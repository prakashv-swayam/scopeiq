from __future__ import annotations

import html
import json
import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone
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
from investigator.second_opinion import improved_agent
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
    "N01": "Keep the email integration after unsubscribe",
    "N02": "Limit automatically created checks",
    "N03": "Show two days in the daily report",
    "N04": "Warn the whole team about unstable checks",
    "N05": "Show local time in alert emails",
    "N06": "Refuse overly long tags",
    "N07": "Show the number used for SMS and calls",
    "N08": "Add the keyword settings to the API",
    "T01": "Accept email addresses with the ping key",
    "T02": "Fix connecting Trello",
    "T03": "Show the downtime in text messages",
    "T04": "Accept calendar schedules in the API",
    "T05": "Show the email subject in alerts",
    "T06": "Send Signal alerts to usernames",
    "T07": "Add labels to GitHub issues",
    "T08": "Create a badge for one check",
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
LIST_SAVED_RUNS_CALLS = 0
FIRST_SEARCH_STARTS = (
    "Making a first quick search through the whole code. The first time after starting the app, this can take about a minute"
)
ONE_AT_A_TIME = "The agent is still working on another request. You can start the next one when it is finished."
_GRAPH_LOCK = threading.Lock()
_DECISION_LOCK = threading.Lock()
_JOB_LOCK = threading.Lock()
_JOBS: dict[str, Job] = {}
_GRAPH_CONN: sqlite3.Connection | None = None
_GRAPH_CONN_PATH: str | None = None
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
    return [row["id"] for row in load_sample_requests() if row.get("id")]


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
                if cleaned.startswith(str(number)):
                    cleaned = cleaned[len(str(number)) :].lstrip(" .:)-")
                found.append((number, cleaned))
                break
        else:
            found.append((number, f"Clause {number} was cited, but its text was not found."))
    return found


def included_but_new_work(scope: dict[str, Any]) -> str:
    """The clause that speaks against a "New work" answer: rule 2.2 covers work that section 3 lists as included."""
    if str(scope.get("verdict") or "") != "new_work" or scope.get("contract_step") == "new" or scope.get("double_check"):
        # The new contract check decides each part in plain code, so it cannot mix these rules up.
        return ""
    for number, text in clause_texts(list(scope.get("clauses") or [])):
        if number.startswith("3.") and "Included:" in text:
            return number
    return ""


def point_to_confirm(scope: dict[str, Any]) -> dict[str, str]:
    """The one open question about the contract answer, with what follows from yes and from no. Empty if none."""
    words = {"in_scope": "Covered", "new_work": "New work", "defect": "Defect, the fix is covered"}
    check = scope.get("double_check") or {}
    verdict = str(scope.get("verdict") or "")
    if check.get("status") == "question":
        return {
            "question": str(check.get("question") or ""),
            "yes": words.get(str(check.get("if_yes")), ""),
            "no": words.get(str(check.get("if_no")), ""),
            "likely": str(check.get("likely") or ""),
            "why": str(check.get("why") or ""),
        }
    if check.get("status") == "open" and check.get("question"):
        return {
            "question": str(check["question"]),
            "yes": words.get(str(check.get("other")), ""),
            "no": words.get(verdict, ""),
            "likely": "no",
            "why": "",
        }
    clause = included_but_new_work(scope)
    if clause:
        return {
            "question": f"Is this one of the works that {clause} lists as included?",
            "yes": "Covered, however many files it needs",
            "no": "New work",
            "likely": "",
            "why": f"The agent names {clause}, but still says New work.",
        }
    return {}


