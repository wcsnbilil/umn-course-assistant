"""Streamlit 页面：输入问题，显示回答和来源链接。

运行（PowerShell）：
    streamlit run app.py
配置读取顺序：st.secrets（线上）-> 环境变量 / .env（本地）。
"""
import os

import streamlit as st

from src.config import load_dotenv


def setting(name: str) -> str:
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:  # 本地没有 secrets.toml 时 st.secrets 会报错
        pass
    return os.environ.get(name, "")


load_dotenv()
# 让 src.llm 能从环境变量读到线上 secrets
for _k in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
    if setting(_k):
        os.environ[_k] = setting(_k)

from openai import RateLimitError  # noqa: E402

import src.llm as llm  # noqa: E402
from src.answer import answer, retriever  # noqa: E402
from src.counter import incr  # noqa: E402

# 页面上限流时只重试一次、最多等 5 秒，然后提示用户，不让人干等几分钟。
llm.MAX_RETRIES = 2
llm.MAX_WAIT = 5.0

st.set_page_config(page_title="UMN 选课问答助手", page_icon="🎓")


@st.cache_resource(show_spinner="首次启动，正在加载检索模型（约 10 秒）...")
def warm_up() -> bool:
    # 第一次运行会下载约 65 MB 的向量模型。整个进程只做一次，之后所有访问者共用。
    retriever().search("warm up", mode="hybrid", k=1)
    return True


warm_up()
st.title("UMN 双城选课问答助手")
st.caption("可以问先修课、修完某些课能选什么、CS 专业要求。回答都带出处，查不到会说不知道。")

examples = [
    "CSCI 4041 的先修课是什么？",
    "我修完了 CSCI 1933 和 CSCI 2011，可以选哪些 4 字头的 CSCI 课？",
    "Which courses cover machine learning?",
]
with st.expander("示例问题"):
    for e in examples:
        st.code(e, language=None)

question = st.text_input("你的问题", placeholder="例如：CSCI 4061 的先修是什么？")
if question.strip():
    incr(setting("COUNTER_REST_URL"), setting("COUNTER_REST_TOKEN"))  # 只记当天次数，不存问题
    with st.spinner("查询中..."):
        try:
            a = answer(question.strip())
        except RateLimitError:
            st.warning("模型接口的免费额度暂时用完了，请过几分钟再试。先修课和能不能选的问题不用模型，不受影响。")
            a = None
        except Exception as e:  # 不把错误细节和堆栈显示给用户
            st.error(f"出错了（{type(e).__name__}），请稍后再试。")
            a = None
    if a is not None:
        st.markdown(a.text)
        if a.sources:
            st.markdown("**来源**")
            for s in a.sources:
                st.markdown(f"[{s['n']}] [{s['title']}]({s['url']})")

st.divider()
st.caption("数据来自 UMN 公开课程目录，可能过时，以官方为准。本工具只匿名统计每天的提问次数，不保存问题内容和任何个人信息。")
