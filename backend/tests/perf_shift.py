"""独立进程测量整班分线的耗时与峰值内存，供 test_performance 调用。"""
import json
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.shift_data import make_shift  # noqa: E402
from src.business.algorithm import analyze  # noqa: E402


def main():
    rows, _, _ = make_shift()
    start = time.perf_counter()
    result = analyze(rows, 0.72)
    elapsed = time.perf_counter() - start
    peak_mib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(json.dumps({"elapsed": elapsed, "peak_mib": peak_mib, "rows": len(result["rows"])}))


if __name__ == "__main__":
    main()
