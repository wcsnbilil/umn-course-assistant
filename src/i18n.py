"""界面语言：英文 / 中文。

为什么这么做：网站要发到 Reddit 等英文社区，菜单全是中文的话英文用户会直接关掉。
做法很简单：每处界面文字写成 tr("English", "中文")，按当前语言挑一个。
不用 gettext 之类的翻译框架，文字少，放在代码旁边最好改。

语言怎么定（先到先得）：
1. 链接里的 ?lang=zh 或 ?lang=en（方便发中文群时直接给中文链接）
2. 用户在侧边栏切换过的选择
3. 浏览器语言是中文就用中文，否则英文
回答的语言不受这里影响：问答还是按问题本身的语言回答。
"""
from __future__ import annotations

import streamlit as st

LANGS = ("en", "zh")


def lang() -> str:
    q = st.query_params.get("lang")
    if q in LANGS:
        st.session_state["lang"] = q
    if st.session_state.get("lang") not in LANGS:
        try:
            loc = (st.context.locale or "").lower()
        except Exception:  # 没有浏览器上下文（比如测试）
            loc = ""
        st.session_state["lang"] = "zh" if loc.startswith("zh") else "en"
    return st.session_state["lang"]


def set_lang(value: str) -> None:
    st.session_state["lang"] = value
    st.query_params["lang"] = value


def tr(en: str, zh: str) -> str:
    return zh if lang() == "zh" else en
