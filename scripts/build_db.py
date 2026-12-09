"""第 2 步：把原始 JSON 规范化成 SQLite（data/courses.db）。

为什么用 SQLite：数据只有几百门课，SQLite 不用装服务，一个文件就能带到线上。
先修关系既存成 JSON 树（用来求值），也拆成边表 prereq_edges（用来查"谁需要这门课"）。

数据来源：
- data/raw/asr/<学科>_<学期>.json：课号、标题、学分、描述（含 "prereq:"）、course_id
- data/raw/catalog/<course_id>.json：公开目录页抽出的字段。描述优先用这里的（更新），
  页面没找到时退回 ASR 的描述。
"""
import json
import random
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import DB_PATH, RAW  # noqa: E402
from src.prereq_parser import courses_in, parse_prereq  # noqa: E402

SCHEMA = """
DROP TABLE IF EXISTS courses;
DROP TABLE IF EXISTS prereq_edges;
CREATE TABLE courses (
    code TEXT PRIMARY KEY,
    subject TEXT NOT NULL,
    number TEXT NOT NULL,
    title TEXT,
    credits TEXT,
    description TEXT,
    prereq_text TEXT,
    prereq_json TEXT,
    parse_warnings TEXT,
    url TEXT
);
CREATE TABLE prereq_edges (
    course TEXT NOT NULL,
    requires TEXT NOT NULL,
    PRIMARY KEY (course, requires)
);
"""

# "prereq:" 最常见；也有 "co-requisite: CSci 4041"（CSCI 4511W）。
# 共同修读（coreq）当作先修处理，偏保守：没修过就判"不能选"。写在 README 已知问题里。
PREREQ_SPLIT = re.compile(r"\b(prereq(?:uisites?)?|co-?req(?:uisites?)?)\s*:", re.IGNORECASE)


def split_prereq(description: str) -> tuple[str, str]:
    """把描述末尾的 "prereq: ..." 拆出来。从第一次出现处拆，前面是描述。"""
    m = PREREQ_SPLIT.search(description or "")
    if not m:
        return (description or "").strip(), ""
    rest = description[m.end():].strip()
    if m.group(1).lower().startswith("co"):
        rest = f"coreq {rest}"  # 保留"共同修读"的信息，解析器会设 concurrent_ok
    return description[: m.start()].strip(), rest


def credits_text(c: dict) -> str:
    lo, hi = c.get("credits_minimum", ""), c.get("credits_maximum", "")
    return lo if lo == hi else f"{lo}-{hi}"


def load_rows() -> list[dict]:
    rows = []
    for path in sorted((RAW / "asr").glob("*.json")):
        for c in json.loads(path.read_text(encoding="utf-8"))["courses"]:
            subject = c["subject"]["subject_id"]
            number = c["catalog_number"]
            page_path = RAW / "catalog" / f"{c['course_id']}.json"
            page = json.loads(page_path.read_text(encoding="utf-8")) if page_path.exists() else {}
            found = page.get("found", False)
            desc_full = page.get("description") if found and page.get("description") else c.get("description", "")
            description, prereq_text = split_prereq(desc_full)
            rows.append({
                "code": f"{subject} {number}",
                "subject": subject,
                "number": number,
                "title": c.get("title", ""),
                "credits": credits_text(c),
                "description": description,
                "prereq_text": prereq_text,
                "url": page.get("url") if found else None,
            })
    return rows


def main() -> None:
    rows = load_rows()
    if not rows:
        print("没有原始数据，先运行 python scripts/fetch_courses.py")
        return
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    seen = set()
    warned = []
    n_prereq = 0
    for r in rows:
        if r["code"] in seen:  # 同一课号只留第一条
            continue
        seen.add(r["code"])
        res = parse_prereq(r["prereq_text"], default_subject=r["subject"])
        if res.tree:
            n_prereq += 1
        if res.warnings:
            warned.append((r["code"], r["prereq_text"], res.warnings))
        con.execute(
            "INSERT INTO courses VALUES (?,?,?,?,?,?,?,?,?,?)",
            (r["code"], r["subject"], r["number"], r["title"], r["credits"], r["description"],
             r["prereq_text"], json.dumps(res.tree) if res.tree else None,
             json.dumps(res.warnings, ensure_ascii=False) if res.warnings else None, r["url"]),
        )
        for req in courses_in(res.tree):
            con.execute("INSERT OR IGNORE INTO prereq_edges VALUES (?,?)", (r["code"], req))
    con.commit()
    no_url = con.execute("SELECT COUNT(*) FROM courses WHERE url IS NULL").fetchone()[0]
    con.close()
    print(f"总课数: {len(seen)}")
    print(f"有先修的课: {n_prereq}")
    print(f"有 warnings 的课: {len(warned)}")
    print(f"没有目录页链接的课: {no_url}")
    random.seed(0)
    for code, text, w in random.sample(warned, min(10, len(warned))):
        print(f"- {code}: {text!r}\n    {w}")


if __name__ == "__main__":
    main()
