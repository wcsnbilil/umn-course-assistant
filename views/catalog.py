"""课程目录页：按学科和关键词找课，点进去看详情。数据直接查 SQLite。"""
import streamlit as st

from src import structured
from src.i18n import tr

PAGE_SIZE = 40

st.title(tr("Courses", "课程目录"))
counts = structured.subject_counts()
n = sum(counts.values())
st.markdown("<p class='muted'>" + tr(f"{n} courses from the public UMN Twin Cities catalog.",
                                     f"{n} 门课，来自 UMN 双城公开课程目录。") + "</p>", unsafe_allow_html=True)

query = st.text_input(tr("Search courses", "搜索课程"), label_visibility="collapsed",
                      placeholder=tr("Search by number or title, e.g. 4041, machine learning",
                                     "搜索课号或课名，例如 4041、machine learning"))
subject = st.segmented_control(tr("Subject", "学科"), list(counts), default="CSCI", format_func=lambda s: f"{s} {counts[s]}",
                               label_visibility="collapsed")
rows = structured.list_courses(subject, query)
if not rows:
    st.info(tr("No match. Try another keyword or subject.", "没有找到。换个关键词试试，或者切换学科。"))

shown = st.session_state.get("catalog_limit", PAGE_SIZE)
for r in rows[:shown]:
    label = f"`{r['code']}`  {r['title'].strip()}  ·  {r['credits']} " + tr("credits", "学分")
    if st.button(label, type="tertiary", key=f"c-{r['code']}"):
        st.session_state.course = r["code"]
        st.switch_page(st.session_state["_pages"]["course"])
if len(rows) > shown and st.button(tr(f"Show more ({len(rows) - shown} left)", f"显示更多（还有 {len(rows) - shown} 门）")):
    st.session_state.catalog_limit = shown + PAGE_SIZE
    st.rerun()
