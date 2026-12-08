"""测试环境：在任何 src 导入前固定连接串，使用 sqlite 与本地目录，不依赖 Compose。"""
import os
import shutil
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

WORK = BACKEND / "tests" / ".work"
shutil.rmtree(WORK, ignore_errors=True)
(WORK / "artifacts").mkdir(parents=True)

os.environ["DATABASE_URL"] = f"sqlite:///{WORK}/workbench.db"
os.environ["REDIS_URL"] = "redis://127.0.0.1:1/0"  # 唤醒信号失败时自动退化为轮询
os.environ["JWT_SECRET"] = "test-secret"
os.environ["JWT_ISSUER"] = "test-issuer"
os.environ["ARTIFACTS_DIR"] = str(WORK / "artifacts")

from migrations.bootstrap import migrate  # noqa: E402
from src.config.settings import engine  # noqa: E402

migrate(engine)
