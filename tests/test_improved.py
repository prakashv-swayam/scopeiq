from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver

import app_backend
from investigator.graph import build_graph
from investigator.second_opinion import DecidingQuestion, double_check
from tests.test_contract import EXCLUDED, INCLUDED, FakeAI, files, part
from tests.test_graph import QUOTE, GraphFakeModel, _evidence_and_report, _happy_structured, _project, _start_state

NEW_WORK = {
    "verdict": "new_work",
    "clauses": ["2.3", "2.4"],
    "broken_assumptions": ["A2"],
    "reason": "Too many files.",
    "application_file_count": "3",
    "close_call": "false",
}


class Judge(FakeAI):
    def __init__(self, *args: Any, found: DecidingQuestion | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.found = found

    def __call__(self, schema: Any, messages: list[dict[str, str]]) -> Any:
        if schema is DecidingQuestion:
            self.asked.append("DecidingQuestion")
            if self.found is None:
                raise RuntimeError("no answer")
            return self.found
        return super().__call__(schema, messages)


def question(likely: str, if_yes: str = "in_scope", if_no: str = "new_work") -> DecidingQuestion:
    return DecidingQuestion(question="Is a tag list a text field, as 3.1 means it?", if_yes=if_yes, if_no=if_no, why="Users type it.", likely=likely)


def test_same_answer_twice_is_shown_as_checked_without_a_question() -> None:
    ai = Judge([part("neither", EXCLUDED)])
    scope = double_check(ai, dict(NEW_WORK), "r", "", files(3), "no")
    assert scope["verdict"] == "new_work" and scope["double_check"] == {"status": "agreed"}
    assert "DecidingQuestion" not in ai.asked and app_backend.point_to_confirm(scope) == {}


def test_different_answers_become_one_answer_and_one_question() -> None:
    ai = Judge([part("included", INCLUDED)], found=question("yes"))
    scope = double_check(ai, dict(NEW_WORK), "r", "", files(3), "no")
    assert scope["verdict"] == "in_scope" and scope["decided_by"] == "3.1" and scope["broken_assumptions"] == ["A2"]
    point = app_backend.point_to_confirm(scope)
    assert point["yes"] == "Covered" and point["no"] == "New work" and point["likely"] == "yes"
    scope = double_check(Judge([part("included", INCLUDED)], found=question("no")), dict(NEW_WORK), "r", "", files(3), "no")
    assert scope["verdict"] == "new_work" and scope["reason"] == "Too many files."


def test_both_say_new_work_but_name_an_included_rule() -> None:
    first = {**NEW_WORK, "clauses": ["2.3", "3.1"]}
    ai = Judge([part("neither", EXCLUDED)], found=question("yes"))
    scope = double_check(ai, first, "r", "", files(3), "no")
    assert scope["verdict"] == "in_scope" and scope["decided_by"] == "3.1" and scope["reason"] == "Users type it."


def test_unusable_question_or_error_keeps_the_first_answer() -> None:
    bad = question("yes", if_yes="defect", if_no="defect")
    for found in (bad, None):
        scope = double_check(Judge([part("included", INCLUDED)], found=found), dict(NEW_WORK), "r", "", files(3), "no")
        assert scope["verdict"] == "new_work" and scope["double_check"]["status"] == "open"
        assert "3.1" in app_backend.point_to_confirm(scope)["question"]

    def broken(*_a: Any) -> Any:
        raise RuntimeError("down")

    scope = double_check(broken, dict(NEW_WORK), "r", "", files(3), "no")
    assert scope["verdict"] == "new_work" and scope["double_check"]["status"] == "not_done"


def _run(tmp_path: Path, suggest: Any) -> dict[str, Any]:
    project = tmp_path / "p"
    _project(project)
    model = GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report() + _evidence_and_report())
    graph = build_graph(model, SqliteSaver(sqlite3.connect(":memory:", check_same_thread=False)), suggest_fn=suggest)
    config = {"configurable": {"thread_id": "t"}}
    graph.invoke(_start_state(project), config)
    return graph.get_state(config).values


def test_graph_starts_from_the_first_search(tmp_path: Path) -> None:
    found = [{"file": "hc/views.py", "reason": "handles it", "quote": QUOTE, "line": 1, "change_needed": "must_change", "area": "api"}]
    state = _run(tmp_path, lambda *_a: found)
    steps = [event["step"] for event in state["trail"]]
    assert steps.index("first_search") < steps.index("investigate")
    assert state["open_items"] == [] and state["suggestions"] == found
    assert "suggested 1 file." in str(app_backend.plain_saved_event(state["trail"][steps.index("first_search")]))


def test_graph_works_when_the_first_search_fails(tmp_path: Path) -> None:
    def broken(*_a: Any) -> Any:
        raise RuntimeError("no index")

    state = _run(tmp_path, broken)
    assert state["suggestions"] == [] and state["draft"]


def test_live_trail_says_that_the_first_search_has_started(monkeypatch: Any) -> None:
    update = {"triage": {"triage_kind": "defect_or_change", "trail": [{"step": "triage", "result": "defect_or_change"}]}}
    monkeypatch.setenv("SCOPEIQ_AGENT", "improved")
    trail = app_backend.LiveTrail()
    trail.on_update(update)
    assert app_backend.FIRST_SEARCH_STARTS in [step["text"] for step in trail.steps]
    monkeypatch.setenv("SCOPEIQ_AGENT", "")
    trail = app_backend.LiveTrail()
    trail.on_update(update)
    assert app_backend.FIRST_SEARCH_STARTS not in [step["text"] for step in trail.steps]
