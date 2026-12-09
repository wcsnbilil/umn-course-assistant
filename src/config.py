"""集中放路径和环境变量。其他模块只从这里读配置。"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RAW = DATA / "raw"
DB_PATH = DATA / "courses.db"
INDEX_DIR = DATA / "index"

# 先只做这些学科。CSCI 是主角，MATH 和 EE 常出现在 CSCI 的先修课里。
SUBJECTS = ["CSCI", "MATH", "EE"]

# 抓取限速：两次请求之间至少隔几秒。
REQUEST_DELAY_SEC = 2.0
USER_AGENT = "umn-course-assistant/0.1 (student project; slow crawl)"

CATALOG_BASE = "https://umtc.catalog.prod.coursedog.com"


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """很简单的 .env 读取，不为这点事多装一个包。"""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())
