from collections import Counter
from statistics import median

from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import f1_score, recall_score

FEATURES = ("mass_delta", "residue", "rebound", "corner_gap")


def train_classifier(rows):
    fit = [row for row in rows if row["split"] == "参考"]
    holdout = [row for row in rows if row["split"] == "留出"]
    pending = [row for row in rows if row["split"] == "待处理"]
    track_names = {"可叠放", "先清洗", "锁扣返修"}
    if not pending:
        raise ValueError("请上传至少一个待分线周转筐。")
    for samples, minimum in ((fit, 10), (holdout, 4)):
        counts = Counter(row["track"] for row in samples)
        if counts.keys() != track_names or any(value < minimum for value in counts.values()):
            raise ValueError("每种分线至少需要 10 个参考筐与 4 个留出筐，均需填写人工分线。")

    # 台架偶尔丢回弹读数：以参考与留出筐的回弹中位数插补，并加缺读数指示特征。
    present = [row["rebound"] for row in fit + holdout if row["rebound"] is not None]
    fill = float(median(present)) if present else 0.0

    def vector(row):
        rebound = row["rebound"]
        return [row["mass_delta"], row["residue"], fill if rebound is None else rebound,
                row["corner_gap"], 1.0 if rebound is None else 0.0]

    model = ExtraTreesClassifier(n_estimators=150, min_samples_leaf=3, class_weight="balanced",
                                 random_state=261129, n_jobs=1)
    model.fit([vector(row) for row in fit], [row["track"] for row in fit])
    expected = [row["track"] for row in holdout]
    predicted = model.predict([vector(row) for row in holdout])
    recalls = recall_score(expected, predicted, labels=model.classes_, average=None)
    metrics = [("留出宏 F1", f1_score(expected, predicted, average="macro")),
               *[(f"{name}召回", score) for name, score in zip(model.classes_, recalls)]]
    return {
        "pending": pending,
        "classes": model.classes_,
        "probabilities": model.predict_proba([vector(row) for row in pending]),
        "missing": [row["rebound"] is None for row in pending],
        "holdout": holdout,
        "holdout_probabilities": model.predict_proba([vector(row) for row in holdout]),
        "holdout_missing": [row["rebound"] is None for row in holdout],
        "metrics": metrics,
    }
