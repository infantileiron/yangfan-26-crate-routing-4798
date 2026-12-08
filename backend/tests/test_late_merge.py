"""晚到复测数据端到端：并入重算、已签发筐保持原线、重跑不重复生成筐。"""
import pytest
from shift_data import late_rows, make_shift

from src.config.settings import Session
from src.constants.workflow import Decision, Stage
from src.models.run import Run
from src.schemas.requests import ReviewRequest, RunRequest
from src.services import datasets, executor, reviews, runs

THRESHOLD = 0.72


def _settle(run_id):
    job = executor.claim()
    assert job is not None and job[0] == run_id
    executor.execute(job)
    with Session() as db:
        run = db.get(Run, run_id)
        assert run.status == Stage.SUCCEEDED.value, run.error
        return run


def _import(name, rows):
    with Session.begin() as db:
        dataset, _ = datasets.save_in(db, name, rows, "analyst@demo.local")
        return dataset


def test_late_readings_merge_signed_lanes_hold():
    rows, _, true_rebound = make_shift()
    dataset = _import("首班.csv", rows)
    first = runs.submit(RunRequest(dataset_id=dataset.id, label="首班", parameter=THRESHOLD),
                        "analyst@demo.local")
    assert first["base_run_id"] is None
    run1 = _settle(first["id"])
    lanes1 = {row["sample_id"]: row["decision"] for row in run1.result["rows"]}
    assert any(row["rebound"] is None for row in rows if row["split"] == "待处理")

    signed = [row["sample_id"] for row in run1.result["rows"] if row["decision"] != "人工复测"][:500]
    reviews.sign(run1.id, ReviewRequest(decision=Decision.APPROVE, samples=signed, note="首班签发"),
                 "reviewer@demo.local")

    late = late_rows(rows, true_rebound)
    assert late, "应有晚到的复测读数"
    late_dataset = _import("晚到复测.csv", late)
    second = runs.submit(
        RunRequest(dataset_id=late_dataset.id, label="晚到并入", parameter=THRESHOLD,
                   base_run_id=run1.id),
        "analyst@demo.local")
    assert second["base_run_id"] == run1.id
    run2 = _settle(second["id"])

    lanes2 = {row["sample_id"]: row["decision"] for row in run2.result["rows"]}
    assert len(lanes2) == len(run2.result["rows"]) == 5000  # 重跑不重复生成筐
    for sample in signed:  # 已签发筐保持原线
        assert lanes2[sample] == lanes1[sample]
        row = next(row for row in run2.result["rows"] if row["sample_id"] == sample)
        assert row.get("locked") is True
    metrics = {item["label"]: item["value"] for item in run2.result["metrics"]}
    assert metrics["缺回弹读数筐数"] == 0  # 晚到读数已并入
    assert not any(item["reason"] == "缺回弹读数" for item in run2.result["retest_list"])


def test_rerun_same_submission_no_duplicate_crates():
    rows, _, _ = make_shift()
    dataset = _import("整班.csv", rows)
    for label in ("第一次", "第二次"):
        submitted = runs.submit(RunRequest(dataset_id=dataset.id, label=label, parameter=THRESHOLD),
                                "analyst@demo.local")
        run = _settle(submitted["id"])
        samples = [row["sample_id"] for row in run.result["rows"]]
        assert len(samples) == len(set(samples)) == 5000


def test_base_run_must_succeed_first():
    rows, _, _ = make_shift()
    dataset = _import("基准.csv", rows)
    pending = runs.submit(RunRequest(dataset_id=dataset.id, label="排队中", parameter=THRESHOLD),
                          "analyst@demo.local")
    with pytest.raises(Exception, match="基准计算单尚未成功"):
        runs.submit(RunRequest(dataset_id=dataset.id, label="过早并入", parameter=THRESHOLD,
                               base_run_id=pending["id"]),
                    "analyst@demo.local")
    _settle(pending["id"])  # 清理队列，避免影响其他测试


def test_same_content_imports_once():
    rows, _, _ = make_shift()
    first = _import("去重.csv", rows)
    second = _import("去重.csv", rows)
    assert first.id == second.id


def test_chained_late_merges_keep_full_shift():
    rows, _, true_rebound = make_shift()
    dataset = _import("链式首班.csv", rows)
    first = runs.submit(RunRequest(dataset_id=dataset.id, label="链式首班", parameter=THRESHOLD),
                        "analyst@demo.local")
    run1 = _settle(first["id"])
    lanes1 = {row["sample_id"]: row["decision"] for row in run1.result["rows"]}
    signed1 = [row["sample_id"] for row in run1.result["rows"] if row["decision"] == "可叠放"][:100]
    reviews.sign(run1.id, ReviewRequest(decision=Decision.APPROVE, samples=signed1, note="首轮签发"),
                 "reviewer@demo.local")

    late_all = late_rows(rows, true_rebound)
    batch1, batch2 = late_all[:300], late_all[300:]
    assert batch1 and batch2, "缺读数超过 300 个名额，需要两轮晚到"

    first_batch = _import("晚到一批.csv", batch1)
    second = runs.submit(RunRequest(dataset_id=first_batch.id, label="并入一批", parameter=THRESHOLD,
                                    base_run_id=run1.id),
                         "analyst@demo.local")
    run2 = _settle(second["id"])
    lanes2 = {row["sample_id"]: row["decision"] for row in run2.result["rows"]}
    assert len(lanes2) == 5000
    signed2 = [row["sample_id"] for row in run2.result["rows"] if row["decision"] == "锁扣返修"][:50]
    reviews.sign(run2.id, ReviewRequest(decision=Decision.APPROVE, samples=signed2, note="二轮签发"),
                 "reviewer@demo.local")

    second_batch = _import("晚到二批.csv", batch2)
    third = runs.submit(RunRequest(dataset_id=second_batch.id, label="并入二批", parameter=THRESHOLD,
                                   base_run_id=run2.id),
                        "analyst@demo.local")
    run3 = _settle(third["id"])
    lanes3 = {row["sample_id"]: row["decision"] for row in run3.result["rows"]}
    assert len(lanes3) == len(run3.result["rows"]) == 5000  # 链式并入不丢筐、不重复
    metrics = {item["label"]: item["value"] for item in run3.result["metrics"]}
    assert metrics["缺回弹读数筐数"] == 0  # 两轮晚到读数全部并入
    expected = {**{sample: lanes1[sample] for sample in signed1},
                **{sample: lanes2[sample] for sample in signed2}}
    for sample, lane in expected.items():  # 各轮签发保持原线
        assert lanes3[sample] == lane
