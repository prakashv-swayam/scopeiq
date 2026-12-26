from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from langchain_core.messages import BaseMessage

from investigator.agent import investigate, is_project_tool_call, is_tool_result
from investigator.config import get_model, load_settings
from investigator.schemas import ImpactReport

ROOT = Path(__file__).resolve().parent.parent


def _redact(text: str) -> str:
    load_settings()
    import os

    key = os.environ.get("LLM_API_KEY", "").strip()
    if key:
        text = text.replace(key, "***")
    return text


def model_error_message(exc: BaseException) -> str:
    return _redact(f"{type(exc).__name__}: {exc}")[:300]


def load_request(request_id: str) -> dict[str, Any]:
    path = ROOT / "agent_input" / "change_requests.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    for row in rows:
        if row.get("id") == request_id:
            return row
    raise SystemExit(f"Unknown request id: {request_id}")


def count_tokens(messages: list[BaseMessage]) -> dict[str, int]:
    inn = out = 0
    for msg in messages:
        usage = getattr(msg, "usage_metadata", None) or {}
        inn += int(usage.get("input_tokens") or 0)
        out += int(usage.get("output_tokens") or 0)
        if usage:
            continue
        meta = getattr(msg, "response_metadata", None) or {}
        tu = meta.get("token_usage") or meta.get("usage") or {}
        inn += int(tu.get("prompt_tokens") or tu.get("input_tokens") or 0)
        out += int(tu.get("completion_tokens") or tu.get("output_tokens") or 0)
    return {"input": inn, "output": out, "total": inn + out}


def print_message(msg: BaseMessage) -> None:
    for call in is_project_tool_call(msg):
        print(f"tool {call.get('name')} {call.get('args')}", flush=True)
    if is_tool_result(msg):
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        preview = content if len(content) <= 500 else content[:500] + "..."
        print(f"  -> {preview}", flush=True)


def save_run(request_id: str, payload: dict[str, Any]) -> Path:
    runs = ROOT / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    path = runs / f"{request_id}.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if not args:
        print("Usage: python -m investigator.run_one <request_id>", file=sys.stderr)
        return 2
    request_id = args[0]
    row = load_request(request_id)
    project_dir = ROOT / "snapshots" / request_id
    if not project_dir.is_dir():
        print(f"Snapshot not found: {project_dir}", file=sys.stderr)
        return 1
    request = row["request"]
    print(f"Request {request_id}: {request}", flush=True)
    tool_log: list[dict[str, Any]] = []

    def on_message(msg: BaseMessage) -> None:
        print_message(msg)
        for call in is_project_tool_call(msg):
            tool_log.append({"name": call.get("name"), "args": call.get("args"), "result": None})
        if is_tool_result(msg) and tool_log and tool_log[-1]["result"] is None:
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            tool_log[-1]["result"] = content

    started = time.perf_counter()
    try:
        model = get_model()
        report, messages = investigate(model, project_dir, request, on_message=on_message)
    except Exception as exc:
        print("Model call failed: " + model_error_message(exc), file=sys.stderr)
        save_run(
            request_id,
            {
                "id": request_id,
                "request": request,
                "tool_calls": tool_log,
                "report": None,
                "tokens": {"input": 0, "output": 0, "total": 0},
                "seconds": round(time.perf_counter() - started, 2),
                "error": model_error_message(exc),
            },
        )
        return 1
    seconds = round(time.perf_counter() - started, 2)
    tokens = count_tokens(messages)
    report_data = report.model_dump() if isinstance(report, ImpactReport) else None
    print("\n=== Report ===", flush=True)
    print(json.dumps(report_data, indent=2, ensure_ascii=False), flush=True)
    print(f"\nTokens: {tokens['input']} in / {tokens['output']} out", flush=True)
    print(f"Time: {seconds}s", flush=True)
    out = save_run(
        request_id,
        {
            "id": request_id,
            "request": request,
            "tool_calls": tool_log,
            "report": report_data,
            "tokens": tokens,
            "seconds": seconds,
            "error": None,
        },
    )
    print(f"Saved {out.as_posix()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
