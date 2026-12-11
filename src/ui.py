"""页面共用的小工具：配置读取、CSS、外部链接。

为什么单独放这里：多个页面都要用同一套样式和链接规则，放一处改一处。
这里只放和界面有关的东西，业务逻辑还在 src/ 的其他模块里。
"""
from __future__ import annotations

import os
from urllib.parse import quote_plus

import streamlit as st

# 少量 CSS：字体、侧边栏底色、来源卡片。只改外观，不改 Streamlit 的结构。
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=Noto+Sans+SC:wght@400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');
html, body, [class*="st-"], .stMarkdown, button, input, textarea { font-family: Inter, 'Noto Sans SC', system-ui, sans-serif; }
[data-testid="stIconMaterial"], .material-symbols-rounded { font-family: 'Material Symbols Rounded' !important; }
code, .mono { font-family: 'JetBrains Mono', ui-monospace, monospace !important; }
[data-testid="stSidebar"] { background: #F9F9F9; border-right: 1px solid #E5E5E5; }
[data-testid="stHeader"] { background: transparent; }
h1 { font-weight: 500 !important; letter-spacing: -0.01em; }
.block-container { padding-top: 2.5rem; max-width: 860px; }
code { color: #0D0D0D !important; background: #F4F4F4 !important; font-size: 0.85em !important; }
.src-card { display: inline-flex; flex-direction: column; gap: 2px; border: 1px solid #E5E5E5; border-radius: 12px;
            padding: 8px 14px; margin: 0 8px 8px 0; text-decoration: none !important; color: #0D0D0D !important; }
.src-card small { color: #5D5D5D; }
.muted { color: #5D5D5D; font-size: 0.9rem; }
.pill { display: inline-block; font-family: 'JetBrains Mono', monospace; font-size: 0.85rem; border: 1px solid #E5E5E5;
        border-radius: 8px; padding: 2px 8px; margin: 2px 4px 2px 0; }
</style>
"""


def setting(name: str) -> str:
    """配置读取顺序：st.secrets（线上）-> 环境变量 / .env（本地）。"""
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:  # 本地没有 secrets.toml 时 st.secrets 会报错
        pass
    return os.environ.get(name, "")


def apply_style() -> None:
    st.html(CSS)


def source_cards(sources: list[dict]) -> str:
    """来源做成小卡片。链接由代码给出，不经过模型。"""
    cards = []
    for s in sources:
        host = s["url"].split("/")[2] if "://" in s["url"] else ""
        cards.append(f'<a class="src-card" href="{s["url"]}" target="_blank">'
                     f'<span>[{s["n"]}] {s["title"]}</span><small>{host}</small></a>')
    return "".join(cards)


# ---------- 外部链接 ----------
# Rate My Professors 和 Gopher Grades 的数据不抓取、不复制，只给跳转链接，让用户自己去看。
# 原因：RMP 的使用条款不允许抓取；Gopher Grades 的数据没有写明许可。

def rmp_search_url(name: str) -> str:
    return f"https://www.ratemyprofessors.com/search/professors?q={quote_plus(name + ' University of Minnesota')}"


def gophergrades_course_url(code: str) -> str:
    return f"https://umn.lol/class/{code.replace(' ', '')}"


# ---------- 周课表 ----------
_COLORS = ["#E8F0FE", "#FCE8E6", "#E6F4EA", "#FEF7E0", "#F3E8FD", "#E4F7FB"]


def week_calendar(picks: dict[str, list[dict]], start_h: int = 8, end_h: int = 21, lang: str = "zh") -> str:
    """把一个课表画成周一到周五的网格（纯 HTML/CSS，st.html 显示）。"""
    import html as _h
    from src.sections import fmt_time, to_minutes

    px_per_min, top0 = 0.8, start_h * 60
    height = int((end_h - start_h) * 60 * px_per_min)
    days = ["M", "T", "W", "R", "F"]
    from src.sections import DAY_CN, DAY_EN
    names = DAY_CN if lang == "zh" else DAY_EN
    cols = []
    for d in days:
        blocks = []
        for i, (code, secs) in enumerate(picks.items()):
            for s in secs:
                for m in s.get("meetings", []):
                    if d not in (m.get("days") or []) or not m.get("start"):
                        continue
                    t = (to_minutes(m["start"]) - top0) * px_per_min
                    h = (to_minutes(m["end"]) - to_minutes(m["start"])) * px_per_min
                    blocks.append(
                        f"<div style='position:absolute;top:{t:.0f}px;height:{h:.0f}px;left:3px;right:3px;"
                        f"background:{_COLORS[i % len(_COLORS)]};border-radius:8px;padding:4px 6px;font-size:11px;"
                        f"line-height:1.3;overflow:hidden'><b>{_h.escape(code)}</b> {s['component']}<br>"
                        f"{fmt_time(m['start'])}<br>{_h.escape(m.get('location') or '')}</div>")
        cols.append(f"<div><div style='text-align:center;font-size:12px;color:#5D5D5D;padding-bottom:6px'>{names[d]}</div>"
                    f"<div style='position:relative;height:{height}px;border-left:1px solid #EEE'>{''.join(blocks)}</div></div>")
    hours = "".join(f"<div style='position:absolute;top:{(h * 60 - top0) * px_per_min + 22:.0f}px;font-size:10px;color:#8F8F8F'>"
                    f"{(h - 1) % 12 + 1}{'a' if h < 12 else 'p'}</div>" for h in range(start_h, end_h))
    online = [f"{_h.escape(c)} {s['component']}" for c, secs in picks.items() for s in secs
              if not any(m.get("days") and m.get("start") for m in s.get("meetings", []))]
    label = "没有固定时间（线上等）：" if lang == "zh" else "No fixed time (online, etc.): "
    extra = (f"<div style='font-size:12px;color:#5D5D5D;margin-top:8px'>{label}{('、' if lang == 'zh' else ', ').join(online)}</div>"
             if online else "")
    return (f"<div style='font-family:Inter,\"Noto Sans SC\",sans-serif;border:1px solid #E5E5E5;border-radius:16px;padding:12px'>"
            f"<div style='display:grid;grid-template-columns:28px repeat(5,minmax(0,1fr));position:relative'>"
            f"<div style='position:relative'>{hours}</div>{''.join(cols)}</div>{extra}</div>")
