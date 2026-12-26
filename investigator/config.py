from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

_ROOT = Path(__file__).resolve().parent.parent


def load_settings() -> None:
    load_dotenv(_ROOT / ".env")


def provider_extra_body(base_url: str, ignore_csv: str) -> dict[str, Any] | None:
    names = [part.strip() for part in ignore_csv.split(",") if part.strip()]
    if not names or "openrouter.ai" not in base_url.lower():
        return None
    return {"provider": {"ignore": names}}


def get_model() -> ChatOpenAI:
    load_settings()
    url = os.environ.get("LLM_BASE_URL", "").strip()
    key = os.environ.get("LLM_API_KEY", "").strip()
    name = os.environ.get("LLM_MODEL", "").strip()
    if not url or not key or not name:
        raise RuntimeError("Missing LLM_BASE_URL, LLM_API_KEY or LLM_MODEL in .env")
    kwargs: dict[str, Any] = {
        "base_url": url,
        "api_key": key,
        "model": name,
        "temperature": 0,
        "timeout": 60,
        "max_retries": 2,
    }
    extra = provider_extra_body(url, os.environ.get("LLM_PROVIDER_IGNORE", ""))
    if extra:
        kwargs["extra_body"] = extra
    return ChatOpenAI(**kwargs)
