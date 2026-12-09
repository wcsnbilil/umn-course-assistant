"""LLM 客户端：用 openai 包连任何 OpenAI 兼容接口（线上 Groq，本地 Ollama）。

配置只从环境变量读：LLM_BASE_URL / LLM_API_KEY / LLM_MODEL。key 不写进代码。
免费额度容易遇到 429（限流）。按服务器给的 retry-after 等待后重试，最多 6 次，还不行就把错误抛给上层。
USAGE 累计 token 用量，评测时用来估算额度。
"""
from __future__ import annotations

import os
import time

from openai import OpenAI, RateLimitError

from src.config import load_dotenv

_client: OpenAI | None = None
USAGE = {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
MAX_RETRIES = 6
MAX_WAIT = 60.0  # 每次重试最多等几秒。页面上调小，免得用户干等。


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


def _retry_after(err: RateLimitError, attempt: int) -> float:
    try:
        return min(MAX_WAIT, float(err.response.headers.get("retry-after")) + 0.5)
    except (AttributeError, TypeError, ValueError):
        return min(MAX_WAIT, 2.0 * 2 ** attempt)


def chat(messages: list[dict], temperature: float = 0.0) -> str:
    model = settings()[2]
    for attempt in range(MAX_RETRIES):
        try:
            resp = client().chat.completions.create(model=model, messages=messages, temperature=temperature)
            if resp.usage:
                USAGE["calls"] += 1
                USAGE["prompt_tokens"] += resp.usage.prompt_tokens or 0
                USAGE["completion_tokens"] += resp.usage.completion_tokens or 0
            return resp.choices[0].message.content or ""
        except RateLimitError as err:
            if attempt == MAX_RETRIES - 1:
                raise
            time.sleep(_retry_after(err, attempt))
    return ""
