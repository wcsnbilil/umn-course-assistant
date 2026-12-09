"""把先修课原文解析成一棵布尔表达式树。

为什么要结构化：
"修完 2041 和 2021 能选什么" 是逻辑判断，不是相似度问题。
向量搜索只能找到"看起来相关"的文字，没法保证 AND / OR 判断正确。
所以先把原文变成树，再用代码求值。

树的格式（都是普通 dict，可以直接存成 JSON）：
    {"op": "and", "args": [...]}
    {"op": "or",  "args": [...]}
    {"course": "CSCI 2011"}
    {"other": "graduate student standing"}   # 非课程条件，代码无法判断

例子：
    "[(CSCI 1913 or CSCI 1933) and CSCI 2011] or Graduate Student Standing"
    -> or( and( or(CSCI 1913, CSCI 1933), CSCI 2011 ), other(graduate student standing) )

做法：先切成 token，再用一个小的递归下降解析器。
优先级：AND 比 OR 紧（和 Python 一样）。逗号的含义看同一层：
同一层出现了 "or" 而没有 "and"，逗号当 OR（"A, B, or C"）；否则逗号当 AND。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

COURSE_RE = re.compile(r"\b([A-Z][A-Za-z]{1,4})\s?(\d{4}[A-Z]?)\b")
BARE_NUM_RE = re.compile(r"\b(\d{4}[A-Z]?)\b")

# 这些词说明是一个"真条件"，即使代码判断不了，也要保留下来告诉学生。
CONDITION_WORDS = (
    "standing", "consent", "permission", "approval", "approved", "admission",
    "admitted", "major", "minor", "equivalent", "instr", "dept", "department",
    "senior", "junior", "sophomore", "graduate", "grad ", "honors",
    "equiv", "placement", "exam", "candidate", "phd", "attendance", "cse",
    "upper div", "lower div", "soph", "undergrad", "student", "adviser", "advisor", "dgs",
)
# 这些学科写成小写也认（例如 "csci2033"）。其他情况要求学科首字母大写。
KNOWN_SUBJECTS = ("csci", "math", "ee", "stat", "phys", "chem", "ie", "cse", "biol", "econ")
# 这些短语只是修饰，不算条件，直接丢掉。
NOISE_RE = re.compile(
    # 正则的 | 是从左到右先匹配先赢，所以多词短语要放在单个短词（a / in / of）前面。
    r"as an?\b|coreq(uisite)?s?|may be repeated for cr"
    r"|prereq(uisite)?s?|requisites?|minimum grade of [a-d][+-]?|grade of [a-d][+-]? or better"
    r"|at least [a-d][+-]?|with a grade of|w/|grade|completion of|in|of|the|a|an|either|both|course|courses"
    r"|concurrent( registration)?( is)? allowed|recommended|preferred|update|:|\.|-",
    re.IGNORECASE,
)


@dataclass
class Token:
    kind: str  # COURSE / AND / OR / COMMA / LP / RP / OTHER
    value: str = ""


@dataclass
class ParseResult:
    tree: dict | None
    warnings: list[str] = field(default_factory=list)
    concurrent_ok: bool = False


def normalize_code(subject: str, number: str) -> str:
    return f"{subject.upper()} {number.upper()}"


def _split_top_level(text: str, sep: str) -> list[str]:
    """按 sep 切，但不切括号里面的。"""
    parts, depth, cur = [], 0, []
    for ch in text:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(depth - 1, 0)
        if ch == sep and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return [p for p in parts if p.strip()]


def drop_recommended(text: str) -> str:
    """"A; B recommended" 和 "A (B recommended but not required)" 里的 B 只是建议，不是要求。
    先去掉含 recommend 的括号，再按分号切开，去掉含 recommended 的段。"""
    text = re.sub(r"[(\[][^()\[\]]*recommend[^()\[\]]*[)\]]", " ", text, flags=re.IGNORECASE)
    parts = [p for p in text.split(";") if "recommend" not in p.lower()]
    return ";".join(parts)


def tokenize(text: str, default_subject: str | None = None) -> tuple[list[Token], list[str]]:
    """把原文切成 token。返回 (tokens, 被丢掉的文字片段)。

    default_subject：开头就是裸数字时用的学科（一般是这门课自己的学科），
    例如 CSCI 5105 的先修 "4061 or 5103" 指的是 CSCI 4061 / CSCI 5103。
    """
    text = text.replace("[", "(").replace("]", ")").replace("{", "(").replace("}", ")")
    text = text.replace("&", " and ").replace(";", " , ")
    # "csci2033" -> "CSCI 2033"；"2081or" -> "2081 or"
    text = re.sub(r"\b(" + "|".join(KNOWN_SUBJECTS) + r")\s?(?=\d{4})",
                  lambda m: m.group(1).upper() + " ", text, flags=re.IGNORECASE)
    text = re.sub(r"(\d)(or|and)\b", r"\1 \2", text, flags=re.IGNORECASE)
    # "MATH 2243/2373/2471" 里的斜杠是"或"
    text = re.sub(r"(?<=\d)([A-Z]?)\s*/\s*(?=\d)", r"\1 or ", text)
    # "concurrent registration is required (or allowed) in 2283"：课号照常认，修饰语去掉
    # （concurrent_ok 在 parse_prereq 里已经从原文判断过）。
    text = re.sub(r"concurrent (registration|enrollment)( is (required|allowed))?(\s*\(or allowed\))?(\s+in)?",
                  " ", text, flags=re.IGNORECASE)
    # "no cr for grads in CSci"、"cannot be taken for grad cr" 是学分说明，不是选课条件
    text = re.sub(r"(no cr(edit)? for grad|cannot be taken for grad)[^;,)]*", " ", text, flags=re.IGNORECASE)
    # 统一用一个正则从左到右扫描。
    pattern = re.compile(
        r"(?P<course>\b[A-Z][A-Za-z]{1,4}\s?\d{4}[A-Z]?\b)"
        r"|(?P<num>\b\d{4}[A-Z]?\b)"
        r"|(?P<subj>\b[A-Z]{2,4}\b)(?=\s*\(\s*\d{4})"  # "CSCI [1103 OR 1113]" 里括号前的学科
        r"|(?P<lp>\()|(?P<rp>\))|(?P<comma>,)"
        r"|(?P<and>\b(?i:and)\b)|(?P<or>\b(?i:or)\b)",
    )  # 课号要求学科首字母大写，避免把 "or 2041" 当成学科 "OR"
    tokens: list[Token] = []
    dropped: list[str] = []
    last_subject: str | None = default_subject.upper() if default_subject else None
    pos = 0

    def flush_text(chunk: str) -> None:
        chunk = chunk.strip()
        if not chunk:
            return
        low = chunk.lower()
        if any(w in low for w in CONDITION_WORDS) or re.search(r"\bgrads?\b", low):
            tokens.append(Token("OTHER", re.sub(r"\s+", " ", low).strip(" .,:")))
            return
        leftover = NOISE_RE.sub(" ", chunk).strip()
        if leftover:
            dropped.append(chunk)

    for m in pattern.finditer(text):
        flush_text(text[pos:m.start()])
        pos = m.end()
        if m.group("course"):
            cm = COURSE_RE.match(m.group("course"))
            # "and 1234" 这种不会走到这里；这里是带学科前缀的课号。
            word = cm.group(1).lower() if cm else ""
            if cm and word not in ("and", "or", "in", "of"):
                last_subject = cm.group(1).upper()
                tokens.append(Token("COURSE", normalize_code(cm.group(1), cm.group(2))))
            elif word in ("and", "or") and last_subject:
                # "OR 1113"：大写的连接词被当成了学科，拆回 连接词 + 课号
                tokens.append(Token(word.upper()))
                tokens.append(Token("COURSE", normalize_code(last_subject, cm.group(2))))
            else:
                flush_text(m.group("course"))
        elif m.group("subj"):
            last_subject = m.group("subj").upper()
        elif m.group("num"):
            # 裸数字，例如 "CSCI 2021 or 2041" 里的 2041，沿用前一个学科。
            if last_subject:
                tokens.append(Token("COURSE", normalize_code(last_subject, m.group("num"))))
            else:
                dropped.append(m.group("num"))
        elif m.group("lp"):
            tokens.append(Token("LP"))
        elif m.group("rp"):
            tokens.append(Token("RP"))
        elif m.group("comma"):
            tokens.append(Token("COMMA"))
        elif m.group("and"):
            tokens.append(Token("AND"))
        elif m.group("or"):
            tokens.append(Token("OR"))
    flush_text(text[pos:])
    return tokens, dropped


class _Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.i = 0
        self.warnings: list[str] = []

    def peek(self) -> Token | None:
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def parse_group(self) -> dict | None:
        """解析到 RP 或结尾为止的一层。"""
        items: list[dict] = []
        ops: list[str] = []  # 每两个 item 之间的连接符：AND / OR / COMMA
        expect_item = True
        while (tok := self.peek()) is not None and tok.kind != "RP":
            if tok.kind in ("AND", "OR", "COMMA"):
                self.i += 1
                if expect_item:
                    # 连续的连接符，例如 ", or"：合并成后一个
                    if ops and tok.kind != "COMMA":
                        ops[-1] = tok.kind
                    continue
                ops.append(tok.kind)
                expect_item = True
                continue
            # 是一个 item
            self.i += 1
            if tok.kind == "LP":
                item = self.parse_group()
                if self.peek() is not None and self.peek().kind == "RP":
                    self.i += 1
                else:
                    self.warnings.append("括号不配对")
            elif tok.kind == "COURSE":
                item = {"course": tok.value}
            else:  # OTHER
                item = {"other": tok.value}
            if item is None:  # 空括号
                continue
            if not expect_item:
                # 两个 item 之间没有连接符，例如 "CSCI 2011 instructor consent"，按 AND 处理
                ops.append("AND")
            items.append(item)
            expect_item = False
        # 去掉结尾多余的连接符
        ops = ops[: max(len(items) - 1, 0)]
        if not items:
            return None
        return combine(items, ops)


def combine(items: list[dict], ops: list[str]) -> dict:
    """按优先级把同一层的 items 组合起来。"""
    has_or = "OR" in ops
    has_and = "AND" in ops
    comma_as = "OR" if (has_or and not has_and) else "AND"
    ops = [comma_as if o == "COMMA" else o for o in ops]
    # AND 先结合：按 OR 切段，每段内部是 AND
    segments: list[list[dict]] = [[items[0]]]
    for op, item in zip(ops, items[1:]):
        if op == "OR":
            segments.append([item])
        else:
            segments[-1].append(item)
    ands = [make("and", seg) for seg in segments]
    return make("or", ands)


def make(op: str, args: list[dict]) -> dict:
    """建一个节点，同时拍平嵌套的同类节点、去重、去掉只有一个孩子的节点。"""
    flat: list[dict] = []
    for a in args:
        if a.get("op") == op:
            flat.extend(a["args"])
        else:
            flat.append(a)
    uniq: list[dict] = []
    for a in flat:
        if a not in uniq:
            uniq.append(a)
    if len(uniq) == 1:
        return uniq[0]
    return {"op": op, "args": uniq}


def parse_prereq(text: str | None, default_subject: str | None = None) -> ParseResult:
    if not text or not text.strip() or text.strip().lower().strip(".") == "none":
        return ParseResult(tree=None)
    concurrent_ok = bool(re.search(r"concurrent|coreq", text, re.IGNORECASE))
    # 分号是最外层的 AND："2021 or EE 2361; CS upper div, ... or dept permission"
    # = (2021 OR EE 2361) AND (upper div ... OR permission)。每段单独解析再 AND 起来。
    # 括号里的分号不切（少见，切了会破坏括号）。
    segments = _split_top_level(drop_recommended(text), ";")
    trees: list[dict] = []
    warnings: list[str] = []
    dropped: list[str] = []
    for seg in segments:
        tokens, seg_dropped = tokenize(seg, default_subject)
        dropped += seg_dropped
        p = _Parser(tokens)
        t = p.parse_group()
        while p.peek() is not None:  # 多余的右括号：跳过继续
            p.warnings.append("多余的右括号")
            p.i += 1
            rest = p.parse_group()
            if rest is not None:
                t = make("and", [t, rest]) if t else rest
        warnings += p.warnings
        if t is not None:
            trees.append(t)
        # 后面的段沿用前面段的学科："MATH 1271; 1272" 里的 1272 是 MATH
        last = [tok.value for tok in tokens if tok.kind == "COURSE"]
        if last:
            default_subject = last[-1].split()[0]
    tree = make("and", trees) if trees else None
    warnings += [f"未识别: {d!r}" for d in dropped]
    if tree is None and dropped:
        # 有先修文字但一个条件都没认出来（例如 "Linear algebra"）。不能当成"没有先修"，
        # 否则会被判成"能选"。整段当作代码判断不了的条件，求值为 None（可能能选）。
        tree = {"other": re.sub(r"\s+", " ", text.lower()).strip(" .")}
    return ParseResult(tree=tree, warnings=warnings, concurrent_ok=concurrent_ok)


# ---------- 求值 ----------
# 三值逻辑：True（满足）、False（不满足）、None（代码判断不了，比如需要老师同意）。

def _eval_other(text: str) -> bool | None:
    # 我们假设用户是本科生，所以 "研究生身份" 这类条件当作不满足。写在 README 的已知问题里。
    if "graduate" in text or re.search(r"\bgrads?\b", text):
        return False
    if any(w in text for w in ("doctoral", "phd", "master's", " ms ")):
        return False
    return None


def evaluate(tree: dict | None, completed: set[str]) -> bool | None:
    if tree is None:
        return True
    if "course" in tree:
        return tree["course"] in completed
    if "other" in tree:
        return _eval_other(tree["other"])
    results = [evaluate(a, completed) for a in tree["args"]]
    if tree["op"] == "and":
        if any(r is False for r in results):
            return False
        return True if all(r is True for r in results) else None
    # or
    if any(r is True for r in results):
        return True
    return False if all(r is False for r in results) else None


def courses_in(tree: dict | None) -> list[str]:
    """树里出现的所有课号，用来建先修关系边。"""
    if tree is None:
        return []
    if "course" in tree:
        return [tree["course"]]
    if "other" in tree:
        return []
    out: list[str] = []
    for a in tree["args"]:
        for c in courses_in(a):
            if c not in out:
                out.append(c)
    return out


def to_text(tree: dict | None) -> str:
    """把树转回人能读的文字，回答问题时用。"""
    if tree is None:
        return "无"
    if "course" in tree:
        return tree["course"]
    if "other" in tree:
        return tree["other"]
    joiner = " AND " if tree["op"] == "and" else " OR "
    parts = []
    for a in tree["args"]:
        s = to_text(a)
        parts.append(f"({s})" if "op" in a else s)
    return joiner.join(parts)
