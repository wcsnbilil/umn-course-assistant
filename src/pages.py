"""把专业要求页的 HTML 切成"小节"，给检索用。

为什么不直接用整页纯文本：第一版用 get_text 按行取文字，行内链接会把一句话切成好几行
（"The B.S. requires an / upper division math oriented requirement / ."），
页面底部的导航链接也混进来。评测里这类块经常让模型答不上来。

做法：按块级元素（标题、段落、列表项）取文字，一个块就是完整的一句或一段；
按标题分小节；遇到 "Questions?" 就停（后面是联系方式和导航）。
"""
from __future__ import annotations

from bs4 import BeautifulSoup

BLOCK_TAGS = ["h1", "h2", "h3", "h4", "h5", "p", "li"]
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5"}
STOP_HEADINGS = ("questions?", "more about")


def page_sections(html: str) -> list[tuple[str, list[str]]]:
    """返回 [(小节标题, [块文字, ...])]。"""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
        tag.decompose()
    main = soup.find("main") or soup.body or soup
    sections: list[tuple[str, list[str]]] = [("", [])]
    # 记住各级标题，小节名带上上级标题：
    # "Fundamental technical elective courses" 单看不知道属于哪个方向，要写成 "Robotics > Fundamental ..."
    stack: dict[int, str] = {}
    for el in main.find_all(BLOCK_TAGS):
        # 列表项里套了段落或子列表时，只取它自己的文字，里面的块会单独被取到，避免重复。
        # （例如 "CSCI 5525 - 3 cr" 下面还套着一条说明）
        if el.name == "li" and el.find(["p", "ul", "ol"]):
            own = [c.get_text(" ", strip=True) if hasattr(c, "get_text") else str(c)
                   for c in el.contents if getattr(c, "name", None) not in ("p", "ul", "ol")]
            text = " ".join(" ".join(own).split())
        else:
            text = " ".join(el.get_text(" ", strip=True).split())
        if not text:
            continue
        if el.name in HEADING_TAGS:
            if text.lower().startswith(STOP_HEADINGS):
                break
            level = int(el.name[1])
            stack = {lv: t for lv, t in stack.items() if lv < level}
            stack[level] = text.lstrip("+ ").strip()
            # 最外层（一般是 h1 页面标题）不重复写，块开头已经有页面标题
            names = [stack[lv] for lv in sorted(stack) if lv > 1 or len(stack) == 1]
            sections.append((" > ".join(names), []))
        else:
            sections[-1][1].append(text)
    return [(h, blocks) for h, blocks in sections if blocks]


def section_chunks(title: str, html: str, size: int = 800, overlap: int = 100) -> list[str]:
    """每个小节切成不超过约 size 字符的块，块开头加 "页面标题 > 小节标题"。

    块之间按整块重叠约 overlap 字符，保证不切断句子。
    """
    chunks: list[str] = []
    for heading, blocks in page_sections(html):
        header = f"{title} > {heading}" if heading else title
        cur: list[str] = []
        for b in blocks:
            if cur and sum(len(x) + 1 for x in cur) + len(b) > size:
                chunks.append(header + "\n" + "\n".join(cur))
                tail: list[str] = []
                for prev in reversed(cur):
                    if sum(len(x) + 1 for x in tail) + len(prev) > overlap:
                        break
                    tail.insert(0, prev)
                cur = tail
            cur.append(b)
        if cur:
            chunks.append(header + "\n" + "\n".join(cur))
    return chunks
