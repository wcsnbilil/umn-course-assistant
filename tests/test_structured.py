"""结构化查询的测试。用内存里的小数据库，不依赖抓取结果。"""
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.build_db import SCHEMA  # noqa: E402
from src.prereq_parser import parse_prereq  # noqa: E402
from src.structured import eligible_courses, get_course, get_prereqs, normalize  # noqa: E402

COURSES = [
    ("CSCI 2011", "Discrete Structures", "MATH 1271"),
    ("CSCI 4041", "Algorithms", "[(CSCI 1913 or CSCI 1933) and CSCI 2011] or Graduate Student Standing"),
    ("CSCI 4061", "Operating Systems", "CSCI 2021 or instructor consent"),
    ("CSCI 4011", "Formal Languages", "CSCI 2011"),
    ("CSCI 4970", "Directed Studies", ""),
]


def make_db() -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    for code, title, prereq in COURSES:
        subject, number = code.split()
        tree = parse_prereq(prereq).tree
        con.execute(
            "INSERT INTO courses VALUES (?,?,?,?,?,?,?,?,?,?)",
            (code, subject, number, title, "4", "desc", prereq,
             json.dumps(tree) if tree else None, None, f"https://example/{number}"),
        )
    return con


def test_normalize():
    assert normalize("csci4041") == "CSCI 4041"
    assert normalize(" Csci  4041 ") == "CSCI 4041"


def test_get_course_and_missing():
    con = make_db()
    assert get_course("csci 4041", con)["title"] == "Algorithms"
    assert get_course("CSCI 9999", con) is None


def test_get_prereqs():
    con = make_db()
    p = get_prereqs("CSCI 4041", con)
    assert p["text"].startswith("[(CSCI 1913")
    assert p["readable"] == "((CSCI 1913 OR CSCI 1933) AND CSCI 2011) OR graduate student standing"
    assert get_prereqs("CSCI 4970", con)["readable"] == "无"


def test_eligible_three_groups():
    con = make_db()
    g = eligible_courses({"CSCI 1933", "CSCI 2011"}, "4", con=con)
    codes = {k: [c["code"] for c in v] for k, v in g.items()}
    assert codes["eligible"] == ["CSCI 4011", "CSCI 4041", "CSCI 4970"]
    assert codes["maybe"] == ["CSCI 4061"]  # 需要老师同意，代码判断不了
    assert codes["not_eligible"] == []


def test_eligible_excludes_completed_and_level():
    con = make_db()
    g = eligible_courses({"csci1933", "CSCI 2011", "CSCI 4011"}, "4", con=con)
    all_codes = [c["code"] for v in g.values() for c in v]
    assert "CSCI 4011" not in all_codes  # 修过的不出现
    assert "CSCI 2011" not in all_codes  # 不是 4 字头


def test_not_eligible():
    con = make_db()
    g = eligible_courses(set(), "4", con=con)
    assert [c["code"] for c in g["not_eligible"]] == ["CSCI 4011", "CSCI 4041"]


def test_default_connection_works_from_another_thread():
    # Streamlit 在不同线程里运行脚本；默认连接不能跨线程共用。
    import threading
    from src import structured
    from src.config import DB_PATH
    if not DB_PATH.exists():
        return
    structured.get_course("CSCI 4041")
    errors = []
    th = threading.Thread(target=lambda: errors.append(None) if structured.get_course("CSCI 4041") else errors.append("missing"))
    th.start(); th.join()
    assert errors == [None]
