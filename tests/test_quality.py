from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage

from investigator.agent import investigate
from investigator.critic import related_unopened
from investigator.run_graph import latest_paused_thread, make_run_id
from investigator.scope import apply_scope_rules, sanitize_scope, set_close_call
from investigator.schemas import ScopeResult
from tests.test_agent import ScriptedModel, _evidence_calls, _project, _report_call


def test_critic_gap_list_helpers_tests_scripts_and_limit(tmp_path: Path) -> None:
    app = tmp_path / "app"
    tags = app / "templatetags"
    tests = app / "tests"
    other = tmp_path / "other" / "tests"
    static = tmp_path / "static"
    for folder in (tags, tests, other, static):
        folder.mkdir(parents=True)
    (app / "views.py").write_text(
        "from app.helpers import fmt\n{% load extras %}\nvalue = fmt(1)\n",
        encoding="utf-8",
    )
    (app / "helpers.py").write_text("from app.calc import duration\n\ndef fmt(n):\n    return n\n", encoding="utf-8")
    (app / "calc.py").write_text("def duration():\n    return 1\n", encoding="utf-8")
    (app / "__init__.py").write_text("", encoding="utf-8")
    (app / "empty.py").write_text("\n", encoding="utf-8")
    (tags / "extras.py").write_text("def extras():\n    return 1\n", encoding="utf-8")
    (app / "page.html").write_text(
        "{% load extras %}\n<script src=\"/static/page.js\"></script>\nhello\n",
        encoding="utf-8",
    )
    (static / "page.js").write_text("console.log(1)\n", encoding="utf-8")
    (tests / "test_views.py").write_text("from app.helpers import fmt\n\ndef test_fmt():\n    assert fmt(1)\n", encoding="utf-8")
    (tests / "test_helpers.py").write_text("from app.helpers import fmt\n\ndef test_helper():\n    assert fmt(1)\n", encoding="utf-8")
    (other / "test_unrelated.py").write_text("from hc.api.models import Check\n\ndef test_other():\n    assert True\n", encoding="utf-8")
    (tmp_path / "hc" / "api").mkdir(parents=True)
    (tmp_path / "hc" / "api" / "models.py").write_text("class Check:\n    pass\n", encoding="utf-8")

    gaps = related_unopened(
        tmp_path,
        [
            {"file": "app/views.py", "quote": "value = fmt(1)"},
            {"file": "app/page.html", "quote": "hello"},
        ],
        opened=["app/views.py"],
    )
    assert "app/helpers.py" in gaps
    assert "app/templatetags/extras.py" in gaps
    assert "app/calc.py" not in gaps
    assert "static/page.js" in gaps
    assert "app/tests/test_views.py" in gaps
    assert "app/__init__.py" not in gaps
    assert "app/empty.py" not in gaps
    assert "app/views.py" not in gaps
    assert "other/tests/test_unrelated.py" not in gaps
    assert len(gaps) <= 8
    assert gaps.index("static/page.js") < gaps.index("app/tests/test_views.py")
    assert gaps.index("app/tests/test_views.py") < gaps.index("app/helpers.py")


def test_clause_list_accepts_section_wording_and_reason() -> None:
    cleaned = sanitize_scope(
        ScopeResult(
            verdict="in_scope",
            clauses=["Section 3.1", "clause 2.4"],
            broken_assumptions=[],
            reason="Section 3.1 covers length limits. It also qualifies under 2.4.",
        )
    )
    assert "3.1" in cleaned["clauses"]
    assert "2.4" in cleaned["clauses"]
    from_reason = sanitize_scope(
        ScopeResult(
            verdict="in_scope",
            clauses=[],
            broken_assumptions=[],
            reason="Section 3.1 expressly includes adding sensible length limits.",
        )
    )
    assert from_reason["clauses"] == ["3.1"]


def test_close_call_when_allowance_is_tight() -> None:
    impacts = [
        {"file": "app/views.py", "change_needed": "must_change"},
        {"file": "app/forms.py", "change_needed": "must_change"},
        {"file": "app/page.html", "change_needed": "check_only"},
    ]
    flagged = set_close_call({"verdict": "in_scope", "clauses": ["2.4", "3.1"]}, impacts)
    assert flagged["close_call"] == "true"
    assert flagged["verdict"] == "in_scope"
    loose = set_close_call(
        {"verdict": "in_scope", "clauses": ["3.1"]},
        [{"file": "app/views.py", "change_needed": "must_change"}],
    )
    assert loose["close_call"] == "false"
    not_relying = set_close_call(
        {"verdict": "new_work", "clauses": ["2.4", "4.2"]},
        impacts,
    )
    assert not_relying["close_call"] == "false"
    assert not_relying["verdict"] == "new_work"