def deciding_clause(scope: dict[str, Any], state: dict[str, Any] | None = None) -> str:
    """Return the clause that decided the verdict, or empty if plain code cannot tell."""
    if scope.get("decided_by"):
        return str(scope["decided_by"])
    state = state or {}
    verdict = str(scope.get("verdict") or "")
    clauses = [str(item) for item in (scope.get("clauses") or [])]
    db = str(state.get("database_change") or "unsure").strip().lower()
    count = count_application_files(list(state.get("impacts") or []))
    covered_by_allowance = count <= 2 and db == "no"
    if verdict == "in_scope" and "2.4" in clauses and covered_by_allowance:
        return "2.4"
    if verdict == "defect":
        if "2.1" in clauses:
            return "2.1"
        if "1.2" in clauses:
            return "1.2"
        return ""
    if verdict == "new_work":
        exclusions = [item for item in clauses if item.startswith("4.")]
        if len(exclusions) == 1:
            return exclusions[0]
        if not exclusions and "2.3" in clauses:
            return "2.3"
        return ""
    if verdict == "in_scope":
        included = [item for item in clauses if item.startswith("3.")]
        if len(included) == 1:
            return included[0]
        if not included and "2.2" in clauses:
            return "2.2"
        return ""
    return ""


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
    if not path.is_file():
        # The run may have been saved on another computer or in another folder.
        path = SNAPSHOTS / re.split(r"[\\/]", str(project_dir).rstrip("\\/"))[-1] / rel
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
    # A long timeout, because a background investigation and a decision may both write.
    return sqlite3.connect(db_path, check_same_thread=False, timeout=30)


@contextmanager
def _own_connection() -> Iterator[sqlite3.Connection]:
    """Runs get their own connection, so other pages can read saved runs while the agent works."""
    conn = _connect(graph_db_path())
    try:
        yield conn
    finally:
        conn.close()


def shared_graph_connection() -> sqlite3.Connection:
    global _GRAPH_CONN, _GRAPH_CONN_PATH
    path = graph_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    key = str(path)
    if _GRAPH_CONN is None or _GRAPH_CONN_PATH != key:
        if _GRAPH_CONN is not None:
            try:
                _GRAPH_CONN.close()
            except sqlite3.Error:
                pass
        _GRAPH_CONN = _connect(path)
        _GRAPH_CONN_PATH = key
    return _GRAPH_CONN


def cache_stamp() -> tuple[str, int, int, str, int]:
    def mtime(path: Path) -> int:
        try:
            return path.stat().st_mtime_ns
        except OSError:
            return 0

    job = running_job()
    if job:
        # The agent writes all the time, but it only changes its own run, which is not in the list.
        return (f"working on {job.thread_id}", 0, 0, str(memory_db_path()), mtime(memory_db_path()))
    graph = graph_db_path()
    wal = Path(str(graph) + "-wal")
    memory = memory_db_path()
    return (str(graph), mtime(graph), mtime(wal), str(memory), mtime(memory))


def _thread_ids(db_path: Path) -> list[str]:
    if not db_path.is_file():
        return []
    conn = shared_graph_connection()
    try:
        rows = conn.execute("SELECT DISTINCT thread_id FROM checkpoints").fetchall()
    except sqlite3.Error:
        return []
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


def card_when(when: str) -> str:
    return re.sub(r"(\d{1,2} [A-Za-z]{3}) \d{4},", r"\1,", str(when or ""))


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
            if stamp.tzinfo is not None:
                stamp = stamp.astimezone()  # saved in UTC, shown in local time like the run IDs
            return stamp.strftime("%d %b %Y, %H:%M")
        except ValueError:
            return raw[:16]
    return ""


def status_label(row: dict[str, Any]) -> str:
    pause = row.get("pause") or {}
    state = row.get("state") or {}
    decision = str((state.get("decision") or {}).get("action") or "")
    if row.get("status") == "stopped":
        return "Stopped"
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


def card_summary(state: dict[str, Any], pause: dict[str, Any] | None) -> str:
    """The answer in a few words for the card on the left, so that the user knows what to open first."""
    if not isinstance(pause, dict) or pause.get("kind") != "approve":
        return ""
    scope = state.get("scope") or pause.get("scope") or {}
    verdict = str(scope.get("verdict") or "")
    if not verdict:
        return "No answer, please read"
    parts = [verdict_words(verdict)]
    if point_to_confirm(scope):
        parts.append("1 point to confirm")
    else:
        count = must_change_count(list(state.get("impacts") or []))
        parts.append(f"{count} file" if count == 1 else f"{count} files")
    return " · ".join(parts)


