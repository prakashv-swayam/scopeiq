from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from investigator.config import get_model, load_settings
from investigator.graph import build_graph
from investigator.llm import RunMeter
from investigator.run_one import load_request, model_error_message

ROOT = Path(__file__).resolve().parent.parent
CHECKPOINT_DB = ROOT / "runs" / "graph.sqlite"


def _redact_obj(value: Any) -> Any:
    load_settings()
    import os

    key = os.environ.get("LLM_API_KEY", "").strip()
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    text = json.dumps(value, ensure_ascii=False, default=str)
    if key:
        text = text.replace(key, "***")
    if token:
        text = text.replace(token, "***")
    return json.loads(text)


def save_graph_run(request_id: str, payload: dict[str, Any]) -> Path:
    runs = ROOT / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    path = runs / f"{request_id}-graph.json"
    path.write_text(json.dumps(_redact_obj(payload), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def load_graph_run(request_id: str) -> dict[str, Any] | None:
    path = ROOT / "runs" / f"{request_id}-graph.json"
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def make_run_id(request_id: str, when: datetime | None = None) -> str:
    stamp = (when or datetime.now()).strftime("%Y%m%d-%H%M%S")
    return f"{request_id}-{stamp}"


def latest_paused_thread(request_id: str) -> str | None:
    saved = load_graph_run(request_id)
    if not saved or saved.get("status") != "paused":
        return None
    state = saved.get("state") or {}
    return str(saved.get("thread_id") or state.get("run_id") or request_id)


def interrupt_value(result: dict[str, Any]) -> dict[str, Any] | None:
    items = result.get("__interrupt__") or []
    if not items:
        return None
    first = items[0]
    value = getattr(first, "value", first)
    return value if isinstance(value, dict) else {"value": value}


def public_state(result: dict[str, Any]) -> dict[str, Any]:
    skip = {"__interrupt__"}
    out: dict[str, Any] = {}
    for key, value in result.items():
        if key in skip:
            continue
        out[key] = value
    return out


def print_pause(info: dict[str, Any]) -> None:
    kind = info.get("kind")
    if kind == "clarify":
        print("Paused for clarification:", flush=True)
        print(info.get("question") or "", flush=True)
        return
    if kind == "approve":
        if info.get("pause_reason"):
            print("Paused for a human after a failed step:", flush=True)
            print(info.get("pause_reason"), flush=True)
        print("Paused for approval. Draft:", flush=True)
        print(json.dumps(info.get("draft") or {}, indent=2, ensure_ascii=False), flush=True)
        return
    print("Paused:", flush=True)
    print(json.dumps(info, indent=2, ensure_ascii=False), flush=True)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m investigator.run_graph")
    parser.add_argument("request_id")
    parser.add_argument("--resume", choices=["approve", "reject", "answer", "edit"])
    parser.add_argument("--reason", default="")
    parser.add_argument("--text", default="")
    parser.add_argument("--use-memory", default="true")
    return parser.parse_args(argv)


def resume_payload(args: argparse.Namespace) -> dict[str, str]:
    if args.resume == "approve":
        return {"action": "approve", "reason": args.reason, "text": args.text}
    if args.resume == "reject":
        return {"action": "reject", "reason": args.reason, "text": args.text}
    if args.resume == "edit":
        return {"action": "edit", "reason": args.reason, "text": args.text}
    return {"action": "answer", "text": args.text, "reason": args.reason}


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    request_id = args.request_id
    row = load_request(request_id)
    project_dir = ROOT / "snapshots" / request_id
    if not project_dir.is_dir():
        print(f"Snapshot not found: {project_dir}", file=sys.stderr)
        return 1
    CHECKPOINT_DB.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    conn = sqlite3.connect(CHECKPOINT_DB, check_same_thread=False)
    thread_id = request_id
    run_id = request_id
    try:
        meter = RunMeter()
        graph = build_graph(get_model(), SqliteSaver(conn), meter=meter)
        if args.resume:
            thread_id = latest_paused_thread(request_id) or ""
            if not thread_id:
                print("No paused run to resume.", file=sys.stderr)
                conn.close()
                return 1
            saved = load_graph_run(request_id) or {}
            run_id = str((saved.get("state") or {}).get("run_id") or thread_id)
            config = {"configurable": {"thread_id": thread_id}}
            result = graph.invoke(Command(resume=resume_payload(args)), config)
        else:
            run_id = make_run_id(request_id)
            thread_id = run_id
            config = {"configurable": {"thread_id": thread_id}}
            print(f"Request {request_id}: {row['request']}", flush=True)
            print(f"Run ID: {run_id}", flush=True)
            result = graph.invoke(
                {
                    "request_id": request_id,
                    "run_id": run_id,
                    "request": row["request"],
                    "project_dir": str(project_dir),
                    "use_memory": args.use_memory,
                    "memory_db": str(ROOT / "runs" / "memory.sqlite"),
                    "clarify_count": "0",
                    "critic_loops": "0",
                    "trail": [],
                    "tool_log": [],
                    "impacts": [],
                    "opened_files": [],
                },
                config,
            )
    except Exception as exc:
        print("Run failed: " + model_error_message(exc), file=sys.stderr)
        conn.close()
        return 1
    seconds = round(time.perf_counter() - started, 2)
    paused = interrupt_value(result)
    state = public_state(result)
    payload = {
        "id": request_id,
        "run_id": state.get("run_id") or run_id,
        "thread_id": thread_id,
        "status": "paused" if paused else "finished",
        "pause": paused,
        "state": state,
        "seconds": seconds,
        "tool_calls": len(state.get("tool_log") or []),
        "input_tokens": meter.input_tokens,
        "output_tokens": meter.output_tokens,
        "model_calls": meter.model_calls,
    }
    out = save_graph_run(request_id, payload)
    conn.close()
    if paused:
        print_pause(paused)
        print(f"Saved {out.as_posix()}", flush=True)
        print(f"Time: {seconds}s", flush=True)
        return 0
    if state.get("answer"):
        print("\n=== Answer ===", flush=True)
        print(state.get("answer"), flush=True)
    if state.get("draft"):
        print("\n=== Draft ===", flush=True)
        print(json.dumps(state.get("draft"), indent=2, ensure_ascii=False), flush=True)
    if state.get("issue"):
        print("\n=== Issue ===", flush=True)
        print(json.dumps(state.get("issue"), indent=2, ensure_ascii=False), flush=True)
    print(f"Saved {out.as_posix()}", flush=True)
    print(f"Time: {seconds}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
