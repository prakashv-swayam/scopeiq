"""Contract check, version 2: the AI reads, plain code decides.

The AI answers one small question at a time. Plain code checks its quotes, chooses the next question,
applies the small change allowance and puts the parts together into one answer.
The AI never sees the number of files, and it never gives the final verdict.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field

from investigator.checks import squeeze
from investigator.scope import count_application_files, known_assumptions, load_contract, set_close_call

Ask = Callable[[Any, list[dict[str, str]]], Any]
CLAUSE_LINE = re.compile(r"^\s*[-*]*\s*\*\*(A?\d+(?:\.\d+)?)\b")
MIN_QUOTE = 12
INCLUDED_MARK = "Included:"


class RequestPart(BaseModel):
    part: str = Field(description="What the customer asks for in this part, in a few plain words.")
    # The order matters: the model writes the proof and the reason before it chooses the answer.
    quote: str = Field(description="One exact sentence copied from the contract that supports the answer.")
    why: str = Field(default="", description="One short sentence that compares the wish with the quoted sentence.")
    answer: Literal["promised", "included", "neither"]


class ContractReading(BaseModel):
    parts: list[RequestPart] = Field(default_factory=list)


class SecondLook(BaseModel):
    why: str = Field(default="", description="One short sentence that compares the wish with the sentence.")
    match: Literal["same", "different"]


class PromiseCheck(BaseModel):
    why: str = Field(default="", description="One short sentence that names the evidence.")
    product_today: Literal["breaks_promise", "keeps_promise", "unsure"]


class AssumptionAnswer(BaseModel):
    id: str = Field(description="A1, A2 and so on, as in the contract.")
    why: str = Field(default="", description="One short sentence: what would be different after the work.")
    still_true: bool = Field(description="True if the assumption's exact sentence is still true after the work.")


class AssumptionCheck(BaseModel):
    assumptions: list[AssumptionAnswer] = Field(default_factory=list)


READING_PROMPT = (
    "You read a support contract. Answer only one question: what does the contract say about this request? "
    "Do not give a final verdict, and do not judge how big the work is or how many files it needs. "
    "First split the request into the separate things the customer asks for. Most requests have one part. "
    "The same change in several places, such as the website and the API, is one part. A reason or a complaint is not a part. "
    "For each part choose one answer. "
    "included: a sentence in section 3 that starts with 'Included:' names this kind of extra work. "
    "promised: section 3 clearly states that the product already behaves in exactly the way the customer asks for, "
    "so the customer only asks for what the contract promises. "
    "neither: everything else. Choose neither if section 4 excludes it, if section 3 describes a different behaviour "
    "than the one the customer wants, if section 3 speaks only in general about this area, or if the contract is silent. "
    "For every part copy one exact sentence from the contract that supports the answer. "
    "For neither, copy the sentence that comes closest, from section 4 if one fits."
)
PROMISE_LOOK_PROMPT = (
    "Compare one contract sentence with one wish of the customer. Take the words in their ordinary meaning. "
    "same: if the product did exactly what the sentence says, the customer would have what they ask for. "
    "A report that the product does not do it today is no reason to choose different. "
    "different: the customer wants something else, something more, or the sentence is only a general description "
    "that does not mention what the customer asks for."
)
INCLUDED_LOOK_PROMPT = (
    "A contract sentence names a kind of extra work that is included. Compare it with one wish of the customer. "
    "Take the words in their ordinary meaning. "
    "same: the wish is an example of this kind of work. different: it is another kind of work. "
    "How big the work is does not matter."
)
PROMISE_PROMPT = (
    "A contract promises a behaviour. Answer only one question: does the product keep this promise today? "
    "breaks_promise: the evidence or the customer's report shows that the product does not do what the sentence says. "
    "keeps_promise: the product already does what the sentence says, and the customer wants something more, stricter or different. "
    "A missing extra feature does not break a general description. "
    "unsure: the evidence does not tell. Compare with the exact words of the promise, including any limits in it."
)
ASSUMPTION_PROMPT = (
    "Section 5 of the contract has numbered assumptions. Go through all of them, one by one. "
    "For each one answer only one question: is its exact sentence still true after this work is done? "
    "Most work leaves all of them true. It does not matter whether the work is covered."
)


def contract_step() -> str:
    """Which contract check to use: 'old' (one question for everything) or 'new' (this file)."""
    return "new" if os.environ.get("CONTRACT_STEP", "").strip().lower() == "new" else "old"


def clause_of_quote(quote: str, contract: str) -> str:
    """The number of the clause that really contains this sentence, or empty."""
    wanted = squeeze(quote.replace("**", "")).strip(".\"'“”").lower()
    if len(wanted) < MIN_QUOTE:
        return ""
    for line in contract.splitlines():
        match = CLAUSE_LINE.match(line)
        if match and wanted in squeeze(line.replace("**", "")).lower():
            return match.group(1)
    return ""


def _is_included_work(quote: str, clause: str, contract: str) -> bool:
    """True if the quote touches the part of the clause that lists included work."""
    if not clause.startswith("3."):
        return False
    wanted = squeeze(quote.replace("**", "")).strip(".\"'“”").lower()
    for line in contract.splitlines():
        match = CLAUSE_LINE.match(line)
        if match and match.group(1) == clause and INCLUDED_MARK in line:
            tail = squeeze(line.replace("**", "").split(INCLUDED_MARK, 1)[1]).lower().rstrip(".")
            return tail in wanted or wanted.removeprefix(INCLUDED_MARK.lower()) in tail
    return False


def _evidence(impacts: list[dict[str, Any]]) -> str:
    """What the investigation found, without any file count."""
    return "\n".join(
        f"- {item.get('file')}: {item.get('reason') or ''}"
        + (f" Code: {str(item.get('quote'))[:300]}" if item.get("quote") else "")
        for item in impacts
    ) or "- nothing found"


def read_contract(ask: Ask, request: str, assumed: str, contract: str) -> tuple[list[dict[str, str]], list[str]]:
    messages = [
        {"role": "system", "content": READING_PROMPT},
        {"role": "user", "content": f"Contract:\n{contract}\n\nRequest:\n{request}\nUnderstood as:\n{assumed}"},
    ]
    parts: list[dict[str, str]] = []
    unknown: list[str] = []
    for attempt in range(2):
        reading = ask(ContractReading, messages)
        parts = [
            {"part": p.part, "answer": p.answer, "quote": p.quote, "why": p.why, "clause": clause_of_quote(p.quote, contract)}
            for p in reading.parts
        ]
        bad = [p for p in parts if not p["clause"]]
        if parts and not bad:
            return parts, unknown
        if attempt == 0:
            problem = "; ".join(p["quote"] for p in bad) or "no parts were given"
            messages = messages + [
                {
                    "role": "user",
                    "content": "These sentences are not in the contract word for word: "
                    f"{problem}\nAnswer again. Copy each sentence exactly as it stands in one numbered clause.",
                }
            ]
    if not parts:
        parts = [{"part": request, "answer": "neither", "quote": "", "why": "", "clause": ""}]
    for part in parts:
        if not part["clause"]:
            # Without proof the careful answer counts: nothing is free.
            part["answer"] = "neither"
            unknown.append(f"No matching contract sentence was found for: {part['part']}")
    return parts, unknown


def included_sentence(clause: str, contract: str) -> str:
    """The part of a clause that lists included work, or empty."""
    for line in contract.splitlines():
        match = CLAUSE_LINE.match(line)
        if match and match.group(1) == clause and INCLUDED_MARK in line:
            return INCLUDED_MARK + line.replace("**", "").split(INCLUDED_MARK, 1)[1].rstrip()
    return ""


def second_look(ask: Ask, part: dict[str, str], request: str, contract: str) -> None:
    """Section 3 says what is covered. If the AI quotes it and still says "neither", ask once more, more closely."""
    promise = part["quote"].replace("**", "")
    listed = included_sentence(part["clause"], contract)
    looks = [("included", INCLUDED_LOOK_PROMPT, listed)] if listed else []
    plain = promise.split(INCLUDED_MARK, 1)[0].strip()
    if len(squeeze(plain)) >= MIN_QUOTE:
        looks.append(("promised", PROMISE_LOOK_PROMPT, plain))
    for answer, prompt, sentence in looks:
        look = ask(
            SecondLook,
            [
                {"role": "system", "content": prompt},
                {
                    "role": "user",
                    "content": f"Contract sentence ({part['clause']}): {sentence}\n\nThe wish: {part['part']}\nFull request: {request}",
                },
            ],
        )
        if look.match == "same":
            part.update(answer=answer, why=look.why, quote=sentence, second_look="changed")
            return
    part["second_look"] = "confirmed"


def judge_contract(
    ask: Ask,
    request: str,
    assumed: str,
    impacts: list[dict[str, Any]],
    database_change: str,
    database_change_reason: str = "",
    contract: str | None = None,
) -> dict[str, Any]:
    contract = contract if contract is not None else load_contract()
    must = [item for item in impacts if str(item.get("change_needed") or "must_change") == "must_change"]
    count = count_application_files(must)
    db = (database_change or "unsure").strip().lower()
    evidence = _evidence(must)

    parts, unknown = read_contract(ask, request, assumed, contract)
    for part in parts:
        if part["answer"] == "neither" and part["clause"].startswith("3."):
            second_look(ask, part, request, contract)
        if part["answer"] == "included" and not _is_included_work(part["quote"], part["clause"], contract):
            part["answer"] = "promised" if part["clause"].startswith("3.") else "neither"
        if part["answer"] == "promised" and not part["clause"].startswith("3."):
            part["answer"] = "neither"
        if part["answer"] == "included":
            part["result"] = "included"
        elif part["answer"] == "promised":
            check = ask(
                PromiseCheck,
                [
                    {"role": "system", "content": PROMISE_PROMPT},
                    {
                        "role": "user",
                        "content": f"The promise ({part['clause']}): {part['quote']}\n\nThe customer asks: {part['part']}\n"
                        f"Full request: {request}\n\nWhat the investigation found in the code:\n{evidence}",
                    },
                ],
            )
            part["promise"] = check.product_today
            part["promise_why"] = check.why
            part["result"] = "open" if check.product_today == "keeps_promise" else "defect"
            if check.product_today == "unsure":
                unknown.append(f"It is not proven that the product breaks {part['clause']} today: {check.why}".strip())
        else:
            part["result"] = "open"

    small = 0 < count <= 2 and db == "no"
    for part in parts:
        if part["result"] == "open":
            part["result"] = "allowance" if small else "new_work"
    results = {part["result"] for part in parts}
    if "new_work" in results:
        verdict = "new_work"
        if count == 0:
            unknown.append("No file was found that must change, so the small change limit could not be used.")
        elif count <= 2 and db == "unsure":
            unknown.append("It is not known whether the database changes. If it does not, the small change allowance applies.")
    elif "defect" in results:
        verdict = "defect"
    else:
        verdict = "in_scope"

    answer = ask(
        AssumptionCheck,
        [
            {"role": "system", "content": ASSUMPTION_PROMPT},
            {
                "role": "user",
                "content": f"Contract:\n{contract}\n\nRequest:\n{request}\nUnderstood as:\n{assumed}\n"
                f"Does the database change: {db}. {database_change_reason}\nWhat would change:\n{evidence}",
            },
        ],
    )
    ok_ids = known_assumptions(contract)
    broken = [a.id.strip().upper() for a in answer.assumptions if not a.still_true and a.id.strip().upper() in ok_ids]
    if db == "yes" and "A1" in ok_ids:
        broken.append("A1")

    clauses, decided = _clauses(parts, verdict)
    scope = {
        "verdict": verdict,
        "clauses": clauses,
        "broken_assumptions": list(dict.fromkeys(broken)),
        "reason": explain(parts, count, db),
        "unknown": " ".join(unknown),
        "decided_by": decided,
        "parts": parts,
        "application_file_count": str(count),
        "contract_step": "new",
    }
    return set_close_call(scope, impacts)


RULE_FOR = {"allowance": "2.4", "new_work": "2.3", "defect": "2.1"}


def _clauses(parts: list[dict[str, str]], verdict: str) -> tuple[list[str], str]:
    clauses: list[str] = []
    decided = ""
    leading = {"new_work": "new_work", "defect": "defect"}.get(verdict)
    for part in parts:
        rule = RULE_FOR.get(part["result"], "")
        if not decided and (leading is None or part["result"] == leading):
            decided = rule if part["result"] == "allowance" else (part["clause"] or rule)
        for number in (part["clause"], rule):
            if number and not number.startswith("A") and number not in clauses:
                clauses.append(number)
    return clauses, decided


def explain(parts: list[dict[str, str]], count: int, db: str) -> str:
    files = f"{count} application file" + ("" if count == 1 else "s")
    lines = []
    for part in parts:
        clause = part["clause"]
        why = (part.get("why") or "").strip()
        if part["result"] == "included":
            text = f"Covered, because {clause} lists this work as included. The number of files does not matter."
        elif part["result"] == "defect":
            text = f"Defect, because {clause} promises this and the product does not do it. The fix is covered."
            why = (part.get("promise_why") or why).strip()
        else:
            if part.get("promise") == "keeps_promise":
                text = f"The product already keeps the promise in {clause}, so this asks for more."
                why = (part.get("promise_why") or why).strip()
            else:
                text = "The contract does not include this" + (f" (see {clause})." if clause else ".")
            if part["result"] == "allowance":
                text += f" It is still covered as a small change under 2.4: {files} and no database change."
            else:
                limits = []
                if count > 2:
                    limits.append(f"it needs {files}, and the limit is 2")
                if db == "yes":
                    limits.append("it changes the database")
                text += " It is new work" + (": " + " and ".join(limits) + "." if limits else ".")
        lines.append((f"{part['part'].rstrip('.')}: " if len(parts) > 1 else "") + text + (f" {why}" if why else ""))
    return " ".join(lines)