def _row_from_graph(graph: Any, thread_id: str, full: bool) -> dict[str, Any] | None:
    snapshot = graph.get_state({"configurable": {"thread_id": thread_id}})
    values = dict(snapshot.values or {})
    if not values:
        return None
    pause = _pause_from_snapshot(snapshot)
    request_id = str(values.get("request_id") or "")
    request = str(values.get("request") or "")
    row: dict[str, Any] = {
        "thread_id": thread_id,
        "request_id": request_id,
        "run_id": str(values.get("run_id") or thread_id),
        "request": request,
        "title": short_title(request, request_id),
        # Steps left to do but nobody to wait for: the app was closed or an error ended the run.
        "status": "paused" if pause else ("stopped" if getattr(snapshot, "next", None) else "finished"),
        "pause": pause,
        "state": values if full else {},
    }
    if full:
        meta = _json_meta(thread_id, request_id)
        tokens = values.get("tokens") or {}
        row["seconds"] = meta.get("seconds")
        row["tool_calls"] = len(values.get("tool_log") or [])
        row["input_tokens"] = meta.get("input_tokens") or tokens.get("input_tokens") or tokens.get("input") or 0
        row["output_tokens"] = meta.get("output_tokens") or tokens.get("output_tokens") or tokens.get("output") or 0
        row["state"] = values
    label_row = dict(row)
    label_row["state"] = values
    row["status_label"] = status_label(label_row)
    row["summary"] = card_summary(values, pause)
    when_row = dict(row)
    when_row["state"] = values
    row["when"] = run_when(when_row)
    return row


def _run_sort_key(row: dict[str, Any]) -> tuple[str, str]:
    """Newest first, by date and not by request ID."""
    run_id = str(row.get("run_id") or row.get("thread_id") or "")
    match = re.search(r"(\d{8}-\d{6})$", run_id)
    if match:
        return match.group(1), run_id
    try:
        stamp = datetime.strptime(str(row.get("when") or ""), "%d %b %Y, %H:%M")
        return stamp.strftime("%Y%m%d-%H%M%S"), run_id
    except ValueError:
        return "", run_id


def load_run(thread_id: str) -> dict[str, Any] | None:
    db_path = graph_db_path()
    if not db_path.is_file():
        return None
    with _GRAPH_LOCK:
        graph = build_graph(ListingModel(), SqliteSaver(shared_graph_connection()))
        return _row_from_graph(graph, thread_id, full=True)


def list_saved_runs() -> list[dict[str, Any]]:
    global LIST_SAVED_RUNS_CALLS
    LIST_SAVED_RUNS_CALLS += 1
    db_path = graph_db_path()
    if not db_path.is_file():
        return []
    found: list[dict[str, Any]] = []
    with _GRAPH_LOCK:
        graph = build_graph(ListingModel(), SqliteSaver(shared_graph_connection()))
        for thread_id in _thread_ids(db_path):
            try:
                row = _row_from_graph(graph, thread_id, full=False)
            except Exception:
                continue
            if row:
                found.append(row)
    job = running_job()
    if job:
        found = [row for row in found if str(row.get("thread_id")) != job.thread_id]
    found.sort(key=_run_sort_key, reverse=True)
    return found


def waiting_runs() -> list[dict[str, Any]]:
    return [row for row in list_saved_runs() if row.get("status") == "paused"]


def past_runs() -> list[dict[str, Any]]:
    return [row for row in list_saved_runs() if row.get("status") != "paused"]


def _request_key(row: dict[str, Any]) -> str:
    """Runs with the same key are runs of the same customer request."""
    request_id = str(row.get("request_id") or "")
    if request_id.startswith("typed"):
        # Requests that the user adds share one id per code version, so the words tell them apart.
        return f"{request_id}|{' '.join(str(row.get('request') or '').lower().split())}"
    return str(request_id or row.get("request") or row.get("thread_id"))


