from __future__ import annotations

import json
import operator
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from investigator.agent import SYSTEM_PROMPT, investigate, is_project_tool_call, is_tool_result
from investigator.critic import (
    drop_bad_impacts,
    merge_impacts,
    opened_from_tool_log,
    read_ranges_from_tool_log,
    related_unopened,
    trim_not_verified,
)
from investigator.docs_search import make_search_docs_tool, search_docs_text
from investigator.issues import create_issue
from investigator.llm import RunMeter, invoke_structured
from investigator.memory import memory_enabled_tools, save_decision
from investigator.schemas import (
    AnswerResult,
    CriticReview,
    DraftResult,
    ImpactReport,
    ScopeResult,
    SearchPhrases,
    TriageResult,
)
from investigator.checks import norm_path
from investigator.contract import contract_step, judge_contract
from investigator.second_opinion import double_check, improved_agent
from investigator.start_list import START_LIST_PREFIX, UNDECIDED_PREFIX, undecided_files
from investigator.scope import (
    CLOSE_CALL_TEXT,
    apply_scope_rules,
    count_application_files,
    load_contract,
    sanitize_scope,
    set_close_call,
)

ROOT = Path(__file__).resolve().parent.parent
FIRST_BUDGET = 25
SECOND_BUDGET = 12
MAX_CLARIFY = 2


class GraphState(TypedDict, total=False):
    request_id: str
    run_id: str
    request: str
    project_dir: str
    use_memory: str
    memory_db: str
    triage_kind: str
    clarify_question: str
    clarify_count: str
    human_answer: str
    assumed: str
    impacts: list[dict]
    first_impacts: list[dict]
    not_verified: list[str]
    summary: str
    database_change: str
    database_change_reason: str
    opened_files: list[str]
    read_ranges: list[str]
    tool_log: list[dict]
    critic_loops: str
    second_pass_done: str
    critic_gaps: list[str]
    suggestions: list[dict]
    open_items: list[str]
    scope: dict
    application_file_count: str
    close_call: str
    tokens: dict
    draft: dict
    decision: dict
    issue: dict
    answer: str
    pause_reason: str
    trail: Annotated[list[dict], operator.add]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _event(step: str, tool: str, inp: str, result: str) -> dict[str, str]:
    return {
        "time": _now(),
        "step": step,
        "tool": tool,
        "input": (inp or "")[:500],
        "result": (result or "")[:300],
    }


def _as_dict(report: ImpactReport) -> list[dict]:
    return [item.model_dump() for item in report.impacts]


def _tool_log_from_messages(messages: list[BaseMessage]) -> list[dict]:
    log: list[dict] = []
    by_id: dict[str, int] = {}
    for msg in messages:
        if isinstance(msg, AIMessage):
            for call in is_project_tool_call(msg):
                cid = str(call.get("id") or "")
                log.append(
                    {
                        "id": cid,
                        "name": call.get("name"),
                        "args": call.get("args") or {},
                        "result": None,
                    }
                )
                if cid:
                    by_id[cid] = len(log) - 1
        if is_tool_result(msg) and isinstance(msg, ToolMessage):
            cid = str(getattr(msg, "tool_call_id", "") or "")
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            if cid in by_id:
                log[by_id[cid]]["result"] = content
    return log


def _trail_from_tools(step: str, tool_log: list[dict]) -> list[dict]:
    events = []
    for row in tool_log:
        events.append(
            _event(
                step,
                str(row.get("name") or ""),
                json.dumps(row.get("args") or {}, ensure_ascii=False),
                str(row.get("result") or "")[:300],
            )
        )
    return events


def _must_change(impacts: list[dict]) -> list[dict]:
    return [i for i in impacts if str(i.get("change_needed") or "must_change") == "must_change"]


def _use_memory(state: GraphState) -> bool:
    return str(state.get("use_memory") or "true").lower() not in {"false", "0", "no"}


