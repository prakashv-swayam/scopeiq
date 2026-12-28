from __future__ import annotations

import html
import json
import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterator

from langchain.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from investigator.checks import squeeze
from investigator.graph import build_graph
from investigator.llm import RunMeter
from investigator.memory import lookup_decisions
from investigator.run_graph import make_run_id
from investigator.run_one import model_error_message
from investigator.scope import count_application_files, load_contract
from investigator.tools import make_tools as original_make_tools

ROOT = Path(__file__).resolve().parent
REQUESTS_PATH = ROOT / "agent_input" / "change_requests.json"
SNAPSHOTS = ROOT / "snapshots"
CONTRACT_PATH = ROOT / "contract" / "support_agreement.md"
RESULTS_PATH = ROOT / "docs" / "results" / "stage3_summary.json"
HOW_SVG_PATH = ROOT / "docs" / "how_it_works.svg"
FIXED_TITLES = {
    "P1": "Limit very long schedules",
    "P2": "Show the downtime in Telegram messages",
    "P3": "Move the time zone setting",
    "S1": "Confusing alerts for the night team",
    "S2": "How long is the history kept?",
}

VERDICT_WORDS = {
    "in_scope": "Covered",
    "new_work": "New work",
    "defect": "Defect",
    "needs_clarification": "Needs an answer",
    "question": "Question answered",
}
PROJECT_TOOLS = {"search_code", "read_file", "list_files", "search_docs", "past_decisions"}
INTERNAL_TOOLS = {
    "ImpactReport",
    "TriageResult",
    "CriticReview",
    "ScopeResult",
    "DraftResult",
    "SearchPhrases",
    "AnswerResult",
}
AREA_REMINDERS = {
    "api",
    "tests",
    "templates",
    "docs",
    "screens",
    "browser code",
    "web form",
    "other callers",
    "emails",
    "background commands",
}
RUN_ID_RE = re.compile(r"^[A-Za-z0-9]+-\d{8}-\d{6}$")
DECISION_LINE = re.compile(
    r"^(?P<created>.+?): (?P<request>.*) \| files=(?P<files>.*) \| verdict=(?P<verdict>.*) \| "
    r"human=(?P<human>.*) \| reason=(?P<reason>.*)$"
)

IssueFn = Callable[[str, str, str], dict[str, str]]
EventFn = Callable[[dict[str, str]], None]


