from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolRetryMiddleware
from langchain.agents.middleware.types import AgentMiddleware, ModelRequest, ModelResponse
from langchain.agents.structured_output import ToolStrategy
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.errors import GraphBubbleUp

from investigator.checks import (
    EVIDENCE_TOOLS,
    MIN_READS,
    MIN_TOOL_RESULTS,
    evidence_ready,
    report_problems,
    strip_bad_impacts,
    successful_tool_stats,
    tool_call_key,
)
from investigator.schemas import ImpactReport
from investigator.tools import make_tools

SYSTEM_PROMPT = """You investigate how a change request would affect an existing codebase.

Use the tools. After each finding, follow the leads: who calls this? where else is the same rule applied? which screens, API, background commands, emails, docs and tests touch it?

Search, then read files before you quote them. Report existing files only. Quote exact text from the file. Prefer leaving a file out over guessing.

For each impact set change_needed:
- must_change: this file has to be edited for the request.
- check_only: the file is related, but it probably needs no edit.

If the request needs a value or behaviour that does not exist yet, find where it would be calculated, where it would be formatted, and where it would be shown. Mark each of those files must_change if it needs an edit, and include the tests that cover them.

Set database_change to yes, no or unsure, with a short reason based on the code.

When you have enough evidence, return an ImpactReport. Put at most 8 short unchecked items in not_verified."""

SEARCH_OVER = (
    "Searching is over. The tool budget is used up. "
    "You must now submit ImpactReport. Do not call list_files, search_code, read_file, "
    "search_docs, past_decisions, or any other search tool."
)

EARLY_REPORT = (
    f"ImpactReport is not available yet. You need at least {MIN_TOOL_RESULTS} successful "
    f"tool results, including at least {MIN_READS} read_file results. Keep investigating."
)

ALLOWED_TOOLS = (
    "Allowed tools and arguments: "
    "list_files(pattern); "
    "search_code(text, file_pattern='**/*'); "
    "read_file(path, start_line=1); "
    "search_docs(question); "
    "past_decisions(text); "
    "ImpactReport for the final answer. "
    "Do not invent other tool names or argument names."
)

SEARCH_BUDGET = 25
UNCHECKED_AREAS = [
    "screens",
    "API",
    "background commands",
    "emails",
    "docs",
    "tests",
]


REPEAT_NOTICE = "You already did this. Try something different."


@dataclass
class Investigation:
    report: ImpactReport
    messages: list[BaseMessage]
    fallback_used: bool
    fallback_reason: str | None
    error: str | None
    tokens: dict[str, int] = field(default_factory=lambda: {"input": 0, "output": 0, "total": 0})
    model_name: str = ""
    model_calls: int = 0
    refused_reports: int = 0
    model_errors: list[str] = field(default_factory=list)


def evidence_tool_count(messages: list[BaseMessage]) -> int:
    return sum(
        1
        for msg in messages
        if isinstance(msg, ToolMessage) and getattr(msg, "name", None) in EVIDENCE_TOOLS
    )


def short_error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:300]


TRANSIENT_WAITS = (2, 5, 10)
TRANSIENT_STATUSES = {429, 500, 502, 503}
NO_RETRY_STATUSES = {400, 404}


def http_status(exc: BaseException) -> int | None:
    for attr in ("status_code", "http_status"):
        val = getattr(exc, attr, None)
        if isinstance(val, int) and val >= 400:
            return val
    body = getattr(exc, "body", None)
    if isinstance(body, dict):
        code = body.get("code")
        if isinstance(code, int) and code >= 400:
            return code
    text = str(exc)
    match = re.search(r"(?:error code|status(?:\s*code)?)\D*(429|500|502|503|400|404)", text, re.I)
    if match:
        return int(match.group(1))
    return None


def is_timeout_error(exc: BaseException) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    text = str(exc).lower()
    return "timeout" in text or "timed out" in text


