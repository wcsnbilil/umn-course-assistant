"""第 4 步：从 data/courses.db 和专业要求页建检索索引（data/index/）。

用法（PowerShell）：
    python scripts/build_index.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.retrieval import build_index  # noqa: E402

if __name__ == "__main__":
    t = time.time()
    n = build_index()
    print(f"索引建好了：{n} 条文档，用时 {time.time() - t:.1f} 秒")