class ListingModel:
    """Used only to reopen saved runs. It must never be asked to think."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> ListingModel:
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        raise RuntimeError("Saved runs can be opened without calling the model.")


def graph_db_path() -> Path:
    return Path(os.environ.get("CII_GRAPH_DB") or (ROOT / "runs" / "graph.sqlite"))


def memory_db_path() -> Path:
    return Path(os.environ.get("CII_MEMORY_DB") or (ROOT / "runs" / "memory.sqlite"))


def runs_dir() -> Path:
    return Path(os.environ.get("CII_RUNS_DIR") or (ROOT / "runs"))


def escape_html(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def load_sample_requests() -> list[dict[str, str]]:
    rows = json.loads(REQUESTS_PATH.read_text(encoding="utf-8"))
    return [{"id": str(row.get("id") or ""), "request": str(row.get("request") or "")} for row in rows]


def snapshot_ids() -> list[str]:
    if not SNAPSHOTS.is_dir():
        return []
    return sorted(path.name for path in SNAPSHOTS.iterdir() if path.is_dir())


def snapshot_dir(snapshot_id: str) -> Path:
    return SNAPSHOTS / snapshot_id


def redact(text: str) -> str:
    cleaned = text or ""
    try:
        from investigator.config import load_settings

        load_settings()
    except Exception:
        return cleaned
    for name in ("LLM_API_KEY", "GITHUB_TOKEN"):
        secret = os.environ.get(name, "").strip()
        if secret:
            cleaned = cleaned.replace(secret, "***")
    return cleaned


def friendly_error(exc: BaseException | str) -> str:
    detail = redact(model_error_message(exc))
    return f"Something went wrong. Please try again. ({detail})"


def verdict_words(verdict: str) -> str:
    return VERDICT_WORDS.get(verdict, verdict or "No verdict yet")


def _cut_words(text: str, limit: int = 48) -> str:
    words = text.split()
    kept: list[str] = []
    for word in words:
        trial = " ".join(kept + [word])
        if kept and len(trial) > limit:
            break
        kept.append(word)
    cut = " ".join(kept) if kept else text[:limit]
    if cut != text:
        return cut.rstrip(" .,;:") + "..."
    return cut


def short_title(request: str, request_id: str = "") -> str:
    rid = (request_id or "").strip()
    if rid in FIXED_TITLES:
        return FIXED_TITLES[rid]
    try:
        titles = (load_results_summary().get("per_request_files_found") or {})
        block = titles.get(rid) or {}
        if block.get("title"):
            return str(block["title"])
    except Exception:
        pass
    text = " ".join((request or "").split())
    if not text:
        return "Untitled request"
    return _cut_words(text)


def looks_like_run_id(value: str) -> bool:
    return bool(RUN_ID_RE.match((value or "").strip()))


def clause_texts(numbers: list[str]) -> list[tuple[str, str]]:
    text = CONTRACT_PATH.read_text(encoding="utf-8")
    found: list[tuple[str, str]] = []
    for number in numbers:
        needle = f"**{number}"
        for line in text.splitlines():
            if needle in line:
                cleaned = line.strip().lstrip("- ").strip()
                cleaned = cleaned.replace("**", "")
                found.append((number, cleaned))
                break
        else:
            found.append((number, f"Clause {number} was cited, but its text was not found."))
    return found


def assumption_texts(numbers: list[str]) -> list[tuple[str, str]]:
    text = CONTRACT_PATH.read_text(encoding="utf-8")
    found: list[tuple[str, str]] = []
    for number in numbers:
        needle = f"**{number}**"
        for line in text.splitlines():
            if needle in line:
                found.append((number, line.strip().lstrip("- ").replace("**", "").strip()))
                break
        else:
            found.append((number, f"Assumption {number} was cited, but its text was not found."))
    return found


def quote_found(project_dir: str | Path, rel: str, quote: str) -> bool:
    path = Path(project_dir) / rel
    if not path.is_file() or not quote:
        return False
    try:
        body = path.read_text(encoding="utf-8")
    except Exception:
        return False
    return squeeze(quote) in squeeze(body)


def split_open_questions(items: list[str]) -> tuple[list[str], list[str]]:
    questions: list[str] = []
    reminders: list[str] = []
    for raw in items:
        text = str(raw or "").strip()
        if not text:
            continue
        key = text.lower().strip(" .")
        if key in AREA_REMINDERS or (len(text.split()) <= 3 and key in AREA_REMINDERS):
            reminders.append(text)
        elif len(text.split()) <= 3 and text[:1].isupper() and "." not in text:
            reminders.append(text)
        else:
            questions.append(text)
    return questions, reminders


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(db_path, check_same_thread=False)


def _thread_ids(db_path: Path) -> list[str]:
    if not db_path.is_file():
        return []
    conn = sqlite3.connect(db_path)
    try:
        rows = conn.execute("SELECT DISTINCT thread_id FROM checkpoints").fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    return [str(row[0]) for row in rows if row and row[0]]


def _pause_from_snapshot(snapshot: Any) -> dict[str, Any] | None:
    interrupts = getattr(snapshot, "interrupts", None) or ()
    if interrupts:
        value = getattr(interrupts[0], "value", interrupts[0])
        return value if isinstance(value, dict) else {"value": value}
    for task in getattr(snapshot, "tasks", None) or []:
        task_interrupts = getattr(task, "interrupts", None) or ()
        if task_interrupts:
            value = getattr(task_interrupts[0], "value", task_interrupts[0])
            return value if isinstance(value, dict) else {"value": value}
    return None


def _json_meta(thread_id: str, request_id: str) -> dict[str, Any]:
    folder = runs_dir()
    for name in (f"{thread_id}-graph.json", f"{request_id}-graph.json"):
        path = folder / name
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                return {}
    return {}


def run_when(row: dict[str, Any]) -> str:
    run_id = str(row.get("run_id") or "")
    match = re.search(r"(\d{8})-(\d{6})$", run_id)
    if match:
        try:
            stamp = datetime.strptime(match.group(1) + match.group(2), "%Y%m%d%H%M%S")
            return stamp.strftime("%d %b %Y, %H:%M")
        except ValueError:
            pass
    trail = ((row.get("state") or {}).get("trail") or [])
    if trail and isinstance(trail[0], dict) and trail[0].get("time"):
        raw = str(trail[0]["time"])
        try:
            stamp = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return stamp.strftime("%d %b %Y, %H:%M")
        except ValueError:
            return raw[:16]
    return ""


def status_label(row: dict[str, Any]) -> str:
    pause = row.get("pause") or {}
    state = row.get("state") or {}
    decision = str((state.get("decision") or {}).get("action") or "")
    if pause.get("kind") == "clarify":
        return "Waiting for your answer"
    if pause.get("kind") == "approve":
        return "Waiting for approval"
    if decision == "reject":
        return "Rejected"
    if decision in {"approve", "edit"}:
        return "Approved"
    if state.get("answer"):
        return "Answered"
    if row.get("status") == "paused":
        return "Waiting for approval"
    return "Finished"


def load_run(thread_id: str) -> dict[str, Any] | None:
    db_path = graph_db_path()
    if not db_path.is_file():
        return None
    conn = _connect(db_path)
    try:
        graph = build_graph(ListingModel(), SqliteSaver(conn))
        snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
        values = dict(snapshot.values or {})
        if not values:
            return None
        pause = _pause_from_snapshot(snapshot)
        request_id = str(values.get("request_id") or "")
        meta = _json_meta(thread_id, request_id)
        tokens = values.get("tokens") or {}
        request = str(values.get("request") or "")
        row = {
            "thread_id": thread_id,
            "request_id": request_id,
            "run_id": str(values.get("run_id") or thread_id),
            "request": request,
            "title": short_title(request, request_id),
            "status": "paused" if pause else "finished",
            "pause": pause,
            "state": values,
            "seconds": meta.get("seconds"),
            "tool_calls": len(values.get("tool_log") or []),
            "input_tokens": meta.get("input_tokens") or tokens.get("input_tokens") or tokens.get("input") or 0,
            "output_tokens": meta.get("output_tokens") or tokens.get("output_tokens") or tokens.get("output") or 0,
        }
        row["status_label"] = status_label(row)
        row["when"] = run_when(row)
        return row
    finally:
        conn.close()


def list_saved_runs() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for thread_id in _thread_ids(graph_db_path()):
        try:
            row = load_run(thread_id)
        except Exception:
            continue
        if row:
            found.append(row)
    found.sort(key=lambda row: str(row.get("run_id") or row.get("thread_id") or ""), reverse=True)
    return found


def waiting_runs() -> list[dict[str, Any]]:
    return [row for row in list_saved_runs() if row.get("status") == "paused"]


def past_runs() -> list[dict[str, Any]]:
    return [row for row in list_saved_runs() if row.get("status") != "paused"]


def newest_and_older(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    newest: list[dict[str, Any]] = []
    older: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        key = str(row.get("request_id") or row.get("request") or row.get("thread_id"))
        if key in seen:
            older.append(row)
        else:
            seen.add(key)
            newest.append(row)
    return newest, older


def parse_decision_hits(raw: str) -> list[dict[str, str]]:
    hits: list[dict[str, str]] = []
    text = (raw or "").strip()
    if not text or text.lower() in {
        "no past decisions.",
        "no matching past decisions.",
        "memory is switched off.",
    }:
        return hits
    if text.lower().startswith("no ") or text.lower().startswith("could not"):
        return hits
    for line in text.splitlines():
        match = DECISION_LINE.match(line.strip())
        if not match:
            continue
        hits.append({key: match.group(key) for key in ("created", "request", "files", "verdict", "human", "reason")})
    return hits


def similar_past_decisions(request: str, current: dict[str, Any] | None = None) -> list[dict[str, str]]:
    raw = lookup_decisions(request, memory_db_path(), use_memory=True)
    hits = parse_decision_hits(raw)
    if not current:
        return hits
    state = current.get("state") or {}
    decision = state.get("decision") or {}
    action = str(decision.get("action") or "")
    reason = str(decision.get("reason") or "")
    current_request = str(current.get("request") or state.get("request") or "")
    if not action:
        return hits
    kept: list[dict[str, str]] = []
    skipped = False
    for hit in hits:
        same = (
            hit.get("request") == current_request
            and hit.get("human") == action
            and hit.get("reason") == reason
        )
        if same and not skipped:
            skipped = True
            continue
        kept.append(hit)
    return kept


def _plain_tool_call(name: str, args: dict[str, Any]) -> str | None:
    if name == "search_code":
        text = str(args.get("text") or "").strip()
        return f"Searched the code for: {text}" if text else None
    if name == "read_file":
        path = str(args.get("path") or "").strip()
        return f"Opened {path}" if path else None
    if name == "list_files":
        pattern = str(args.get("pattern") or "").strip()
        return f"Listed files matching: {pattern}" if pattern else None
    if name == "search_docs":
        question = str(args.get("question") or "").strip()
        return f"Searched the documents for: {question}" if question else None
    if name == "past_decisions":
        return "Looked up past decisions"
    return None


def _call_complete(name: str, args: dict[str, Any]) -> bool:
    if name not in PROJECT_TOOLS:
        return False
    if name == "past_decisions":
        return True
    needed = {
        "search_code": "text",
        "read_file": "path",
        "list_files": "pattern",
        "search_docs": "question",
    }[name]
    return bool(str(args.get(needed) or "").strip())


def _step(kind: str, text: str) -> dict[str, str]:
    return {"kind": kind, "text": text}


class LiveTrail:
    """Turns graph stream pieces into complete, plain-language steps."""

    def __init__(self) -> None:
        self.steps: list[dict[str, str]] = []
        self._pending: dict[str, dict[str, Any]] = {}
        self._seen_calls: set[str] = set()
        self._seen_results: set[str] = set()
        self._seen_text: set[str] = set()
        self._search_failures = 0
        self._search_again = False
        self._recovered = False
        self._saw_success_after_fail = False

    def lines(self) -> list[str]:
        return [step["text"] for step in self.steps]

    def add(self, kind: str, text: str) -> None:
        if not text:
            return
        if text.startswith("Used ") or any(name in text for name in INTERNAL_TOOLS):
            return
        once = kind in {"step", "reviewer", "memory"} and not text.startswith("Searched") and not text.startswith("Opened")
        if once and text in self._seen_text:
            return
        self._seen_text.add(text)
        self.steps.append(_step(kind, text))

    def _emit_call(self, call_id: str, name: str, args: dict[str, Any]) -> None:
        if name in INTERNAL_TOOLS or name not in PROJECT_TOOLS:
            return
        if not _call_complete(name, args):
            return
        key = call_id or f"{name}:{json.dumps(args, sort_keys=True, ensure_ascii=False)}"
        if key in self._seen_calls:
            return
        line = _plain_tool_call(name, args)
        if not line:
            return
        self._seen_calls.add(key)
        if name == "search_code" and self._search_failures and not self._search_again:
            self.add("retry", "The agent searched again")
            self._search_again = True
        kind = {
            "search_code": "search",
            "read_file": "file",
            "list_files": "search",
            "search_docs": "search",
            "past_decisions": "memory",
        }.get(name, "step")
        self.add(kind, line)

    def _merge_chunk(self, chunk: dict[str, Any]) -> None:
        index = str(chunk.get("index") if chunk.get("index") is not None else chunk.get("id") or "0")
        current = self._pending.setdefault(index, {"id": "", "name": "", "args_text": "", "args": {}})
        if chunk.get("id"):
            current["id"] = str(chunk.get("id"))
        if chunk.get("name"):
            current["name"] = str(chunk.get("name"))
        raw_args = chunk.get("args")
        if isinstance(raw_args, dict):
            current["args"] = raw_args
        elif raw_args:
            current["args_text"] = str(current.get("args_text") or "") + str(raw_args)
            try:
                parsed = json.loads(current["args_text"])
                if isinstance(parsed, dict):
                    current["args"] = parsed
            except Exception:
                pass
        self._emit_call(str(current.get("id") or index), str(current.get("name") or ""), dict(current.get("args") or {}))

    def on_message(self, msg: Any) -> None:
        for chunk in getattr(msg, "tool_call_chunks", None) or []:
            if isinstance(chunk, dict):
                self._merge_chunk(chunk)
        for call in getattr(msg, "tool_calls", None) or []:
            args = call.get("args") or {}
            if isinstance(args, str):
                try:
                    parsed = json.loads(args)
                    args = parsed if isinstance(parsed, dict) else {}
                except Exception:
                    args = {}
            self._emit_call(str(call.get("id") or ""), str(call.get("name") or ""), dict(args))
        name = str(getattr(msg, "name", "") or "")
        if not name or name in INTERNAL_TOOLS:
            return
        call_id = str(getattr(msg, "tool_call_id", "") or "")
        result_key = call_id or f"{name}:{getattr(msg, 'content', '')}"
        if result_key in self._seen_results:
            return
        self._seen_results.add(result_key)
        content = msg.content if isinstance(getattr(msg, "content", ""), str) else str(getattr(msg, "content", ""))
        lower = content.lower()
        failed = "timed out" in lower or "timeout" in lower or lower.startswith("tool error")
        if name == "search_code" and failed:
            self._search_failures += 1
            self.add("failure", "Search failed: timed out")
            if self._search_failures >= 2 and self._saw_success_after_fail and not self._recovered:
                self.add("retry", "Search recovered")
                self._recovered = True
            return
        if name == "search_code" and not failed and self._search_failures:
            self._saw_success_after_fail = True
            if not self._search_again:
                self.add("retry", "The agent searched again")
                self._search_again = True
            if self._search_failures >= 2 and not self._recovered:
                self.add("retry", "Search recovered")
                self._recovered = True

    def on_update(self, data: dict[str, Any]) -> None:
        if "triage" in data:
            trail = (data.get("triage") or {}).get("trail") or []
            result = str(trail[0].get("result") or "") if trail else ""
            line = plain_saved_event({"step": "triage", "result": result})
            if line:
                self.add("step", line)
        if "clarify" in data:
            self.add("step", "Received your answer")
        if "critic" in data:
            for event in (data.get("critic") or {}).get("trail") or []:
                line = plain_saved_event(event)
                if line:
                    self.add("reviewer", line)
        if "scope" in data:
            self.add("step", "Checked the request against the contract")
        if "draft" in data:
            self.add("step", "Wrote a draft change request")
        if "answer" in data:
            self.add("step", "Answered the question from the documents")
        if "create_issue" in data:
            self.add("step", "Created the GitHub issue")
        if "save_decision" in data:
            self.add("memory", "Saved this decision for later")
        if "investigate" in data:
            self.add("step", "Finished looking through the code")


def plain_saved_event(event: dict[str, Any]) -> str | None:
    step = str(event.get("step") or "")
    tool = str(event.get("tool") or "")
    raw_input = str(event.get("input") or "")
    result = str(event.get("result") or "")
    if tool:
        if tool in INTERNAL_TOOLS:
            return None
        args: dict[str, Any] = {}
        try:
            parsed = json.loads(raw_input)
            if isinstance(parsed, dict):
                args = parsed
        except Exception:
            args = {"text": raw_input, "path": raw_input, "question": raw_input, "pattern": raw_input}
        return _plain_tool_call(tool, args)
    if step == "triage":
        kind = result.split(":", 1)[0]
        if kind == "question":
            return "This is a question, so the documents will be checked"
        if kind == "unclear":
            return "The request is unclear, so a question will be asked"
        return "This looks like a change or a defect, so the code will be checked"
    if step == "clarify":
        return "Received your answer"
    if step == "investigate" and not tool:
        return "Finished looking through the code"
    if step == "critic" and raw_input == "related unopened":
        files = [part.strip() for part in result.split(",") if part.strip()]
        if files:
            return f"Reviewer found {len(files)} related files not opened, sent it back"
        return "Reviewer found no extra related files"
    if step == "critic" and raw_input == "code checks":
        return f"Reviewer checked the quotes ({result})"
    if step == "scope":
        return "Checked the request against the contract"
    if step == "draft":
        return "Wrote a draft change request"
    if step == "approve":
        return f"Recorded your decision: {raw_input or result}"
    if step == "create_issue":
        return "Created the GitHub issue" if result else "Tried to create the GitHub issue"
    if step == "save_decision":
        return "Saved this decision for later"
    if step == "answer":
        return "Answered the question from the documents"
    return None


def saved_trail_steps(state: dict[str, Any]) -> list[dict[str, str]]:
    trail = LiveTrail()
    failures = 0
    recovered = False
    searched_again = False
    for event in state.get("trail") or []:
        if not isinstance(event, dict):
            continue
        tool = str(event.get("tool") or "")
        result = str(event.get("result") or "")
        line = plain_saved_event(event)
        if tool == "search_code" and ("timed out" in result.lower() or "timeout" in result.lower() or result.lower().startswith("tool error")):
            if line:
                trail.add("search", line)
            failures += 1
            trail.add("failure", "Search failed: timed out")
            continue
        if tool == "search_code" and failures and not searched_again:
            trail.add("retry", "The agent searched again")
            searched_again = True
        if line:
            kind = "reviewer" if event.get("step") == "critic" else "search" if tool == "search_code" else "file" if tool == "read_file" else "memory" if tool in {"past_decisions", ""} and event.get("step") == "save_decision" else "step"
            if tool == "read_file":
                kind = "file"
            elif tool in {"search_code", "list_files", "search_docs"}:
                kind = "search"
            elif tool == "past_decisions":
                kind = "memory"
            trail.add(kind, line)
        if tool == "search_code" and failures >= 2 and not recovered and "timed out" not in result.lower():
            trail.add("retry", "Search recovered")
            recovered = True
    return trail.steps


def saved_trail_lines(state: dict[str, Any]) -> list[str]:
    return [step["text"] for step in saved_trail_steps(state)]


def _save_run_json(payload: dict[str, Any]) -> None:
    folder = runs_dir()
    folder.mkdir(parents=True, exist_ok=True)
    thread_id = str(payload.get("thread_id") or "run")
    path = folder / f"{thread_id}-graph.json"
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


@contextmanager
def search_failure_switch(enabled: bool) -> Iterator[dict[str, int]]:
    stats = {"failures": 0, "recoveries": 0}
    if not enabled:
        yield stats
        return
    import investigator.agent as agent_mod

    lock = threading.Lock()
    original = agent_mod.make_tools

    def wrapped(project_dir: str | Path, extra: list | None = None) -> list:
        tools = original_make_tools(project_dir, extra=extra)
        replaced: list = []
        for item in tools:
            if getattr(item, "name", "") != "search_code":
                replaced.append(item)
                continue
            inner = item

            @tool
            def search_code(text: str, file_pattern: str = "**/*") -> str:
                """Case-insensitive plain-text search. file_pattern is a glob such as **/*.py (default **/*)."""
                with lock:
                    should_fail = stats["failures"] < 2
                    if should_fail:
                        stats["failures"] += 1
                if should_fail:
                    raise TimeoutError("search_code timed out")
                stats["recoveries"] += 1
                return inner.invoke({"text": text, "file_pattern": file_pattern})

            replaced.append(search_code)
        return replaced

    agent_mod.make_tools = wrapped
    try:
        yield stats
    finally:
        agent_mod.make_tools = original


def _message_from_chunk(data: Any) -> Any:
    if isinstance(data, tuple) and data:
        return data[0]
    return data


def handle_stream_chunk(chunk: Any, trail: LiveTrail, on_event: EventFn | None = None) -> None:
    mode = ""
    data = chunk
    if isinstance(chunk, tuple) and len(chunk) == 3:
        _ns, mode, data = chunk
    elif isinstance(chunk, tuple) and len(chunk) == 2:
        mode, data = chunk
    before = len(trail.steps)
    if mode == "messages":
        trail.on_message(_message_from_chunk(data))
    elif mode == "updates" and isinstance(data, dict) and "__interrupt__" not in data:
        trail.on_update(data)
    if on_event:
        for step in trail.steps[before:]:
            on_event(step)


def _collect_after_stream(
    graph: Any,
    config: dict[str, Any],
    meter: RunMeter,
    started: float,
    trail: LiveTrail,
    request_id: str,
    thread_id: str,
) -> dict[str, Any]:
    snapshot = graph.get_state(config)
    state = dict(snapshot.values or {})
    pause = _pause_from_snapshot(snapshot)
    seconds = round(time.perf_counter() - started, 2)
    payload = {
        "id": request_id,
        "run_id": state.get("run_id") or thread_id,
        "thread_id": thread_id,
        "status": "paused" if pause else "finished",
        "pause": pause,
        "state": state,
        "seconds": seconds,
        "tool_calls": len(state.get("tool_log") or []),
        "input_tokens": meter.input_tokens,
        "output_tokens": meter.output_tokens,
        "model_calls": meter.model_calls,
        "live_trail": trail.lines(),
        "live_steps": trail.steps,
    }
    _save_run_json(payload)
    return payload


def start_run(
    request_id: str,
    request: str,
    snapshot_id: str,
    model: Any,
    simulate_failure: bool = False,
    issue_fn: IssueFn | None = None,
    on_event: EventFn | None = None,
) -> dict[str, Any]:
    project = snapshot_dir(snapshot_id)
    if not project.is_dir():
        raise FileNotFoundError(f"The code snapshot {snapshot_id} was not found.")
    run_id = make_run_id(request_id)
    thread_id = run_id
    meter = RunMeter()
    started = time.perf_counter()
    trail = LiveTrail()
    conn = _connect(graph_db_path())
    try:
        graph = build_graph(model, SqliteSaver(conn), issue_fn=issue_fn, meter=meter)
        config = {"configurable": {"thread_id": thread_id}}
        payload_in = {
            "request_id": request_id,
            "run_id": run_id,
            "request": request,
            "project_dir": str(project),
            "use_memory": "true",
            "memory_db": str(memory_db_path()),
            "clarify_count": "0",
            "critic_loops": "0",
            "trail": [],
            "tool_log": [],
            "impacts": [],
            "opened_files": [],
        }
        with search_failure_switch(simulate_failure):
            for chunk in graph.stream(
                payload_in,
                config,
                stream_mode=["updates", "messages"],
                subgraphs=True,
            ):
                handle_stream_chunk(chunk, trail, on_event)
        return _collect_after_stream(graph, config, meter, started, trail, request_id, thread_id)
    finally:
        conn.close()


def resume_run(
    thread_id: str,
    payload: dict[str, str],
    model: Any,
    issue_fn: IssueFn | None = None,
    on_event: EventFn | None = None,
) -> dict[str, Any]:
    action = str(payload.get("action") or "")
    reason = str(payload.get("reason") or "").strip()
    if action == "reject" and not reason:
        raise ValueError("Please give a reason before rejecting.")
    current = load_run(thread_id)
    if current is None:
        raise FileNotFoundError("That run could not be found.")
    if current.get("status") != "paused":
        return current
    meter = RunMeter()
    started = time.perf_counter()
    trail = LiveTrail()
    conn = _connect(graph_db_path())
    try:
        graph = build_graph(model, SqliteSaver(conn), issue_fn=issue_fn, meter=meter)
        config = {"configurable": {"thread_id": thread_id}}
        for chunk in graph.stream(
            Command(resume=payload),
            config,
            stream_mode=["updates", "messages"],
            subgraphs=True,
        ):
            handle_stream_chunk(chunk, trail, on_event)
        request_id = str((current.get("state") or {}).get("request_id") or current.get("request_id") or "")
        return _collect_after_stream(graph, config, meter, started, trail, request_id, thread_id)
    finally:
        conn.close()


def load_results_summary() -> dict[str, Any]:
    return json.loads(RESULTS_PATH.read_text(encoding="utf-8"))


def application_count(impacts: list[dict]) -> int:
    return count_application_files(impacts)


def contract_text() -> str:
    return load_contract()


def must_change_count(impacts: list[dict]) -> int:
    files = {
        str(item.get("file") or "")
        for item in impacts
        if str(item.get("change_needed") or "must_change") == "must_change" and item.get("file")
    }
    return len(files)


def progress_steps(row: dict[str, Any]) -> list[tuple[str, str]]:
    state = row.get("state") or {}
    pause = row.get("pause") or {}
    done = {
        "Understood": bool(state.get("triage_kind")),
        "Investigated": bool(state.get("tool_log") or state.get("impacts") or state.get("answer")),
        "Reviewed": bool(state.get("critic_loops") is not None and (state.get("impacts") is not None) and state.get("triage_kind") == "defect_or_change" and (state.get("scope") or pause.get("kind") == "approve" or state.get("draft"))),
        "Contract checked": bool(state.get("scope") or state.get("answer")),
        "Your decision": bool(state.get("decision") or state.get("answer")),
    }
    if state.get("answer"):
        done["Investigated"] = True
        done["Reviewed"] = True
        done["Contract checked"] = True
        done["Your decision"] = True
    current = "Understood"
    for name, finished in done.items():
        if not finished:
            current = name
            break
        current = name
    out: list[tuple[str, str]] = []
    reached_current = False
    for name, finished in done.items():
        if finished and name != current:
            out.append((name, "done"))
        elif name == current and not done["Your decision"]:
            out.append((name, "current"))
            reached_current = True
        elif finished:
            out.append((name, "done"))
        else:
            out.append((name, "todo" if reached_current or True else "todo"))
    if done["Your decision"]:
        out = [(name, "done") for name, _ in out]
    return out


def format_int(value: Any) -> str:
    try:
        return f"{int(value):,}"
    except Exception:
        return str(value)


def results_summary_rows(data: dict[str, Any]) -> list[dict[str, Any]]:
    versions = data.get("versions") or {}
    specs = [
        ("Real files found", "found_percent", True, lambda v: f"{v.get('found_percent')}%"),
        ("Predictions that were right", "correct_percent", True, lambda v: f"{v.get('correct_percent')}%"),
        ("F1 (balance of files found and extra files)", "f1", True, lambda v: str(v.get("f1"))),
        ("Wrong extra files per request", "false_alarms_per_request", False, lambda v: str(v.get("false_alarms_per_request"))),
        ("Contract verdicts right", "verdicts_right", True, lambda v: f"{v.get('verdicts_right')} of {v.get('verdicts_total')}"),
        ("Broken assumptions found", "broken_assumptions_found", True, lambda v: f"{v.get('broken_assumptions_found')} of {v.get('broken_assumptions_total')}"),
        ("Files fixed later that were found", "files_fixed_later_found", True, lambda v: f"{v.get('files_fixed_later_found')} of {v.get('files_fixed_later_total')}"),
        ("Tokens per run", "tokens_per_run", False, lambda v: format_int(v.get("tokens_per_run"))),
        ("Seconds per request", "seconds_per_request", False, lambda v: str(v.get("seconds_per_request"))),
    ]
    rows: list[dict[str, Any]] = []
    names = ["llm", "rag", "agent"]
    for label, key, higher, fmt in specs:
        values = {name: (versions.get(name) or {}).get(key) for name in names}
        nums = [values[name] for name in names if isinstance(values[name], (int, float))]
        best = (max(nums) if higher else min(nums)) if nums else None
        rows.append(
            {
                "label": label,
                "cells": {name: fmt(versions.get(name) or {}) for name in names},
                "best": {name: values[name] == best for name in names},
            }
        )
    return rows


def version_heading(data: dict[str, Any], key: str) -> str:
    names = data.get("version_names") or {}
    label = str((names.get(key) or {}).get("name") or key)
    return f"{escape_html(label)}<br><small>{escape_html(key)}</small>"


def results_tables_html(data: dict[str, Any] | None = None) -> str:
    data = data or load_results_summary()
    heads = "".join(f"<th>{version_heading(data, name)}</th>" for name in ("llm", "rag", "agent"))
    head = f"<table class='result-table'><thead><tr><th>Measure</th>{heads}</tr></thead><tbody>"
    body = []
    for row in results_summary_rows(data):
        cells = [f"<td>{escape_html(row['label'])}</td>"]
        for name in ("llm", "rag", "agent"):
            klass = " best" if row["best"].get(name) else ""
            cells.append(f"<td class='{klass.strip()}'>{escape_html(row['cells'][name])}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    first = head + "".join(body) + "</tbody></table>"
    avg_head = (
        "<table class='result-table'><thead><tr>"
        "<th>ID</th><th>Title</th><th>Level</th><th>Files needed</th>"
        f"{heads}</tr></thead><tbody>"
    )
    avg_body = []
    run_head = (
        "<table class='result-table'><thead><tr>"
        "<th>ID</th><th>Title</th>"
        "<th>llm 1</th><th>llm 2</th><th>llm 3</th>"
        "<th>rag 1</th><th>rag 2</th><th>rag 3</th>"
        "<th>agent 1</th><th>agent 2</th><th>agent 3</th>"
        "</tr></thead><tbody>"
    )
    run_body = []
    for req_id, block in (data.get("per_request_files_found") or {}).items():
        averages = block.get("average_found") or {}
        nums = [averages.get(name) for name in ("llm", "rag", "agent")]
        best = max((n for n in nums if isinstance(n, (int, float))), default=None)
        title = str(block.get("title") or short_title("", req_id))
        avg_cells = [
            f"<td>{escape_html(req_id)}</td>",
            f"<td>{escape_html(title)}</td>",
            f"<td>{escape_html(block.get('level'))}</td>",
            f"<td>{escape_html(block.get('needed'))}</td>",
        ]
        for name in ("llm", "rag", "agent"):
            value = averages.get(name)
            klass = "best" if best is not None and value == best else ""
            avg_cells.append(f"<td class='{klass}'>{escape_html(value)}</td>")
        avg_body.append("<tr>" + "".join(avg_cells) + "</tr>")
        run_vals = [req_id, title]
        for name in ("llm", "rag", "agent"):
            runs = list(block.get(name) or []) + ["", "", ""]
            run_vals.extend(runs[:3])
        run_body.append("<tr>" + "".join(f"<td>{escape_html(v)}</td>" for v in run_vals) + "</tr>")
    second = avg_head + "".join(avg_body) + "</tbody></table>"
    third = run_head + "".join(run_body) + "</tbody></table>"
    return first + second + third


def how_it_works_svg() -> str:
    return HOW_SVG_PATH.read_text(encoding="utf-8")


def visible_waiting_runs() -> list[dict[str, Any]]:
    newest, _older = newest_and_older(waiting_runs())
    return newest
