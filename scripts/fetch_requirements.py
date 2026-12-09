"""抓取 CS 专业要求页面，存成纯文本。

为什么只抓这几页：它们是 CS&E 系官方的要求说明，公开、不用登录。
cse.umn.edu 的 robots.txt 只禁止带 "?" 的链接和后台路径，这几页允许。
"""
import json
import sys
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.config import RAW, REQUEST_DELAY_SEC, USER_AGENT  # noqa: E402

PAGES = {
    "cs_ba_bs": "https://cse.umn.edu/cs/ba-bs",
    "cs_bs_technical_electives": "https://cse.umn.edu/cs/computer-science-bs-technical-electives-0",
    "cs_upper_division_math": "https://cse.umn.edu/cs/upper-division-math",
    "cs_bs_specializations": "https://cse.umn.edu/cs/computer-science-bs-specializations",
}


def page_text(html: str) -> tuple[str, str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "header", "footer", "noscript"]):
        tag.decompose()
    title = soup.title.get_text(strip=True) if soup.title else ""
    main = soup.find("main") or soup.body or soup
    lines = [ln.strip() for ln in main.get_text("\n").splitlines()]
    return title, "\n".join(ln for ln in lines if ln)


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="忽略缓存重新抓")
    args = ap.parse_args()
    out_dir = RAW / "pages"
    out_dir.mkdir(parents=True, exist_ok=True)
    for i, (name, url) in enumerate(PAGES.items()):
        path = out_dir / f"{name}.json"
        if path.exists() and not args.force:
            print(f"[skip] {name}")
            continue
        if i > 0:
            time.sleep(REQUEST_DELAY_SEC)
        try:
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
            resp.raise_for_status()
        except Exception as e:
            print(f"[fail] {name}: {e}")
            continue
        title, text = page_text(resp.text)
        path.write_text(
            # 也存 HTML：检索按 HTML 的标题/段落切小节（见 src/pages.py）。
            json.dumps({"url": url, "title": title, "text": text, "html": resp.text}, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        print(f"[ok]   {name}: {len(text)} 字符")


if __name__ == "__main__":
    main()
