"""自动排课页：说一句话（要什么课、什么教授、什么时间），出几种不冲突的周课表。

一句话先翻译成约束（src/schedule_nl.py），用户可以在下面的表单里改；排课由 src/scheduler.py 计算。
"""
import streamlit as st

from src import sections, structured
from src.schedule_nl import parse
from src.scheduler import Prefs, solve
from src.i18n import lang, tr
from src.ui import week_calendar

st.title(tr("Schedule builder", "自动排课"))
L = lang()
term = sections.term_name()
data = sections.all_courses()
if not data:
    st.info(tr("No class time data yet, so schedules can't be built.", "还没有开课时间数据，暂时不能排课。"))
    st.stop()
SB = "<a href='https://schedulebuilder.umn.edu/' target='_blank'>Schedule Builder</a>"
st.markdown(f"<p class='muted'>{term} · " + tr(
    f"Describe what you want in one sentence, or set the options below. Always confirm in the official {SB} before you register.",
    f"用一句话说要求，或者直接改下面的选项。结果以官方 Schedule Builder 为准，选好后去 {SB} 注册。") + "</p>",
    unsafe_allow_html=True)

text = st.chat_input(tr("e.g. CSCI 4041, 4061 and MATH 2243, Kluver if possible, no Friday classes, after 10am",
                        "例如：我要上 CSCI 4041、4061 和 MATH 2243，想要 Kluver 的课，周五不上课，10 点以后开始"))
if text:
    courses, p = parse(text)
    st.session_state.sched = {"courses": [c for c in courses if c in data], "missing": [c for c in courses if c not in data],
                              "earliest": p.earliest, "latest": p.latest, "days_off": sorted(p.days_off),
                              "want": ", ".join(sorted(p.want_instructors)), "avoid": ", ".join(sorted(p.avoid_instructors))}
cur = st.session_state.get("sched", {})
if cur.get("missing"):
    st.warning(tr("No section data this term, skipped: " + ", ".join(cur["missing"]),
                  "这些课这学期没有开课数据，已跳过：" + "、".join(cur["missing"])))

times = [f"{h:02d}:{m:02d}" for h in range(7, 22) for m in (0, 30)]
with st.container(border=True):
    courses = st.multiselect(tr("Courses", "课程"), sorted(data), default=cur.get("courses", []),
                             placeholder=tr("Pick a few courses", "选几门课"))
    c1, c2 = st.columns(2)
    earliest = c1.selectbox(tr("Start no earlier than", "最早几点开始"), [None] + times, index=([None] + times).index(cur.get("earliest")) if cur.get("earliest") in times else 0,
                            format_func=lambda t: tr("Any", "不限") if t is None else sections.fmt_time(t))
    latest = c2.selectbox(tr("End no later than", "最晚几点结束"), [None] + times, index=([None] + times).index(cur.get("latest")) if cur.get("latest") in times else 0,
                          format_func=lambda t: tr("Any", "不限") if t is None else sections.fmt_time(t))
    days_off = st.pills(tr("Days off", "不上课的日子"), ["M", "T", "W", "R", "F"], selection_mode="multi", default=cur.get("days_off", []),
                        format_func=lambda d: (sections.DAY_CN if L == "zh" else sections.DAY_EN)[d])
    c3, c4 = st.columns(2)
    want = c3.text_input(tr("Instructors you want (comma-separated, last name is fine)", "想要的教授（逗号分隔，写姓就行）"),
                         value=cur.get("want", ""))
    avoid = c4.text_input(tr("Instructors to avoid", "不想要的教授"), value=cur.get("avoid", ""))

if not courses:
    st.stop()
split = lambda s: {x.strip() for x in s.replace("，", ",").split(",") if x.strip()}
prefs = Prefs(earliest, latest, set(days_off or []), split(want), split(avoid))
results, problems = solve({c: data[c] for c in courses}, prefs, lang=L)

if problems:
    for code, why in problems.items():
        st.error(why if code == "_" else f"{code}：{why}")
    st.caption(tr("Try relaxing the time limits or swapping a course.", "试试放宽时间，或者换掉一门课。"))
    st.stop()

st.subheader(tr(f"Found {len(results)} schedules", f"找到 {len(results)} 种课表"), divider="gray")
tabs = st.tabs([tr(f"Option {i + 1}", f"方案 {i + 1}") for i in range(len(results))])
for tab, s in zip(tabs, results):
    with tab:
        st.caption(("；" if L == "zh" else "; ").join(s.reasons))
        st.html(week_calendar(s.picks, lang=L))
        rows = []
        for code, secs in s.picks.items():
            c = structured.get_course(code)
            for sec in secs:
                rows.append({tr("Course", "课程"): code, tr("Title", "课名"): (c or {}).get("title", "").strip(),
                             **sections.table([sec], L)[0]})
        st.dataframe(rows, hide_index=True, width="stretch")
