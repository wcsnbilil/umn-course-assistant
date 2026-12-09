"""第 1 步：抓取课程数据，存成原始 JSON。

为什么这样做：
- 用 Coursedog 的 JSON 接口，因为公开目录网页本身就从这里取数据，比解析 HTML 稳。
- 每个学科只发 1 个请求，请求之间停 2 秒。结果存到 data/raw/，以后都读缓存，不重复抓。
- 只抓公开数据，不带任何登录信息。

用法（PowerShell）：
    python scripts/fetch_courses.py            # 抓 config.SUBJECTS 里的学科
    python scripts/fetch_courses.py --force    # 忽略缓存重新抓
"""
import argparse
import json
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import RAW, REQUEST_DELAY_SEC, SUBJECTS, USER_AGENT  # noqa: E402

API = "https://app.coursedog.com/api/v1/cm/umn_umntc_peoplesoft/courses/"


def fetch_subject(subject: str) -> object:
    resp = requests.get(
        API,
        params={"subjectCode": subject},
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()


def count_records(data: object) -> int:
    # 接口可能返回列表，也可能返回 {id: course} 的字典。两种都认。
    if isinstance(data, list):
        return len(data)
    if isinstance(data, dict):
        return len(data)
    return 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    out_dir = RAW / "courses"
    out_dir.mkdir(parents=True, exist_ok=True)

    for i, subject in enumerate(SUBJECTS):
        path = out_dir / f"{subject}.json"
        if path.exists() and not args.force:
            print(f"[skip] {subject}: 已有缓存 {path}")
            continue
        if i > 0:
            time.sleep(REQUEST_DELAY_SEC)
        try:
            data = fetch_subject(subject)
        except Exception as e:  # 网络错误、403、非 JSON 都在这里
            print(f"[fail] {subject}: {e}")
            print("       接口不可用时请把这行错误发给我，我们改用公开课程页。")
            continue
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[ok]   {subject}: {count_records(data)} 条 -> {path}")


if __name__ == "__main__":
    main()
