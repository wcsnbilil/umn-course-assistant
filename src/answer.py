"""把问题变成带出处的回答。

流程：router 分类 -> 结构化查询或检索 -> 拼成带编号的上下文 -> LLM 只根据上下文组织语言。
- 先修和"能不能选"是确定的结果，回答直接由代码模板生成，不经过 LLM。
  只有检索类（开放）问题由 LLM 根据检索到的上下文组织语言。
- 来源列表由代码附在答案后面，不让模型生成链接（模型会编链接）。
- 查不到课、检索没结果或分数太低时，直接回答"我不知道"，不调用 LLM。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from src import sections, structured
from src.config import CATALOG_BASE
from src.llm import chat
from src.prereq_parser import evaluate
from src.retrieval import course_doc_text
from src.router import OTHER_TERM_RE, Route, route

# 检索最高的余弦相似度低于这个值，就认为知识库里没有相关内容。由 eval 里的 unanswerable 题调出来。
MIN_VEC_SCORE = 0.60
IDK = ("我不知道。课程目录和专业要求页里没有找到能回答这个问题的内容。\n\n"
       "我能回答：某门课的先修、修完哪些课能选什么、Spring 2027 谁教 / 几点上、"
       "某个主题有哪些课、CS 专业要求。")
IDK_EN = ("I don't know. I found nothing in the course catalog or the CS requirement pages that answers this.\n\n"
          "I can answer: prerequisites of a course, what you can take after some courses, "
          "who teaches a course and when (Spring 2027), which courses cover a topic, and CS degree requirements.")
MAX_LIST = 40  # eligible 每组最多列多少门，避免上下文太长
MAX_SECTIONS = 8  # 一门课最多列几个班（讲课在前）

SYSTEM_PROMPT = """You are a course-planning assistant for University of Minnesota Twin Cities students.
Rules:
1. Answer ONLY from the numbered context. Do not use outside knowledge.
2. Start the answer by naming the course code the question asks about (if any). For every claim, name the course code and cite the context number like [1].
3. Read every context item. If any item answers the question, even in part, answer from it and cite it.
   Only if no item addresses the question, reply exactly: 我不知道 (or "I don't know" if the question is in English). Do not guess.
