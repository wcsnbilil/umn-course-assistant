"""HTTP 接口（FastAPI）：把网站的功能开放成 JSON API，给别的前端或脚本调用。

运行（PowerShell）：
    uvicorn api:app --reload
然后打开 http://127.0.0.1:8000/docs 看自动生成的接口文档。

这里只做"HTTP <-> 函数"的转换，逻辑全在 src/ 里，和 Streamlit 网站共用同一套代码。
Streamlit 网站（app.py）不依赖这个文件，两边互不影响。
"""
from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from src import sections, structured
from src.answer import answer
from src.schedule_nl import parse
from src.scheduler import Prefs, solve

app = FastAPI(
    title="UMN Course Assistant API",
    description="Course Q&A, prerequisites and schedule builder for UMN Twin Cities (CSCI, MATH, EE).",
    version="0.1.0",
)

Time = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$", examples=["10:00"])
Day = Literal["M", "T", "W", "R", "F"]  # R 是周四


# ---------- 请求和返回的格式 ----------

class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500, examples=["What are the prerequisites for CSCI 4041?"])
    mode: Literal["vector", "hybrid", "hybrid_rerank"] = "hybrid"


class Source(BaseModel):
    n: int
    title: str
    url: str


class AskResponse(BaseModel):
    answer: str
    intent: str | None
    used_llm: bool
    sources: list[Source]


class EligibleRequest(BaseModel):
    completed: list[str] = Field(min_length=1, examples=[["CSCI 1133", "CSCI 1933", "CSCI 2011"]])
    level: str = Field(default="4", pattern=r"^\d?$", description="课号首位，例如 4 表示 4xxx；空字符串表示不限")
    subject: str | None = "CSCI"


class ScheduleRequest(BaseModel):
    courses: list[str] = Field(default_factory=list, examples=[["CSCI 4041", "CSCI 4061"]])
    text: str | None = Field(default=None, max_length=500,
                             description="可选：一句话的要求，规则会从里面抽课号、星期和时间，和上面的字段合并")
    earliest: str | None = Time
    latest: str | None = Time
    days_off: list[Day] = Field(default_factory=list)
    want_instructors: list[str] = Field(default_factory=list)
    avoid_instructors: list[str] = Field(default_factory=list)
    top: int = Field(default=5, ge=1, le=10)


# ---------- 接口 ----------

@app.get("/health")
def health():
    return {"status": "ok", "courses": sum(structured.subject_counts().values()), "term": sections.term_name()}


@app.get("/courses")
def list_courses(subject: str | None = None, q: str = ""):
    """课程目录：按学科（CSCI/MATH/EE）和关键词（课号或课名）筛选。"""
    return structured.list_courses(subject, q)


def _course_or_404(code: str) -> dict:
    c = structured.get_course(code)
    if c is None:
        raise HTTPException(404, f"Course not found: {structured.normalize(code)}")
    return c


@app.get("/courses/{code}")
def course_detail(code: str):
    """课程详情：基本信息、先修、学完能解锁的课、这学期的开课班级。课号写 CSCI4041 或 CSCI 4041 都行。"""
    c = _course_or_404(code)
    p = structured.get_prereqs(c["code"])
    return {
        "code": c["code"], "title": (c["title"] or "").strip(), "credits": c["credits"],
        "description": c["description"], "url": c["url"],
        "prereq": {"text": p["text"], "readable": p["readable"], "tree": p["tree"]},
        "unlocks": structured.unlocks(c["code"]),
        "term": sections.term_name(),
        "sections": sections.for_course(c["code"]),
    }


@app.get("/courses/{code}/prereqs")
def course_prereqs(code: str):
    """先修要求：目录原文 + 解析后的逻辑树（and/or）+ 树转回的文字。"""
    c = _course_or_404(code)
    p = structured.get_prereqs(c["code"])
    return {k: p[k] for k in ("code", "title", "url", "text", "readable", "tree")}


@app.post("/eligible")
def eligible(req: EligibleRequest):
    """修完这些课以后，哪些课能选（eligible）、可能能选（maybe，需要老师同意等）、还不能选。"""
    return structured.eligible_courses(set(req.completed), req.level, subject=req.subject)


@app.post("/ask", response_model=AskResponse)
def ask(req: AskRequest):
    """问答：先修、能不能选由代码直接回答；开放问题检索后交给 LLM，答案带来源。"""
    try:
        a = answer(req.question, mode=req.mode)
    except Exception as err:  # 模型没配好、限流等。不把内部错误细节返回给调用方。
        raise HTTPException(503, "The language model is unavailable right now. Try again later.") from err
    return AskResponse(answer=a.text, intent=a.route.intent if a.route else None, used_llm=a.used_llm,
                       sources=[Source(n=s["n"], title=s["title"], url=s["url"]) for s in a.sources])


@app.post("/schedule")
def schedule(req: ScheduleRequest):
    """自动排课：返回几种不冲突的周课表，按偏好排序。排不出来时 problems 里写原因。"""
    courses = [structured.normalize(c) for c in req.courses]
    p = Prefs(req.earliest, req.latest, set(req.days_off), set(req.want_instructors), set(req.avoid_instructors))
    if req.text:
        # 接口里只用规则解析，不调 LLM：结果可复现，也不会被别人用来消耗模型额度。
        more, q = parse(req.text, use_llm=False)
        courses += more
        p.earliest, p.latest = p.earliest or q.earliest, p.latest or q.latest
        p.days_off |= q.days_off
    courses = list(dict.fromkeys(courses))
    if not courses:
        raise HTTPException(422, "No courses given. Use 'courses' or mention course codes in 'text'.")

    data = sections.all_courses()
    missing = [c for c in courses if c not in data]
    found = {c: data[c] for c in courses if c in data}
    if found:
        results, problems = solve(found, p, top=req.top)
    else:
        results, problems = [], {"_": "这些课这学期都没有开课数据"}
    return {
        "term": sections.term_name(),
        "courses": courses,
        "missing": missing,  # 这学期没有开课数据的课，已跳过
        "prefs": {"earliest": p.earliest, "latest": p.latest, "days_off": sorted(p.days_off),
                  "want_instructors": sorted(p.want_instructors), "avoid_instructors": sorted(p.avoid_instructors)},
        "problems": problems,
        "schedules": [{"score": s.score, "days": s.days, "reasons": s.reasons, "picks": s.picks} for s in results],
    }
