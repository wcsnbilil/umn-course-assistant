"""LLM 客户端：用 openai 包连任何 OpenAI 兼容接口（线上 Groq，本地 Ollama）。

配置只从环境变量读：LLM_BASE_URL / LLM_API_KEY / LLM_MODEL。key 不写进代码。
免费额度容易遇到 429（限流），等 2 秒重试一次，还不行就把错误抛给上层。
"""
from __future__ import annotations

import os
import time

from openai import OpenAI, RateLimitError

from src.config import load_dotenv

_client: OpenAI | None = None


def settings() -> tuple[str, str, str]:
    load_dotenv()
    return (
        os.environ.get("LLM_BASE_URL", "http://localhost:11434/v1"),
        os.environ.get("LLM_API_KEY", "ollama"),
        os.environ.get("LLM_MODEL", "qwen2.5:7b"),
    )


def client() -> OpenAI:
    global _client
    if _client is None:
        base_url, api_key, _ = settings()
        _client = OpenAI(base_url=base_url, api_key=api_key, timeout=120)
    return _client


def chat(messages: list[dict], temperature: float = 0.0) -> str:
    model = settings()[2]
    for attempt in range(2):
        try:
            resp = client().chat.completions.create(model=model, messages=messages, temperature=temperature)
            return resp.choices[0].message.content or ""
        except RateLimitError:
            if attempt == 1:
                raise
            time.sleep(2)
    return ""
