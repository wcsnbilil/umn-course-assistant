"""结构化查询：直接查 SQLite，不经过向量检索。

为什么单独一层：先修和"能不能选"是确定的逻辑问题，答案必须可复现。
这里的结果会原样交给 LLM 组织语言，LLM 不负责判断。
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading

from src.config import DB_PATH
from src.prereq_parser import evaluate, to_text

CODE_RE = re.compile(r"\b([A-Za-z]{2,5})\s*(\d{4}[A-Za-z]?)\b")


def normalize(code: str) -> str:
    """"csci4041" / "CSCI 4041" / "Csci  4041" -> "CSCI 4041"。"""
    m = CODE_RE.search(code or "")
    if not m:
        return (code or "").strip().upper()
    return f"{m.group(1).upper()} {m.group(2).upper()}"


def connect(path=DB_PATH) -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    return con


_con: sqlite3.Connection | None = None  # 测试时可以换成内存库
# Streamlit 每次访问在不同线程里运行脚本，而 SQLite 连接不能跨线程用，所以每个线程一个连接。
_local = threading.local()


def _db(con: sqlite3.Connection | None) -> sqlite3.Connection:
    if con is not None:
        return con
    if _con is not None:
        return _con
    if getattr(_local, "con", None) is None:
        _local.con = connect()
    return _local.con


def get_course(code: str, con: sqlite3.Connection | None = None) -> dict | None:
    row = _db(con).execute("SELECT * FROM courses WHERE code = ?", (normalize(code),)).fetchone()
    return dict(row) if row else None


def get_prereqs(code: str, con: sqlite3.Connection | None = None) -> dict | None:
    """返回 {code, title, url, text: 原文, tree, readable: 树转回的文字}。课不存在返回 None。"""
    c = get_course(code, con)
    if c is None:
        return None
    tree = json.loads(c["prereq_json"]) if c["prereq_json"] else None
    return {
        "code": c["code"],
        "title": c["title"],
        "url": c["url"],
        "text": c["prereq_text"] or "",
        "tree": tree,
        "readable": to_text(tree),
        "warnings": json.loads(c["parse_warnings"]) if c["parse_warnings"] else [],
    }


def eligible_courses(
    completed: set[str],
    level_prefix: str = "4",
    subject: str | None = None,
    con: sqlite3.Connection | None = None,
) -> dict[str, list[dict]]:
    """按先修树把课分成三组：能选 / 可能能选（需要同意等，代码判断不了）/ 不能选。

    已修过的课不出现在结果里。只看课号以 level_prefix 开头的课。
    """
    done = {normalize(c) for c in completed}
    sql = "SELECT code, title, url, prereq_text, prereq_json FROM courses WHERE number LIKE ?"
    args: list = [f"{level_prefix}%"]
    if subject:
        sql += " AND subject = ?"
        args.append(subject.upper())
    groups: dict[str, list[dict]] = {"eligible": [], "maybe": [], "not_eligible": []}
    for row in _db(con).execute(sql + " ORDER BY code", args):
        if row["code"] in done:
            continue
        tree = json.loads(row["prereq_json"]) if row["prereq_json"] else None
        result = evaluate(tree, done)
        item = {"code": row["code"], "title": row["title"], "url": row["url"],
                "prereq_text": row["prereq_text"] or ""}
        key = "eligible" if result is True else "maybe" if result is None else "not_eligible"
        groups[key].append(item)
    return groups


def list_courses(subject: str | None = None, query: str = "", con: sqlite3.Connection | None = None) -> list[dict]:
    """课程目录页用：按学科和关键词（课号或课名）筛选。"""
    sql = "SELECT code, subject, number, title, credits FROM courses WHERE 1=1"
    args: list = []
    if subject:
        sql += " AND subject = ?"
        args.append(subject.upper())
    q = query.strip()
    if q:
        sql += " AND (REPLACE(code, ' ', '') LIKE ? OR title LIKE ?)"
        args += [f"%{q.replace(' ', '')}%", f"%{q}%"]
    return [dict(r) for r in _db(con).execute(sql + " ORDER BY subject, number", args)]


def subject_counts(con: sqlite3.Connection | None = None) -> dict[str, int]:
    return {r[0]: r[1] for r in _db(con).execute("SELECT subject, COUNT(*) FROM courses GROUP BY subject ORDER BY subject")}


def unlocks(code: str, con: sqlite3.Connection | None = None) -> list[dict]:
    """哪些课的先修里出现了这门课（学完它可能解锁的课）。"""
    rows = _db(con).execute(
        "SELECT c.code, c.title FROM prereq_edges e JOIN courses c ON c.code = e.course "
        "WHERE e.requires = ? ORDER BY c.code", (normalize(code),))
    return [dict(r) for r in rows]
