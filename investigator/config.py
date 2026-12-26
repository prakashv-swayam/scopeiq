from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

_ROOT = Path(__file__).resolve().parent.parent


def load_settings() -> None:
    load_dotenv(_ROOT / ".env")


def get_model() -> ChatOpenAI:
    load_settings()
    url = os.environ.get("LLM_BASE_URL", "").strip()
    key = os.environ.get("LLM_API_KEY", "").strip()
    name = os.environ.get("LLM_MODEL", "").strip()
    if not url or not key or not name:
        raise RuntimeError("Missing LLM_BASE_URL, LLM_API_KEY or LLM_MODEL in .env")
    return ChatOpenAI(
        base_url=url,
        api_key=key,
        model=name,
        temperature=0,
        timeout=60,
        max_retries=2,
    )
