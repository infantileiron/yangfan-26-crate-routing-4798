LANES = ("可叠放", "先清洗", "锁扣返修", "人工复测")
STACK, WASH, REPAIR, RETEST = LANES

STACK_LOCK_RISK = 0.05  # 单筐上叠放线允许的最高锁扣返修概率
MAX_RETEST = 300        # 复测台每班名额


def _decide(rows, classes, probabilities, missing, threshold):
    """按模型概率与叠放风险门限为每个筐定线，返回与输入顺序对齐的条目与分线结果。"""
    lock = list(classes).index(REPAIR)
    entries = []
    for row, scores, miss in zip(rows, probabilities, missing):
        top = int(scores.argmax())
        entries.append({
            "sample_id": row["sample_id"],
            "prediction": str(classes[top]),
            "confidence": float(scores[top]),
            "lock_risk": float(scores[lock]),
            "missing": bool(miss),
        })
    for entry in entries:
        # 叠放线只放读数齐全、模型确信且锁扣风险低于门限的筐。
        entry["stacked"] = (not entry["missing"] and entry["prediction"] == STACK
                            and entry["confidence"] >= threshold and entry["lock_risk"] <= STACK_LOCK_RISK)
        if entry["stacked"]:
            entry["reason"] = None
        # 缺读数但已确信是锁扣返修的筐直接进返修，不占复测名额。
        elif entry["missing"] and not (entry["prediction"] == REPAIR and entry["confidence"] >= threshold):
            entry["reason"] = "缺回弹读数"
        elif entry["confidence"] < threshold:
            entry["reason"] = "置信度不足"
        elif entry["prediction"] == STACK:
            entry["reason"] = "锁扣风险待核"
        else:
            entry["reason"] = None
    # 复测名额有限：缺读数筐优先补测（信息量最大），其余名额给锁扣风险最高的筐。
    candidates = sorted((entry for entry in entries if entry["reason"]),
                        key=lambda entry: (not entry["missing"], -entry["lock_risk"],
                                           entry["confidence"], entry["sample_id"]))
    retest = {entry["sample_id"] for entry in candidates[:MAX_RETEST]}
    output = []
    for entry in entries:
        if entry["sample_id"] in retest:
            decision = RETEST
        elif entry["stacked"]:
            decision = STACK
        elif entry["prediction"] == STACK:
            decision = WASH  # 没通过叠放核查的筐只进清洗线，绝不直接叠放。
        else:
            decision = entry["prediction"]
        entry["decision"] = decision
        output.append({
            "sample_id": entry["sample_id"],
            "prediction": entry["prediction"],
            "confidence": round(entry["confidence"], 5),
            "lock_risk": round(entry["lock_risk"], 5),
            "decision": decision,
        })
    return entries, output


def routing(rows, classes, probabilities, threshold, missing, locked=None):
    """待处理筐分线。locked 记录已签发筐的原线，重算时保持不变。"""
    entries, output = _decide(rows, classes, probabilities, missing, threshold)
    if locked:
        by_id = {entry["sample_id"]: entry for entry in entries}
        for row in output:
            lane = locked.get(row["sample_id"])
            if lane in LANES:
                row["decision"] = lane
                row["locked"] = True
                by_id[row["sample_id"]]["decision"] = lane
    reasons = {entry["sample_id"]: entry["reason"] for entry in entries}
    risks = {entry["sample_id"]: entry["lock_risk"] for entry in entries}
    retest_list = [
        {"crate": row["sample_id"], "reason": reasons[row["sample_id"]] or "已签发保持",
         "lock_risk": round(risks[row["sample_id"]], 5)}
        for row in output if row["decision"] == RETEST
    ]
    output.sort(key=lambda row: (LANES.index(row["decision"]), -row["confidence"], row["sample_id"]))
    return output, retest_list


def lock_misplacement_rate(rows, classes, probabilities, missing, threshold):
    """锁扣误放率：留出真值筐走完整分线流程后，真锁扣返修筐被送上叠放线的比例。"""
    entries, _ = _decide(rows, classes, probabilities, missing, threshold)
    locks = [entry for entry, row in zip(entries, rows) if row["track"] == REPAIR]
    if not locks:
        return 0.0
    misplaced = sum(entry["decision"] == STACK for entry in locks)
    return misplaced / len(locks)


def project_handoff(result):
    rows = result["rows"]
    queues = {lane: [{"crate": row["sample_id"], "top_probability": row["confidence"]}
                     for row in rows if row["decision"] == lane] for lane in LANES}
    return {
        "rows": rows,
        "lane_queues": queues,
        "auto_routed": len(rows) - len(queues[RETEST]),
        "retest_list": result.get("retest_list", []),
        "lock_misplacement_rate": result.get("lock_misplacement_rate"),
    }
