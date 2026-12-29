"""Compare llm, rag, agent and guided on the same requests.

guided = the same agent, but it starts from the file list that rag suggests.

Usage:
  python evaluate.py --version llm|rag|agent|guided --set practice|scored|followup --run 1
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rank_bm25 import BM25Okapi

from investigator.agent import SYSTEM_PROMPT, investigate
from investigator.checks import norm_path
from investigator.config import get_model
from investigator.critic import (
    drop_bad_impacts,
    merge_impacts,
    opened_from_tool_log,
    read_ranges_from_tool_log,
    related_unopened,
    trim_not_verified,
)
from investigator.docs_search import (
    _cosine,
    _embed_texts,
    _tokenize,
    make_search_docs_tool,
    reciprocal_rank_fusion,
)
from investigator.graph import (
    FIRST_BUDGET,
    SECOND_BUDGET,
    _as_dict,
    _must_change,
    _tool_log_from_messages,
)
from investigator.llm import RunMeter, invoke_structured
from investigator.run_one import model_error_message
from investigator.schemas import CriticReview, ImpactReport, ScopeResult, TriageResult
from investigator.contract import contract_step, judge_contract
from investigator.second_opinion import double_check
from investigator.start_list import START_LIST_PREFIX, UNDECIDED_PREFIX, undecided_files
from investigator.scope import (
    apply_scope_rules,
    count_application_files,
    load_contract,
    sanitize_scope,
    set_close_call,
)
from investigator.tools import IMAGE_SUFFIXES, skip_file

ROOT = Path(__file__).resolve().parent
CHUNK_LINES = 60
CHUNK_OVERLAP = 10
RAG_TOP = 20
RAG_CACHE = ROOT / ".cache" / "rag_embeddings"
MAX_TRIES = 3
RETRY_WAIT = 20
STYLE_SUFFIXES = {".css", ".scss", ".less", ".sass"}
DB_SUFFIXES = {".db", ".sqlite", ".sqlite3"}
RAG_SUFFIXES = {".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".htm", ".md", ".rst", ".sh", ".txt"}
AREA_HELP = "Consider every area: API, web form, templates, browser code, tests, docs and other callers."
CHANGE_HELP = (
    "For each impact set change_needed: "
    "must_change: this file has to be edited for the request. "
    "check_only: the file is related, but it probably needs no edit."
)
# graph.py keeps these prompts inline, not as constants, so they are copied here unchanged.
TRIAGE_PROMPT = (
    "Classify the request as defect_or_change, question, or unclear. "
    "Do not decide contract scope. If unclear, write one clarifying question. "
    "If the human already answered, use that answer."
)
CRITIC_PROMPT = (
    "Name areas that were not checked: API, web form, templates, browser code, "
    "tests, docs, other callers. Do not invent files."
)
SCOPE_PROMPT = (
    "Judge the request against the whole contract. "
    "Do not count files. The application file count is given. "
    "Use needs_clarification only when the customer's request itself is unclear. "
    "A technical unknown is ours: choose the most likely verdict and put the unknown in unknown. "
    "If new work meets clause 2.4, the verdict is in_scope and cites 2.4. Otherwise it is new_work. "
    "Use only clause numbers and assumption IDs that appear in the contract. "
    "Verdict must be one of: defect, in_scope, new_work, needs_clarification, question."
)
SECOND_PASS_PREFIX = (
    "\n\nThis is a second pass. Open the gap files first. "
    "Do not read the same part of a file again. "
    "Keep every confirmed finding from the first pass; you may add more. "
    "You may change an earlier check_only finding to must_change if you give a reason and a quote.\n"
)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python evaluate.py")
    parser.add_argument("--version", required=True, choices=["llm", "rag", "agent", "guided", "improved"])
    parser.add_argument("--set", dest="set_name", required=True, choices=["practice", "scored", "followup", "final"])
    parser.add_argument("--run", type=int, default=1)
    return parser.parse_args(argv)


def load_requests(root: Path, set_name: str) -> list[dict[str, Any]]:
    path = root / "agent_input" / "change_requests.json"
    rows = json.loads(path.read_text(encoding="utf-8"))
    separate = {"practice", "followup", "final"}
    if set_name in separate:
        return [row for row in rows if row.get("set") == set_name]
    return [row for row in rows if row.get("set") not in separate]


def prediction_paths(root: Path, version: str, set_name: str, run: int) -> tuple[Path, Path]:
    folder = root / "predictions"
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{version}-{set_name}-run{run}"
    return folder / f"{stem}.json", folder / f"{stem}-details.json"


def read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def list_file_names(project_dir: Path) -> list[str]:
    names: list[str] = []
    for path in sorted(project_dir.rglob("*")):
        if path.is_file():
            names.append(path.resolve().relative_to(project_dir.resolve()).as_posix())
    return names


def read_readme(project_dir: Path) -> str:
    path = project_dir / "README.md"
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8")


def request_with_assumed(request: str, assumed: str) -> str:
    text = request
    if assumed:
        text += f"\nAssumed: {assumed}"
    return text


def skip_rag_file(path: Path) -> bool:
    if skip_file(path):
        return True
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES or suffix in STYLE_SUFFIXES or suffix in DB_SUFFIXES:
        return True
    if suffix not in RAG_SUFFIXES:
        return True
    return False


def split_chunks(text: str, size: int = CHUNK_LINES, overlap: int = CHUNK_OVERLAP) -> list[tuple[int, int, str]]:
    lines = text.splitlines()
    if not lines:
        return []
    step = max(1, size - overlap)
    chunks: list[tuple[int, int, str]] = []
    start = 0
    while start < len(lines):
        end = min(len(lines), start + size)
        chunks.append((start + 1, end, "\n".join(lines[start:end])))
        if end >= len(lines):
            break
        start += step
    return chunks


def load_rag_chunks(project_dir: Path) -> list[dict[str, Any]]:
    chunks: list[dict[str, Any]] = []
    root = project_dir.resolve()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or skip_rag_file(path):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except Exception:
            continue
        rel = path.resolve().relative_to(root).as_posix()
        for start, end, body in split_chunks(text):
            chunks.append({"path": rel, "start": start, "end": end, "text": body})
    return chunks


def piece_index_text(chunk: dict[str, Any]) -> str:
    return f"{chunk['path']}\n{chunk['text']}"


def _chunk_hash(chunk: dict[str, Any]) -> str:
    return hashlib.sha256(piece_index_text(chunk).encode("utf-8")).hexdigest()


def _cache_file(digest: str) -> Path:
    RAG_CACHE.mkdir(parents=True, exist_ok=True)
    return RAG_CACHE / f"{digest}.json"


def embed_chunks(chunks: list[dict[str, Any]], label: str) -> list[list[float]] | None:
    vectors: list[list[float] | None] = [None] * len(chunks)
    missing: list[int] = []
    for i, chunk in enumerate(chunks):
        digest = _chunk_hash(chunk)
        path = _cache_file(digest)
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, list) and data:
                    vectors[i] = [float(x) for x in data]
                    continue
            except Exception:
                pass
        missing.append(i)
    total = len(chunks)
    done = total - len(missing)
    print(f"Indexing {label}: {done}/{total} pieces from cache", flush=True)
    batch = 32
    for offset in range(0, len(missing), batch):
        group = missing[offset : offset + batch]
        texts = [piece_index_text(chunks[i]) for i in group]
        embedded = _embed_texts(texts)
        if embedded is None:
            print(f"Indexing {label}: embedding model unavailable, using BM25 only", flush=True)
            return None
        for i, vec in zip(group, embedded):
            vectors[i] = vec
            _cache_file(_chunk_hash(chunks[i])).write_text(json.dumps(vec), encoding="utf-8")
        done = total - len(missing) + min(offset + batch, len(missing))
        print(f"Indexing {label}: {done}/{total} pieces", flush=True)
    if any(v is None for v in vectors):
        return None
    return [v for v in vectors if v is not None]


def search_rag(chunks: list[dict[str, Any]], query: str, vectors: list[list[float]] | None) -> list[dict[str, Any]]:
    if not chunks:
        return []
    corpus = [_tokenize(piece_index_text(c)) or ["_"] for c in chunks]
    scores = BM25Okapi(corpus).get_scores(_tokenize(query) or ["_"])
    bm25 = sorted(range(len(chunks)), key=lambda i: float(scores[i]), reverse=True)
    ranks = [bm25]
    if vectors is not None:
        query_vecs = _embed_texts([query])
        if query_vecs is not None:
            dense_scores = [_cosine(query_vecs[0], vec) for vec in vectors]
            dense = sorted(range(len(chunks)), key=lambda i: dense_scores[i], reverse=True)
            ranks.append(dense)
    order = reciprocal_rank_fusion(ranks) if len(ranks) > 1 else ranks[0]
    return [chunks[i] for i in order[:RAG_TOP]]


def impacts_from_report(report: ImpactReport) -> list[dict[str, Any]]:
    return [item.model_dump() for item in report.impacts]


def must_files(impacts: list[dict[str, Any]]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for item in _must_change(impacts):
        rel = norm_path(str(item.get("file") or ""))
        if rel and rel not in seen:
            seen.add(rel)
            found.append(rel)
    return found


def check_only_files(impacts: list[dict[str, Any]]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for item in impacts:
        if str(item.get("change_needed") or "") != "check_only":
            continue
        rel = norm_path(str(item.get("file") or ""))
        if rel and rel not in seen:
            seen.add(rel)
            found.append(rel)
    return found


def missing_count(project_dir: Path, files: list[str]) -> int:
    n = 0
    for rel in files:
        path = project_dir / rel
        if not path.is_file():
            n += 1
    return n


def model_name_of(model: Any) -> str:
    return str(getattr(model, "model_name", None) or getattr(model, "model", None) or "")


def run_triage(model: Any, request: str, meter: RunMeter) -> TriageResult:
    return invoke_structured(
        model,
        TriageResult,
        [
            {"role": "system", "content": TRIAGE_PROMPT},
            {"role": "user", "content": f"Request:\n{request}"},
        ],
        meter=meter,
    )


def run_scope(
    model: Any,
    request: str,
    assumed: str,
    impacts: list[dict[str, Any]],
    database_change: str,
    database_change_reason: str,
    meter: RunMeter,
) -> dict[str, Any]:
    count = count_application_files(impacts)
    contract = load_contract()
    if contract_step() == "new":
        return judge_contract(
            lambda schema, messages: invoke_structured(model, schema, messages, meter=meter),
            request,
            assumed,
            impacts,
            database_change,
            database_change_reason,
            contract,
        )
    raw = invoke_structured(
        model,
        ScopeResult,
        [
            {"role": "system", "content": SCOPE_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Contract:\n{contract}\n\n"
                    f"Request:\n{request}\n"
                    f"Assumed:\n{assumed}\n"
                    f"Application file count (clause 1.3, counted in code): {count}\n"
                    f"database_change: {database_change or 'unsure'}\n"
                    f"database_change_reason: {database_change_reason or ''}\n"
                    f"Confirmed must_change impacts:\n{json.dumps(_must_change(impacts), ensure_ascii=False)}"
                ),
            },
        ],
        meter=meter,
    )
    cleaned = sanitize_scope(raw, contract)
    cleaned = apply_scope_rules(cleaned, count, database_change or "unsure", request_unclear=False)
    cleaned = set_close_call(cleaned, impacts)
    cleaned["application_file_count"] = str(count)
    return cleaned


def catalog_block(project_dir: Path) -> str:
    names = "\n".join(list_file_names(project_dir))
    readme = read_readme(project_dir)
    return f"README:\n{readme}\n\nFile names:\n{names}"


def run_llm_impacts(
    model: Any, request: str, assumed: str, project_dir: Path, meter: RunMeter
) -> ImpactReport:
    asked = request_with_assumed(request, assumed)
    return invoke_structured(
        model,
        ImpactReport,
        [
            {
                "role": "system",
                "content": (
                    "Name existing files this change would affect. "
                    "You only have the README and the list of file names. "
                    "Do not invent files. Prefer leaving a file out over guessing. "
                    + AREA_HELP
                    + " "
                    + CHANGE_HELP
                ),
            },
            {
                "role": "user",
                "content": f"Request:\n{asked}\n\n{catalog_block(project_dir)}",
            },
        ],
        meter=meter,
    )


def run_rag_impacts(
    model: Any,
    request: str,
    assumed: str,
    project_dir: Path,
    request_id: str,
    meter: RunMeter,
) -> tuple[ImpactReport, list[dict[str, Any]], float]:
    asked = request_with_assumed(request, assumed)
    index_started = time.perf_counter()
    chunks = load_rag_chunks(project_dir)
    vectors = embed_chunks(chunks, request_id)
    top = search_rag(chunks, asked, vectors)
    indexing_seconds = round(time.perf_counter() - index_started, 2)
    pieces = []
    received = []
    for chunk in top:
        pieces.append(f"{chunk['path']}:{chunk['start']}-{chunk['end']}\n{chunk['text']}")
        received.append({"path": chunk["path"], "start": chunk["start"], "end": chunk["end"]})
    report = invoke_structured(
        model,
        ImpactReport,
        [
            {
                "role": "system",
                "content": (
                    "Name existing files this change would affect. "
                    "You have the README, the list of file names, and the pieces below. "
                    "You may name a file from the list even if no piece shows it, "
                    "and you may leave the quote empty for such a file. "
                    "Prefer leaving a file out over guessing. "
                    + AREA_HELP
                    + " "
                    + CHANGE_HELP
                ),
            },
            {
                "role": "user",
                "content": (
                    f"Request:\n{asked}\n\n{catalog_block(project_dir)}\n\nPieces:\n\n"
                    + "\n\n".join(pieces)
                ),
            },
        ],
        meter=meter,
    )
    return report, received, indexing_seconds


def _critic_call(
    model: Any,
    request: str,
    impacts: list[dict[str, Any]],
    opened: list[str],
    unopened: list[str],
    removed: list[str],
    meter: RunMeter,
    critic_errors: list[str],
) -> list[str]:
    try:
        review = invoke_structured(
            model,
            CriticReview,
            [
                {"role": "system", "content": CRITIC_PROMPT},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "request": request,
                            "impacts": impacts,
                            "opened_files": opened,
                            "related_unopened": unopened,
                            "removed": removed,
                        },
                        ensure_ascii=False,
                    ),
                },
            ],
            meter=meter,
        )
        return list(review.unchecked_areas)
    except Exception as exc:
        msg = f"critic LLM failed: {exc}"[:200]
        critic_errors.append(msg)
        return [msg]


def run_agent_impacts(
    model: Any,
    request: str,
    assumed: str,
    project_dir: Path,
    meter: RunMeter,
) -> tuple[list[dict[str, Any]], str, str, int, list[str], list[str]]:
    extra = [make_search_docs_tool(project_dir)]
    text = request_with_assumed(request, assumed)
    result = investigate(
        model,
        project_dir,
        text,
        search_budget=FIRST_BUDGET,
        extra_tools=extra,
        system_prompt=SYSTEM_PROMPT,
    )
    meter.add_investigation(result.tokens, result.model_calls)
    tool_log = _tool_log_from_messages(result.messages)
    impacts = _as_dict(result.report)
    opened = opened_from_tool_log(tool_log)
    ranges = read_ranges_from_tool_log(tool_log)
    db_change = result.report.database_change
    db_reason = result.report.database_change_reason
    critic_errors: list[str] = []
    kept, removed = drop_bad_impacts(impacts, project_dir)
    first_impacts = kept
    must = _must_change(kept)
    unopened = related_unopened(project_dir, must, opened)
    areas = _critic_call(model, request, kept, opened, unopened, removed, meter, critic_errors)
    file_gaps = unopened[:8]
    _ = trim_not_verified(list(result.report.not_verified) + file_gaps + areas + removed)
    if file_gaps:
        second_request = (
            text
            + SECOND_PASS_PREFIX
            + f"Gap files to open first: {json.dumps(file_gaps, ensure_ascii=False)}\n"
            f"First findings: {json.dumps(kept, ensure_ascii=False)}\n"
            f"Files already read (path:start_line): {json.dumps(ranges, ensure_ascii=False)}"
        )
        second = investigate(
            model,
            project_dir,
            second_request,
            search_budget=SECOND_BUDGET,
            extra_tools=extra,
            system_prompt=SYSTEM_PROMPT,
            prior_reads=ranges,
        )
        meter.add_investigation(second.tokens, second.model_calls)
        new_log = _tool_log_from_messages(second.messages)
        tool_log = tool_log + new_log
        impacts = merge_impacts(first_impacts, _as_dict(second.report))
        opened = list(dict.fromkeys(opened + opened_from_tool_log(new_log)))
        if db_change in {"yes", "no"} and second.report.database_change == "unsure":
            pass
        else:
            db_change = second.report.database_change
            db_reason = second.report.database_change_reason
        kept, removed = drop_bad_impacts(impacts, project_dir)
        kept = merge_impacts(first_impacts, kept)
        kept, removed_again = drop_bad_impacts(kept, project_dir)
        removed.extend(removed_again)
        unopened = related_unopened(project_dir, _must_change(kept), opened)
        _critic_call(model, request, kept, opened, unopened, removed, meter, critic_errors)
    return kept, db_change, db_reason, len(tool_log), opened, critic_errors


def existing_suggestions(report: ImpactReport, project_dir: Path) -> list[dict[str, Any]]:
    return [
        item for item in impacts_from_report(report) if (project_dir / norm_path(str(item.get("file") or ""))).is_file()
    ]


def suggest_files(model: Any, request: str, project_dir: Path, request_id: str, meter: RunMeter) -> list[dict[str, Any]]:
    """The first search of the improved agent in the app: the same search as in the rag version."""
    report, _pieces, _seconds = run_rag_impacts(model, request, "", project_dir, request_id, meter)
    return existing_suggestions(report, project_dir)


def run_guided_impacts(
    model: Any,
    request: str,
    assumed: str,
    project_dir: Path,
    request_id: str,
    meter: RunMeter,
) -> dict[str, Any]:
    """rag suggests the files, then the unchanged agent checks each one and looks for more.

    Same agent, tools, limits, reviewer and rules as run_agent_impacts. New: the starting list in the request,
    and a check in plain code that the agent decided on every suggested file.
    """
    report, pieces, indexing_seconds = run_rag_impacts(model, request, assumed, project_dir, request_id, meter)
    suggestions = existing_suggestions(report, project_dir)
    suggested_must = must_files(suggestions)
    start_list = [
        {
            "file": norm_path(str(item.get("file") or "")),
            "why": str(item.get("reason") or ""),
        }
        for item in suggestions
    ]

    extra = [make_search_docs_tool(project_dir)]
    text = request_with_assumed(request, assumed)
    if start_list:
        text += START_LIST_PREFIX + json.dumps(start_list, ensure_ascii=False)
    first = investigate(
        model,
        project_dir,
        text,
        search_budget=FIRST_BUDGET,
        extra_tools=extra,
        system_prompt=SYSTEM_PROMPT,
    )
    meter.add_investigation(first.tokens, first.model_calls)
    tool_log = _tool_log_from_messages(first.messages)
    opened = opened_from_tool_log(tool_log)
    ranges = read_ranges_from_tool_log(tool_log)
    db_change = first.report.database_change
    db_reason = first.report.database_change_reason
    errors: list[str] = []
    first_impacts, removed = drop_bad_impacts(_as_dict(first.report), project_dir)
    kept = first_impacts
    open_items = undecided_files(suggested_must, kept)
    undecided_after_first = list(open_items)
    unopened = related_unopened(project_dir, _must_change(kept), opened)
    _critic_call(model, request, kept, opened, unopened, removed, meter, errors)
    gaps = list(dict.fromkeys(open_items + unopened))[:8]
    if gaps:
        second_request = (
            text
            + SECOND_PASS_PREFIX
            + (UNDECIDED_PREFIX + json.dumps(open_items, ensure_ascii=False) + "\n" if open_items else "")
            + f"Gap files to open first: {json.dumps(gaps, ensure_ascii=False)}\n"
            f"First findings: {json.dumps(kept, ensure_ascii=False)}\n"
            f"Files already read (path:start_line): {json.dumps(ranges, ensure_ascii=False)}"
        )
        second = investigate(
            model,
            project_dir,
            second_request,
            search_budget=SECOND_BUDGET,
            extra_tools=extra,
            system_prompt=SYSTEM_PROMPT,
            # A file without a decision may be read again, otherwise the agent could not quote it.
            prior_reads=[item for item in ranges if item.rsplit(":", 1)[0] not in set(open_items)],
        )
        meter.add_investigation(second.tokens, second.model_calls)
        new_log = _tool_log_from_messages(second.messages)
        tool_log = tool_log + new_log
        opened = list(dict.fromkeys(opened + opened_from_tool_log(new_log)))
        if not (db_change in {"yes", "no"} and second.report.database_change == "unsure"):
            db_change = second.report.database_change
            db_reason = second.report.database_change_reason
        merged, removed = drop_bad_impacts(merge_impacts(first_impacts, _as_dict(second.report)), project_dir)
        kept = merged
        unopened = related_unopened(project_dir, _must_change(kept), opened)
        _critic_call(model, request, kept, opened, unopened, removed, meter, errors)

    # Never lose a suggested file in silence. Without a decision it stays, but only with a real quote.
    undecided = undecided_files(suggested_must, kept)
    waiting = [item for item in suggestions if norm_path(str(item.get("file") or "")) in set(undecided)]
    proven, _unproven = drop_bad_impacts(waiting, project_dir)
    for item in proven:
        item["reason"] = f"Suggested by the first search, the agent did not decide: {item.get('reason') or ''}".strip()
    kept = merge_impacts(kept, proven)
    return {
        "impacts": kept,
        "db_change": db_change,
        "db_reason": db_reason,
        "tool_calls": len(tool_log),
        "opened": opened,
        "errors": errors,
        "pieces": pieces,
        "indexing_seconds": indexing_seconds,
        "guided": {
            "suggested_must_change": suggested_must,
            "suggested_check_only": check_only_files(suggestions),
            "undecided_after_first_pass": undecided_after_first,
            "undecided_at_the_end": undecided,
            "kept_without_decision": must_files(proven),
        },
    }


def empty_prediction(verdict: str = "") -> dict[str, Any]:
    return {"files": [], "verdict": verdict, "clauses": [], "assumptions": []}


def prediction_from_scope(files: list[str], scope: dict[str, Any]) -> dict[str, Any]:
    return {
        "files": files,
        "verdict": str(scope.get("verdict") or ""),
        "clauses": list(scope.get("clauses") or []),
        "assumptions": list(scope.get("broken_assumptions") or []),
    }


def details_row(
    impacts: list[dict[str, Any]],
    meter: RunMeter,
    seconds: float,
    tool_calls: int,
    errors: list[str],
    missing: int,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    tokens = meter.as_dict()
    row = {
        "check_only": check_only_files(impacts),
        "reasons": [
            {
                "file": norm_path(str(item.get("file") or "")),
                "change_needed": str(item.get("change_needed") or "must_change"),
                "reason": str(item.get("reason") or ""),
            }
            for item in impacts
        ],
        "tokens": tokens,
        "seconds": seconds,
        "indexing_seconds": 0.0,
        "model_calls": tokens.get("model_calls", 0),
        "tool_calls": tool_calls,
        "errors": errors,
        "missing_files": missing,
        "model": "",
        "start_time": "",
        "triage_kind": "",
        "triage_assumed": "",
        "scope_reason": "",
        "close_call": "",
        "tries": 1,
        "rag_pieces": [],
        "opened_files": [],
    }
    if extra:
        row.update(extra)
    return row


def evaluate_one(
    version: str,
    row: dict[str, Any],
    model: Any,
    root: Path,
) -> tuple[dict[str, Any], dict[str, Any]]:
    request_id = str(row["id"])
    request = str(row["request"])
    project_dir = root / "snapshots" / request_id
    meter = RunMeter()
    started = time.perf_counter()
    start_time = datetime.now(timezone.utc).isoformat()
    extra_base = {
        "model": model_name_of(model),
        "start_time": start_time,
    }
    triage = run_triage(model, request, meter)
    assumed = triage.assumed or ""
    extra_base["triage_kind"] = triage.kind
    extra_base["triage_assumed"] = assumed
    if triage.kind == "unclear":
        seconds = round(time.perf_counter() - started, 2)
        pred = empty_prediction("needs_clarification")
        detail = details_row([], meter, seconds, 0, [], 0, extra_base)
        return pred, detail
    if triage.kind == "question":
        seconds = round(time.perf_counter() - started, 2)
        pred = empty_prediction("question")
        detail = details_row([], meter, seconds, 0, [], 0, extra_base)
        return pred, detail
    tool_calls = 0
    db_change = "unsure"
    db_reason = ""
    indexing_seconds = 0.0
    rag_pieces: list[dict[str, Any]] = []
    opened_files: list[str] = []
    critic_errors: list[str] = []
    if version == "llm":
        report = run_llm_impacts(model, request, assumed, project_dir, meter)
        impacts = impacts_from_report(report)
        db_change = report.database_change
        db_reason = report.database_change_reason
    elif version == "rag":
        report, rag_pieces, indexing_seconds = run_rag_impacts(
            model, request, assumed, project_dir, request_id, meter
        )
        impacts = impacts_from_report(report)
        db_change = report.database_change
        db_reason = report.database_change_reason
    elif version in {"guided", "improved"}:
        result = run_guided_impacts(model, request, assumed, project_dir, request_id, meter)
        impacts, db_change, db_reason = result["impacts"], result["db_change"], result["db_reason"]
        tool_calls, opened_files, critic_errors = result["tool_calls"], result["opened"], result["errors"]
        rag_pieces, indexing_seconds = result["pieces"], result["indexing_seconds"]
        extra_base["guided"] = result["guided"]
    else:
        impacts, db_change, db_reason, tool_calls, opened_files, critic_errors = run_agent_impacts(
            model, request, assumed, project_dir, meter
        )
    files = must_files(impacts)
    reported = files + check_only_files(impacts)
    scope = run_scope(model, request, assumed, impacts, db_change, db_reason, meter)
    asked: list[str] = []
    if version == "improved":
        extra_base["first_contract_answer"] = str(scope.get("verdict") or "")
        scope = double_check(
            lambda schema, messages: invoke_structured(model, schema, messages, meter=meter),
            scope,
            request,
            assumed,
            impacts,
            db_change,
            db_reason,
        )
        extra_base["double_check"] = dict(scope.get("double_check") or {})
        check = extra_base["double_check"]
        if check.get("status") in {"question", "open"}:
            asked = [check.get("if_yes"), check.get("if_no"), check.get("other"), scope.get("verdict")]
            asked = list(dict.fromkeys(str(item) for item in asked if item))
    total = time.perf_counter() - started
    seconds = round(max(0.0, total - indexing_seconds), 2)
    pred = prediction_from_scope(files, scope)
    if asked:
        pred["asked"] = asked
    extra = {
        **extra_base,
        "scope_reason": str(scope.get("reason") or ""),
        "close_call": str(scope.get("close_call") or "false"),
        "database_change": db_change,
        "contract_step": str(scope.get("contract_step") or "old"),
        "contract_parts": list(scope.get("parts") or []),
        "indexing_seconds": indexing_seconds,
        "rag_pieces": rag_pieces,
        "opened_files": opened_files,
    }
    detail = details_row(
        impacts,
        meter,
        seconds,
        tool_calls,
        list(critic_errors),
        missing_count(project_dir, reported),
        extra,
    )
    return pred, detail


def evaluate_set(
    version: str,
    set_name: str,
    run: int,
    *,
    model: Any | None = None,
    root: Path | None = None,
    requests: list[dict[str, Any]] | None = None,
    retry_wait: float = RETRY_WAIT,
) -> tuple[Path, Path]:
    root = root or ROOT
    model = model or get_model()
    rows = requests if requests is not None else load_requests(root, set_name)
    pred_path, detail_path = prediction_paths(root, version, set_name, run)
    predictions = read_json(pred_path)
    details = read_json(detail_path)
    unfinished: list[str] = []
    for row in rows:
        request_id = str(row["id"])
        if request_id in predictions:
            print(f"Skip {request_id}: already finished", flush=True)
            continue
        print(f"Run {version} {request_id}", flush=True)
        tries = 0
        last_err = ""
        work_seconds = 0.0
        indexing_seconds = 0.0
        start_time = datetime.now(timezone.utc).isoformat()
        succeeded = False
        while tries < MAX_TRIES:
            tries += 1
            attempt_started = time.perf_counter()
            try:
                pred, detail = evaluate_one(version, row, model, root)
                work_seconds += time.perf_counter() - attempt_started
                indexing_seconds = float(detail.get("indexing_seconds") or 0)
                detail["tries"] = tries
                detail["seconds"] = round(max(0.0, work_seconds - indexing_seconds), 2)
                detail["start_time"] = detail.get("start_time") or start_time
                predictions[request_id] = pred
                details[request_id] = detail
                write_json(pred_path, predictions)
                write_json(detail_path, details)
                print(f"Saved {request_id}", flush=True)
                succeeded = True
                break
            except Exception as exc:
                work_seconds += time.perf_counter() - attempt_started
                last_err = model_error_message(exc)
                print(f"Error {request_id} try {tries}: {last_err}", flush=True)
                if tries < MAX_TRIES:
                    time.sleep(retry_wait)
        if not succeeded:
            details[request_id] = details_row(
                [],
                RunMeter(),
                round(work_seconds, 2),
                0,
                [last_err],
                0,
                {
                    "model": model_name_of(model),
                    "start_time": start_time,
                    "tries": tries,
                },
            )
            write_json(detail_path, details)
            unfinished.append(request_id)
    print("Unfinished requests: " + (", ".join(unfinished) if unfinished else "none"), flush=True)
    return pred_path, detail_path


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    pred_path, detail_path = evaluate_set(args.version, args.set_name, args.run)
    print(f"Wrote {pred_path.as_posix()}", flush=True)
    print(f"Wrote {detail_path.as_posix()}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
