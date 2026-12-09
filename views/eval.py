"""评测与数据页：直接读 results/summary.md，保证网页上的数字和 README、评测结果一致。"""
from pathlib import Path

import streamlit as st

from src import sections, structured

SUMMARY = Path(__file__).resolve().parent.parent / "results" / "summary.md"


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


st.title("评测与数据")
md = SUMMARY.read_text(encoding="utf-8") if SUMMARY.exists() else ""
rows = first_table(md)
best = max(rows, key=lambda r: float(r["答案正确率（均值 ± 标准差）"].split("%")[0]), default=None) if rows else None
counts = structured.subject_counts()

cols = st.columns(4)
if best:
    cols[0].metric("答案正确率", best["答案正确率（均值 ± 标准差）"].split(" ")[0], help=f"{best['模型']}，{best['题数']} 题")
    cols[1].metric("拒答正确率", best["拒答正确率"], help="资料里没有答案时回答“不知道”的比例")
    cols[2].metric("来源命中率@5", best["系统来源命中率@5"], help="前 5 条来源里有正确课号")
cols[3].metric("收录课程", sum(counts.values()), help=" · ".join(f"{k} {v}" for k, v in counts.items()))

st.subheader("怎么做的", divider="gray")
st.markdown("""1. 抓取 UMN 公开课程目录，每 2 秒一页，不登录。
2. 先修条件解析成布尔表达式树。先修和“能不能选”由代码直接算，不用模型。
3. 其他问题用混合检索（关键词 + 向量）加重排，再让模型只根据检索到的内容回答，并标出处。
4. 自动排课：模型只把一句话翻译成约束，冲突检查和搜索由代码完成。""")
if sections.term_name():
    st.caption(f"开课时间数据：{sections.term_name()}，来自 UMN 公开课程接口（{sections.load().get('fetched_at', '')[:10]} 抓取）。")

st.subheader("评测结果", divider="gray")
st.markdown(md.split("\n", 1)[1] if md.startswith("#") else md)
