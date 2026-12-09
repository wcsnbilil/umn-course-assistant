"""课程目录页：按学科和关键词找课，点进去看详情。数据直接查 SQLite。"""
import streamlit as st

from src import structured

PAGE_SIZE = 40

st.title("课程目录")
counts = structured.subject_counts()
st.markdown(f"<p class='muted'>{sum(counts.values())} 门课，来自 UMN 双城公开课程目录。</p>", unsafe_allow_html=True)

query = st.text_input("搜索课程", placeholder="搜索课号或课名，例如 4041、machine learning", label_visibility="collapsed")
subject = st.segmented_control("学科", list(counts), default="CSCI", format_func=lambda s: f"{s} {counts[s]}",
                               label_visibility="collapsed")
rows = structured.list_courses(subject, query)
if not rows:
    st.info("没有找到。换个关键词试试，或者切换学科。")

shown = st.session_state.get("catalog_limit", PAGE_SIZE)
for r in rows[:shown]:
    label = f"`{r['code']}`  {r['title'].strip()}  ·  {r['credits']} 学分"
    if st.button(label, type="tertiary", key=f"c-{r['code']}"):
        st.session_state.course = r["code"]
        st.switch_page(st.session_state["_pages"]["course"])
if len(rows) > shown and st.button(f"显示更多（还有 {len(rows) - shown} 门）"):
    st.session_state.catalog_limit = shown + PAGE_SIZE
    st.rerun()
