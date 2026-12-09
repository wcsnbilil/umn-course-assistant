"""问题分类：用规则，不用 LLM。

为什么不用 LLM 分类：三类问题的特征很明显（课号 + 关键词），规则 0 成本、0 延迟、可测试，
分错了也能一眼看出原因。以后规则不够用再换。

三类：
- prereq：问某门课的先修。例如 "CSCI 4041 的先修是什么？"
- eligible：给出已修课，问能选什么，或能不能选某门课。例如 "修完 1933 和 2011 能选哪些 4 字头的课？"
- search：其余都走检索。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# 只认这些学科前缀，避免把 "took 4041" 里的 "took" 当成学科。
KNOWN_SUBJECTS = {"CSCI", "MATH", "EE", "STAT", "PHYS", "CHEM", "BIOL", "ECON", "IE", "AEM", "ME", "CSE", "INET", "WRIT"}

CODE_RE = re.compile(r"(?<![A-Za-z])([A-Za-z]{2,4})\s*(\d{4}[A-Za-z]?)(?!\d)|(?<![\dA-Za-z])(\d{4}[A-Za-z]?)(?!\d)")
# "4 字头" "4xxx" "4000-level" "4000 level"
LEVEL_RE = re.compile(r"(\d)\s*字头|(?<!\d)(\d)xxx|(?<!\d)(\d)000\s*-?\s*level", re.IGNORECASE)

PREREQ_WORDS = ("先修", "前置", "prereq", "prerequisite")
# "require" 要单独按整词匹配：评测发现 "requirement"（专业要求）也含 "require"，
# 会把 "CSCI 5525 能不能算 math requirement" 错分到 prereq。
REQUIRE_RE = re.compile(r"\brequire[sd]?\b", re.IGNORECASE)
COMPLETED_WORDS = ("修完", "修过", "上过", "学过", "took", "completed", "taken", "finished", "have done")
CAN_TAKE_WORDS = ("能选", "可以选", "能上", "可以上", "能修", "可以修", "eligible", "can i take", "can i enroll",
                  "can i register", "am i able to take", "what can i take", "which courses can")


@dataclass
class Route:
    intent: str  # prereq / eligible / search
    courses: list[str] = field(default_factory=list)  # 问题里出现的所有课号
    completed: list[str] = field(default_factory=list)  # eligible：已修课
    targets: list[str] = field(default_factory=list)  # eligible：问能不能选的具体课
    level: str = ""  # eligible：几字头，空字符串表示不限


def find_courses(text: str, default_subject: str = "CSCI") -> list[tuple[str, int]]:
    """返回 [(课号, 在原文中的位置)]。裸数字沿用上一个学科，开头就是裸数字时用 CSCI。"""
    out: list[tuple[str, int]] = []
    subject = default_subject
    for m in CODE_RE.finditer(text):
        if m.group(1):
            subj = m.group(1).upper()
            if subj in KNOWN_SUBJECTS:
                subject = subj
                code = f"{subject} {m.group(2).upper()}"
            else:
                code = f"{subject} {m.group(2).upper()}"
        else:
            code = f"{subject} {m.group(3).upper()}"
        if code not in [c for c, _ in out]:
            out.append((code, m.start()))
    return out


def route(question: str) -> Route:
    q = question.strip()
    low = q.lower()
    level = ""
    lm = LEVEL_RE.search(q)
    if lm:
        level = next(g for g in lm.groups() if g)
        q_wo_level = q[: lm.start()] + " " + q[lm.end():]
    else:
        q_wo_level = q
    found = find_courses(q_wo_level)
    codes = [c for c, _ in found]

    has_completed = any(w in low for w in COMPLETED_WORDS)
    can_pos = min((low.find(w) for w in CAN_TAKE_WORDS if w in low), default=-1)
    if has_completed and can_pos >= 0:
        # 问句关键词后面出现的课号是"想选的课"，前面的是"已修课"。
        # 位置是在去掉 "4字头" 后的文本里算的，所以按同样的文本重新找关键词位置。
        low_wo = q_wo_level.lower()
        can_pos2 = min((low_wo.find(w) for w in CAN_TAKE_WORDS if w in low_wo), default=len(low_wo))
        completed = [c for c, pos in found if pos < can_pos2]
        targets = [c for c, pos in found if pos >= can_pos2]
        return Route("eligible", codes, completed, targets, level)

    if (any(w in low for w in PREREQ_WORDS) or REQUIRE_RE.search(q)) and len(codes) == 1:
        return Route("prereq", codes)
    return Route("search", codes)
