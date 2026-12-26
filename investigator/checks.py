from __future__ import annotations

import json
import re
from pathlib import Path

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from investigator.schemas import Impact, ImpactReport
from investigator.tools import resolve_in_project

EVIDENCE_TOOLS = {"list_files", "search_code", "read_file", "search_docs", "past_decisions"}
SEARCH_HIT = re.compile(r"^(.+):(\d+): ")
MIN_TOOL_RESULTS = 6
MIN_READS = 3


def squeeze(text: str) -> str:
    return "".join(text.split())


def norm_path(path: str) -> str:
    return path.strip().replace("\\", "/").lstrip("./")


EMPTY_RESULT_MARKERS = (
    "file not found",
    "no matches",
    "no files matched",
    "too many files",
    "you already did this",
    "call one tool at a time",
    "searching is over",
    "refused:",
    "tool error",
    "could not",
)


def tool_call_key(name: str, args: object) -> str:
    if not isinstance(args, dict):
        args = {"_": str(args)}
    return name + ":" + json.dumps(args, sort_keys=True, default=str)


def is_successful_tool_result(msg: BaseMessage) -> bool:
    if not isinstance(msg, ToolMessage) or getattr(msg, "name", None) not in EVIDENCE_TOOLS:
        return False
    if getattr(msg, "status", None) == "error":
        return False
    content = msg.content if isinstance(msg.content, str) else str(msg.content)
    low = content.lower()
    return not any(marker in low for marker in EMPTY_RESULT_MARKERS)


def successful_tool_stats(messages: list[BaseMessage]) -> tuple[int, int]:
    n = reads = 0
    for msg in messages:
        if not is_successful_tool_result(msg):
            continue
        n += 1
        if msg.name == "read_file":
            reads += 1
    return n, reads


def evidence_ready(messages: list[BaseMessage]) -> bool:
    n, reads = successful_tool_stats(messages)
    return n >= MIN_TOOL_RESULTS and reads >= MIN_READS


def _call_map(messages: list[BaseMessage]) -> dict[str, dict]:
    found: dict[str, dict] = {}
    for msg in messages:
        if not isinstance(msg, AIMessage):
            continue
        for call in msg.tool_calls or []:
            cid = call.get("id")
            if cid:
                found[cid] = call
    return found


def files_from_tool_results(messages: list[BaseMessage]) -> set[str]:
    calls = _call_map(messages)
    files: set[str] = set()
    for msg in messages:
        if not is_successful_tool_result(msg):
            continue
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        call = calls.get(getattr(msg, "tool_call_id", "") or "")
        args = (call or {}).get("args") or {}
        if msg.name == "read_file":
            path = args.get("path")
            if path:
                files.add(norm_path(str(path)))
        elif msg.name == "list_files":
            for line in content.splitlines():
                line = line.strip()
                if line and not line.lower().startswith("no files"):
                    files.add(norm_path(line))
        elif msg.name == "search_code":
            for line in content.splitlines():
                hit = SEARCH_HIT.match(line)
                if hit:
                    files.add(norm_path(hit.group(1)))
        elif msg.name == "search_docs":
            for line in content.splitlines():
                hit = SEARCH_HIT.match(line)
                if hit:
                    files.add(norm_path(hit.group(1)))
    return files


def quote_in_file(project_dir: Path, rel: str, quote: str) -> bool:
    if not squeeze(quote):
        return False
    resolved = resolve_in_project(project_dir, rel)
    if isinstance(resolved, str) or not resolved.is_file():
        return False
    try:
        text = resolved.read_text(encoding="utf-8")
    except Exception:
        return False
    return squeeze(quote) in squeeze(text)


def impact_problems(impact: Impact, project_dir: Path, seen: set[str]) -> list[str]:
    rel = norm_path(impact.file)
    problems: list[str] = []
    resolved = resolve_in_project(project_dir, rel)
    exists = not isinstance(resolved, str) and resolved.is_file()
    if not exists:
        problems.append(f"{rel}: file does not exist")
    if rel not in seen:
        problems.append(f"{rel}: did not appear in a tool result this run")
    if exists and not quote_in_file(project_dir, rel, impact.quote):
        problems.append(f"{rel}: quote not found in the file")
    return problems


def report_problems(report: ImpactReport, messages: list[BaseMessage], project_dir: Path) -> list[str]:
    seen = files_from_tool_results(messages)
    found: list[str] = []
    for impact in report.impacts:
        found.extend(impact_problems(impact, project_dir, seen))
    return found


def strip_bad_impacts(report: ImpactReport, messages: list[BaseMessage], project_dir: Path) -> ImpactReport:
    seen = files_from_tool_results(messages)
    kept: list[Impact] = []
    extra = list(report.not_verified)
    for impact in report.impacts:
        problems = impact_problems(impact, project_dir, seen)
        if problems:
            extra.append("; ".join(problems))
        else:
            kept.append(impact)
    return ImpactReport(
        impacts=kept,
        not_verified=extra[:8],
        summary=report.summary,
        database_change=report.database_change,
        database_change_reason=report.database_change_reason,
    )
