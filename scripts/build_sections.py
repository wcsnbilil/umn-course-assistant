"""把 courses.umn.edu 的原始开课数据整理成 data/sections.json（网站和排课用）。

为什么要整理：
- 原始 JSON 在 data/raw/（不提交），每个学科几 MB；线上只需要时间、地点、教授几个字段。
- 原始数据里有教师邮箱。邮箱不存、不显示，只留名字。
- 只保留要打印出来的教师（role=PI 且 print=Y）和要打印的 section（print != N）。

原始数据由 scripts/fetch_courses.py 第 1 段抓取（courses.umn.edu 公开接口，不登录，限速）。

用法（PowerShell）：
    python scripts/build_sections.py            # 自动选 data/raw/asr 里最新的学期
    python scripts/build_sections.py --term 1273
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import RAW, SUBJECTS  # noqa: E402
from src.sections import PATH  # noqa: E402

DAY_MAP = {"m": "M", "t": "T", "w": "W", "th": "R", "f": "F", "sa": "S", "su": "U", "s": "S", "u": "U"}
SEASON = {"3": "Spring", "5": "Summer", "9": "Fall"}


def term_name(term: str) -> str:
    """1273 -> Spring 2027（学期代码 = 1 + 两位年份 + 季节）。"""
    return f"{SEASON.get(term[3], '?')} 20{term[1:3]}"


def norm_time(t: str | None) -> str | None:
    if not t:
        return None
    parts = t.strip().split(":")
    return f"{int(parts[0]):02d}:{parts[1][:2]}" if len(parts) >= 2 else None


def convert_section(s: dict) -> dict | None:
    if str(s.get("print", "Y")).upper() == "N":
        return None
    meetings = []
    for mp in s.get("meeting_patterns") or []:
        days = [DAY_MAP[d["abbreviation"].lower()] for d in mp.get("days") or [] if d.get("abbreviation", "").lower() in DAY_MAP]
        loc = mp.get("location") or {}
        meetings.append({
            "days": days,
            "start": norm_time(mp.get("start_time")),
            "end": norm_time(mp.get("end_time")),
            "location": (loc.get("description") if isinstance(loc, dict) else str(loc)) or "",
        })
    instructors = []
    for i in s.get("instructors") or []:
        if i.get("role", "PI") == "PI" and str(i.get("print", "Y")).upper() != "N" and i.get("name"):
            if i["name"] not in instructors:
                instructors.append(i["name"])  # 只存名字，不存邮箱
    mode = s.get("instruction_mode") or {}
    return {
        "class_number": str(s.get("class_number", "")),
        "number": str(s.get("number", "")),
        "component": s.get("component", ""),
        "mode": mode.get("description", "") if isinstance(mode, dict) else str(mode),
        "instructors": instructors,
        "meetings": meetings,
    }


def build(term: str, raw_dir: Path = RAW / "asr") -> dict:
    courses: dict[str, list[dict]] = {}
    for subject in SUBJECTS:
        path = raw_dir / f"{subject}_{term}.json"
        if not path.exists():
            print(f"跳过 {subject}：没有 {path.name}")
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for c in data.get("courses", []):
            code = f"{c.get('subject', {}).get('subject_id', subject)} {c.get('catalog_number', '')}".strip()
            secs = [x for x in (convert_section(s) for s in c.get("sections") or []) if x]
            if secs:
                courses[code] = secs
    return {
        "term": term,
        "term_name": term_name(term),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "https://courses.umn.edu (UMN ASR public course data)",
        "courses": dict(sorted(courses.items())),
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--term")
    args = ap.parse_args()
    raw_dir = RAW / "asr"
    term = args.term or max((p.stem.split("_")[-1] for p in raw_dir.glob("*_*.json")), default=None)
    if not term:
        sys.exit("data/raw/asr 里没有原始数据，先运行 python scripts/fetch_courses.py --list-only")
    out = build(term, raw_dir)
    PATH.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    n = sum(len(v) for v in out["courses"].values())
    print(f"{out['term_name']}：{len(out['courses'])} 门课，{n} 个 section -> {PATH}（{PATH.stat().st_size // 1024} KB）")


if __name__ == "__main__":
    main()
