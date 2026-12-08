"""整班分线验收：缺读数筐完成分线、复测清单 300 名额、锁扣误放率 ≤2%、演示断言。"""
import time
from collections import Counter

from shift_data import make_shift

from src.business.algorithm import analyze
from src.business.demo import demo_rows
from src.business.handoff import MAX_RETEST
from src.business.profile import PROFILE

THRESHOLD = 0.72


def test_missing_readings_all_routed():
    rows, _, _ = make_shift()
    result = analyze(rows, THRESHOLD)
    decisions = {row["sample_id"]: row["decision"] for row in result["rows"]}
    pending = [row for row in rows if row["split"] == "待处理"]
    assert len(pending) == 5000
    assert len(result["rows"]) == len(decisions) == 5000  # 每筐恰有一条分线
    missing = [row["sample_id"] for row in pending if row["rebound"] is None]
    assert len(missing) > 300  # 仿真规模足以压过复测名额
    for sample in missing:  # 缺读数筐全部分线，且一律不上叠放线
        assert decisions[sample] in ("先清洗", "锁扣返修", "人工复测")


def test_retest_list_capped_and_prioritized():
    rows, _, _ = make_shift()
    result = analyze(rows, THRESHOLD)
    retest = [row for row in result["rows"] if row["decision"] == "人工复测"]
    assert 0 < len(retest) <= MAX_RETEST
    assert len(result["retest_list"]) == len(retest)
    reasons = Counter(item["reason"] for item in result["retest_list"])
    missing_count = sum(1 for row in rows if row["split"] == "待处理" and row["rebound"] is None)
    # 缺读数筐优先占用复测名额
    assert reasons["缺回弹读数"] == min(MAX_RETEST, missing_count)


def test_lock_misplacement_within_two_percent():
    rows, truth, _ = make_shift()
    result = analyze(rows, THRESHOLD)
    decisions = {row["sample_id"]: row["decision"] for row in result["rows"]}
    locks = [sample for sample, track in truth.items() if track == "锁扣返修"]
    misplaced = [sample for sample in locks if decisions[sample] == "可叠放"]
    assert len(misplaced) / len(locks) <= 0.02
    metrics = {item["label"]: item["value"] for item in result["metrics"]}
    assert metrics["锁扣误放率"] <= 0.02
    assert result["lock_misplacement_rate"] <= 0.02


def test_shift_timing():
    rows, _, _ = make_shift()
    start = time.perf_counter()
    analyze(rows, THRESHOLD)
    assert time.perf_counter() - start < 15


def test_demo_verification_unchanged():
    result = analyze(demo_rows(), THRESHOLD)
    decisions = {row["sample_id"]: row for row in result["rows"]}
    for assertion in PROFILE["verification"]["assertions"]:
        row = decisions[assertion["sample_id"]]
        if "value" in assertion:
            assert row[assertion["key"]] == assertion["value"]
        else:
            assert assertion["min"] <= row[assertion["key"]] <= assertion["max"]