4. For yes/no questions, start with "Yes" or "No" (是 / 不是 in Chinese), then explain any condition stated in the context.
5. Prerequisite and eligibility results in the context were computed by code from the official catalog. Report them faithfully; do not re-judge them.
6. Reply in the same language as the question. Be short and clear. Do not output URLs."""


@dataclass
class Answer:
    text: str
    sources: list[dict] = field(default_factory=list)  # [{n, title, url}]
    route: Route | None = None
    used_llm: bool = False

    def render(self) -> str:
        if not self.sources:
            return self.text
        lines = [self.text, "", "来源："]
        lines += [f"[{s['n']}] {s['title']} — {s['url']}" for s in self.sources]
        return "\n".join(lines)


class _Context:
    def __init__(self):
        self.blocks: list[str] = []
        self.sources: list[dict] = []

    def add(self, title: str, url: str, body: str) -> int:
        n = len(self.sources) + 1
        # 少数课没找到目录页时，退回目录首页，保证每条来源都有链接。
        self.sources.append({"n": n, "title": title, "url": url or f"{CATALOG_BASE}/courses", "text": body})
        self.blocks.append(f"[{n}] {title}\n{body}")
        return n

    def text(self) -> str:
        return "\n\n".join(self.blocks)


def _course_title(c: dict) -> str:
    return f"{c['code']} {c['title']}"


def _prereq_answer(question: str, r: Route) -> Answer | None:
    """先修：直接用代码模板回答，不经过 LLM。问题里有几门课就列几门（最多 3 门）。

    第一版让 LLM 组织语言，评测里 7B 模型经常只回答 "CSCI 4041 [1]"，不说是哪门课的先修。
    先修本来就是查表 + 解析的确定结果，和"能不能选"一样交给代码写，更可靠也更快。
    """
    zh = _is_chinese(question)
    ctx = _Context()
    blocks: list[str] = []
    for code in r.courses[:3]:
        p = structured.get_prereqs(code)
        if p is None:
            continue
        n = ctx.add(f"{p['code']} {p['title']}", p["url"], "")
        if not p["text"]:
            blocks.append(f"{p['code']} {p['title']}：目录里没有写先修要求 [{n}]。" if zh
                          else f"{p['code']} {p['title']}: the catalog lists no prerequisite [{n}].")
            continue
        if zh:
            lines = [f"{p['code']} {p['title']} 的先修要求 [{n}]：",
                     f"- 目录原文：{p['text']}",
                     f"- 整理后：{p['readable']}"]
            if _concurrent(p["text"]):
                lines.append("- 目录注明部分课程可以同时修读。")
        else:
            lines = [f"Prerequisites for {p['code']} {p['title']} [{n}]:",
                     f"- Catalog text: {p['text']}",
                     f"- Structured: {p['readable']}"]
            if _concurrent(p["text"]):
                lines.append("- The catalog allows taking some of these at the same time (co-requisite).")
        blocks.append("\n".join(lines))
    if not blocks:
        return None
    return Answer("\n\n".join(blocks), ctx.sources, r)


def _concurrent(prereq_text: str) -> bool:
    return bool(re.search(r"concurrent|coreq", prereq_text or "", re.IGNORECASE))


def _is_chinese(text: str) -> bool:
    return any("一" <= ch <= "鿿" for ch in text)


def _eligible_answer(question: str, r: Route) -> Answer | None:
    """能不能选：判断和列表都由代码生成，不经过 LLM。

    为什么：这是确定的逻辑结果，而且列表可能有几十门。7B 模型试过会漏掉大半，
    让代码直接写出来最可靠，也更快。
    """
    zh = _is_chinese(question)
    done = set(r.completed)
    ctx = _Context()
    lines: list[str] = []
    if r.targets:
        words = {True: ("可以选", "Yes, you can take"), False: ("还不能选", "Not yet:"),
                 None: ("可能可以选（还需要满足代码判断不了的条件，比如老师同意）",
                        "Maybe (it also needs a condition code cannot check, e.g. instructor consent):")}
        for code in r.targets:
            p = structured.get_prereqs(code)
            if p is None:
                continue
            n = ctx.add(f"{p['code']} {p['title']}", p["url"], "")
            w = words[evaluate(p["tree"], done)]
            if zh:
                lines.append(f"{p['code']}：{w[0]} [{n}]。先修原文：{p['text'] or '无'}")
            else:
                lines.append(f"{p['code']}: {w[1]} [{n}]. Official prerequisite: {p['text'] or 'none listed'}")
            # 共修课当成先修课判断（保守）。答"还不能选"时要说清楚，有些课可以同时修。
            if _concurrent(p["text"]) and evaluate(p["tree"], done) is not True:
                lines.append("  注意：目录写明部分课程可以同时修读，所以同一学期一起选也可能可以。" if zh
                             else "  Note: the catalog says some of these can be taken at the same time (co-requisite).")
        if not ctx.sources:
            return None
        return Answer("\n".join(lines), ctx.sources, r)

    subject = r.completed[0].split()[0] if r.completed else "CSCI"
    groups = structured.eligible_courses(done, r.level or "", subject=subject)
    scope = f"{r.level}xxx {subject}" if r.level else subject
    done_text = ", ".join(sorted(done))
    lines.append(f"按目录里的先修要求，修完 {done_text} 后，{scope} 课程中：" if zh
                 else f"Based on catalog prerequisites, after {done_text}, among {scope} courses:")
    for key, zh_head, en_head in (
        ("eligible", "可以选", "You can take"),
        ("maybe", "可能可以选（还需要老师/系里同意或其他代码判断不了的条件）",
         "Maybe (also needs consent or a condition code cannot check)"),
    ):
        items = groups[key]
        lines.append("")
        lines.append(f"**{zh_head if zh else en_head}（{len(items)} 门）**" if zh else f"**{en_head} ({len(items)})**")
        for c in items[:MAX_LIST]:
            n = ctx.add(_course_title(c), c["url"], "")
            lines.append(f"- {c['code']} {c['title']} [{n}]")
        if len(items) > MAX_LIST:
            lines.append(f"- ……还有 {len(items) - MAX_LIST} 门" if zh else f"- ... and {len(items) - MAX_LIST} more")
    lines.append("")
    lines.append(f"不能选的有 {len(groups['not_eligible'])} 门，没有列出。" if zh
                 else f"{len(groups['not_eligible'])} courses are not yet available (not listed).")
    return Answer("\n".join(lines), ctx.sources, r)


def _section_answer(question: str, r: Route) -> Answer | None:
    """这学期谁教、几点、在哪：直接查 data/sections.json，不经过 LLM。

    以前这类问题在评测里算"资料里没有"，但网站的排课和教授页明明有这份数据，聊天却说不知道。
    数据只有一个学期，问到别的学期就说不知道，不拿这学期的数据硬答。
    """
    term = sections.term_name()
    if not term:
        return None
    zh = _is_chinese(question)
    if OTHER_TERM_RE.search(question):
        return Answer(f"我不知道。我只有 {term} 的开课数据。" if zh
                      else f"I don't know. I only have class times for {term}.", [], r)
    ctx = _Context()
    lines: list[str] = []
    for code in r.courses[:3]:
        c = structured.get_course(code)
        if c is None:
            continue
        n = ctx.add(_course_title(c), c["url"], "")
        secs = sorted(sections.for_course(c["code"]), key=lambda s: (s["component"] != "LEC", s["number"]))
        if not secs:
            lines.append(f"{c['code']}：{term} 没有开课记录 [{n}]。" if zh
                         else f"{c['code']}: not offered in {term} [{n}].")
            continue
        lines.append(f"{c['code']} {c['title']}，{term} [{n}]：" if zh else f"{c['code']} {c['title']}, {term} [{n}]:")
        for s in secs[:MAX_SECTIONS]:
            when = "; ".join(sections.meeting_text(m) for m in s["meetings"]) or "TBA"
            where = "; ".join(m.get("location") or "" for m in s["meetings"]).strip("; ")
            who = ", ".join(s["instructors"]) or "TBA"
            lines.append(f"- {s['number']} {s['component']}: {when} · {where or 'TBA'} · {who}")
        if len(secs) > MAX_SECTIONS:
            lines.append(f"- ……还有 {len(secs) - MAX_SECTIONS} 个班，见课程详情页" if zh
                         else f"- ... and {len(secs) - MAX_SECTIONS} more sections (see the course page)")
    if not ctx.sources:
        return None
    return Answer("\n".join(lines), ctx.sources, r)


TRANSLATE_PROMPT = ("Translate this question about university courses into English. "
                    "Keep course codes like CSCI 4041 exactly. Output only the translation.")


def search_query(question: str) -> str:
    """中文问题先让 LLM 翻成英文再检索。

    向量模型 bge-small-en 和 BM25 分词都只懂英文：中文问题的相似度几乎都低于 0.60，
    还没到 LLM 就答"我不知道"。网站界面是中文，这其实是最常见的用法。
    换多语言向量模型要 220 MB 以上，免费云主机内存不够，所以多花一次 LLM 调用来翻译。
    翻译失败就用原文，不影响其他功能。
    """
    if not _is_chinese(question):
        return question
    try:
        text = clean_text(chat([{"role": "system", "content": TRANSLATE_PROMPT},
                                {"role": "user", "content": question}]))
    except Exception:
        return question
    return text if text and not _is_chinese(text) else question


_retriever = None


def retriever():
    global _retriever
    if _retriever is None:
        from src.retrieval import Retriever
        _retriever = Retriever()
    return _retriever


def _search_context(question: str, mode: str, codes: list[str], k: int = 5) -> tuple[_Context | None, list[dict]]:
    """检索上下文。问题里点名的课号先直接查库放在最前面（精确查找比相似度可靠），再补检索结果。"""
    hits = retriever().search(question, mode=mode, k=k)
    ctx = _Context()
    named = set()
    for code in codes:
        c = structured.get_course(code)
        if c is None:
            continue
        named.add(c["code"])
        ctx.add(_course_title(c), c["url"] or f"{CATALOG_BASE}/courses", course_doc_text(c))
    good_hits = [h for h in hits if h["vec_score"] >= MIN_VEC_SCORE and h.get("code") not in named]
    if not named and (not hits or max(h["vec_score"] for h in hits) < MIN_VEC_SCORE):
        return None, hits
    for h in good_hits[: max(k - len(named), 0)]:
        ctx.add(h["title"], h["source_url"], h["text"])
    return (ctx if ctx.sources else None), hits


def answer(question: str, mode: str = "hybrid") -> Answer:
    r = route(question)
    ctx = None
    if r.intent == "eligible" and (r.completed or r.targets):
        a = _eligible_answer(question, r)
        if a is not None:
            return a
    if r.intent == "prereq":
        a = _prereq_answer(question, r)
        if a is not None:
            return a
    if r.intent == "section":
        a = _section_answer(question, r)
        if a is not None:
            return a
    if ctx is None:  # search，或者结构化查询没查到课
        ctx, _ = _search_context(search_query(question), mode, r.courses)
        if r.intent != "search":
            r = Route("search", r.courses)
    if ctx is None:
        return Answer(IDK if _is_chinese(question) else IDK_EN, [], r, used_llm=False)
    # 语言由代码判断后直接告诉模型。只写"用问题的语言"时，gpt-oss-20b 会把一些英文问题答成中文。
    lang = "用中文回答。" if _is_chinese(question) else "Answer in English."
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Context:\n{ctx.text()}\n\nQuestion: {question}\n\n{lang}"},
    ]
    return Answer(clean_text(chat(messages)), ctx.sources, r, used_llm=True)


# 有的模型（gpt-oss）输出窄不换行空格和不换行连字符，例如 "CSCI 5521"、"C‑"。
# 换成普通字符，用户复制、搜索课号时才不会出问题。
_CHAR_FIX = str.maketrans({" ": " ", " ": " ", " ": " ", " ": " ",
                           "‐": "-", "‑": "-", "‒": "-", "−": "-"})


def clean_text(text: str) -> str:
    return text.translate(_CHAR_FIX).strip()
