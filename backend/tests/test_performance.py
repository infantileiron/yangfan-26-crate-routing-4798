"""整班分线资源上限：5000 筐 ≤15 秒，峰值内存 <256MiB（独立进程测量）。"""
import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).with_name("perf_shift.py")


def test_shift_within_time_and_memory_limits():
    proc = subprocess.run([sys.executable, "-I", str(SCRIPT)], capture_output=True, text=True,
                          timeout=120)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    assert report["rows"] == 5000
    assert report["elapsed"] < 15, f"分线耗时 {report['elapsed']:.2f}s 超过 15s"
    assert report["peak_mib"] < 256, f"峰值内存 {report['peak_mib']:.1f}MiB 超过 256MiB"
