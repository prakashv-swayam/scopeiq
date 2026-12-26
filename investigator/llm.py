from __future__ import annotations

import time
from typing import Any

from investigator.agent import (
    TRANSIENT_WAITS,
    is_transient_error,
    short_error,
    usage_from_message,
)


class RunMeter:
    def __init__(self) -> None:
        self.input_tokens = 0
        self.output_tokens = 0
        self.model_calls = 0

    def add_usage(self, raw: Any) -> None:
        self.model_calls += 1
        if raw is None:
            return
        inn, out = usage_from_message(raw)
        self.input_tokens += inn
        self.output_tokens += out

    def add_investigation(self, tokens: dict[str, int], model_calls: int) -> None:
        self.input_tokens += int(tokens.get("input") or 0)
        self.output_tokens += int(tokens.get("output") or 0)
        self.model_calls += int(model_calls or 0)

    def as_dict(self) -> dict[str, int]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "model_calls": self.model_calls,
        }


def invoke_structured(
    model: Any,
    schema: Any,
    messages: list[dict[str, str]],
    meter: RunMeter | None = None,
) -> Any:
    """One structured call with the same transient retries as Stage 1, then one extra try."""
    try:
        structured = model.with_structured_output(schema, method="function_calling", include_raw=True)
    except TypeError:
        structured = model.with_structured_output(schema, method="function_calling")
    last: BaseException | None = None
    waits_used = 0
    attempts = 0
    while attempts < 2 + len(TRANSIENT_WAITS):
        attempts += 1
        try:
            result = structured.invoke(messages)
            raw = None
            parsed = result
            if isinstance(result, dict) and "parsed" in result:
                raw = result.get("raw")
                parsed = result.get("parsed")
                if result.get("parsing_error") and parsed is None:
                    raise RuntimeError(str(result.get("parsing_error")))
            if meter is not None:
                meter.add_usage(raw)
            return parsed
        except Exception as exc:
            last = exc
            if is_transient_error(exc) and waits_used < len(TRANSIENT_WAITS):
                time.sleep(TRANSIENT_WAITS[waits_used])
                waits_used += 1
                continue
            if attempts < 2:
                continue
            break
    raise RuntimeError(short_error(last) if last else "structured call failed")
