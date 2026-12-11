"""自动排课：给定想上的课和偏好，找出不冲突的课表，按偏好排序。

为什么用代码而不是让 LLM 排：时间冲突是确定的约束问题，LLM 会排出冲突的课表，而且没法验证。
LLM 只负责把一句话翻译成约束（见 src/schedule_nl.py），真正的搜索在这里，可测试、可复现。

做法：
1. 每门课先展开成"可选组合"：一个讲座 + 每种其他类型（讨论课、实验课）各一个。
   UMN 的惯例是讲座 001 配 002–009，讲座 010 配 011–019，所以按 编号 // 10 分组配对。
2. 硬约束直接过滤：最早上课时间、最晚下课时间、不上课的日子、不要的教授。
3. 回溯搜索：一门课一门课往里放，冲突就剪枝。最多试 MAX_NODES 次，防止课太多时卡住。
4. 软偏好打分：选中想要的教授加分，上课天数少、空档少加分。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import product

from src.sections import to_minutes

MAX_NODES = 20000


@dataclass
class Prefs:
    earliest: str | None = None          # "10:00"：不上这之前开始的课
    latest: str | None = None            # "17:00"：不上这之后结束的课
    days_off: set[str] = field(default_factory=set)        # {"F"}
    want_instructors: set[str] = field(default_factory=set)  # 想要的教授（名字的一部分即可，不分大小写）
    avoid_instructors: set[str] = field(default_factory=set)


@dataclass
class Schedule:
    picks: dict[str, list[dict]]   # 课号 -> 选中的几个 section（讲座 + 讨论课...）
    score: float
    days: list[str]
    reasons: list[str]


def _slots(sec: dict) -> list[tuple[str, int, int]]:
    out = []
    for m in sec.get("meetings", []):
        if m.get("days") and m.get("start") and m.get("end"):
            for d in m["days"]:
                out.append((d, to_minutes(m["start"]), to_minutes(m["end"])))
    return out


def _name_match(name: str, wanted: set[str]) -> bool:
    n = name.lower()
    return any(w.lower() in n for w in wanted if w.strip())


def section_ok(sec: dict, p: Prefs) -> bool:
    for d, s, e in _slots(sec):
        if d in p.days_off:
            return False
        if p.earliest and s < to_minutes(p.earliest):
            return False
        if p.latest and e > to_minutes(p.latest):
            return False
    if p.avoid_instructors and any(_name_match(i, p.avoid_instructors) for i in sec.get("instructors", [])):
        return False
    return True


def bundles(secs: list[dict], p: Prefs) -> list[list[dict]]:
    """一门课的所有可选组合（每个组合是几个 section）。"""
    ok = [s for s in secs if section_ok(s, p)]
    groups: dict[int, dict[str, list[dict]]] = {}
    for s in ok:
        try:
            g = int(s["number"]) // 10
        except ValueError:
            g = -1
        groups.setdefault(g, {}).setdefault(s["component"], []).append(s)
    # 每组需要的类型：这门课所有 section（过滤前）在该组出现过的类型，缺一种就不能选
    need: dict[int, set[str]] = {}
    for s in secs:
        try:
            g = int(s["number"]) // 10
        except ValueError:
            g = -1
        need.setdefault(g, set()).add(s["component"])
    out = []
    for g, by_comp in groups.items():
        if set(by_comp) != need.get(g, set()):
            continue
        for combo in product(*by_comp.values()):
            if not _conflict([x for c in combo for x in _slots(c)]):
                out.append(sorted(combo, key=lambda x: (x["component"] != "LEC", x["number"])))  # 讲座排前面
    return out


def _conflict(slots: list[tuple[str, int, int]]) -> bool:
    by_day: dict[str, list[tuple[int, int]]] = {}
    for d, s, e in slots:
        by_day.setdefault(d, []).append((s, e))
    for v in by_day.values():
        v.sort()
        for (s1, e1), (s2, _) in zip(v, v[1:]):
            if s2 < e1:
                return True
    return False


def _score(picks: dict[str, list[dict]], p: Prefs, lang: str = "zh") -> tuple[float, list[str], list[str]]:
    zh = lang == "zh"
    slots = [x for secs in picks.values() for s in secs for x in _slots(s)]
    days = sorted({d for d, _, _ in slots}, key="MTWRFSU".index)
    gaps = 0
    for d in days:
        v = sorted((s, e) for dd, s, e in slots if dd == d)
        gaps += sum(max(0, s2 - e1) for (_, e1), (s2, _) in zip(v, v[1:]))
    score, reasons = 0.0, []
    if p.want_instructors:
        hit = sorted({i for secs in picks.values() for s in secs for i in s.get("instructors", [])
                      if _name_match(i, p.want_instructors)})
        score += 10 * len(hit)
        if hit:
            reasons.append("有你想要的教授：" + "、".join(hit) if zh else "Has the instructors you want: " + ", ".join(hit))
    score -= 3 * len(days) + gaps / 60
    reasons.append(f"每周 {len(days)} 天有课，空档共 {gaps // 60} 小时 {gaps % 60} 分" if zh
                   else f"Classes {len(days)} days a week, {gaps // 60} h {gaps % 60} min of gaps")
    # 没有固定时间的班（多半是线上）不占时间，不扣分的话会总被排在前面。大多数人想要面授，所以扣分。
    online = [c for c, secs in picks.items() if any(not _slots(s) for s in secs)]
    if online:
        score -= 10 * len(online)
        reasons.append("线上或时间待定：" + "、".join(online) if zh else "Online or TBA: " + ", ".join(online))
    return score, days, reasons


def solve(course_sections: dict[str, list[dict]], p: Prefs, top: int = 5,
          lang: str = "zh") -> tuple[list[Schedule], dict[str, str]]:
    """返回 (排好序的课表, 排不进的原因)。原因按课号给，方便页面告诉用户哪门课出了问题。
    lang 只影响原因和说明文字的语言（zh / en），不影响排课结果。"""
    zh = lang == "zh"
    problems: dict[str, str] = {}
    options: list[tuple[str, list[list[dict]]]] = []
    for code, secs in course_sections.items():
        if not secs:
            problems[code] = "这学期没有开课数据" if zh else "No section data this term"
            continue
        b = bundles(secs, p)
        if not b:
            problems[code] = ("所有班级都不满足你的时间或教授要求" if zh
                              else "No section fits your time or instructor limits")
            continue
        options.append((code, b))
    if problems:
        return [], problems
    options.sort(key=lambda x: len(x[1]))  # 选择少的课先放，剪枝更快

    found: list[Schedule] = []
    nodes = 0

    def dfs(i: int, picks: dict[str, list[dict]], slots: list):
        nonlocal nodes
        nodes += 1
        if nodes > MAX_NODES:
            return
        if i == len(options):
            score, days, reasons = _score(picks, p, lang)
            found.append(Schedule(dict(picks), score, days, reasons))
            return
        code, bs = options[i]
        for b in bs:
            new = [x for s in b for x in _slots(s)]
            if _conflict(slots + new):
                continue
            picks[code] = b
            dfs(i + 1, picks, slots + new)
            del picks[code]

    dfs(0, {}, [])
    if not found:
        return [], {"_": "这些课两两之间总有时间冲突，排不出不冲突的课表" if zh
                    else "These courses always have a time conflict. No conflict-free schedule exists."}
    found.sort(key=lambda s: -s.score)
    return found[:top], {}
