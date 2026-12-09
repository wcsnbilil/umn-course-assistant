"""网站入口：左侧边栏导航 + 多个页面（Streamlit 多页面）。

运行（PowerShell）：
    streamlit run app.py
每个页面的代码在 views/ 里。这里只做三件事：读配置、加样式、注册页面。
"""
import html
import os

import streamlit as st

from src.config import load_dotenv
from src.ui import apply_style, setting

load_dotenv()
# 让 src.llm 能从环境变量读到线上 secrets
for _k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
    if setting(_k):
        os.environ[_k] = setting(_k)

st.set_page_config(page_title="UMN 选课助手", page_icon="🎓", layout="centered")
apply_style()

PAGES = {
    "chat": st.Page("views/chat.py", title="问答", icon=":material/chat_bubble:", default=True),
    "catalog": st.Page("views/catalog.py", title="课程目录", icon=":material/grid_view:", url_path="courses"),
    "course": st.Page("views/course.py", title="课程详情", icon=":material/menu_book:", url_path="course"),
    "schedule": st.Page("views/schedule.py", title="自动排课", icon=":material/calendar_month:", url_path="schedule"),
    "professors": st.Page("views/professors.py", title="教授", icon=":material/person:", url_path="professors"),
    "eval": st.Page("views/eval.py", title="评测与数据", icon=":material/bar_chart:", url_path="eval"),
}
st.session_state["_pages"] = PAGES  # 页面之间跳转（st.switch_page）要用

# 课程详情页不放进导航，从目录或回答里点进去。
nav = st.navigation([p for k, p in PAGES.items() if k != "course"] + [PAGES["course"]], position="hidden")

with st.sidebar:
    st.markdown("**选课助手** <span class='muted'>UMN 双城</span>", unsafe_allow_html=True)
    if st.button("＋ 新对话", width="stretch"):
        st.session_state.messages = []
        st.switch_page(PAGES["chat"])
    for k in ("chat", "catalog", "schedule", "professors", "eval"):
        st.page_link(PAGES[k])
    history = [m["text"] for m in st.session_state.get("messages", []) if m["role"] == "user"]
    if history:
        st.caption("本次对话")
        for q in history[-8:][::-1]:
            st.markdown(f"<div class='muted' style='padding:2px 0;white-space:nowrap;overflow:hidden;"
                        f"text-overflow:ellipsis'>{html.escape(q)}</div>", unsafe_allow_html=True)
    st.caption("不保存问题内容，刷新页面后对话清空。数据来自 UMN 公开课程目录，可能过时，以官方为准。")

nav.run()
