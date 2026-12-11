"""评测与数据页：直接读 results/summary.md，保证网页上的数字和 README、评测结果一致。"""
from pathlib import Path

import streamlit as st

from src import sections, structured
from src.i18n import lang, tr

SUMMARY = Path(__file__).resolve().parent.parent / "results" / "summary.md"
REPO = "https://github.com/wcsnbilil/umn-course-assistant"
# 英文界面下把结果表的列名换成英文。summary.md 本身是评测脚本生成的中文文件，不改它。
HEAD_EN = {"模式": "Search mode", "题数": "Questions", "运行次数": "Runs", "系统来源命中率@5": "System source hit@5",
           "纯检索命中率@5": "Retrieval-only hit@5", "答案正确率（均值 ± 标准差）": "Answer accuracy (mean ± sd)",
           "拒答正确率": "Correct \"I don't know\"", "误拒率": "False \"I don't know\"", "模型": "Model", "时间": "Time"}


def first_table(md: str) -> list[dict]:
    lines = [l for l in md.splitlines() if l.startswith("|")]
    if len(lines) < 3:
        return []
    head = [h.strip() for h in lines[0].strip("|").split("|")]
    rows = []
    for l in lines[2:]:
        cells = [c.strip() for c in l.strip("|").split("|")]
        if len(cells) != len(head):
            break
        rows.append(dict(zip(head, cells)))
    return rows


st.title(tr("Evaluation", "评测与数据"))
md = SUMMARY.read_text(encoding="utf-8") if SUMMARY.exists() else ""
rows = first_table(md)
best = max(rows, key=lambda r: float(r["答案正确率（均值 ± 标准差）"].split("%")[0]), default=None) if rows else None
counts = structured.subject_counts()

cols = st.columns(4)
if best:
    cols[0].metric(tr("Answer accuracy", "答案正确率"), best["答案正确率（均值 ± 标准差）"].split(" ")[0],
                   help=tr(f"{best['模型']}, {best['题数']} questions", f"{best['模型']}，{best['题数']} 题"))
    cols[1].metric(tr("Correct \"I don't know\"", "拒答正确率"), best["拒答正确率"],
                   help=tr("How often it says \"I don't know\" when the data has no answer", "资料里没有答案时回答“不知道”的比例"))
    cols[2].metric(tr("Source hit@5", "来源命中率@5"), best["系统来源命中率@5"],
                   help=tr("The right course is in the top 5 sources", "前 5 条来源里有正确课号"))
cols[3].metric(tr("Courses", "收录课程"), sum(counts.values()), help=" · ".join(f"{k} {v}" for k, v in counts.items()))

st.subheader(tr("How it works", "怎么做的"), divider="gray")
st.markdown(tr("""1. Collects the public UMN course catalog, one page every 2 seconds, with no login.
2. Parses prerequisite rules into a boolean tree. Prerequisite and "can I take it?" questions are answered by code, not the model.
3. Other questions use hybrid search (keywords + vectors). The model answers only from what was found, with sources.
4. Schedule builder: the model only turns your sentence into constraints. Conflict checks and the search are plain code.""",
"""1. 抓取 UMN 公开课程目录，每 2 秒一页，不登录。
2. 先修条件解析成布尔表达式树。先修和“能不能选”由代码直接算，不用模型。
3. 其他问题用混合检索（关键词 + 向量）加重排，再让模型只根据检索到的内容回答，并标出处。
4. 自动排课：模型只把一句话翻译成约束，冲突检查和搜索由代码完成。"""))
if sections.term_name():
    fetched = sections.load().get("fetched_at", "")[:10]
    st.caption(tr(f"Class times: {sections.term_name()}, from the public UMN class data (collected {fetched}).",
                  f"开课时间数据：{sections.term_name()}，来自 UMN 公开课程接口（{fetched} 抓取）。"))

st.subheader(tr("Results", "评测结果"), divider="gray")
if lang() == "zh":
    st.markdown(md.split("\n", 1)[1] if md.startswith("#") else md)
else:
    st.markdown("100 test questions, each checked by hand against official UMN pages. "
                f"Details are in the [README]({REPO}#results).")
    if rows:
        st.dataframe([{HEAD_EN.get(k, k): v for k, v in r.items()} for r in rows], hide_index=True, width="stretch")
