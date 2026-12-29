from __future__ import annotations

from typing import Any

from investigator.contract import (
    AssumptionCheck,
    AssumptionAnswer,
    ContractReading,
    PromiseCheck,
    RequestPart,
    SecondLook,
    clause_of_quote,
    judge_contract,
)
from investigator.scope import load_contract

INCLUDED = "Included: adding sensible length limits to existing text fields when the Customer asks."
EXCLUDED = "Changes to screens, navigation, email layouts or report content."
PROMISE = "A one-time login code is refused if it is used again within its 90-second validity."


class FakeAI:
    def __init__(self, parts: list[RequestPart] | list[list[RequestPart]], promise: str = "breaks_promise", broken: list[str] | None = None, same: tuple[str, ...] = ()):
        self.readings = parts if parts and isinstance(parts[0], list) else [parts]
        self.promise = promise
        self.broken = broken or []
        self.same = same
        self.asked: list[str] = []
        self.texts: list[str] = []

    def __call__(self, schema: Any, messages: list[dict[str, str]]) -> Any:
        self.asked.append(schema.__name__)
        self.texts.append(" ".join(m["content"] for m in messages))
        if schema is ContractReading:
            return ContractReading(parts=self.readings.pop(0) if len(self.readings) > 1 else self.readings[0])
        if schema is PromiseCheck:
            return PromiseCheck(product_today=self.promise, why="seen in the code")
        if schema is SecondLook:
            kind = "included" if "extra work that is included" in messages[0]["content"] else "promised"
            return SecondLook(match="same" if kind in self.same else "different", why="closer look")
        ids = ("A1", "A2", "A3", "A4")
        return AssumptionCheck(assumptions=[AssumptionAnswer(id=item, still_true=item not in self.broken) for item in ids])


def part(answer: str, quote: str, text: str = "the wish") -> RequestPart:
    return RequestPart(part=text, answer=answer, quote=quote)


def files(count: int) -> list[dict[str, str]]:
    return [{"file": f"hc/a{i}.py", "reason": "r", "change_needed": "must_change"} for i in range(count)]


def judge(ai: FakeAI, count: int, db: str = "no") -> dict[str, Any]:
    return judge_contract(ai, "request", "", files(count), db)


def test_included_work_is_covered_however_many_files() -> None:
    ai = FakeAI([part("included", INCLUDED)], broken=["A2"])
    scope = judge(ai, 3)
    assert scope["verdict"] == "in_scope" and scope["clauses"] == ["3.1"] and scope["decided_by"] == "3.1"
    assert scope["broken_assumptions"] == ["A2"] and scope["close_call"] == "false"
    assert ai.asked == ["ContractReading", "AssumptionCheck"]


def test_the_ai_never_sees_the_file_count_when_it_reads_the_contract() -> None:
    ai = FakeAI([part("neither", EXCLUDED)])
    judge(ai, 7)
    assert "hc/a0.py" not in ai.texts[0] and "7" not in ai.texts[0].split("Request:")[-1]


def test_neither_uses_the_small_change_limit() -> None:
    ai = FakeAI([part("neither", EXCLUDED)])
    assert judge(ai, 2)["verdict"] == "in_scope"
    assert judge(ai, 2)["decided_by"] == "2.4" and judge(ai, 2)["close_call"] == "true"
    assert judge(ai, 3)["verdict"] == "new_work" and judge(ai, 3)["decided_by"] == "4.2"
    assert judge(ai, 1, db="yes")["verdict"] == "new_work"
    assert judge(ai, 1, db="yes")["broken_assumptions"] == ["A1"]
    assert judge(ai, 1, db="unsure")["verdict"] == "new_work"
    none_found = judge(ai, 0)
    assert none_found["verdict"] == "new_work" and "No file was found" in none_found["unknown"]


def test_promise_is_a_defect_only_if_the_product_breaks_it() -> None:
    assert judge(FakeAI([part("promised", PROMISE)], "breaks_promise"), 5, "yes")["verdict"] == "defect"
    more = judge(FakeAI([part("promised", PROMISE)], "keeps_promise"), 5, "yes")
    assert more["verdict"] == "new_work" and "asks for more" in more["reason"]
    unsure = judge(FakeAI([part("promised", PROMISE)], "unsure"), 5)
    assert unsure["verdict"] == "defect" and "not proven" in unsure["unknown"]


def test_one_new_part_makes_the_whole_request_new_work() -> None:
    ai = FakeAI([part("included", INCLUDED, "limit"), part("neither", EXCLUDED, "screen")])
    scope = judge(ai, 3)
    assert scope["verdict"] == "new_work" and scope["decided_by"] == "4.2"
    assert [p["result"] for p in scope["parts"]] == ["included", "new_work"]
    assert "limit: Covered" in scope["reason"]


