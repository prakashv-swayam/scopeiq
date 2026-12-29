"""Double check of the contract answer.

Two separate checks judge the same facts: the first one in a single step, the second one in small steps
(contract.py). If they agree, the answer stands. If they do not, or if the answer does not fit the rule it names,
a third look finds the one question that decides it. The person sees one recommended answer and that question,
never two answers to choose from.
"""
from __future__ import annotations

import os
from typing import Any, Literal

from pydantic import BaseModel, Field

from investigator.contract import Ask, included_sentence, judge_contract
from investigator.scope import load_contract

WORDS = {"in_scope": "Covered", "new_work": "New work", "defect": "Defect, the fix is covered"}


class DecidingQuestion(BaseModel):
    question: str = Field(description="One short yes or no question in plain words, at most 25 words.")
    if_yes: Literal["in_scope", "new_work", "defect"]
    if_no: Literal["in_scope", "new_work", "defect"]
    why: str = Field(description="One or two short sentences: what the contract sentence says and how the request compares.")
    likely: Literal["yes", "no"]


QUESTION_PROMPT = (
    "Two checks read the same support contract and came to different answers about one customer request. "
    "Find the single point where they differ and turn it into one question that a delivery manager, who is not a "
    "developer, can answer with yes or no by reading one contract sentence next to the request. "
    "Name the clause number in the question. Say which answer follows from yes and which from no. "
    "Then compare the exact words of the contract with the request, and only after that say which reply is more likely. "
    "Rules of this contract: work that section 3 lists as included, and defects, are covered however many files they need. "
    "The 2-file limit of 2.4 is only for work that section 3 does not include. "
    "in_scope means covered, new_work means the customer must approve it first, "
    "defect means the product does not do what section 3 promises."
)


def improved_agent() -> bool:
    """The improved agent starts from the search results and double-checks the contract answer."""
    return os.environ.get("SCOPEIQ_AGENT", "").strip().lower() == "improved"


def names_included_work(scope: dict[str, Any], contract: str) -> str:
    """The clause that speaks against "New work": the answer names a rule that lists this kind of work as included."""
    if scope.get("verdict") != "new_work":
        return ""
    return next((c for c in scope.get("clauses") or [] if included_sentence(str(c), contract)), "")


def double_check(
    ask: Ask,
    first: dict[str, Any],
    request: str,
    assumed: str,
    impacts: list[dict[str, Any]],
    database_change: str,
    database_change_reason: str = "",
    contract: str | None = None,
) -> dict[str, Any]:
    contract = contract if contract is not None else load_contract()
    if first.get("verdict") not in WORDS:
        return first
    try:
        second = judge_contract(ask, request, assumed, impacts, database_change, database_change_reason, contract)
    except Exception as exc:
        return {**first, "double_check": {"status": "not_done", "why": str(exc)[:200]}}
    agree = first["verdict"] == second["verdict"]
    clause = names_included_work(first, contract)
    if agree and not clause:
        parts = second["parts"] if len(second["parts"]) > 1 else []
        return {**first, "parts": parts, "double_check": {"status": "agreed"}}

    options = {first["verdict"], second["verdict"]} if not agree else {"new_work", "in_scope"}
    result = None
    try:
        found = ask(
            DecidingQuestion,
            [
                {"role": "system", "content": QUESTION_PROMPT},
                {
                    "role": "user",
                    "content": f"Contract:\n{contract}\n\nRequest:\n{request}\nUnderstood as:\n{assumed}\n"
                    f"Application files that must change: {first.get('application_file_count')}. "
                    f"Does the database change: {database_change or 'unsure'}.\n\n"
                    f"Possible answers: {', '.join(sorted(options))}\n"
                    f"First check: {first['verdict']}. {first.get('reason')}\n"
                    f"Second check: {second['verdict']}. {second.get('reason')}",
                },
            ],
        )
        if {found.if_yes, found.if_no} == options:
            result = found
    except Exception:
        result = None
    if result is None:
        # No usable question: keep the first answer and show the rule that decides.
        number = clause or str(second.get("decided_by") or "")
        return {
            **first,
            "double_check": {
                "status": "open",
                "question": f"Does {number} describe what the customer asks for?" if number else "",
                "clause": number,
                "other": second["verdict"] if not agree else "in_scope",
            },
        }
    verdict = result.if_yes if result.likely == "yes" else result.if_no
    base = first if first["verdict"] == verdict else second if second["verdict"] == verdict else first
    scope = {
        **base,
        "verdict": verdict,
        # The first check was reliable about the assumptions, so its list counts.
        "broken_assumptions": list(first.get("broken_assumptions") or []),
        "reason": result.why if base["verdict"] != verdict else base.get("reason"),
        "double_check": {
            "status": "question",
            "question": result.question,
            "if_yes": result.if_yes,
            "if_no": result.if_no,
            "likely": result.likely,
            "why": result.why,
        },
    }
    if base["verdict"] != verdict:
        scope["decided_by"] = clause
        scope["close_call"] = "false"
    return scope
