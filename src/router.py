"""问题分类：用规则，不用 LLM。

为什么不用 LLM 分类：这几类问题的特征很明显（课号 + 关键词），规则 0 成本、0 延迟、可测试，
分错了也能一眼看出原因。以后规则不够用再换。

四类：
- prereq：问某门课的先修。例如 "CSCI 4041 的先修是什么？"
- eligible：给出已修课，问能选什么，或能不能选某门课。例如 "修完 1933 和 2011 能选哪些 4 字头的课？"
- section：问某门课这学期谁教、几点上、在哪上。例如 "CSCI 4041 的老师是谁？"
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

PREREQ_WORDS = ("先修", "前置", "prereq", "prerequisite", "need before", "take before", "before taking",
                "before i take", "需要先", "之前要")
# "require" 要单独按整词匹配：评测发现 "requirement"（专业要求）也含 "require"，
# 会把 "CSCI 5525 能不能算 math requirement" 错分到 prereq。
REQUIRE_RE = re.compile(r"\brequire[sd]?\b", re.IGNORECASE)
COMPLETED_WORDS = ("修完", "修过", "上过", "学过", "上了", "修了", "学了", "之后", "以后",
                   "took", "completed", "taken", "finished", "done", "passed", "after")
CAN_TAKE_WORDS = ("能选", "可以选", "能上", "可以上", "能修", "可以修", "eligible", "can i take", "can i enroll",
                  "can i register", "am i able to take", "what can i take", "which courses can")
# 问开课信息（数据只有 sections.json 里的一个学期）。
SECTION_WORDS = ("who teaches", "who is teaching", "who's teaching", "instructor", "professor", "what time",
                 "when does", "when is", "meet", "offered", "which room", "where is", "location",
                 "老师是谁", "谁教", "教授是谁", "几点", "上课时间", "什么时候上", "教室", "在哪上")
# 问到别的学期时不能拿现有学期的数据回答。
# 不按年份判断：课号 "2021" 也是四位数字。
OTHER_TERM_RE = re.compile(r"\b(fall|summer|autumn)\b|秋季|夏季|秋天|夏天|暑期", re.IGNORECASE)
# 这些问的是评价、答疑时间等，开课数据里没有，交给检索（通常答"不知道"）。
SECTION_EXCLUDE = ("office hour", "rate my", "say about", "rating", "review", "email", "评价", "答疑")


def _word_positions(low: str, words: tuple[str, ...]) -> list[int]:
    """每个关键词在文本里的所有位置。英文按整词匹配（"done" 不匹配 "abandoned"），中文按子串。"""
    out = []
    for w in words:
        pat = re.escape(w) if not w.isascii() else rf"\b{re.escape(w)}\b"
        out += [m.start() for m in re.finditer(pat, low)]
    return out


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
            # 位置用数字开头，不用整个匹配的开头："took 2021" 会匹配成"学科 took + 2021"。
            out.append((code, m.start(2) if m.group(1) else m.start(3)))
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

    low_wo = q_wo_level.lower()
    done_pos = _word_positions(low_wo, COMPLETED_WORDS)
    can_pos = _word_positions(low_wo, CAN_TAKE_WORDS)
    if done_pos and can_pos:
        # 每个课号看它前面最近的关键词：跟在"修过/took/after"后面的是已修课，跟在"能选/can I take"后面的是想选的课。
        # 这样两种语序都对："I took 2021, can I take 4061?" 和 "can I take 4061 if I took 2021?"。
        # 前面没有关键词的课号（"1933 and 2011 done, can I take 4041?"）算已修课。
        markers = sorted([(p, "done") for p in done_pos] + [(p, "can") for p in can_pos])
        completed, targets = [], []
        for c, pos in found:
            kind = next((k for p, k in reversed(markers) if p < pos), "done")
            (completed if kind == "done" else targets).append(c)
        if completed:
            return Route("eligible", codes, completed, targets, level)
        # 没说修过哪门课，就不能判断"能不能选"（以前会直接答 "Not yet"）。退回去回答先修要求。
        if targets:
            return Route("prereq", targets)

    if codes and any(w in low for w in SECTION_WORDS) and not any(w in low for w in SECTION_EXCLUDE):
        return Route("section", codes)

    if any(w in low for w in PREREQ_WORDS) or (REQUIRE_RE.search(q) and len(codes) == 1):
        if codes:
            return Route("prereq", codes)
    return Route("search", codes)
