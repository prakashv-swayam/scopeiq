from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from langchain_core.messages import BaseMessage

from investigator.agent import Investigation, count_tokens, investigate, is_project_tool_call, is_tool_result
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


def model_error_message(exc: BaseException | str) -> str:
    text = exc if isinstance(exc, str) else f"{type(exc).__name__}: {exc}"
    return _redact(text)[:300]


def load_request(request_id: str) -> dict[str, Any]:
    path = ROOT / "agent_input" / "change_requests.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    for row in rows:
        if row.get("id") == request_id:
            return row
    raise SystemExit(f"Unknown request id: {request_id}")


def record_tool_event(
    tool_log: list[dict[str, Any]], by_id: dict[str, int], msg: BaseMessage
) -> None:
    for call in is_project_tool_call(msg):
        cid = str(call.get("id") or "")
        tool_log.append(
            {"id": cid, "name": call.get("name"), "args": call.get("args"), "result": None}
        )
        if cid:
            by_id[cid] = len(tool_log) - 1
    if is_tool_result(msg):
        cid = str(getattr(msg, "tool_call_id", "") or "")
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        if cid in by_id:
            tool_log[by_id[cid]]["result"] = content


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


def _payload(
    request_id: str,
    request: str,
    tool_log: list[dict[str, Any]],
    result: Investigation | None,
    seconds: float,
    error: str | None,
) -> dict[str, Any]:
    report = result.report if result else None
    tokens = result.tokens if result else count_tokens([])
    return {
        "id": request_id,
        "request": request,
        "tool_calls": tool_log,
        "report": report.model_dump() if isinstance(report, ImpactReport) else None,
        "tokens": tokens,
        "seconds": seconds,
        "fallback_used": result.fallback_used if result else False,
        "fallback_reason": _redact(result.fallback_reason) if result and result.fallback_reason else None,
        "error": _redact(error) if error else None,
        "model": result.model_name if result else "",
        "model_calls": result.model_calls if result else 0,
        "refused_reports": result.refused_reports if result else 0,
        "model_errors": [_redact(e) for e in (result.model_errors if result else [])],
    }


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
    by_id: dict[str, int] = {}

    def on_message(msg: BaseMessage) -> None:
        print_message(msg)
        record_tool_event(tool_log, by_id, msg)

    started = time.perf_counter()
    result: Investigation | None = None
    try:
        model = get_model()
        result = investigate(model, project_dir, request, on_message=on_message)
    except Exception as exc:
        seconds = round(time.perf_counter() - started, 2)
        err = model_error_message(exc)
        print("Model call failed: " + err, file=sys.stderr)
        save_run(request_id, _payload(request_id, request, tool_log, result, seconds, err))
        return 1
    seconds = round(time.perf_counter() - started, 2)
    error = result.error
    if error:
        print("Could not finish the report: " + model_error_message(error), flush=True)
        print("Saved an empty report and the tool evidence.", flush=True)
    report_data = result.report.model_dump()
    print("\n=== Report ===", flush=True)
    print(json.dumps(report_data, indent=2, ensure_ascii=False), flush=True)
    tokens = result.tokens
    print(f"\nTokens: {tokens['input']} in / {tokens['output']} out", flush=True)
    print(f"Time: {seconds}s", flush=True)
    print(f"Fallback used: {result.fallback_used}", flush=True)
    if result.fallback_reason:
        print(f"Fallback reason: {model_error_message(result.fallback_reason)}", flush=True)
    print(f"Model: {result.model_name or '(unknown)'}", flush=True)
    print(f"Model calls: {result.model_calls}", flush=True)
    print(f"Refused reports: {result.refused_reports}", flush=True)
    print(f"Model errors: {len(result.model_errors)}", flush=True)
    for err in result.model_errors:
        print("  " + model_error_message(err), flush=True)
    out = save_run(request_id, _payload(request_id, request, tool_log, result, seconds, error))
    print(f"Saved {out.as_posix()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
