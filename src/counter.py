"""匿名使用计数：只记每天的提问次数。

隐私：不存问题原文、IP、cookie 或任何个人信息。key 只有日期，例如 q:2026-12-09。
配了 COUNTER_REST_URL / COUNTER_REST_TOKEN（Upstash Redis REST）就调 INCR，
否则记到本地 SQLite（data/counter.db，不提交）。计数失败不影响回答。
"""
from __future__ import annotations

import sqlite3
from datetime import date

import requests

from src.config import DATA


def day_key(d: date | None = None) -> str:
    return f"q:{(d or date.today()).isoformat()}"


def incr(rest_url: str = "", rest_token: str = "", db_path=DATA / "counter.db") -> int | None:
    key = day_key()
    try:
        if rest_url and rest_token:
            resp = requests.post(f"{rest_url.rstrip('/')}/incr/{key}",
                                 headers={"Authorization": f"Bearer {rest_token}"}, timeout=5)
            resp.raise_for_status()
            return int(resp.json()["result"])
        db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(db_path)
        con.execute("CREATE TABLE IF NOT EXISTS counts (key TEXT PRIMARY KEY, n INTEGER NOT NULL)")
        con.execute("INSERT INTO counts VALUES (?, 1) ON CONFLICT(key) DO UPDATE SET n = n + 1", (key,))
        n = con.execute("SELECT n FROM counts WHERE key = ?", (key,)).fetchone()[0]
        con.commit()
        con.close()
        return n
    except Exception:
        return None