def is_transient_error(exc: BaseException) -> bool:
    status = http_status(exc)
    if status in NO_RETRY_STATUSES:
        return False
    if status in TRANSIENT_STATUSES:
        return True
    return is_timeout_error(exc)


def usage_from_message(msg: Any) -> tuple[int, int]:
    usage = getattr(msg, "usage_metadata", None) or {}
    inn = int(usage.get("input_tokens") or 0)
    out = int(usage.get("output_tokens") or 0)
    if inn or out:
        return inn, out
    meta = getattr(msg, "response_metadata", None) or {}
    tu = meta.get("token_usage") or meta.get("usage") or {}
    return (
        int(tu.get("prompt_tokens") or tu.get("input_tokens") or 0),
        int(tu.get("completion_tokens") or tu.get("output_tokens") or 0),
    )


def count_tokens(messages: list[BaseMessage]) -> dict[str, int]:
    inn = out = 0
    for msg in messages:
        i, o = usage_from_message(msg)
        inn += i
        out += o
    return {"input": inn, "output": out, "total": inn + out}


def merge_tokens(*parts: dict[str, int]) -> dict[str, int]:
    inn = sum(p.get("input", 0) for p in parts)
    out = sum(p.get("output", 0) for p in parts)
    return {"input": inn, "output": out, "total": inn + out}


class TokenCallback(BaseCallbackHandler):
    """Counts tokens from every model call that finishes, including before a later failure."""

    def __init__(self) -> None:
        super().__init__()
        self.input_tokens = 0
        self.output_tokens = 0

    def on_llm_end(self, response: Any, **kwargs: Any) -> None:
        llm_output = getattr(response, "llm_output", None) or {}
        usage = llm_output.get("token_usage") or llm_output.get("usage") or {}
        inn = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
        out = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
        if not inn and not out:
            for gens in getattr(response, "generations", None) or []:
                for gen in gens:
                    i, o = usage_from_message(getattr(gen, "message", None))
                    inn += i
                    out += o
        self.input_tokens += inn
        self.output_tokens += out

    def as_dict(self) -> dict[str, int]:
        return {
            "input": self.input_tokens,
            "output": self.output_tokens,
            "total": self.input_tokens + self.output_tokens,
        }


def empty_report() -> ImpactReport:
    return ImpactReport(
        impacts=[],
        not_verified=list(UNCHECKED_AREAS),
        summary="Could not produce a report after the model failed.",
    )


def tool_correction_message(exc: BaseException) -> str:
    return (
        f"The last tool call was rejected ({short_error(exc)}). "
        f"{ALLOWED_TOOLS} Fix the call and continue. Do not stop."
    )