def test_second_pass_skips_same_read_and_gets_prior_context(tmp_path: Path) -> None:
    _project(tmp_path)
    first = AIMessage(
        "",
        tool_calls=[{"name": "read_file", "args": {"path": "hc/views.py", "start_line": 1}, "id": "r0"}],
    )
    extra_reads = [
        AIMessage(
            "",
            tool_calls=[{"name": "read_file", "args": {"path": "hc/views.py", "start_line": n}, "id": f"rx{n}"}],
        )
        for n in (2, 3, 4)
    ]
    model = ScriptedModel(replies=[first, *_evidence_calls()[:3], *extra_reads, _report_call("ok")])
    result = investigate(
        model,
        tmp_path,
        "Second pass. Open gap files first. Files already read: hc/views.py:1",
        prior_reads=["hc/views.py:1"],
        search_budget=12,
    )
    blocked = [
        m
        for m in result.messages
        if isinstance(m, ToolMessage) and m.name == "read_file" and "already read this part" in str(m.content)
    ]
    assert blocked


def test_scope_rules_allowance_and_technical_unknown() -> None:
    covered = apply_scope_rules(
        {
            "verdict": "new_work",
            "clauses": ["2.3"],
            "broken_assumptions": [],
            "reason": "Adds message content.",
            "unknown": "",
        },
        application_file_count=2,
        database_change="no",
        request_unclear=False,
    )
    assert covered["verdict"] == "in_scope"
    assert "2.4" in covered["clauses"]

    technical = apply_scope_rules(
        {
            "verdict": "needs_clarification",
            "clauses": ["4.1"],
            "broken_assumptions": [],
            "reason": "Unknown whether a stored field is needed.",
            "unknown": "",
        },
        application_file_count=3,
        database_change="unsure",
        request_unclear=False,
    )
    assert technical["verdict"] == "new_work"
    assert technical["unknown"]

    unclear = apply_scope_rules(
        {
            "verdict": "needs_clarification",
            "clauses": [],
            "broken_assumptions": [],
            "reason": "The request does not say what to change.",
            "unknown": "",
        },
        application_file_count=0,
        database_change="unsure",
        request_unclear=True,
    )
    assert unclear["verdict"] == "needs_clarification"


def _scope(verdict: str, clauses: list[str], reason: str = "Model reason.") -> dict:
    return {
        "verdict": verdict,
        "clauses": clauses,
        "broken_assumptions": [],
        "reason": reason,
        "unknown": "",
    }


def test_included_section3_stays_in_scope_over_file_limit() -> None:
    kept = apply_scope_rules(_scope("in_scope", ["3.1", "2.4"]), 4, "no")
    assert kept["verdict"] == "in_scope"


def test_section4_with_section3_over_file_limit_is_new_work() -> None:
    changed = apply_scope_rules(_scope("in_scope", ["2.4", "3.3", "4.1"]), 4, "no")
    assert changed["verdict"] == "new_work"


def test_only_allowance_over_file_limit_is_new_work() -> None:
    changed = apply_scope_rules(_scope("in_scope", ["2.4"]), 4, "no")
    assert changed["verdict"] == "new_work"


def test_section4_within_allowance_stays_in_scope() -> None:
    kept = apply_scope_rules(_scope("in_scope", ["2.4", "4.1"]), 2, "no")
    assert kept["verdict"] == "in_scope"


def test_section4_with_database_change_is_new_work() -> None:
    changed = apply_scope_rules(_scope("in_scope", ["2.4", "4.1"]), 2, "yes")
    assert changed["verdict"] == "new_work"


def test_unique_run_id_and_resume_latest_paused(tmp_path: Path, monkeypatch) -> None:
    first = make_run_id("P2", datetime(2026, 12, 26, 21, 15, 1))
    second = make_run_id("P2", datetime(2026, 12, 26, 21, 16, 2))
    assert first != second
    assert first.startswith("P2-20261226-")
    runs = tmp_path / "runs"
    runs.mkdir()
    payload = {
        "id": "P2",
        "run_id": second,
        "thread_id": second,
        "status": "paused",
        "state": {"run_id": second},
    }
    (runs / "P2-graph.json").write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr("investigator.run_graph.ROOT", tmp_path)
    assert latest_paused_thread("P2") == second
    payload["status"] = "finished"
    (runs / "P2-graph.json").write_text(json.dumps(payload), encoding="utf-8")
    assert latest_paused_thread("P2") is None
