"""教授页：这学期谁教哪些课，附外部评价链接。

只给 Rate My Professors 的跳转链接，不抓取也不显示它的评分：RMP 的使用条款不允许抓取。
"""
import html

import streamlit as st

from src import sections
from src.i18n import tr
from src.ui import rmp_search_url

st.title(tr("Instructors", "教授"))
profs = sections.instructors()
if not profs:
    st.info(tr("No class schedule data yet, so there is no instructor list.", "还没有开课数据，暂时没有教授列表。"))
    st.stop()
term = sections.term_name()
st.markdown("<p class='muted'>" + tr(f"{len(profs)} instructors teaching in {term}. Ratings are on Rate My Professors (link only).",
                                     f"{term} 的 {len(profs)} 位授课老师。评分请点链接去 Rate My Professors 查看。") + "</p>",
            unsafe_allow_html=True)
q = st.text_input(tr("Search instructor or course", "搜索教授或课号"), label_visibility="collapsed",
                  placeholder=tr("e.g. Kluver or CSCI 4041", "例如 Kluver 或 CSCI 4041")).strip().lower()
q_code = q.replace(" ", "")
shown = 0
for name, codes in profs.items():
    if q and q not in name.lower() and not any(q_code in c.lower().replace(" ", "") for c in codes):
        continue
    shown += 1
    if shown > 60:
        st.caption(tr("Showing the first 60. Type a name to narrow it down.", "结果太多，只显示前 60 位。可以输入名字缩小范围。"))
        break
    with st.container(border=True):
        a, b = st.columns([3, 1])
        a.markdown(f"**{html.escape(name)}**<br><span class='muted'>{' · '.join(codes)}</span>", unsafe_allow_html=True)
        b.link_button(tr("RMP ratings", "RMP 评价"), rmp_search_url(name), width="stretch")