class InvestigatorGuardMiddleware(AgentMiddleware):
    """Evidence first, report checks, transient retries, and search budget."""

    def __init__(
        self,
        project_dir: str | Path,
        search_budget: int = SEARCH_BUDGET,
        prior_reads: list[str] | None = None,
    ) -> None:
        super().__init__()
        self.project_dir = Path(project_dir).resolve()
        self.search_budget = search_budget
        self.prior_reads = set(prior_reads or [])
        self.tokens = {"input": 0, "output": 0, "total": 0}
        self.report_refusals = 0
        self.budget_used = 0
        self.model_calls = 0
        self.seen_calls: dict[str, str] = {}
        self.model_errors: list[str] = []

    def wrap_model_call(self, request: ModelRequest, handler):
        current = self._prepare(request)
        waits_used = 0
        while True:
            try:
                self.model_calls += 1
                response = handler(current)
                self._note_tokens(response)
                response = self._answer_early_report(current, response)
                return self._check_report(current, response)
            except GraphBubbleUp:
                raise
            except Exception as exc:
                self.model_errors.append(short_error(exc))
                if is_transient_error(exc) and waits_used < len(TRANSIENT_WAITS):
                    time.sleep(TRANSIENT_WAITS[waits_used])
                    waits_used += 1
                    continue
                raise

    def wrap_tool_call(self, request, handler):
        name = (request.tool_call or {}).get("name")
        args = (request.tool_call or {}).get("args") or {}
        call_id = (request.tool_call or {}).get("id") or ""
        messages = (request.state or {}).get("messages") or []
        if name == "ImpactReport" and not self._may_report(messages):
            return ToolMessage(
                content=EARLY_REPORT,
                tool_call_id=call_id,
                name="ImpactReport",
                status="error",
            )
        if name not in EVIDENCE_TOOLS:
            try:
                return handler(request)
            except GraphBubbleUp:
                raise
            except Exception as exc:
                return ToolMessage(
                    content=f"Tool error: {short_error(exc)}. {ALLOWED_TOOLS}",
                    tool_call_id=call_id,
                    name=name or "unknown",
                    status="error",
                )
        if self.budget_used >= self.search_budget:
            return ToolMessage(content=SEARCH_OVER, tool_call_id=call_id, name=name)
        if name == "read_file":
            path = str(args.get("path") or "").replace("\\", "/").lstrip("./")
            start = str(args.get("start_line") or 1)
            read_key = f"{path}:{start}"
            if read_key in self.prior_reads:
                return ToolMessage(
                    content="You already read this part of the file. Open a different file or a later start_line.",
                    tool_call_id=call_id,
                    name=name,
                    status="error",
                )
        key = tool_call_key(name or "", args)
        if key in self.seen_calls:
            prev = self.seen_calls[key]
            short = prev if len(prev) <= 400 else prev[:400] + "..."
            return ToolMessage(
                content=f"{REPEAT_NOTICE}\n{short}",
                tool_call_id=call_id,
                name=name,
                status="error",
            )
        try:
            result = handler(request)
        except GraphBubbleUp:
            raise
        except Exception as exc:
            return ToolMessage(
                content=f"Tool error: {short_error(exc)}. {ALLOWED_TOOLS}",
                tool_call_id=call_id,
                name=name or "unknown",
                status="error",
            )
        content = result.content if isinstance(result, ToolMessage) else str(result)
        self.seen_calls[key] = content if isinstance(content, str) else str(content)
        if name == "read_file":
            path = str(args.get("path") or "").replace("\\", "/").lstrip("./")
            start = str(args.get("start_line") or 1)
            self.prior_reads.add(f"{path}:{start}")
        self.budget_used += 1
        return result

    def _may_report(self, messages: list[BaseMessage]) -> bool:
        return evidence_ready(messages) or self.budget_used >= self.search_budget

    def _prepare(self, request: ModelRequest) -> ModelRequest:
        request = self._close_search_if_needed(request)
        settings = dict(request.model_settings or {})
        settings.pop("parallel_tool_calls", None)
        settings.pop("require_parameters", None)
        request = request.override(model_settings=settings)
        if self._may_report(request.messages):
            return request
        tools = [t for t in request.tools if getattr(t, "name", None) != "ImpactReport"]
        return request.override(response_format=None, tool_choice="any", tools=tools)

    def _as_response(self, response: Any) -> ModelResponse:
        if isinstance(response, AIMessage):
            return ModelResponse(result=[response])
        return response

    def _answer_early_report(self, request: ModelRequest, response: Any) -> Any:
        response = self._as_response(response)
        if self._may_report(request.messages) or getattr(response, "structured_response", None) is not None:
            return response
        msgs = list(getattr(response, "result", None) or [])
        answered_ids = {
            m.tool_call_id
            for m in msgs
            if isinstance(m, ToolMessage) and m.name == "ImpactReport"
        }
        extra: list[ToolMessage] = []
        for msg in msgs:
            if not isinstance(msg, AIMessage):
                continue
            for call in msg.tool_calls or []:
                if call.get("name") != "ImpactReport":
                    continue
                cid = call.get("id") or ""
                if cid in answered_ids:
                    continue
                extra.append(
                    ToolMessage(
                        content=EARLY_REPORT,
                        tool_call_id=cid,
                        name="ImpactReport",
                        status="error",
                    )
                )
        if extra:
            return ModelResponse(result=msgs + extra, structured_response=None)
        return response

    def _check_report(self, request: ModelRequest, response: Any) -> Any:
        if isinstance(response, AIMessage):
            response = ModelResponse(result=[response])
        report = getattr(response, "structured_response", None)
        if not isinstance(report, ImpactReport):
            return response
        prior = list(request.messages) + list(getattr(response, "result", None) or [])
        problems = report_problems(report, prior, self.project_dir)
        if not problems:
            return response
        if self.report_refusals < 2:
            self.report_refusals += 1
            return ModelResponse(result=self._error_messages(response, problems), structured_response=None)
        cleaned = strip_bad_impacts(report, prior, self.project_dir)
        return ModelResponse(result=list(getattr(response, "result", None) or []), structured_response=cleaned)

    def _error_messages(self, response: Any, problems: list[str]) -> list[BaseMessage]:
        err = "ImpactReport rejected:\n" + "\n".join(f"- {p}" for p in problems)
        err += "\nUse tool evidence only. Do not invent files or quotes."
        msgs: list[BaseMessage] = []
        answered = False
        for msg in getattr(response, "result", None) or []:
            if isinstance(msg, ToolMessage) and msg.name == "ImpactReport":
                msgs.append(
                    ToolMessage(
                        content=err,
                        tool_call_id=msg.tool_call_id,
                        name="ImpactReport",
                        status="error",
                    )
                )
                answered = True
            else:
                msgs.append(msg)
        if not answered:
            for msg in msgs:
                if not isinstance(msg, AIMessage):
                    continue
                for call in msg.tool_calls or []:
                    if call.get("name") == "ImpactReport":
                        msgs.append(
                            ToolMessage(
                                content=err,
                                tool_call_id=call.get("id") or "",
                                name="ImpactReport",
                                status="error",
                            )
                        )
        return msgs

    def _note_tokens(self, response: Any) -> None:
        messages = getattr(response, "result", None)
        if not messages:
            return
        self.tokens = merge_tokens(self.tokens, count_tokens(list(messages)))

    def _close_search_if_needed(self, request: ModelRequest) -> ModelRequest:
        if self.budget_used < self.search_budget:
            return request
        tools = [t for t in request.tools if getattr(t, "name", None) not in EVIDENCE_TOOLS]
        sys = request.system_message
        base = ""
        if sys is not None:
            base = sys.content if isinstance(sys.content, str) else str(sys.content)
        system_message = SystemMessage(content=(base + "\n\n" + SEARCH_OVER).strip())
        messages = list(request.messages) + [HumanMessage(content=SEARCH_OVER)]
        return request.override(system_message=system_message, messages=messages, tools=tools)


