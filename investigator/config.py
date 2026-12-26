from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

_ROOT = Path(__file__).resolve().parent.parent


def load_settings() -> None:
    load_dotenv(_ROOT / ".env")


def _csv(raw: str) -> list[str]:
    return [part.strip() for part in raw.split(",") if part.strip()]


def provider_extra_body(
    base_url: str,
    ignore_csv: str = "",
    only_csv: str = "",
) -> dict[str, Any] | None:
    if "openrouter.ai" not in base_url.lower():
        return None
    provider: dict[str, Any] = {}
    ignore = _csv(ignore_csv)
    only = _csv(only_csv)
    if ignore:
        provider["ignore"] = ignore
    if only:
        provider["only"] = only
    if not provider:
        return None
    return {"provider": provider}


def apply_temperature(kwargs: dict[str, Any], raw: str) -> dict[str, Any]:
    raw = (raw or "").strip()
    if raw:
        kwargs["temperature"] = float(raw)
    return kwargs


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
        "timeout": 60,
        "max_retries": 0,
    }
    apply_temperature(kwargs, os.environ.get("LLM_TEMPERATURE", ""))
    extra = provider_extra_body(
        url,
        os.environ.get("LLM_PROVIDER_IGNORE", ""),
        os.environ.get("LLM_PROVIDER_ONLY", ""),
    )
    if extra:
        kwargs["extra_body"] = extra
    return ChatOpenAI(**kwargs)
