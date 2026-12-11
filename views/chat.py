"""问答页：没提问时显示居中的大标题和示例；提问后变成对话。

回答逻辑没变，还是 src.answer.answer()。这里只管显示。
对话只存在 st.session_state 里（每个浏览器标签页一份），刷新就没了，服务器不保存。
"""
import html

import streamlit as st
from openai import RateLimitError

import src.llm as llm
from src.answer import answer, retriever
from src.counter import incr
from src.i18n import lang, tr
from src.ui import setting, source_cards

# 页面上限流时只重试一次、最多等 5 秒，然后提示用户，不让人干等几分钟。
llm.MAX_RETRIES = 2
llm.MAX_WAIT = 5.0

EXAMPLES = {
    "en": ["What are the prerequisites for CSCI 4041?",
           "I took CSCI 1933 and CSCI 2011. Which 4xxx CSCI courses can I take?",
           "Which courses cover machine learning?"],
    "zh": ["CSCI 4041 的先修课是什么？",
           "我修完了 CSCI 1933 和 CSCI 2011，可以选哪些 4 字头的 CSCI 课？",
           "Which courses cover machine learning?"],
}


@st.cache_resource(show_spinner="Loading the search model for the first time (about 10 seconds)...")
def warm_up() -> bool:
    # 第一次运行会下载约 65 MB 的向量模型。整个进程只做一次，之后所有访问者共用。
    retriever().search("warm up", mode="hybrid", k=1)
    return True


def ask(question: str) -> dict:
    incr(setting("COUNTER_REST_URL"), setting("COUNTER_REST_TOKEN"))  # 只记当天次数，不存问题
    try:
        a = answer(question)
        return {"role": "assistant", "text": a.text, "sources": a.sources}
    except RateLimitError:
        return {"role": "assistant", "kind": "warning", "sources": [],
                "text": tr("The free model quota is used up for now. Please try again in a few minutes. "
                           "Prerequisite and \"can I take it?\" questions don't use the model, so they still work.",
                           "模型接口的免费额度暂时用完了，请过几分钟再试。先修课和能不能选的问题不用模型，不受影响。")}
    except Exception as e:  # 不把错误细节和堆栈显示给用户
        return {"role": "assistant", "kind": "error", "sources": [], "text": tr(f"Something went wrong ({type(e).__name__}). Please try again later.",
                                                                     f"出错了（{type(e).__name__}），请稍后再试。")}


def show(m: dict) -> None:
    with st.chat_message(m["role"], avatar=":material/person:" if m["role"] == "user" else ":material/school:"):
        if m.get("kind") == "warning":
            st.warning(m["text"])
        elif m.get("kind") == "error":
            st.error(m["text"])
        elif m["role"] == "user":
            st.markdown(html.escape(m["text"]))
        else:
            st.markdown(m["text"])
            if m["sources"]:
                st.caption(tr("Sources", "来源"))
                st.html(source_cards(m["sources"]))


warm_up()
msgs = st.session_state.setdefault("messages", [])
pending = st.session_state.pop("pending_question", None)

typed = st.chat_input(tr("Ask about prerequisites, what you can take next, CS degree requirements...",
                         "问先修课、修完能选什么、CS 专业要求…"))
question = (typed or pending or "").strip()

if not msgs and not question:
    st.markdown("<div style='height:12vh'></div>", unsafe_allow_html=True)
    st.markdown(f"<h1 style='text-align:center'>{tr('Which class are you looking at?', '今天想查什么课？')}</h1>",
                unsafe_allow_html=True)
    st.markdown("<p class='muted' style='text-align:center'>"
                + tr("Every answer links to its source. If it can't find the answer, it says so. "
                     "Covers 493 CSCI, MATH, and EE courses. Ask in English or Chinese.",
                     "回答都带出处，查不到会说不知道。覆盖 CSCI、MATH、EE 共 493 门课。中英文都能问。")
                + "</p>", unsafe_allow_html=True)
    for e in EXAMPLES[lang()]:
        if st.button(f"→ {e}", type="tertiary", key=f"ex-{e}"):
            st.session_state.pending_question = e
            st.rerun()
else:
    for m in msgs:
        show(m)
    if question:
        user_msg = {"role": "user", "text": question}
        msgs.append(user_msg)
        show(user_msg)
        with st.spinner(tr("Looking it up...", "查询中...")):
            reply = ask(question)
        msgs.append(reply)
        show(reply)
