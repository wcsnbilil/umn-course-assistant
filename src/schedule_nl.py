"""把一句话的排课要求翻译成约束（Prefs + 课号列表）。

例子："我要上 CSCI 4041、4061 和 MATH 2243，想要 Kluver 的课，周五不上课，10 点以后开始"
-> courses=["CSCI 4041","CSCI 4061","MATH 2243"], want={"Kluver"}, days_off={"F"}, earliest="10:00"

两层：
1. 规则先抽课号（复用 router 的课号识别，和问答一致）、星期、时间。不调模型，0 成本。
2. 配了 LLM 时，再让模型抽教授名字等规则不好抽的部分，输出 JSON。模型输出只当建议：
   课号必须在数据库里，星期和时间必须是合法格式，不合法的丢掉。页面上用户还能再改。
"""
from __future__ import annotations

import json
import re

from src.router import find_courses
from src.scheduler import Prefs

DAY_WORDS = {
    "M": ["周一", "星期一", "礼拜一", "monday", "mon"],
    "T": ["周二", "星期二", "礼拜二", "tuesday", "tue"],
    "W": ["周三", "星期三", "礼拜三", "wednesday", "wed"],
    "R": ["周四", "星期四", "礼拜四", "thursday", "thu"],
    "F": ["周五", "星期五", "礼拜五", "friday", "fri"],
}
OFF_WORDS = ["不上课", "没课", "空出", "不要课", "off", "free", "no class", "no ", "nothing", "without", "avoid"]
# 英文时间短语。"nothing before 10am" 是最早时间，"nothing after 5pm" 是最晚时间，
# 不能只看 before / after 这个词，所以先认这些带否定的说法。
_T = r"(\d{1,2}(?::\d{2})?\s*(?:am|pm)?)"
_EN_LATE_NEG = rf"(?:nothing|no class(?:es)?)\s+after\s*{_T}"
_EN_EARLY_NEG = rf"(?:nothing|no class(?:es)?)\s+before\s*{_T}"

PROMPT = """Extract course-schedule preferences from the student's request. Reply with JSON only:
{"want_instructors": [last names the student wants], "avoid_instructors": [last names to avoid],
 "earliest": "HH:MM" or null, "latest": "HH:MM" or null, "days_off": subset of ["M","T","W","R","F"]}
R means Thursday. Use 24-hour time. Do not invent names that are not in the request."""


def _hour(text: str) -> str | None:
    m = re.match(r"(\d{1,2})(?:[:：点](\d{2})?)?\s*(am|pm|半)?", text.strip(), re.I)
    if not m:
        return None
    h, mm, suf = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if suf == "半":
        mm = 30
    if suf == "pm" and h < 12:
        h += 12
    if not suf and 1 <= h <= 7:  # "下午 3 点"之类：1–7 点按下午算，没人早上 3 点上课
        h += 12
    return f"{h:02d}:{mm:02d}" if 0 <= h < 24 and mm < 60 else None


def parse_rules(text: str) -> tuple[list[str], Prefs]:
    courses = [c for c, _ in find_courses(text)]
    low = text.lower()
    p = Prefs()
    # 按标点切成小句，同一小句里既有星期又有"不上课"才算
    for clause in re.split(r"[，,。.;；!！?？\n]", low):
        for d, words in DAY_WORDS.items():
            if any(re.search(rf"(?<![a-z]){w}s?(?![a-z])" if w.isascii() else w, clause) for w in words) \
                    and any(o in clause for o in OFF_WORDS):
                p.days_off.add(d)
    late_neg, early_neg = re.search(_EN_LATE_NEG, low), re.search(_EN_EARLY_NEG, low)
    rest = re.sub(_EN_EARLY_NEG, " ", re.sub(_EN_LATE_NEG, " ", low))  # 去掉已认出的，免得 before/after 再被误认
    m = early_neg or re.search(r"(\d{1,2}(?:[:：点]\d{0,2})?\s*(?:am|pm|半)?)\s*(?:点)?\s*(?:以后|之后|后)", rest) or \
        re.search(rf"(?:after|not before|no earlier than|start at)\s*{_T}", rest)
    if m:
        p.earliest = _hour(m.group(1))
    m = late_neg or re.search(r"(\d{1,2}(?:[:：点]\d{0,2})?\s*(?:am|pm|半)?)\s*(?:点)?\s*(?:以前|之前|前)", rest) or \
        re.search(rf"(?:before|no later than|end by|done by)\s*{_T}", rest)
    if m:
        p.latest = _hour(m.group(1))
    return list(dict.fromkeys(courses)), p


def _valid_time(t) -> str | None:
    return t if isinstance(t, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t) else None


def parse(text: str, use_llm: bool = True) -> tuple[list[str], Prefs]:
    courses, p = parse_rules(text)
    if not use_llm:
        return courses, p
    try:
        from src.llm import chat
        raw = chat([{"role": "system", "content": PROMPT}, {"role": "user", "content": text}])
        data = json.loads(raw[raw.find("{"): raw.rfind("}") + 1])
    except Exception:  # 没配模型、限流、输出不是 JSON：只用规则的结果
        return courses, p
    names = lambda k: {n.strip() for n in data.get(k) or [] if isinstance(n, str) and n.strip() and n.lower() in text.lower()}
    p.want_instructors |= names("want_instructors")
    p.avoid_instructors |= names("avoid_instructors")
    p.earliest = p.earliest or _valid_time(data.get("earliest"))
    p.latest = p.latest or _valid_time(data.get("latest"))
    p.days_off |= {d for d in data.get("days_off") or [] if d in DAY_WORDS}
    return courses, p