def build_investigator(
    model: Any,
    project_dir: str | Path,
    guard: InvestigatorGuardMiddleware | None = None,
    extra_tools: list | None = None,
    system_prompt: str | None = None,
):
    guard = guard or InvestigatorGuardMiddleware(project_dir)
    return create_agent(
        model,
        tools=make_tools(project_dir, extra=extra_tools),
        system_prompt=system_prompt or SYSTEM_PROMPT,
        middleware=[
            ToolRetryMiddleware(max_retries=2, on_failure="continue"),
            guard,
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


def fallback_report(
    model: Any,
    request: str,
    messages: list[BaseMessage],
    config: dict[str, Any] | None = None,
) -> ImpactReport:
    evidence = evidence_summary(messages)
    structured = model.with_structured_output(ImpactReport, method="function_calling")
    kwargs: dict[str, Any] = {}
    if config:
        kwargs["config"] = config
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
                    "Leave a file out rather than guess. List at most 8 unchecked areas in not_verified. "
                    "Set database_change to yes, no or unsure, with a short reason based on the code."
                ),
            },
        ],
        **kwargs,
    )


def _fallback_with_retry(
    model: Any,
    request: str,
    messages: list[BaseMessage],
    project_dir: Path,
    errors: list[str],
    config: dict[str, Any] | None = None,
) -> tuple[ImpactReport, str | None, int]:
    waits_used = 0
    calls = 0
    last: BaseException | None = None
    while True:
        calls += 1
        try:
            report = fallback_report(model, request, messages, config=config)
            return strip_bad_impacts(report, messages, project_dir), None, calls
        except GraphBubbleUp:
            raise
        except Exception as exc:
            last = exc
            errors.append(short_error(exc))
            if is_transient_error(exc) and waits_used < len(TRANSIENT_WAITS):
                time.sleep(TRANSIENT_WAITS[waits_used])
                waits_used += 1
                continue
            return empty_report(), short_error(last), calls


