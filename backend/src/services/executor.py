import json
import logging
import math
from datetime import timedelta

from sqlalchemy import and_, or_, select, update

from src.business.algorithm import analyze
from src.business.profile import PROFILE
from src.config.settings import ARTIFACTS, Session
from src.constants.workflow import Decision, Stage
from src.models.base import new_id, utcnow
from src.models.dataset import Dataset
from src.models.review import Review
from src.models.run import Run
from src.services.audit import record
from src.services.exports import result_keys
from src.utils.csv_data import render_csv

log = logging.getLogger(__name__)
LEASE = timedelta(minutes=10)
MAX_ATTEMPTS = 3


def claim():
    expired = utcnow() - LEASE
    stale = and_(Run.status == Stage.RUNNING.value, Run.started_at < expired)
    available = or_(Run.status == Stage.QUEUED.value, stale)
    with Session.begin() as db:
        exhausted = db.scalars(select(Run).where(stale, Run.attempts >= MAX_ATTEMPTS).with_for_update(skip_locked=True))
        for run in exhausted:
            run.status = Stage.FAILED.value
            run.error = "后台任务多次中断。请提交新的计算单。"
            run.finished_at = utcnow()
            record(db, "worker", "run_failed", run.id)
        run = db.scalar(
            select(Run).where(available, Run.attempts < MAX_ATTEMPTS)
            .order_by(Run.created_at, Run.id).limit(1).with_for_update(skip_locked=True)
        )
        if run is None:
            return None
        run.status = Stage.RUNNING.value
        run.lease = new_id()
        run.started_at = utcnow()
        run.attempts += 1
        dataset = db.get(Dataset, run.dataset_id)
        return run.id, run.lease, run.parameter, dataset.rows, run.base_run_id


def verify_result(result):
    if not result["rows"]:
        raise ValueError("当前参数没有得到可交接的结果。请检查数据并调整参数。")
    samples = set()
    chart = PROFILE["chart"]["key"]
    for row in result["rows"]:
        if not set(result_keys()).issubset(row) or row["sample_id"] in samples:
            raise ValueError("算法结果包含重复样本或缺少导出列。")
        if not isinstance(row[chart], (float, int)) or not math.isfinite(row[chart]):
            raise ValueError("算法结果包含无效的图表数值。")
        samples.add(row["sample_id"])
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    return result


def merge_late(base_run_id, late_rows):
    """并入晚到的复测读数：沿基准链回溯，以最初计算单的数据为底，各轮晚到行
    按样本号逐层覆盖去重；链上历次签发（approve）的筐保持原线。
    返回 (合并后的行, 签发锁定的分线)。"""
    with Session() as db:
        chain = []
        run = db.get(Run, base_run_id)
        if run is None or run.status != Stage.SUCCEEDED.value or run.result is None:
            raise ValueError("基准计算单不存在或尚未成功，无法并入晚到数据。")
        while run is not None:
            chain.append(run)
            run = db.get(Run, run.base_run_id) if run.base_run_id else None
        versions = [db.get(Dataset, item.dataset_id).rows for item in reversed(chain)]
        locked = {}
        for item in reversed(chain):  # 由早到晚，晚签发的覆盖先签发的
            review = db.scalar(select(Review).where(Review.run_id == item.id))
            if review and review.decision == Decision.APPROVE.value:
                lanes = {row["sample_id"]: row["decision"] for row in item.result["rows"]}
                for sample in dict.fromkeys(review.samples):
                    if sample in lanes:
                        locked[sample] = lanes[sample]
    merged = {}
    for rows in versions:
        for row in rows:
            merged[row["sample_id"]] = row
    for row in late_rows:
        merged[row["sample_id"]] = row
    return list(merged.values()), locked


def execute(job):
    run_id, lease, parameter, rows, base_run_id = job
    artifact = None
    result = None
    error = None
    try:
        locked = None
        if base_run_id:
            rows, locked = merge_late(base_run_id, rows)
        result = verify_result(analyze(rows, parameter, locked=locked))
        artifact = f"{run_id}-{lease}.csv"
        path = ARTIFACTS / artifact
        temporary = path.with_suffix(".tmp")
        temporary.write_text("\ufeff" + render_csv(result["rows"], result_keys(), protect=True), encoding="utf-8")
        temporary.replace(path)
    except ValueError as exc:
        error = str(exc)
    except Exception:
        log.exception("Run %s failed", run_id)
        error = "计算或导出失败。请检查输入并重新提交。"
    if error:
        result = None
    stage = Stage.FAILED.value if error else Stage.SUCCEEDED.value
    with Session.begin() as db:
        change = db.execute(update(Run).where(Run.id == run_id, Run.lease == lease, Run.status == Stage.RUNNING.value).values(
            status=stage, result=result, artifact=artifact if not error else None, error=error, finished_at=utcnow(),
        ))
        if change.rowcount:
            record(db, "worker", f"run_{stage}", run_id)
    if artifact and (error or not change.rowcount):
        (ARTIFACTS / artifact).unlink(missing_ok=True)
