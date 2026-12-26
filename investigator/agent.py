from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage

from investigator.schemas import ImpactReport
from investigator.tools import make_tools

SYSTEM_PROMPT = """You investigate how a change request would affect an existing codebase.

Use the tools. After each finding, follow the leads: who calls this? where else is the same rule applied? which screens, API, background commands, emails, docs and tests touch it?

Report existing files only. Quote exact text from the file. Prefer leaving a file out over guessing.

When you are done, return an ImpactReport. Put areas you did not check in not_verified."""

EVIDENCE_TOOLS = {"list_files", "search_code", "read_file"}


def build_investigator(model: Any, project_dir: str | Path):
    return create_agent(
        model,
        tools=make_tools(project_dir),
        system_prompt=SYSTEM_PROMPT,
        middleware=[
            ToolCallLimitMiddleware(run_limit=25, exit_behavior="continue"),
            ModelCallLimitMiddleware(run_limit=30, exit_behavior="end"),
        ],
        response_format=ToolStrategy(ImpactReport),
    )


def evidence_summary(messages: list[BaseMessage]) -> str:
    chunks: list[str] = []
    for msg in messages:
        name = getattr(msg, "name", None)
        if name not in EVIDENCE_TOOLS:
            continue
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        if len(content) > 4000:
            content = content[:4000] + "\n...(cut)"
        chunks.append(f"## {name}\n{content}")
    return "\n\n".join(chunks) if chunks else "No tool results."


def fallback_report(model: Any, request: str, messages: list[BaseMessage]) -> ImpactReport:
    evidence = evidence_summary(messages)
    structured = model.with_structured_output(ImpactReport, method="function_calling")
    return structured.invoke(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    "Change request:\n"
                    f"{request}\n\n"
                    "Evidence gathered from tools (summary, not the raw message list):\n"
                    f"{evidence}\n\n"
                    "Fill in ImpactReport from this evidence only. Existing files, exact quotes. "
                    "Leave a file out rather than guess. List unchecked areas in not_verified."
                ),
            },
        ]
    )


def investigate(
    model: Any,
    project_dir: str | Path,
    request: str,
    on_message: Callable[[BaseMessage], None] | None = None,
) -> tuple[ImpactReport | None, list[BaseMessage]]:
    agent = build_investigator(model, project_dir)
    seen = 0
    final: dict[str, Any] | None = None
    for state in agent.stream(
        {"messages": [{"role": "user", "content": request}]},
        stream_mode="values",
    ):
        final = state
        messages = state.get("messages") or []
        if on_message:
            for msg in messages[seen:]:
                on_message(msg)
        seen = len(messages)
    if final is None:
        return None, []
    messages = list(final.get("messages") or [])
    report = final.get("structured_response")
    if report is None:
        report = fallback_report(model, request, messages)
    return report, messages


def is_project_tool_call(msg: BaseMessage) -> list[dict[str, Any]]:
    if not isinstance(msg, AIMessage):
        return []
    return [tc for tc in (msg.tool_calls or []) if tc.get("name") in EVIDENCE_TOOLS]


def is_tool_result(msg: BaseMessage) -> bool:
    return isinstance(msg, ToolMessage) and getattr(msg, "name", None) in EVIDENCE_TOOLS
