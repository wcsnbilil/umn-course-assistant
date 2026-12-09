"""第 1 步：抓取课程数据。分两段，都只抓公开数据、不登录、限速、带缓存。

为什么这样做：
- 原计划用 Coursedog 的 JSON 接口，但它返回 401（要登录）。我们不绕过登录。
- 第 1 段：UMN ASR 的公开接口 courses.umn.edu，每个学科 1 个请求，拿到全部课号、
  标题、学分、描述（描述末尾带 "prereq:"）和 PeopleSoft 的 course_id。
- 第 2 段：用 course_id 拼出公开目录页 https://umtc.catalog.prod.coursedog.com/courses/<course_id>1
  （例如 CSCI 4041: 003675 -> 0036751），每页间隔 >= 2 秒。目录页是出处链接，
  里面的描述是最新的官方文字。只存抽出来的几个字段，不存整页 HTML（每页约 700KB，
  放在 OneDrive 里太占空间）。已经抓过的页跳过，可以中断后接着抓。

用法（PowerShell）：
    python scripts/fetch_courses.py              # 两段都跑
    python scripts/fetch_courses.py --list-only  # 只跑第 1 段
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import CATALOG_BASE, RAW, REQUEST_DELAY_SEC, SUBJECTS, USER_AGENT  # noqa: E402

ASR = "https://courses.umn.edu/campuses/umntc/terms/{term}/courses.json"
# 学期代码 = 1 + 两位年份 + 季节（3 春，5 夏，9 秋）。先用最新的，失败再往前。
TERMS = ["1273", "1269"]

_last_request = 0.0


def polite_get(url: str, **kwargs) -> requests.Response:
    """所有请求都走这里，保证两次请求之间至少隔 REQUEST_DELAY_SEC 秒。"""
    global _last_request
    wait = REQUEST_DELAY_SEC - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    try:
        return requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60, **kwargs)
    finally:
        _last_request = time.time()


def catalog_id(course_id: str) -> str:
    return f"{course_id}1"


def catalog_url(course_id: str) -> str:
    return f"{CATALOG_BASE}/courses/{catalog_id(course_id)}"


# ---------- 第 1 段：课程列表 ----------

def fetch_list(subject: str) -> Path | None:
    out_dir = RAW / "asr"
    out_dir.mkdir(parents=True, exist_ok=True)
    for term in TERMS:
        path = out_dir / f"{subject}_{term}.json"
        if path.exists():
            print(f"[skip] {subject} {term}: 已有缓存")
            return path
    for term in TERMS:
        path = out_dir / f"{subject}_{term}.json"
        try:
            resp = polite_get(ASR.format(term=term), params={"q": f"subject_id={subject}"})
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"[fail] {subject} {term}: {e}")
            continue
        if not data.get("courses"):
            print(f"[empty] {subject} {term}")
            continue
        path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[ok]   {subject} {term}: {len(data['courses'])} 门课")
        return path
    return None


# ---------- 第 2 段：目录页 ----------

def parse_catalog_page(html: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    out: dict = {}
    h2 = soup.find("h2", class_="heading-5")
    if h2:
        heading = h2.get_text(" ", strip=True)
        out["heading"] = heading
        m = re.search(r"\(([\d.\-]+) Cr\.\)", heading)
        if m:
            out["credits"] = m.group(1)
    for f in soup.select(".field"):
        text = f.get_text("\n", strip=True)
        if text.startswith("Course description"):
            out["description"] = text[len("Course description"):].strip()
            break
    return out


def fetch_pages(list_paths: list[Path]) -> None:
    out_dir = RAW / "catalog"
    out_dir.mkdir(parents=True, exist_ok=True)
    todo = []
    for p in list_paths:
        for c in json.loads(p.read_text(encoding="utf-8"))["courses"]:
            todo.append((c["subject"]["subject_id"], c["catalog_number"], c["course_id"]))
    print(f"共 {len(todo)} 门课，按每页 {REQUEST_DELAY_SEC} 秒估计约 {len(todo) * REQUEST_DELAY_SEC / 60:.0f} 分钟")
    ok = missing = 0
    for n, (subject, number, course_id) in enumerate(todo, 1):
        path = out_dir / f"{course_id}.json"
        if path.exists():
            continue
        url = catalog_url(course_id)
        try:
            resp = polite_get(url)
        except Exception as e:
            print(f"[fail] {subject} {number}: {e}")
            continue
        record = {"code": f"{subject} {number}", "course_id": course_id, "url": url, "status": resp.status_code}
        if resp.status_code == 200:
            record.update(parse_catalog_page(resp.text))
        # 页面在但没抽到标题，说明 id 不对或页面格式变了，标记出来。
        record["found"] = bool(record.get("heading")) and f"{subject} {number}" in record.get("heading", "").upper()
        ok += record["found"]
        missing += not record["found"]
        path.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
        if n % 25 == 0 or not record["found"]:
            print(f"[{n}/{len(todo)}] {subject} {number}: {'ok' if record['found'] else 'NOT FOUND'}")
    print(f"本次新抓：找到 {ok}，没找到 {missing}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list-only", action="store_true")
    args = parser.parse_args()
    paths = [p for s in SUBJECTS if (p := fetch_list(s))]
    if not args.list_only:
        fetch_pages(paths)


if __name__ == "__main__":
    main()
