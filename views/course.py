"""课程详情页：先修课、学完能解锁的课、这学期的开课时间和教授。

课号从 ?code=CSCI4041 或 st.session_state.course 来，这样详情页可以直接分享链接。
"""
import html

import streamlit as st

from src import sections, structured
from src.i18n import lang, tr
from src.ui import gophergrades_course_url, rmp_search_url

pages = st.session_state["_pages"]
code = structured.normalize(st.query_params.get("code") or st.session_state.get("course") or "CSCI 4041")
c = structured.get_course(code)
if c is None:
    st.warning(tr(f"{code} not found. Only CSCI, MATH, and EE are included for now.",
                  f"没有找到 {code}。目前只收录 CSCI、MATH、EE 三个学科。"))
    st.page_link(pages["catalog"], label=tr("← Back to courses", "← 回到课程目录"))
    st.stop()
st.query_params["code"] = c["code"].replace(" ", "")

st.page_link(pages["catalog"], label=tr("← Courses", "← 课程目录"))
st.markdown(f"<div class='muted mono'>{c['code']} · {c['credits']} {tr('credits', '学分')}</div>", unsafe_allow_html=True)
st.title(c["title"].strip())
if st.button(tr("Ask about this course", "问问这门课"), icon=":material/chat_bubble:"):
    st.session_state.pending_question = tr(f"What are the prerequisites for {c['code']}?", f"{c['code']} 的先修课是什么？")
    st.switch_page(pages["chat"])
if c["description"]:
    st.markdown(f"<p class='muted'>{html.escape(c['description'])}</p>", unsafe_allow_html=True)

left, right = st.columns(2)
with left, st.container(border=True):
    st.markdown(tr("**Prerequisites**", "**先修课**"))
    p = structured.get_prereqs(c["code"])
    if p and p["text"]:
        st.markdown(p["readable"] or p["text"])
        st.caption(tr("Catalog text: ", "原文：") + p["text"])
    else:
        st.markdown(f"<span class='muted'>{tr('No prerequisites listed in the catalog.', '目录里没有写先修课。')}</span>",
                    unsafe_allow_html=True)
with right, st.container(border=True):
    nxt = structured.unlocks(c["code"])
    st.markdown(tr(f"**Unlocks · {len(nxt)} courses**", f"**学完能解锁 · {len(nxt)} 门**"))
    for u in nxt:
        if st.button(f"`{u['code']}` {u['title'].strip()}", type="tertiary", key=f"u-{u['code']}"):
            st.session_state.course = u["code"]
            st.query_params["code"] = u["code"].replace(" ", "")
            st.rerun()
    if not nxt:
        st.markdown(f"<span class='muted'>{tr('No course lists it as a prerequisite.', '没有课把它列为先修。')}</span>",
                    unsafe_allow_html=True)

st.subheader(tr("Sections this term", "这学期的开课"), divider="gray")
term, secs = sections.term_name(), sections.for_course(c["code"])
if not secs:
    st.markdown(f"<span class='muted'>{tr('No section data for this course yet.', '还没有这门课的开课数据。')}</span>",
                unsafe_allow_html=True)
else:
    st.caption(f"{term} · " + tr("From the public UMN class data. Schedule Builder is the final word.",
                                 "数据来自 UMN 公开课程接口，以官方 Schedule Builder 为准"))
    st.dataframe(sections.table(secs, lang()), hide_index=True, width="stretch")
    profs = sorted({i for s in secs for i in s["instructors"]})
    if profs:
        st.markdown(tr("**Instructor ratings** (external site)", "**教授评价**（跳转到外部网站）"))
        for name in profs:
            st.markdown(f"- {name}: [Rate My Professors]({rmp_search_url(name)})")
st.markdown(f"[{tr('View in the official catalog', '在官方目录查看')}]({c['url']}) · "
            f"[{tr('Past grades on Gopher Grades', '在 Gopher Grades 看历年给分')}]({gophergrades_course_url(c['code'])})")