def build_graph(
    model: Any,
    checkpointer: Any,
    issue_fn: Any | None = None,
    meter: RunMeter | None = None,
    suggest_fn: Any | None = None,
):
    issue_fn = issue_fn or create_issue
    meter = meter or RunMeter()

    def _structured(schema: Any, messages: list[dict[str, str]]) -> Any:
        return invoke_structured(model, schema, messages, meter=meter)

    def triage(state: GraphState) -> GraphState:
        count = int(state.get("clarify_count") or "0")
        request = state.get("request") or ""
        extra = ""
        if state.get("human_answer"):
            extra = f"\nHuman clarification: {state['human_answer']}"
        if state.get("assumed"):
            extra += f"\nAssumptions already stated: {state['assumed']}"
        try:
            result = _structured(
                TriageResult,
                [
                    {
                        "role": "system",
                        "content": (
                            "Classify the request as defect_or_change, question, or unclear. "
                            "Do not decide contract scope. If unclear, write one clarifying question. "
                            "If the human already answered, use that answer."
                        ),
                    },
                    {"role": "user", "content": f"Request:\n{request}{extra}"},
                ],
            )
        except Exception as exc:
            result = TriageResult(kind="unclear", question="Please clarify the request.", assumed=str(exc)[:200])
        kind = result.kind
        assumed = state.get("assumed") or result.assumed
        question = result.question
        if kind == "unclear" and count >= MAX_CLARIFY:
            kind = "defect_or_change"
            assumed = assumed or "Continued after two clarifications; assumed a concrete change is wanted."
            question = ""
        return {
            "triage_kind": kind,
            "clarify_question": question,
            "assumed": assumed or "",
            "trail": [_event("triage", "", request, f"{kind}: {question or assumed or 'ok'}")],
        }

    def clarify(state: GraphState) -> GraphState:
        answer = interrupt(
            {
                "kind": "clarify",
                "question": state.get("clarify_question") or "Please clarify the request.",
            }
        )
        text = answer.get("text") if isinstance(answer, dict) else str(answer)
        count = str(int(state.get("clarify_count") or "0") + 1)
        return {
            "human_answer": str(text or ""),
            "clarify_count": count,
            "trail": [_event("clarify", "", state.get("clarify_question") or "", str(text or "")[:300])],
        }

    def answer(state: GraphState) -> GraphState:
        project_dir = state.get("project_dir") or ""
        question = state.get("request") or ""
        phrases: list[str] = []
        try:
            written = _structured(
                SearchPhrases,
                [
                    {
                        "role": "system",
                        "content": (
                            "Write 3 other search phrases for this question. "
                            "Include technical words the product documentation might use."
                        ),
                    },
                    {"role": "user", "content": question},
                ],
            )
            phrases = [p.strip() for p in written.phrases if str(p).strip()][:3]
        except Exception:
            phrases = []
        docs = search_docs_text(project_dir, question, extra_phrases=phrases)
        try:
            result = _structured(
                AnswerResult,
                [
                    {
                        "role": "system",
                        "content": (
                            "Answer the question from the documentation sections only. "
                            "Name the document and section the answer came from. If unknown, say so."
                        ),
                    },
                    {"role": "user", "content": f"Question:\n{question}\n\nDocs:\n{docs}"},
                ],
            )
            text = result.answer
        except Exception as exc:
            text = f"Could not answer from the model ({exc}). Docs found:\n{docs[:500]}"
        return {
            "answer": text,
            "trail": [
                _event("answer", "search_docs", question + " | " + "; ".join(phrases), docs[:300]),
                _event("answer", "", question, text[:300]),
            ],
        }

    def _full_request(state: GraphState) -> str:
        request = state.get("request") or ""
        if state.get("human_answer"):
            request += f"\nHuman clarification: {state['human_answer']}"
        if state.get("assumed"):
            request += f"\nAssumed: {state['assumed']}"
        return request

    def first_search(state: GraphState) -> GraphState:
        """Only the improved agent: a quick search suggests files, and the agent has to check each one."""
        try:
            found = suggest_fn(
                model,
                _full_request(state),
                Path(state.get("project_dir") or "."),
                Path(state.get("project_dir") or ".").name,
                meter,
            )
        except Exception as exc:
            # The agent can also start without a list.
            return {"suggestions": [], "trail": [_event("first_search", "", "", f"failed: {exc}"[:200])]}
        return {"suggestions": found, "trail": [_event("first_search", "", "", str(len(found)))]}

    def investigate_node(state: GraphState) -> GraphState:
        project_dir = Path(state.get("project_dir") or ".")
        loops = int(state.get("critic_loops") or "0")
        budget = SECOND_BUDGET if loops else FIRST_BUDGET
        extra = []
        extra.append(make_search_docs_tool(project_dir))
        extra.extend(memory_enabled_tools(_use_memory(state), state.get("memory_db") or None))
        request = _full_request(state)
        suggestions = list(state.get("suggestions") or [])
        if suggestions:
            start_list = [
                {"file": norm_path(str(item.get("file") or "")), "why": str(item.get("reason") or "")} for item in suggestions
            ]
            request += START_LIST_PREFIX + json.dumps(start_list, ensure_ascii=False)
        open_items = list(state.get("open_items") or [])
        prior_reads = list(state.get("read_ranges") or [])
        if loops:
            request += (
                "\n\nThis is a second pass. Open the gap files first. "
                "Do not read the same part of a file again. "
                "Keep every confirmed finding from the first pass; you may add more. "
                "You may change an earlier check_only finding to must_change if you give a reason and a quote.\n"
                + (UNDECIDED_PREFIX + json.dumps(open_items, ensure_ascii=False) + "\n" if open_items else "")
                + f"Gap files to open first: {json.dumps(state.get('critic_gaps') or [], ensure_ascii=False)}\n"
                f"First findings: {json.dumps(state.get('impacts') or [], ensure_ascii=False)}\n"
                f"Files already read (path:start_line): {json.dumps(prior_reads, ensure_ascii=False)}"
            )
        result = investigate(
            model,
            project_dir,
            request,
            search_budget=budget,
            extra_tools=extra,
            system_prompt=SYSTEM_PROMPT,
            # A file without a decision may be read again, otherwise the agent could not quote it.
            prior_reads=[r for r in prior_reads if r.rsplit(":", 1)[0] not in set(open_items)] if loops else None,
        )
        meter.add_investigation(result.tokens, result.model_calls)
        new_log = _tool_log_from_messages(result.messages)
        old_log = list(state.get("tool_log") or [])
        impacts = _as_dict(result.report)
        if loops:
            impacts = merge_impacts(list(state.get("first_impacts") or state.get("impacts") or []), impacts)
        opened = list(dict.fromkeys((state.get("opened_files") or []) + opened_from_tool_log(new_log)))
        ranges = list(dict.fromkeys((state.get("read_ranges") or []) + read_ranges_from_tool_log(new_log)))
        update_pass = {"second_pass_done": "yes"} if loops else {}
        db_change = result.report.database_change
        db_reason = result.report.database_change_reason
        if loops and state.get("database_change") in {"yes", "no"} and db_change == "unsure":
            db_change = str(state.get("database_change"))
            db_reason = str(state.get("database_change_reason") or db_reason)
        return {
            "impacts": impacts,
            "not_verified": trim_not_verified(list(result.report.not_verified)),
            "summary": result.report.summary,
            "database_change": db_change,
            "database_change_reason": db_reason,
            "tool_log": old_log + new_log,
            "opened_files": opened,
            "read_ranges": ranges,
            "tokens": meter.as_dict(),
            **update_pass,
            "trail": [_event("investigate", "", f"budget={budget}", f"{len(new_log)} tool calls")]
            + _trail_from_tools("investigate", new_log),
        }

    def critic(state: GraphState) -> GraphState:
        project_dir = state.get("project_dir") or ""
        kept, removed = drop_bad_impacts(list(state.get("impacts") or []), project_dir)
        loops = int(state.get("critic_loops") or "0")
        if loops:
            kept = merge_impacts(list(state.get("first_impacts") or []), kept)
            kept, removed_again = drop_bad_impacts(kept, project_dir)
            removed.extend(removed_again)
        suggested = _must_change(list(state.get("suggestions") or []))
        open_items = undecided_files(list(dict.fromkeys(norm_path(str(i.get("file") or "")) for i in suggested)), kept)
        if loops and open_items:
            # Never lose a suggested file in silence: without a decision it stays, but only with a real quote.
            waiting = [i for i in suggested if norm_path(str(i.get("file") or "")) in set(open_items)]
            proven, _unproven = drop_bad_impacts(waiting, project_dir)
            for item in proven:
                item["reason"] = f"Suggested by the first search, the agent did not decide: {item.get('reason') or ''}".strip()
            kept = merge_impacts(kept, proven)
        must = _must_change(kept)
        unopened = related_unopened(project_dir, must, list(state.get("opened_files") or []))
        try:
            review = _structured(
                CriticReview,
                [
                    {
                        "role": "system",
                        "content": (
                            "Name areas that were not checked: API, web form, templates, browser code, "
                            "tests, docs, other callers. Do not invent files."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "request": state.get("request"),
                                "impacts": kept,
                                "opened_files": state.get("opened_files") or [],
                                "related_unopened": unopened,
                                "removed": removed,
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
            )
            areas = list(review.unchecked_areas)
        except Exception as exc:
            areas = [f"critic LLM failed: {exc}"[:200]]
        file_gaps = list(dict.fromkeys((open_items if not loops else []) + unopened))[:8]
        gaps = list(dict.fromkeys(file_gaps + areas + removed))
        not_verified = trim_not_verified(list(state.get("not_verified") or []) + gaps)
        update: GraphState = {
            "impacts": kept,
            "not_verified": not_verified,
            "critic_gaps": file_gaps,
            "open_items": open_items,
            "trail": [
                _event("critic", "", "code checks", f"kept {len(kept)}, removed {len(removed)}"),
                _event("critic", "", "related unopened", ", ".join(unopened)[:300]),
                _event("critic", "", "unchecked areas", ", ".join(areas)[:300]),
            ],
        }
        if loops == 0:
            update["first_impacts"] = kept
        if file_gaps and loops == 0:
            update["critic_loops"] = "1"
        return update

    def scope(state: GraphState) -> GraphState:
        impacts = _must_change(list(state.get("impacts") or []))
        count = count_application_files(list(state.get("impacts") or []))
        contract = load_contract()
        try:
            if contract_step() == "new":
                judged = judge_contract(
                    _structured,
                    str(state.get("request") or ""),
                    str(state.get("assumed") or ""),
                    list(state.get("impacts") or []),
                    str(state.get("database_change") or "unsure"),
                    str(state.get("database_change_reason") or ""),
                    contract,
                )
                return {
                    "scope": judged,
                    "application_file_count": str(count),
                    "close_call": judged.get("close_call") or "false",
                    "pause_reason": "",
                    "trail": [_event("scope", "", f"count={count}", json.dumps(judged, ensure_ascii=False)[:300])],
                }
            raw = _structured(
                ScopeResult,
                [
                    {
                        "role": "system",
                        "content": (
                            "Judge the request against the whole contract. "
                            "Do not count files. The application file count is given. "
                            "Use needs_clarification only when the customer's request itself is unclear. "
                            "A technical unknown is ours: choose the most likely verdict and put the unknown in unknown. "
                            "If new work meets clause 2.4, the verdict is in_scope and cites 2.4. Otherwise it is new_work. "
                            "Use only clause numbers and assumption IDs that appear in the contract. "
                            "Verdict must be one of: defect, in_scope, new_work, needs_clarification, question."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            f"Contract:\n{contract}\n\n"
                            f"Request:\n{state.get('request')}\n"
                            f"Assumed:\n{state.get('assumed') or ''}\n"
                            f"Application file count (clause 1.3, counted in code): {count}\n"
                            f"database_change: {state.get('database_change') or 'unsure'}\n"
                            f"database_change_reason: {state.get('database_change_reason') or ''}\n"
                            f"Confirmed must_change impacts:\n{json.dumps(impacts, ensure_ascii=False)}"
                        ),
                    },
                ],
            )
            cleaned = sanitize_scope(raw, contract)
            cleaned = apply_scope_rules(
                cleaned,
                count,
                str(state.get("database_change") or "unsure"),
                request_unclear=False,
            )
            cleaned = set_close_call(cleaned, list(state.get("impacts") or []))
            cleaned["application_file_count"] = str(count)
            if improved_agent():
                cleaned = double_check(
                    _structured,
                    cleaned,
                    str(state.get("request") or ""),
                    str(state.get("assumed") or ""),
                    list(state.get("impacts") or []),
                    str(state.get("database_change") or "unsure"),
                    str(state.get("database_change_reason") or ""),
                    contract,
                )
            return {
                "scope": cleaned,
                "application_file_count": str(count),
                "close_call": cleaned.get("close_call") or "false",
                "pause_reason": "",
                "trail": [_event("scope", "", f"count={count}", json.dumps(cleaned, ensure_ascii=False)[:300])],
            }
        except Exception as exc:
            return {
                "scope": {},
                "application_file_count": str(count),
                "pause_reason": f"scope failed: {exc}"[:300],
                "trail": [_event("scope", "", f"count={count}", f"failed: {exc}"[:300])],
            }

    def draft(state: GraphState) -> GraphState:
        if state.get("pause_reason"):
            return {"trail": [_event("draft", "", "", "skipped because scope paused")]}
        try:
            raw = _structured(
                DraftResult,
                [
                    {
                        "role": "system",
                        "content": (
                            "Write a change request following section 6 of the contract. "
                            "State what was asked, why it is or is not covered (with clause numbers), "
                            "what it affects (with evidence), which assumptions it breaks, and what is still unknown. "
                            "Do not include effort or price."
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps(
                            {
                                "request": state.get("request"),
                                "assumed": state.get("assumed"),
                                "scope": state.get("scope"),
                                "impacts": state.get("impacts"),
                                "not_verified": state.get("not_verified"),
                            },
                            ensure_ascii=False,
                        ),
                    },
                ],
            )
            body = raw.body or "\n\n".join(
                [
                    f"Asked: {raw.asked}",
                    f"Coverage: {raw.coverage}",
                    f"Affects: {raw.affects}",
                    f"Assumptions: {raw.assumptions}",
                    f"Unknown: {raw.unknown}",
                ]
            )
            if str((state.get("scope") or {}).get("close_call") or state.get("close_call") or "") == "true":
                if CLOSE_CALL_TEXT not in body:
                    body = body.rstrip() + "\n\n" + CLOSE_CALL_TEXT
            draft_data = {
                "title": raw.title or "Change request",
                "asked": raw.asked,
                "coverage": raw.coverage,
                "affects": raw.affects,
                "assumptions": raw.assumptions,
                "unknown": raw.unknown,
                "body": body,
            }
            return {
                "draft": draft_data,
                "trail": [_event("draft", "", "", draft_data["title"])],
            }
        except Exception as exc:
            return {
                "draft": {},
                "pause_reason": f"draft failed: {exc}"[:300],
                "trail": [_event("draft", "", "", f"failed: {exc}"[:300])],
            }

    def approve(state: GraphState) -> GraphState:
        payload = {
            "kind": "approve",
            "draft": state.get("draft") or {},
            "scope": state.get("scope") or {},
            "pause_reason": state.get("pause_reason") or "",
        }
        answer = interrupt(payload)
        data = answer if isinstance(answer, dict) else {"action": str(answer)}
        action = str(data.get("action") or "reject")
        if action == "edit" and data.get("text"):
            draft_data = dict(state.get("draft") or {})
            draft_data["body"] = str(data.get("text"))
        else:
            draft_data = dict(state.get("draft") or {})
        return {
            "decision": {
                "action": action,
                "reason": str(data.get("reason") or ""),
                "text": str(data.get("text") or ""),
            },
            "draft": draft_data,
            "trail": [_event("approve", "", action, str(data.get("reason") or "")[:300])],
        }

    def create_issue_node(state: GraphState) -> GraphState:
        draft_data = state.get("draft") or {}
        result = issue_fn(
            str(draft_data.get("title") or "Change request"),
            str(draft_data.get("body") or ""),
            str(state.get("run_id") or state.get("request_id") or ""),
        )
        return {
            "issue": result,
            "trail": [_event("create_issue", "github", state.get("run_id") or "", str(result.get("detail") or ""))],
        }

    def save_decision_node(state: GraphState) -> GraphState:
        decision = state.get("decision") or {}
        files = [str(i.get("file") or "") for i in (state.get("impacts") or [])]
        save_decision(
            request=state.get("request") or "",
            files=files,
            verdict=str((state.get("scope") or {}).get("verdict") or ""),
            human_decision=str(decision.get("action") or ""),
            reason=str(decision.get("reason") or ""),
            db_path=state.get("memory_db") or None,
            use_memory=_use_memory(state),
        )
        return {"trail": [_event("save_decision", "", str(decision.get("action") or ""), "saved")]}

    def after_triage(state: GraphState) -> str:
        kind = state.get("triage_kind") or ""
        if kind == "question":
            return "answer"
        if kind == "unclear":
            return "clarify"
        return "first_search" if suggest_fn is not None else "investigate"

    def after_critic(state: GraphState) -> str:
        loops = int(state.get("critic_loops") or "0")
        gaps = state.get("critic_gaps") or []
        if gaps and loops == 1 and state.get("second_pass_done") != "yes":
            return "investigate"
        return "scope"

    def after_approve(state: GraphState) -> str:
        action = str((state.get("decision") or {}).get("action") or "")
        if action == "reject":
            return "save_decision"
        return "create_issue"

    g = StateGraph(GraphState)
    g.add_node("triage", triage)
    g.add_node("clarify", clarify)
    g.add_node("answer", answer)
    g.add_node("first_search", first_search)
    g.add_node("investigate", investigate_node)
    g.add_node("critic", critic)
    g.add_node("scope", scope)
    g.add_node("draft", draft)
    g.add_node("approve", approve)
    g.add_node("create_issue", create_issue_node)
    g.add_node("save_decision", save_decision_node)
    g.add_edge(START, "triage")
    g.add_conditional_edges("triage", after_triage, ["answer", "clarify", "first_search", "investigate"])
    g.add_edge("clarify", "triage")
    g.add_edge("answer", END)
    g.add_edge("first_search", "investigate")
    g.add_edge("investigate", "critic")
    g.add_conditional_edges("critic", after_critic, ["investigate", "scope"])
    g.add_edge("scope", "draft")
    g.add_edge("draft", "approve")
    g.add_conditional_edges("approve", after_approve, ["create_issue", "save_decision"])
    g.add_edge("create_issue", "save_decision")
    g.add_edge("save_decision", END)
    return g.compile(checkpointer=checkpointer)