def test_invented_sentence_is_asked_again_and_then_not_trusted() -> None:
    fixed = FakeAI([[part("included", "Everything is included for free.")], [part("included", INCLUDED)]])
    assert judge(fixed, 5)["verdict"] == "in_scope" and fixed.asked.count("ContractReading") == 2
    never = FakeAI([part("included", "Everything is included for free.")])
    scope = judge(never, 5)
    assert scope["verdict"] == "new_work" and "No matching contract sentence" in scope["unknown"]


def test_included_needs_the_included_list() -> None:
    general = "Users can create, edit and delete checks in the web interface and through the API."
    ai = FakeAI([part("included", general)], "keeps_promise")
    scope = judge(ai, 2)
    assert "PromiseCheck" in ai.asked and scope["verdict"] == "in_scope" and scope["decided_by"] == "2.4"


def test_quote_finds_its_clause() -> None:
    contract = load_contract()
    assert clause_of_quote(INCLUDED, contract) == "3.1"
    assert clause_of_quote(EXCLUDED.rstrip("."), contract) == "4.2"
    assert clause_of_quote("made up sentence here", contract) == ""


def test_compare_contract_marks_old_and_new(tmp_path: Any, monkeypatch: Any, capsys: Any) -> None:
    import json

    import compare_contract

    key = {
        "id": "X1",
        "must_find": [{"file": "hc/a.py"}, {"file": "hc/b.py"}, {"file": "hc/c.py"}],
        "new_files_not_scored": [],
        "scope": {"verdict": "in_scope", "clauses": ["3.1"], "assumptions_broken": [], "assumptions_arguable": []},
    }
    folder = tmp_path / "predictions"
    folder.mkdir()
    detail = {"X1": {"reasons": files(3), "triage_assumed": ""}}
    (folder / "agent-scored-run1-details.json").write_text(json.dumps(detail), encoding="utf-8")
    monkeypatch.setattr(compare_contract.evaluate, "load_requests", lambda _root, _name: [{"id": "X1", "request": "limit"}])

    def fake_scope(*_a: Any) -> dict[str, Any]:
        import os

        return {"verdict": "in_scope" if os.environ["CONTRACT_STEP"] == "new" else "new_work", "clauses": []}

    monkeypatch.setattr(compare_contract.evaluate, "run_scope", fake_scope)
    cases = compare_contract.build_cases(tmp_path, {"X1": key})
    assert len(cases) == 1 and cases[0]["db"] == "no" and cases[0]["files_ok"]
    saved = compare_contract.run(tmp_path, cases, folder / "out.json", object(), workers=1)
    compare_contract.report(cases, saved, {"X1": key})
    text = " ".join(capsys.readouterr().out.split())
    assert "Contract answers right 0 of 1 1 of 1" in text
    assert "old X1-run1: said new_work, should be in_scope" in text


def test_slow_down_waits_and_tries_again_at_the_limit() -> None:
    import time

    import pytest

    from compare_contract import SlowDown

    calls: list[float] = []

    def ask() -> str:
        calls.append(time.monotonic())
        if len(calls) == 1:
            raise RuntimeError("Error code: 429 - Rate limit exceeded")
        return "ok"

    slow = SlowDown(ask, per_minute=1200, wait=0.2)
    assert slow() == "ok" and slow() == "ok"
    assert calls[1] - calls[0] >= 0.19 and calls[2] - calls[1] >= 0.04

    def broken() -> None:
        raise ValueError("something else")

    with pytest.raises(ValueError):
        SlowDown(broken, per_minute=1200)()


def test_second_look_when_section_3_is_quoted_but_not_used() -> None:
    ai = FakeAI([part("neither", PROMISE)], "breaks_promise", same=("promised",))
    scope = judge(ai, 3)
    assert scope["verdict"] == "defect" and scope["parts"][0]["second_look"] == "changed"
    listed = "3.1 Checks. Users can create, edit and delete checks in the web interface and through the API. " + INCLUDED
    scope = judge(FakeAI([part("neither", listed)], same=("included",)), 3)
    assert scope["verdict"] == "in_scope" and scope["decided_by"] == "3.1"


def test_second_look_can_confirm_and_is_not_used_for_section_4() -> None:
    ai = FakeAI([part("neither", PROMISE)])
    scope = judge(ai, 3)
    assert scope["verdict"] == "new_work" and scope["parts"][0]["second_look"] == "confirmed"
    ai = FakeAI([part("neither", EXCLUDED)], same=("promised", "included"))
    assert judge(ai, 3)["verdict"] == "new_work" and "SecondLook" not in ai.asked
