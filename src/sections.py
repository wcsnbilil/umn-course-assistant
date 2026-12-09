"""开课数据（section）：时间、地点、教授。排课和课程详情页用。

数据文件 data/sections.json 由 scripts/fetch_sections.py 生成，格式（已整理过，和接口原始格式无关）：
{
  "term": "1269", "term_name": "Fall 2026", "fetched_at": "...", "source": "...",
  "courses": {
    "CSCI 4041": [
      {"class_number": "12345", "number": "001", "component": "LEC", "mode": "In Person",
       "instructors": ["Jane Doe"],
       "meetings": [{"days": ["M", "W"], "start": "09:45", "end": "11:00", "location": "Keller 3-210"}]}
    ]
  }
}
没有这个文件时，所有函数都返回空，页面显示"还没有开课数据"，其他功能不受影响。
"""
from __future__ import annotations

import json
from functools import lru_cache

from src.config import DATA

PATH = DATA / "sections.json"
DAYS = ["M", "T", "W", "R", "F", "S", "U"]  # UMN 的写法：R 是周四，U 是周日
DAY_CN = {"M": "周一", "T": "周二", "W": "周三", "R": "周四", "F": "周五", "S": "周六", "U": "周日"}


@lru_cache(maxsize=1)
def load(path=PATH) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def term_name() -> str:
    return load().get("term_name", "")


def all_courses() -> dict[str, list[dict]]:
    return load().get("courses", {})


def for_course(code: str) -> list[dict]:
    return all_courses().get(code, [])


def to_minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")[:2]
    return int(h) * 60 + int(m)


def fmt_time(hhmm: str) -> str:
    """'13:25' -> '1:25 PM'，和 UMN 页面的写法一致，方便对照。"""
    m = to_minutes(hhmm)
    h, mm = divmod(m, 60)
    return f"{(h - 1) % 12 + 1}:{mm:02d} {'AM' if h < 12 else 'PM'}"


def meeting_text(mt: dict) -> str:
    if not mt.get("days") or not mt.get("start"):
        return "时间待定 / 线上"
    days = "".join(mt["days"])
    return f"{days} {fmt_time(mt['start'])}–{fmt_time(mt['end'])}"


def table(secs: list[dict]) -> list[dict]:
    """课程详情页的表格行。"""
    rows = []
    for s in sorted(secs, key=lambda x: x["number"]):
        rows.append({
            "班级": f"{s['number']} {s['component']}",
            "时间": "；".join(meeting_text(m) for m in s["meetings"]) or "时间待定 / 线上",
            "地点": "；".join(m.get("location") or "" for m in s["meetings"]).strip("；"),
            "教授": "、".join(s["instructors"]) or "待定",
            "方式": s.get("mode", ""),
            "Class #": s["class_number"],
        })
    return rows


def instructors() -> dict[str, list[str]]:
    """教授 -> 这学期教的课。"""
    out: dict[str, set[str]] = {}
    for code, secs in all_courses().items():
        for s in secs:
            for name in s["instructors"]:
                out.setdefault(name, set()).add(code)
    return {k: sorted(v) for k, v in sorted(out.items())}
