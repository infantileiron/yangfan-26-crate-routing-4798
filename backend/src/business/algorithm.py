from .classifier import train_classifier
from .handoff import lock_misplacement_rate, routing


def analyze(rows, parameter, locked=None):
    trained = train_classifier(rows)
    output, retest_list = routing(
        trained["pending"], trained["classes"], trained["probabilities"],
        parameter, trained["missing"], locked=locked)
    # 整班锁扣误放率：用留出真值筐走同一套分线流程实测，直接对标 2% 红线。
    lock_rate = lock_misplacement_rate(
        trained["holdout"], trained["classes"], trained["holdout_probabilities"],
        trained["holdout_missing"], parameter)
    missing = sum(trained["missing"])
    uncertain = sum(row["decision"] == "人工复测" for row in output)
    metrics = trained["metrics"] + [
        ("缺回弹读数筐数", missing),
        ("人工复测筐数", uncertain),
        ("锁扣误放率", lock_rate),
    ]
    return {
        "rows": output,
        "retest_list": retest_list,
        "lock_misplacement_rate": round(lock_rate, 5),
        "summary": f"{len(output)} 个返仓筐，{uncertain} 个需人工复测，锁扣误放率（留出真值实测）{lock_rate:.2%}。",
        "metrics": [{"label": name, "value": round(float(value), 5)} for name, value in metrics],
        "notes": [
            "仅使用返仓台架的四种测量，不根据站点身份分线。",
            "缺回弹读数的筐按中位数插补并加缺读数标记，一律不直接上叠放线。",
            "低置信度筐须核查原始测量后再分线，复测台每班最多 300 个名额。",
            "锁扣误放率按留出真值筐实测：真锁扣返修筐被送上叠放线的比例。",
        ],
    }