def _pick_tokens(
    guard: InvestigatorGuardMiddleware, callback: TokenCallback, messages: list[BaseMessage]
) -> dict[str, int]:
    from_messages = count_tokens(messages)
    from_cb = callback.as_dict()
    from_guard = guard.tokens
    inn = max(from_messages["input"], from_cb["input"], from_guard["input"])
    out = max(from_messages["output"], from_cb["output"], from_guard["output"])
    return {"input": inn, "output": out, "total": inn + out}


def investigate(
    model: Any,
    project_dir: str | Path,
    request: str,
    on_message: Callable[[BaseMessage], None] | None = None,
    search_budget: int = SEARCH_BUDGET,
    extra_tools: list | None = None,
    system_prompt: str | None = None,
    prior_reads: list[str] | None = None,
) -> Investigation:
    root = Path(project_dir).resolve()
    guard = InvestigatorGuardMiddleware(root, search_budget=search_budget, prior_reads=prior_reads)
    agent = build_investigator(
        model, root, guard=guard, extra_tools=extra_tools, system_prompt=system_prompt
    )
    callback = TokenCallback()
    config = {"callbacks": [callback]}
    seen = 0
    final: dict[str, Any] | None = None
    loop_error: BaseException | None = None
    try:
        for state in agent.stream(
            {"messages": [{"role": "user", "content": request}]},
            config=config,
            stream_mode="values",
        ):
            final = state
            messages = state.get("messages") or []
            if on_message:
                for msg in messages[seen:]:
                    on_message(msg)
            seen = len(messages)
    except GraphBubbleUp:
        raise
    except Exception as exc:
        loop_error = exc
    messages = list((final or {}).get("messages") or [])
    report = (final or {}).get("structured_response")
    tokens = _pick_tokens(guard, callback, messages)
    model_name = str(getattr(model, "model_name", "") or getattr(model, "model", "") or "")
    errors = list(guard.model_errors)
    if isinstance(report, ImpactReport):
        return Investigation(
            report,
            messages,
            False,
            None,
            None,
            tokens,
            model_name,
            guard.model_calls,
            guard.report_refusals,
            errors,
        )
    if loop_error is not None:
        reason = "model_error_after_retry: " + short_error(loop_error)
    elif guard.budget_used >= guard.search_budget:
        reason = "tool_budget_exhausted"
    else:
        n, reads = successful_tool_stats(messages)
        reason = f"no_structured_report ({n} tool results, {reads} reads)"
    report, fallback_error, extra_calls = _fallback_with_retry(
        model, request, messages, root, errors, config=config
    )
    tokens = _pick_tokens(guard, callback, messages)
    return Investigation(
        report,
        messages,
        True,
        reason,
        fallback_error,
        tokens,
        model_name,
        guard.model_calls + extra_calls,
        guard.report_refusals,
        errors,
    )


def is_project_tool_call(msg: BaseMessage) -> list[dict[str, Any]]:
    if not isinstance(msg, AIMessage):
        return []
    return [tc for tc in (msg.tool_calls or []) if tc.get("name") != "ImpactReport"]


def is_tool_result(msg: BaseMessage) -> bool:
    return isinstance(msg, ToolMessage) and getattr(msg, "name", None) != "ImpactReport"