def newest_and_older(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    newest: list[dict[str, Any]] = []
    older: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in rows:
        key = _request_key(row)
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


def format_decision_stamp(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    local = stamp.astimezone()
    return f"{local.day} {local.strftime('%b %Y, %H:%M')}"


def format_decision_day(raw: str) -> str:
    text = (raw or "").strip()
    if not text:
        return ""
    try:
        stamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return text
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    local = stamp.astimezone()
    return f"{local.day} {local.strftime('%b')}"


def decision_action_words(human: str) -> str:
    return {"reject": "Rejected", "approve": "Approved", "edit": "Edited"}.get(str(human or ""), str(human or "Decided"))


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
        if pattern in {"*", "**", "**/*"}:
            return "Listed all files"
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
        self._reviewer_gaps = 0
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
        if kind == "reviewer" and "related files not opened" in text:
            self._reviewer_gaps += 1
            if self._reviewer_gaps > 1:
                # The work is sent back only once. The second review only reports.
                text = text.replace("sent it back", "left them for you to check")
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
        status = str(getattr(msg, "status", "") or "")
        failed = is_real_search_error(content, status)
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
            kind = str((data.get("triage") or {}).get("triage_kind") or "")
            if kind == "defect_or_change" and improved_agent():
                self.add("step", FIRST_SEARCH_STARTS)
        if "first_search" in data:
            for event in (data.get("first_search") or {}).get("trail") or []:
                self.add("step", plain_saved_event(event) or "")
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
    if step == "first_search":
        if not result.isdigit():
            return "The first search did not work, so the agent starts without a list"
        noun = "file" if result == "1" else "files"
        return f"A first search suggested {result} {noun}. The agent checks each one"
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


def is_real_search_error(content: str, status: str = "") -> bool:
    """A search failed only when the tool itself returned an error."""
    text = (content or "").strip()
    if not text.lower().startswith("tool error"):
        return False
    if status and status != "error":
        return False
    return True


def saved_trail_steps(state: dict[str, Any]) -> list[dict[str, str]]:
    trail = LiveTrail()
    failures = 0
    recovered = False
    searched_again = False
    pending_finished: str | None = None

    def flush_finished() -> None:
        nonlocal pending_finished
        if pending_finished:
            trail.add("step", pending_finished)
            pending_finished = None

    for event in state.get("trail") or []:
        if not isinstance(event, dict):
            continue
        tool = str(event.get("tool") or "")
        result = str(event.get("result") or "")
        line = plain_saved_event(event)
        if not tool and str(event.get("step") or "") == "investigate":
            pending_finished = line or "Finished looking through the code"
            continue
        if tool == "search_code" and is_real_search_error(result):
            if line:
                trail.add("search", line)
            failures += 1
            trail.add("failure", "Search failed: timed out")
            continue
        if tool == "search_code" and failures and not searched_again:
            trail.add("retry", "The agent searched again")
            searched_again = True
        if tool:
            if line:
                kind = "search"
                if tool == "read_file":
                    kind = "file"
                elif tool == "past_decisions":
                    kind = "memory"
                trail.add(kind, line)
            if tool == "search_code" and failures >= 2 and not recovered and not is_real_search_error(result):
                trail.add("retry", "Search recovered")
                recovered = True
            continue
        flush_finished()
        if line:
            kind = "reviewer" if event.get("step") == "critic" else "memory" if event.get("step") == "save_decision" else "step"
            trail.add(kind, line)
    flush_finished()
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
    before: dict[str, Any] | None = None,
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
    # An answer or a decision continues the same run, so add to its time and tokens instead of replacing them.
    for key in ("seconds", "input_tokens", "output_tokens", "model_calls"):
        payload[key] = payload[key] + ((before or {}).get(key) or 0)
    payload["seconds"] = round(payload["seconds"], 2)
    _save_run_json(payload)
    return payload


def _suggest_fn() -> Any | None:
    if not improved_agent():
        return None
    from evaluate import suggest_files

    return suggest_files


def start_run(
    request_id: str,
    request: str,
    snapshot_id: str,
    model: Any,
    simulate_failure: bool = False,
    issue_fn: IssueFn | None = None,
    on_event: EventFn | None = None,
    run_id: str | None = None,
) -> dict[str, Any]:
    project = snapshot_dir(snapshot_id)
    if not project.is_dir():
        raise FileNotFoundError(f"The code snapshot {snapshot_id} was not found.")
    run_id = run_id or make_run_id(request_id)
    thread_id = run_id
    meter = RunMeter()
    started = time.perf_counter()
    trail = LiveTrail()
    with _own_connection() as conn:
        graph = build_graph(model, SqliteSaver(conn), issue_fn=issue_fn, meter=meter, suggest_fn=_suggest_fn())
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
    # A decision may create a GitHub issue, so only one at a time. An answer starts a long investigation.
    with nullcontext() if action == "answer" else _DECISION_LOCK:
        return _resume_run(thread_id, payload, model, issue_fn, on_event)


def _resume_run(
    thread_id: str,
    payload: dict[str, str],
    model: Any,
    issue_fn: IssueFn | None,
    on_event: EventFn | None,
) -> dict[str, Any]:
    current = load_run(thread_id)
    if current is None:
        raise FileNotFoundError("That run could not be found.")
    if current.get("status") != "paused":
        return current
    before = _json_meta(thread_id, thread_id)
    meter = RunMeter()
    started = time.perf_counter()
    trail = LiveTrail()
    with _own_connection() as conn:
        graph = build_graph(model, SqliteSaver(conn), issue_fn=issue_fn, meter=meter, suggest_fn=_suggest_fn())
        config = {"configurable": {"thread_id": thread_id}}
        for chunk in graph.stream(
            Command(resume=payload),
            config,
            stream_mode=["updates", "messages"],
            subgraphs=True,
        ):
            handle_stream_chunk(chunk, trail, on_event)
        request_id = str((current.get("state") or {}).get("request_id") or current.get("request_id") or "")
        return _collect_after_stream(graph, config, meter, started, trail, request_id, thread_id, before)


@dataclass
class Job:
    """One investigation that runs in the background, so the user can visit other pages."""

    thread_id: str
    request_id: str
    request: str
    steps: list[dict[str, str]] = field(default_factory=list)
    started: float = field(default_factory=time.time)
    status: str = "running"
    result: dict[str, Any] | None = None
    error: str = ""
    thread: threading.Thread | None = None

    @property
    def title(self) -> str:
        return short_title(self.request, self.request_id)


def running_job() -> Job | None:
    with _JOB_LOCK:
        return next((job for job in _JOBS.values() if job.status == "running"), None)


def job_for(thread_id: str | None) -> Job | None:
    with _JOB_LOCK:
        return _JOBS.get(str(thread_id or ""))


def _launch(job: Job, work: Callable[[EventFn], dict[str, Any]]) -> Job:
    def body() -> None:
        try:
            job.result = work(job.steps.append)
            job.status = "done"
        except Exception as exc:
            job.error = friendly_error(exc)
            job.status = "failed"

    with _JOB_LOCK:
        if any(other.status == "running" for other in _JOBS.values()):
            raise RuntimeError(ONE_AT_A_TIME)
        _JOBS[job.thread_id] = job
        job.thread = threading.Thread(target=body, name=f"investigation-{job.thread_id}", daemon=True)
        job.thread.start()
    return job


def start_in_background(
    request_id: str,
    request: str,
    snapshot_id: str,
    model: Any,
    simulate_failure: bool = False,
    issue_fn: IssueFn | None = None,
) -> Job:
    run_id = make_run_id(request_id)
    job = Job(thread_id=run_id, request_id=request_id, request=request)
    return _launch(
        job,
        lambda on_event: start_run(
            request_id, request, snapshot_id, model, simulate_failure, issue_fn, on_event, run_id=run_id
        ),
    )


def answer_in_background(row: dict[str, Any], answer: str, model: Any, issue_fn: IssueFn | None = None) -> Job:
    thread_id = str(row["thread_id"])
    job = Job(thread_id=thread_id, request_id=str(row.get("request_id") or ""), request=str(row.get("request") or ""))
    payload = {"action": "answer", "text": answer, "reason": ""}
    return _launch(job, lambda on_event: resume_run(thread_id, payload, model, issue_fn, on_event))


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
        ("Balance of the two rows above (F1, 1 is perfect)", "f1", True, lambda v: str(v.get("f1"))),
        ("Wrong extra files per request", "false_alarms_per_request", False, lambda v: str(v.get("false_alarms_per_request"))),
        ("Contract answers right", "answers_right", True, lambda v: f"{v.get('answers_right')} of {v.get('answers_total')}"),
        ("Contract answers right, with the 2 special requests", "verdicts_right", True, lambda v: f"{v.get('verdicts_right')} of {v.get('verdicts_total')}"),
        ("Broken assumptions found", "broken_assumptions_found", True, lambda v: f"{v.get('broken_assumptions_found')} of {v.get('broken_assumptions_total')}"),
        ("Files the developers missed at first", "files_fixed_later_found", True, lambda v: f"{v.get('files_fixed_later_found')} of {v.get('files_fixed_later_total')}"),
        ("Tokens per request", "tokens_per_request", False, lambda v: format_int(v.get("tokens_per_request"))),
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
    return escape_html(label)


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
        "<th>LLM 1</th><th>LLM 2</th><th>LLM 3</th>"
        "<th>RAG 1</th><th>RAG 2</th><th>RAG 3</th>"
        "<th>Agent 1</th><th>Agent 2</th><th>Agent 3</th>"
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


def must_change_files(impacts: list[dict[str, Any]]) -> list[str]:
    files: list[str] = []
    seen: set[str] = set()
    for item in impacts:
        if str(item.get("change_needed") or "must_change") != "must_change":
            continue
        path = str(item.get("file") or "").strip()
        if path and path not in seen:
            seen.add(path)
            files.append(path)
    return files


def developer_message(row: dict[str, Any]) -> str:
    state = row.get("state") or {}
    title = str(row.get("title") or short_title(str(row.get("request") or ""), str(row.get("request_id") or "")))
    request = str(row.get("request") or "")
    files = must_change_files(list(state.get("impacts") or []))
    questions, _reminders = split_open_questions(list(state.get("not_verified") or []))
    lines = [f"Title: {title}", f"Request: {request}", "Files:"]
    lines.extend([f"- {path}" for path in files] or ["- none"])
    lines.append("Open questions:")
    lines.extend([f"- {item}" for item in questions] or ["- none"])
    lines.append("Is anything missing from this list?")
    return "\n".join(lines)


def finished_detail(row: dict[str, Any]) -> str:
    state = row.get("state") or {}
    issue = state.get("issue") or {}
    decision = state.get("decision") or {}
    if issue.get("url"):
        return str(issue.get("url") or "")
    if str(decision.get("action") or "") == "reject":
        return str(decision.get("reason") or "")
    if state.get("answer"):
        return str(state.get("answer") or "")
    return ""


def need_to_do_text(row: dict[str, Any]) -> str:
    label = str(row.get("status_label") or status_label(row))
    if label == "Waiting for approval":
        return "Read sections 1 to 4, then decide in section 5. It takes about 2 minutes."
    if label == "Waiting for your answer":
        return "The request is not clear enough. Answer the question below and the agent will continue."
    if label == "Stopped":
        return "This investigation stopped before it was finished, so there is no result. No GitHub issue was created. Start it again below."
    if label == "Rejected":
        return (
            "You rejected this draft, and no GitHub issue was created. The customer's request is still open. "
            "Next: ask a developer to confirm the files, or start a new investigation."
        )
    if label in {"Approved", "Answered"}:
        return "This one is finished. Nothing to do."
    return ""


def suggested_next_step(row: dict[str, Any], hits: list[dict[str, str]] | None = None) -> tuple[str, str]:
    state = row.get("state") or {}
    pause = row.get("pause") if isinstance(row.get("pause"), dict) else {}
    scope = state.get("scope") or pause.get("scope") or {}
    close_call = str(scope.get("close_call") or state.get("close_call") or "") == "true"
    hits = hits if hits is not None else similar_past_decisions(str(row.get("request") or ""), row)
    rejected = next((hit for hit in hits if str(hit.get("human") or "") == "reject"), None)
    questions, _reminders = split_open_questions(list(state.get("not_verified") or []))
    verdict = str(scope.get("verdict") or "")
    if point_to_confirm(scope):
        return "Answer the one question in section 1, then decide.", "It is the only open point about the contract."
    if close_call or rejected:
        reasons: list[str] = []
        if close_call:
            reasons.append("This is a close call")
        if rejected:
            day = format_decision_day(str(rejected.get("created") or ""))
            reasons.append(f"you rejected a similar request on {day}" if day else "you rejected a similar request")
        why = reasons[0] if len(reasons) == 1 else f"{reasons[0]}, and {reasons[1]}"
        if why and not why.endswith("."):
            why += "."
        if why:
            why = why[0].upper() + why[1:]
        return "Ask a developer to confirm the file list before you approve.", why
    if questions:
        return "Send the open questions to a developer, then decide.", ""
    if verdict == "new_work":
        return "Check the draft, then approve it to start the change request.", ""
    if verdict == "in_scope":
        return "Check the file list, then approve it.", ""
    if verdict == "defect":
        return "Check the draft, then approve it so the fix can start.", ""
    return "", ""


def how_it_works_svg() -> str:
    return HOW_SVG_PATH.read_text(encoding="utf-8")


def visible_waiting_runs() -> list[dict[str, Any]]:
    newest, _older = newest_and_older(waiting_runs())
    return newest


def answer_runs() -> list[dict[str, Any]]:
    return [row for row in waiting_runs() if (row.get("pause") or {}).get("kind") == "clarify"]


def decision_runs() -> list[dict[str, Any]]:
    return [row for row in waiting_runs() if (row.get("pause") or {}).get("kind") != "clarify"]


def newest_thread_ids(rows: list[dict[str, Any]] | None = None) -> set[str]:
    found = rows if rows is not None else list_saved_runs()
    seen: set[str] = set()
    ids: set[str] = set()
    for row in found:
        if row.get("status") == "stopped":
            continue
        key = _request_key(row)
        if key in seen:
            continue
        seen.add(key)
        ids.add(str(row.get("thread_id")))
    return ids


def older_runs(rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    found = rows if rows is not None else list_saved_runs()
    shown = newest_thread_ids(found) | {str(row.get("thread_id")) for row in stopped_runs(found)}
    return [row for row in found if str(row.get("thread_id")) not in shown]


def stopped_runs(rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The newest run of a request, if it stopped halfway. One that was started again is not listed."""
    found = rows if rows is not None else list_saved_runs()
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for row in found:
        key = _request_key(row)
        if key in seen:
            continue
        seen.add(key)
        if row.get("status") == "stopped":
            out.append(row)
    return out


def visible_answer_runs(rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    found = rows if rows is not None else list_saved_runs()
    newest = newest_thread_ids(found)
    return [
        row
        for row in found
        if str(row.get("thread_id")) in newest and (row.get("pause") or {}).get("kind") == "clarify"
    ]


def visible_decision_runs(rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    found = rows if rows is not None else list_saved_runs()
    newest = newest_thread_ids(found)
    return [
        row
        for row in found
        if str(row.get("thread_id")) in newest
        and row.get("status") == "paused"
        and (row.get("pause") or {}).get("kind") != "clarify"
    ]


def visible_past_runs(rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    found = rows if rows is not None else list_saved_runs()
    newest = newest_thread_ids(found)
    return [row for row in found if str(row.get("thread_id")) in newest and row.get("status") != "paused"]


def runs_for_request(request_id: str, rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    wanted = (request_id or "").strip()
    found = rows if rows is not None else list_saved_runs()
    return [row for row in found if str(row.get("request_id") or "") == wanted]


def newest_run_for_request(request_id: str, rows: list[dict[str, Any]] | None = None) -> dict[str, Any] | None:
    found = [row for row in runs_for_request(request_id, rows) if row.get("status") != "stopped"]
    return found[0] if found else None


def received_request_state(request_id: str, rows: list[dict[str, Any]] | None = None) -> str:
    job = running_job()
    if job and job.request_id == request_id:
        return "the agent is working on it"
    row = newest_run_for_request(request_id, rows)
    if not row:
        return "not investigated yet"
    if (row.get("pause") or {}).get("kind") == "clarify":
        return "needs your answer"
    if row.get("status") == "paused":
        return "needs your decision"
    return "completed"
