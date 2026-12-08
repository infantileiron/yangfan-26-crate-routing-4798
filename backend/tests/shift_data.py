"""整班仿真数据：参考/留出标注筐 + 五千待分线筐（含缺回弹读数），并保留真值。"""
from random import Random

TRACKS = ("可叠放", "先清洗", "锁扣返修")
PENDING = 5000
MISSING_RATE = 0.08


def _draw(track, rng):
    if track == "可叠放":
        return (rng.uniform(-15, 270), rng.uniform(0, 38), rng.uniform(6, 13), rng.uniform(0.5, 5))
    if track == "先清洗":
        return (rng.uniform(28, 410), rng.uniform(31, 95), rng.uniform(5.5, 14), rng.uniform(1, 6))
    return (rng.uniform(-20, 320), rng.uniform(3, 69), rng.uniform(0.4, 7), rng.uniform(5, 16))


def make_shift(seed=20261208, n_pending=PENDING, missing_rate=MISSING_RATE):
    """返回 (rows, truth, true_rebound)。truth/ true_rebound 以待分线筐编号为键。"""
    rng = Random(seed)
    rows = []
    for split, tag, count in (("参考", "T", 240), ("留出", "H", 75)):
        for idx in range(count):
            track = TRACKS[idx % len(TRACKS)]
            mass, residue, rebound, gap = _draw(track, rng)
            rows.append(dict(sample_id=f"QL-{tag}{idx + 1:03d}", split=split, track=track,
                             mass_delta=mass, residue=residue, rebound=rebound, corner_gap=gap))
    truth, true_rebound = {}, {}
    for idx in range(n_pending):
        track = rng.choices(TRACKS, weights=(0.6, 0.25, 0.15))[0]
        mass, residue, rebound, gap = _draw(track, rng)
        sample = f"QL-P{idx + 1:04d}"
        truth[sample] = track
        true_rebound[sample] = rebound
        rows.append(dict(sample_id=sample, split="待处理", track=None, mass_delta=mass,
                         residue=residue, rebound=None if rng.random() < missing_rate else rebound,
                         corner_gap=gap))
    return rows, truth, true_rebound


def late_rows(rows, true_rebound):
    """晚到的复测读数：补回台架丢失的回弹，只含原先缺读数的筐。"""
    late = []
    for row in rows:
        if row["split"] == "待处理" and row["rebound"] is None:
            late.append({**row, "rebound": true_rebound[row["sample_id"]]})
    return late
