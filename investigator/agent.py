from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware
from langchain.agents.middleware.types import AgentMiddleware, ModelRequest
from langchain.agents.structured_output import ToolStrategy
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.errors import GraphBubbleUp

from investigator.schemas import ImpactReport
from investigator.tools import make_tools

SYSTEM_PROMPT = """You investigate how a change request would affect an existing codebase.

Use the tools. After each finding, follow the leads: who calls this? where else is the same rule applied? which screens, API, background commands, emails, docs and tests touch it?

Report existing files only. Quote exact text from the file. Prefer leaving a file out over guessing.

When you are done, return an ImpactReport. Put areas you did not check in not_verified."""

SEARCH_OVER = (
    "Searching is over. The tool budget is used up. "
    "You must now submit ImpactReport. Do not call list_files, search_code, read_file, "
    "or any other search tool."
)

ALLOWED_TOOLS = (
    "Allowed tools and arguments: "
    "list_files(pattern); "
    "search_code(text, file_pattern='**/*'); "
    "read_file(path, start_line=1); "
    "ImpactReport for the final answer. "
    "Do not invent other tool names or argument names."
)

EVIDENCE_TOOLS = {"list_files", "search_code", "read_file"}
SEARCH_BUDGET = 25
UNCHECKED_AREAS = [
    "screens",
    "API",
    "background commands",
    "emails",
    "docs",
    "tests",
]


@dataclass
class Investigation:
    report: ImpactReport
    messages: list[BaseMessage]
    fallback_used: bool
    fallback_reason: str | None
    error: str | None
    tokens: dict[str, int] = field(default_factory=lambda: {"input": 0, "output": 0, "total": 0})


def evidence_tool_count(messages: list[BaseMessage]) -> int:
    return sum(
        1
        for msg in messages
        if isinstance(msg, ToolMessage) and getattr(msg, "name", None) in EVIDENCE_TOOLS
    )


def short_error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:300]


def is_tool_validation_error(exc: BaseException) -> bool:
    text = str(exc).lower()
    status = getattr(exc, "status_code", None)
    if status != 400 and "400" not in text:
        return False
    return any(word in text for word in ("tool", "schema", "validation", "parameter", "argument"))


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
        usage: dict[str, Any] = {}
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
    """Retry failed model calls, return tool mistakes to the model, close search at the budget."""

    def __init__(self) -> None:
        super().__init__()
        self.tokens = {"input": 0, "output": 0, "total": 0}

    def wrap_model_call(self, request: ModelRequest, handler):
        request = self._close_search_if_needed(request)
        current = request
        hinted = False
        validation_tries = 0
        generic_retried = False
        while True:
            try:
                response = handler(current)
                self._note_tokens(response)
                return response
            except GraphBubbleUp:
                raise
            except Exception as exc:
                if is_tool_validation_error(exc) and validation_tries < 3:
                    if not hinted:
                        current = current.override(
                            messages=list(current.messages)
                            + [HumanMessage(content=tool_correction_message(exc))]
                        )
                        hinted = True
                    validation_tries += 1
                    continue
                if not is_tool_validation_error(exc) and not generic_retried:
                    generic_retried = True
                    continue
                raise

    def wrap_tool_call(self, request, handler):
        name = (request.tool_call or {}).get("name")
        call_id = (request.tool_call or {}).get("id") or ""
        messages = (request.state or {}).get("messages") or []
        if name in EVIDENCE_TOOLS and evidence_tool_count(messages) >= SEARCH_BUDGET:
            return ToolMessage(content=SEARCH_OVER, tool_call_id=call_id, name=name)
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

    def _note_tokens(self, response: Any) -> None:
        messages = getattr(response, "result", None)
        if not messages:
            return
        added = count_tokens(list(messages))
        self.tokens = merge_tokens(self.tokens, added)

    def _close_search_if_needed(self, request: ModelRequest) -> ModelRequest:
        if evidence_tool_count(request.messages) < SEARCH_BUDGET:
            return request
        tools = [t for t in request.tools if getattr(t, "name", None) not in EVIDENCE_TOOLS]
        sys = request.system_message
        base = ""
        if sys is not None:
            base = sys.content if isinstance(sys.content, str) else str(sys.content)
        system_message = SystemMessage(content=(base + "\n\n" + SEARCH_OVER).strip())
        messages = list(request.messages) + [HumanMessage(content=SEARCH_OVER)]
        return request.override(system_message=system_message, messages=messages, tools=tools)


def build_investigator(model: Any, project_dir: str | Path, guard: InvestigatorGuardMiddleware | None = None):
    guard = guard or InvestigatorGuardMiddleware()
    return create_agent(
        model,
        tools=make_tools(project_dir),
        system_prompt=SYSTEM_PROMPT,
        middleware=[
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
                    "Leave a file out rather than guess. List unchecked areas in not_verified."
                ),
            },
        ],
        **kwargs,
    )


def _fallback_with_retry(
    model: Any,
    request: str,
    messages: list[BaseMessage],
    config: dict[str, Any] | None = None,
) -> tuple[ImpactReport, str | None]:
    last: BaseException | None = None
    for _ in range(2):
        try:
            return fallback_report(model, request, messages, config=config), None
        except GraphBubbleUp:
            raise
        except Exception as exc:
            last = exc
    return empty_report(), short_error(last) if last else "fallback failed"


def _pick_tokens(guard: InvestigatorGuardMiddleware, callback: TokenCallback, messages: list[BaseMessage]) -> dict[str, int]:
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
) -> Investigation:
    guard = InvestigatorGuardMiddleware()
    agent = build_investigator(model, project_dir, guard=guard)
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
    if isinstance(report, ImpactReport):
        return Investigation(report, messages, False, None, None, tokens)
    if loop_error is not None:
        reason = "model_error_after_retry: " + short_error(loop_error)
    elif evidence_tool_count(messages) >= SEARCH_BUDGET:
        reason = "tool_budget_exhausted"
    else:
        reason = "no_structured_report"
    report, fallback_error = _fallback_with_retry(model, request, messages, config=config)
    tokens = _pick_tokens(guard, callback, messages)
    return Investigation(report, messages, True, reason, fallback_error, tokens)


def is_project_tool_call(msg: BaseMessage) -> list[dict[str, Any]]:
    if not isinstance(msg, AIMessage):
        return []
    return [tc for tc in (msg.tool_calls or []) if tc.get("name") != "ImpactReport"]


def is_tool_result(msg: BaseMessage) -> bool:
    return isinstance(msg, ToolMessage)
