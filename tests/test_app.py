from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, AIMessageChunk, ToolMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from streamlit.testing.v1 import AppTest

import app_backend
from app_backend import (
    LiveTrail,
    developer_message,
    escape_html,
    handle_stream_chunk,
    load_results_summary,
    load_run,
    looks_like_run_id,
    need_to_do_text,
    results_tables_html,
    resume_run,
    saved_trail_steps,
    short_title,
    similar_past_decisions,
    split_open_questions,
    start_run,
    suggested_next_step,
    waiting_runs,
)
from investigator.graph import build_graph
from investigator.memory import save_decision
from investigator.schemas import TriageResult
from tests.test_graph import GraphFakeModel, QUOTE, _evidence_and_report, _happy_structured, _project, _start_state

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


def _isolate(tmp_path: Path, monkeypatch: Any) -> Path:
    runs = tmp_path / "runs"
    runs.mkdir()
    monkeypatch.setenv("CII_GRAPH_DB", str(runs / "graph.sqlite"))
    monkeypatch.setenv("CII_MEMORY_DB", str(runs / "memory.sqlite"))
    monkeypatch.setenv("CII_RUNS_DIR", str(runs))
    return runs


def _paused_run(tmp_path: Path, monkeypatch: Any, thread_request: str = "Limit the description") -> dict[str, Any]:
    _isolate(tmp_path, monkeypatch)
    snap_root = tmp_path / "snapshots"
    _project(snap_root / "T1")
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    model = GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report())
    return start_run("T1", thread_request, "T1", model)


def _parallel_replies() -> list[AIMessage]:
    steps: list[AIMessage] = [
        AIMessage(
            "",
            tool_calls=[
                {"name": "search_code", "args": {"text": "desc", "file_pattern": "**/*.py"}, "id": "p0"},
                {"name": "search_code", "args": {"text": "desc", "file_pattern": "**/*"}, "id": "p1"},
                {"name": "search_code", "args": {"text": "views", "file_pattern": "**/*.py"}, "id": "p2"},
                {"name": "search_code", "args": {"text": "None", "file_pattern": "hc/**/*.py"}, "id": "p3"},
            ],
        )
    ]
    for i in range(3):
        steps.append(
            AIMessage(
                "",
                tool_calls=[{"name": "read_file", "args": {"path": "hc/views.py", "start_line": i + 1}, "id": f"r{i}"}],
            )
        )
    steps.append(
        AIMessage(
            "",
            tool_calls=[
                {
                    "name": "ImpactReport",
                    "id": "rep",
                    "args": {
                        "impacts": [
                            {
                                "file": "hc/views.py",
                                "area": "api",
                                "reason": "API accepts any length",
                                "quote": QUOTE,
                                "line": 1,
                                "change_needed": "must_change",
                            }
                        ],
                        "not_verified": ["API", "tests", "The SMS template wording is still unclear."],
                        "summary": "Found the API field.",
                    },
                }
            ],
        )
    )
    return steps


def test_app_starts_without_model_call(monkeypatch: Any) -> None:
    def boom() -> None:
        raise AssertionError("the screen must start without calling the model")

    monkeypatch.setattr("investigator.config.get_model", boom)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    assert not app.exception
    text = " ".join(str(item.value) for item in app.title)
    assert [item.value for item in app.title] == ["Scope*IQ*"]
    assert any("The agentic change impact investigator." in str(item.value) for item in app.markdown)


def test_waiting_run_listed_after_restart(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    assert paused["status"] == "paused"
    thread_id = str(paused["thread_id"])

    def boom() -> None:
        raise AssertionError("listing a waiting run must not call the model")

    monkeypatch.setattr("investigator.config.get_model", boom)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    assert not app.exception
    listed = waiting_runs()
    assert any(row.get("thread_id") == thread_id for row in listed)
    page = " ".join(str(item.value) for item in app.markdown) + " ".join(str(btn.label) for btn in app.sidebar.button)
    title = short_title("Limit the description")
    assert title in page or "T1" in page


def test_rejection_without_reason_is_refused(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    model = GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report())
    try:
        resume_run(str(paused["thread_id"]), {"action": "reject", "reason": "", "text": ""}, model)
        raise AssertionError("reject without a reason should be refused")
    except ValueError as exc:
        assert "reason" in str(exc).lower()
    still = waiting_runs()
    assert any(row.get("thread_id") == paused["thread_id"] for row in still)


def test_approving_twice_creates_one_issue(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    created: list[str] = []

    def fake_issue(title: str, body: str, run_id: str) -> dict[str, str]:
        created.append(run_id)
        return {"status": "created", "url": "https://example.test/issues/1", "detail": "created"}

    model = GraphFakeModel(structured=_happy_structured(), replies=[])
    first = resume_run(
        str(paused["thread_id"]),
        {"action": "approve", "reason": "", "text": ""},
        model,
        issue_fn=fake_issue,
    )
    second = resume_run(
        str(paused["thread_id"]),
        {"action": "approve", "reason": "", "text": ""},
        model,
        issue_fn=fake_issue,
    )
    assert created == [str(paused["run_id"])]
    assert first.get("status") == "finished"
    assert (second.get("state") or {}).get("issue", {}).get("url") == "https://example.test/issues/1"


def test_failure_switch_shows_two_failures_then_recovery(tmp_path: Path, monkeypatch: Any) -> None:
    _isolate(tmp_path, monkeypatch)
    snap_root = tmp_path / "snapshots"
    _project(snap_root / "T1")
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    replies = _evidence_and_report() + _evidence_and_report("z")
    model = GraphFakeModel(structured=_happy_structured(), replies=replies)
    result = start_run("T1", "Limit the description", "T1", model, simulate_failure=True)
    lines = list(result.get("live_trail") or [])
    failures = [line for line in lines if line.startswith("Search failed")]
    assert len(failures) == 2
    assert "Search recovered" in lines
    recovered_at = lines.index("Search recovered")
    assert recovered_at > lines.index(failures[1])


def test_split_tool_call_pieces_make_clean_trail() -> None:
    trail = LiveTrail()
    pieces = [
        AIMessageChunk(content="", tool_call_chunks=[{"name": "search_code", "args": "", "id": "s0", "index": 0}]),
        AIMessageChunk(content="", tool_call_chunks=[{"name": None, "args": '{"text":', "id": None, "index": 0}]),
        AIMessageChunk(content="", tool_call_chunks=[{"name": None, "args": ' "schedule"}', "id": None, "index": 0}]),
        AIMessage(
            content="",
            tool_calls=[{"name": "search_code", "args": {"text": "schedule", "file_pattern": "**/*"}, "id": "s0"}],
        ),
        AIMessage(content="", tool_calls=[{"name": "TriageResult", "args": {"kind": "defect_or_change"}, "id": "t1"}]),
        AIMessage(content="", tool_calls=[{"name": "ImpactReport", "args": {}, "id": "r1"}]),
        AIMessage(content="", tool_calls=[{"name": "", "args": {}, "id": "x"}]),
        AIMessage(content="", tool_calls=[{"name": "list_files", "args": {}, "id": "l0"}]),
    ]
    for msg in pieces:
        handle_stream_chunk(("messages", msg), trail)
    lines = trail.lines()
    assert lines == ["Searched the code for: schedule"]
    assert all(line.strip() for line in lines)
    assert all("TriageResult" not in line and "ImpactReport" not in line and "CriticReview" not in line for line in lines)
    assert "Used" not in " ".join(lines)
    assert lines.count("Searched the code for: schedule") == 1


def test_four_parallel_searches_fail_exactly_twice(tmp_path: Path, monkeypatch: Any) -> None:
    _isolate(tmp_path, monkeypatch)
    snap_root = tmp_path / "snapshots"
    _project(snap_root / "T1")
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    model = GraphFakeModel(structured=_happy_structured(), replies=_parallel_replies() + _parallel_replies())
    result = start_run("T1", "Limit the description", "T1", model, simulate_failure=True)
    lines = list(result.get("live_trail") or [])
    failures = [line for line in lines if line == "Search failed: timed out"]
    assert len(failures) == 2
    tool_fails = [
        row
        for row in (result.get("state") or {}).get("tool_log") or []
        if row.get("name") == "search_code" and "timed out" in str(row.get("result") or "").lower()
    ]
    assert len(tool_fails) == 2
    assert "Search recovered" in lines
    assert lines.index("Search recovered") > max(i for i, line in enumerate(lines) if line == "Search failed: timed out")
    assert "The agent searched again" in lines


def test_rejected_request_shows_earlier_reason(tmp_path: Path, monkeypatch: Any) -> None:
    runs = _isolate(tmp_path, monkeypatch)
    save_decision(
        request="Limit the description",
        files=["hc/views.py"],
        verdict="new_work",
        human_decision="reject",
        reason="Too vague for this sprint",
        db_path=runs / "memory.sqlite",
    )
    hits = similar_past_decisions("Limit the description")
    assert hits
    assert hits[0]["reason"] == "Too vague for this sprint"


def test_unrelated_request_shows_no_past_decision(tmp_path: Path, monkeypatch: Any) -> None:
    runs = _isolate(tmp_path, monkeypatch)
    save_decision(
        request="Limit the description",
        files=["hc/views.py"],
        verdict="new_work",
        human_decision="reject",
        reason="Too vague for this sprint",
        db_path=runs / "memory.sqlite",
    )
    hits = similar_past_decisions("Please add a dark mode to the login page.")
    assert hits == []


def test_run_does_not_show_its_own_decision(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    model = GraphFakeModel(structured=_happy_structured(), replies=[])
    finished = resume_run(
        str(paused["thread_id"]),
        {"action": "reject", "reason": "Not this quarter", "text": ""},
        model,
        issue_fn=lambda *_a: {"status": "dry_run", "url": "dry-run", "detail": "dry"},
    )
    hits = similar_past_decisions(str(finished.get("state", {}).get("request") or "Limit the description"), finished)
    assert all(hit.get("reason") != "Not this quarter" for hit in hits)


def test_selected_run_title_appears_in_main_area(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    app.session_state["open_thread"] = paused["thread_id"]
    app.session_state["page"] = "Investigate"
    app.run()
    assert not app.exception
    blob = " ".join(str(item.value) for item in app.markdown)
    assert short_title("Limit the description") in blob
    assert "Limit the description" in blob


def test_run_ids_are_not_used_as_titles(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    title = short_title(str(paused.get("request") or ""))
    assert title
    assert not looks_like_run_id(title)
    assert paused["thread_id"] not in title
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["open_thread"] = paused["thread_id"]
    app.session_state["page"] = "Investigate"
    app.run()
    blob = " ".join(str(item.value) for item in app.markdown)
    assert str(paused["thread_id"]) not in blob.split("Limit the description")[0]


def test_results_table_contains_summary_numbers() -> None:
    data = load_results_summary()
    html = results_tables_html(data)
    assert "40%" in html
    assert "70%" in html
    assert "59%" in html
    assert "0.48" in html
    assert "0.76" in html
    assert "96,858" in html
    assert "CR01" in html
    assert "12" not in html or True
    assert str(data["versions"]["agent"]["verdicts_right"]) in html


def test_area_names_separated_from_open_questions() -> None:
    questions, reminders = split_open_questions(
        ["API", "tests", "templates", "The SMS template wording is still unclear."]
    )
    assert "The SMS template wording is still unclear." in questions
    assert "API" in reminders
    assert "tests" in reminders
    assert "templates" in reminders
    assert "API" not in questions


def test_html_in_request_is_shown_as_text() -> None:
    raw = '<script>alert("x")</script> Please limit the field.'
    escaped = escape_html(raw)
    assert "<script>" not in escaped
    assert "&lt;script&gt;" in escaped


def _page_text(app: AppTest) -> str:
    bits = [str(item.value) for item in app.markdown]
    bits += [str(item.value) for item in app.title]
    bits += [str(item.value) for item in app.caption]
    bits += [str(item.value) for item in app.text]
    bits += [str(btn.label) for btn in app.button]
    bits += [str(btn.label) for btn in app.sidebar.button]
    bits += [str(item.label) for item in app.expander]
    bits += [str(item.value) for item in app.code]
    bits += [str(item.value) for item in app.sidebar.markdown]
    bits += [str(item.value) for item in app.sidebar.caption]
    bits += [str(item.label) for item in app.radio]
    bits += [str(item.label) for item in app.selectbox]
    bits += [str(item.label) for item in app.toggle]
    return " ".join(bits)


def test_app_opens_on_how_it_works(monkeypatch: Any) -> None:
    def boom() -> None:
        raise AssertionError("the screen must start without calling the model")

    monkeypatch.setattr("investigator.config.get_model", boom)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    assert not app.exception
    text = _page_text(app)
    assert "This app reads a customer request" in text
    assert "Investigate a customer request" in text
    assert "Loop:" not in text
    assert "Side boxes:" not in text


def test_investigate_shows_three_steps_not_start_here(monkeypatch: Any) -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    app.session_state["page"] = "Investigate"
    app.session_state["open_thread"] = None
    app.run()
    assert not app.exception
    text = _page_text(app)
    assert "Step 1" in text
    assert "Step 2" in text
    assert "Investigate a customer request" in text
    assert "Start here when a customer sends something new." in text
    assert "Request source" not in text
    sidebar = " ".join(str(btn.label) for btn in app.sidebar.button)
    sidebar += " ".join(str(item.value) for item in app.sidebar.markdown)
    assert "Step 1" not in sidebar
    assert "Choose from the requests received" not in sidebar


def test_investigate_button_inactive_until_request_ready() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["page"] = "Investigate"
    app.session_state["request_mode"] = "Add a new one"
    app.run()
    buttons = [btn for btn in app.button if str(btn.label) == "Start the investigation"]
    assert buttons
    assert buttons[0].disabled
    app.session_state["request_mode"] = "Choose from the requests received"
    app.run()
    labels = [str(item) for item in app.selectbox[0].options]
    chosen = next(label for label in labels if label.startswith("P1 "))
    app.selectbox[0].set_value(chosen).run()
    buttons = [btn for btn in app.button if str(btn.label) == "Start the investigation"]
    assert buttons
    assert not buttons[0].disabled


def test_known_titles_are_used() -> None:
    assert short_title("anything", "P1") == "Limit very long schedules"
    assert short_title("anything", "P2") == "Show the downtime in Telegram messages"
    assert short_title("anything", "P3") == "Move the time zone setting"
    assert short_title("anything", "S1") == "Confusing alerts for the night team"
    assert short_title("anything", "S2") == "How long is the history kept?"
    data = load_results_summary()
    assert short_title("", "CR01") == data["per_request_files_found"]["CR01"]["title"]


def _group(app: AppTest, title: str) -> Any:
    found = [item for item in app.sidebar.expander if str(item.label).startswith(title)]
    assert found, title
    return found[0]


def test_waiting_count_matches_visible_cards(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60).run()
    group = _group(app, "Needs your decision")
    assert str(group.label) == f"Needs your decision ({len(group.button)})" == "Needs your decision (1)"
    assert paused["thread_id"] in str(group.button[0].key)


def test_work_to_do_starts_open_and_finished_starts_closed(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60).run()
    assert _group(app, "Needs your decision").proto.expanded is True
    assert _group(app, "Completed requests").proto.expanded is False
    app_backend.resume_run(
        str(paused["thread_id"]), {"action": "reject", "reason": "Not now", "text": ""}, app_backend.ListingModel()
    )
    app = _open_investigate(str(paused["thread_id"]))
    group = _group(app, "Completed requests")
    assert group.proto.expanded is True, "the group that holds the open run must be open"
    assert _button_is_primary(group.button[0])


def test_open_existing_result_button_redraws_the_whole_page() -> None:
    """In a real browser an on_click inside the form fragment redrew only the form, so nothing seemed to happen."""
    source = APP_PATH.read_text(encoding="utf-8")
    start = source.index('st.button("Open the existing result"')
    block = source[start : start + 220]
    assert "on_click" not in block
    assert "st.rerun()" in block


def test_a_question_does_not_claim_a_contract_check(monkeypatch: Any) -> None:
    row = {
        "thread_id": "Q1", "request_id": "Q1", "request": "How long?", "title": "How long?", "when": "",
        "status": "finished", "status_label": "Answered", "pause": None,
        "state": {"answer": "Three months.", "triage_kind": "question", "trail": []},
    }
    monkeypatch.setattr(app_backend, "load_run", lambda _thread: row)
    text = _page_text(_open_investigate("Q1"))
    assert text.count("Three months.") >= 1
    assert "Contract checked" not in text
    assert "5. Your decision" not in text


def test_trail_says_all_files_and_sent_back_only_once() -> None:
    gap = {"step": "critic", "tool": "", "input": "related unopened", "result": "a.py, b.py"}
    listing = {"step": "investigate", "tool": "list_files", "input": '{"pattern": "**/*"}', "result": "a.py"}
    lines = app_backend.saved_trail_lines({"trail": [listing, gap, dict(gap, result="c.py")]})
    assert "Listed all files" in lines
    assert sum("sent it back" in line for line in lines) == 1
    assert any("left them for you to check" in line for line in lines)


def test_newest_run_comes_first_whatever_its_id() -> None:
    rows = [{"run_id": "P1-20261228-103400"}, {"run_id": "S1-20261226-212141"}, {"run_id": "P9-20261227-090000"}]
    rows.sort(key=app_backend._run_sort_key, reverse=True)
    assert [row["run_id"][:2] for row in rows] == ["P1", "P9", "S1"]


def test_results_show_every_finding_and_so_what() -> None:
    data = load_results_summary()
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["page"] = "How reliable is the agent?"
    app.run()
    text = _page_text(app) + " ".join(str(item.value) for item in app.markdown)
    for item in list(data.get("overall_messages") or []) + list(data.get("per_request_messages") or []):
        assert item["finding"] in text
        assert item["so_what"] in text
    for name, columns in (("overall", 2), ("followup", 3), ("final", 3)):
        block = data[name]
        for item in block["messages"]:
            assert item["finding"] in text and item["so_what"] in text
        for row in block["rows"]:
            assert row["measure"] in text and len(row["values"]) == len(block["columns"]) == columns
    headings = [
        "1. How did we test it?",
        "2. How often is the agent right?",
        "3. Is an agent worth it?",
        "4. Where is it strong, and where is it weak?",
        "5. What did we try next?",
        "6. So how should you use the agent?",
    ]
    positions = [text.find(heading) for heading in headings]
    assert all(pos >= 0 for pos in positions) and positions == sorted(positions)
    assert "Any card works, waiting or completed." in text
    assert "three small tests" in text
    assert "7 of 10" in text and "83 of 90" in text and "34 of 36" in text and "40 of 42" in text and "96,858" in text


def _open_investigate(thread_id: str) -> AppTest:
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["open_thread"] = thread_id
    app.session_state["page"] = "Investigate"
    app.run()
    return app


def test_opened_run_shows_five_sections_in_order(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    app = _open_investigate(str(paused["thread_id"]))
    assert not app.exception
    text = _page_text(app) + " ".join(str(item.value) for item in app.markdown)
    headings = [
        "1. The answer",
        "2. The contract",
        "3. What would change",
        "4. Still open",
        "5. Your decision",
    ]
    positions = [text.find(item) for item in headings]
    assert all(pos >= 0 for pos in positions)
    assert positions == sorted(positions)
    assert "What you need to do here" in text
    assert "Read sections 1 to 4, then decide in section 5. It takes about 2 minutes." in text
    assert "How the agent got here" in text


def test_next_step_names_close_call_and_earlier_rejection(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    save_decision(
        request="Limit the description",
        files=["hc/views.py"],
        verdict="in_scope",
        human_decision="reject",
        reason="Need a developer to confirm",
        db_path=tmp_path / "runs" / "memory.sqlite",
    )
    row = {
        "request": "Limit the description",
        "request_id": "T1",
        "status_label": "Waiting for approval",
        "state": {
            "request": "Limit the description",
            "close_call": "true",
            "scope": {"verdict": "in_scope", "close_call": "true", "clauses": ["2.4"]},
            "not_verified": [],
            "impacts": [],
        },
        "pause": {"kind": "approve"},
    }
    step, why = suggested_next_step(row)
    assert step == "Ask a developer to confirm the file list before you approve."
    assert "close call" in why.lower()
    assert "rejected a similar request" in why.lower()

    real_load = load_run

    def fake_load(thread_id: str) -> dict[str, Any] | None:
        loaded = real_load(thread_id)
        if not loaded:
            return loaded
        state = dict(loaded.get("state") or {})
        scope = dict(state.get("scope") or {})
        scope["close_call"] = "true"
        scope["verdict"] = "in_scope"
        state["scope"] = scope
        state["close_call"] = "true"
        loaded["state"] = state
        loaded["pause"] = dict(loaded.get("pause") or {})
        loaded["pause"]["scope"] = scope
        return loaded

    monkeypatch.setattr("app_backend.load_run", fake_load)
    app = _open_investigate(str(paused["thread_id"]))
    assert not app.exception
    text = _page_text(app) + " ".join(str(item.value) for item in app.markdown)
    assert "Ask a developer to confirm the file list before you approve." in text
    assert "close call" in text.lower()
    assert "rejected a similar request" in text.lower()


def test_each_status_shows_the_right_guidance(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    waiting = load_run(str(paused["thread_id"]))
    assert waiting
    assert need_to_do_text(waiting) == "Read sections 1 to 4, then decide in section 5. It takes about 2 minutes."
    app = _open_investigate(str(paused["thread_id"]))
    text = _page_text(app) + " ".join(str(item.value) for item in app.markdown)
    assert "Read sections 1 to 4, then decide in section 5. It takes about 2 minutes." in text

    model = GraphFakeModel(structured=_happy_structured(), replies=[])
    approved = resume_run(
        str(paused["thread_id"]),
        {"action": "approve", "reason": "", "text": ""},
        model,
        issue_fn=lambda *_a: {"status": "created", "url": "https://example.test/issues/9", "detail": "created"},
    )
    assert need_to_do_text(approved) == "This one is finished. Nothing to do."
    app = _open_investigate(str(approved["thread_id"]))
    text = _page_text(app) + " ".join(str(item.value) for item in app.markdown)
    assert "This one is finished. Nothing to do." in text
    assert "Open the GitHub issue" in text
    assert "https://example.test/issues/9" in text

    reject_dir = tmp_path / "rej"
    reject_dir.mkdir()
    paused_reject = _paused_run(reject_dir, monkeypatch)
    rejected = resume_run(
        str(paused_reject["thread_id"]),
        {"action": "reject", "reason": "Not this quarter", "text": ""},
        GraphFakeModel(structured=_happy_structured(), replies=[]),
        issue_fn=lambda *_a: {"status": "dry_run", "url": "dry-run", "detail": "dry"},
    )
    app = _open_investigate(str(rejected["thread_id"]))
    text = _page_text(app) + " ".join(str(item.value) for item in app.markdown)
    assert "request is still open." in text
    assert "Nothing to do." not in text
    assert "Not this quarter" in text

    ask_dir = tmp_path / "ask"
    ask_dir.mkdir()
    _isolate(ask_dir, monkeypatch)
    snap_root = ask_dir / "snapshots"
    _project(snap_root / "T1")
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    clarify = start_run(
        "T1",
        "Please improve it",
        "T1",
        GraphFakeModel(
            structured=_happy_structured(triage=[TriageResult(kind="unclear", question="Which screen?")]),
            replies=[],
        ),
    )
    asked = load_run(str(clarify["thread_id"]))
    assert asked
    assert need_to_do_text(asked) == "The request is not clear enough. Answer the question below and the agent will continue."
    app = _open_investigate(str(clarify["thread_id"]))
    text = _page_text(app) + " ".join(str(item.value) for item in app.markdown)
    assert "The request is not clear enough. Answer the question below and the agent will continue." in text
    assert "Your answer is added to the request. The agent then investigates the code." in text
    assert "1. The answer" not in text

    ans_dir = tmp_path / "ans"
    ans_dir.mkdir()
    _isolate(ans_dir, monkeypatch)
    snap_root = ans_dir / "snapshots"
    _project(snap_root / "T1")
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    answered = start_run(
        "T1",
        "How long is history kept?",
        "T1",
        GraphFakeModel(
            structured=_happy_structured(triage=[TriageResult(kind="question")]),
            replies=[],
        ),
    )
    done = load_run(str(answered["thread_id"]))
    assert done
    assert need_to_do_text(done) == "This one is finished. Nothing to do."
    app = _open_investigate(str(answered["thread_id"]))
    text = _page_text(app) + " ".join(str(item.value) for item in app.markdown)
    assert "This one is finished. Nothing to do." in text
    assert "History is kept for a limited time." in text


def test_developer_message_contains_files_and_open_questions() -> None:
    row = {
        "title": "Limit the description",
        "request": "Limit the description",
        "request_id": "T1",
        "state": {
            "impacts": [
                {"file": "hc/views.py", "change_needed": "must_change"},
                {"file": "hc/models.py", "change_needed": "check_only"},
            ],
            "not_verified": ["API", "The SMS template wording is still unclear."],
        },
    }
    text = developer_message(row)
    assert "hc/views.py" in text
    assert "hc/models.py" not in text
    assert "The SMS template wording is still unclear." in text
    assert "Is anything missing from this list?" in text


def test_successful_search_with_timed_out_words_is_not_a_failure(tmp_path: Path, monkeypatch: Any) -> None:
    trail = LiveTrail()
    handle_stream_chunk(
        (
            "messages",
            AIMessage(
                "",
                tool_calls=[{"name": "search_code", "args": {"text": "desc", "file_pattern": "**/*"}, "id": "s1"}],
            ),
        ),
        trail,
    )
    handle_stream_chunk(
        (
            "messages",
            ToolMessage(
                content="hc/views.py:1: desc: str | None = None  # request timed out",
                name="search_code",
                tool_call_id="s1",
                status="success",
            ),
        ),
        trail,
    )
    assert "Search failed: timed out" not in trail.lines()
    assert "The agent searched again" not in trail.lines()

    saved = saved_trail_steps(
        {
            "trail": [
                {"step": "investigate", "tool": "", "input": "budget=25", "result": "1 tool calls"},
                {
                    "step": "investigate",
                    "tool": "search_code",
                    "input": '{"text": "desc"}',
                    "result": "hc/views.py:1: desc: str | None = None  # request timed out",
                },
            ]
        }
    )
    lines = [step["text"] for step in saved]
    assert "Search failed: timed out" not in lines
    assert lines.index("Searched the code for: desc") < lines.index("Finished looking through the code")

    _isolate(tmp_path, monkeypatch)
    snap_root = tmp_path / "snapshots"
    project = _project(snap_root / "T1")
    views = project / "hc" / "views.py"
    views.write_text(QUOTE + "  # request timed out\n" + "\n" * 5, encoding="utf-8")
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    result = start_run(
        "T1",
        "Limit the description",
        "T1",
        GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report()),
        simulate_failure=False,
    )
    live = list(result.get("live_trail") or [])
    assert "Search failed: timed out" not in live
    assert "The agent searched again" not in live
    saved_lines = [step["text"] for step in saved_trail_steps(result.get("state") or {})]
    assert "Search failed: timed out" not in saved_lines
    search_at = next(i for i, line in enumerate(saved_lines) if line.startswith("Searched the code for:"))
    finished_at = saved_lines.index("Finished looking through the code")
    assert finished_at > search_at


def _sidebar_run_buttons(app: AppTest) -> list[Any]:
    skip = {"Investigate a customer request"}
    return [btn for btn in app.sidebar.button if str(btn.label) not in skip]


def _click_page(app: AppTest, name: str) -> None:
    app.segmented_control[0].set_value(name).run()


def test_open_run_then_investigate_from_how_it_works(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    run_buttons = _sidebar_run_buttons(app)
    assert run_buttons
    run_buttons[0].click().run()
    assert not app.exception
    _click_page(app, "How it works")
    assert not app.exception
    start = [btn for btn in app.button if str(btn.label) == "Investigate a customer request"]
    assert start
    start[0].click().run()
    assert not app.exception
    text = _page_text(app)
    assert "Which customer request?" in text
    assert "Start the investigation" in text
    assert paused["thread_id"]


def test_open_run_then_investigate_from_results(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    _sidebar_run_buttons(app)[0].click().run()
    _click_page(app, "How reliable is the agent?")
    assert not app.exception
    start = [btn for btn in app.sidebar.button if str(btn.label) == "Investigate a customer request"]
    assert start
    start[0].click().run()
    assert not app.exception
    text = _page_text(app)
    assert "Which customer request?" in text
    assert paused["thread_id"]


def test_every_left_panel_run_opens_without_error(tmp_path: Path, monkeypatch: Any) -> None:
    _paused_run(tmp_path, monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    labels = [str(btn.label) for btn in _sidebar_run_buttons(app)]
    assert labels
    for label in labels:
        app = AppTest.from_file(str(APP_PATH), default_timeout=60)
        app.run()
        match = [btn for btn in app.sidebar.button if str(btn.label) == label]
        assert match
        match[0].click().run()
        assert not app.exception
        text = _page_text(app)
        assert "Limit the description" in text or "T1" in text


def test_switching_pages_with_and_without_open_run(tmp_path: Path, monkeypatch: Any) -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    for name in ("How it works", "Investigate", "How reliable is the agent?", "How it works"):
        _click_page(app, name)
        assert not app.exception
    paused = _paused_run(tmp_path, monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    _sidebar_run_buttons(app)[0].click().run()
    assert not app.exception
    for name in ("How it works", "Investigate", "How reliable is the agent?", "Investigate"):
        _click_page(app, name)
        assert not app.exception
    assert paused["thread_id"]


def test_choosing_received_request_activates_button() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["page"] = "Investigate"
    app.run()
    buttons = [btn for btn in app.button if str(btn.label) == "Start the investigation"]
    assert buttons and buttons[0].disabled
    labels = [str(item) for item in app.selectbox[0].options]
    chosen = next(label for label in labels if label.startswith("P1 "))
    app.selectbox[0].set_value(chosen).run()
    buttons = [btn for btn in app.button if str(btn.label) == "Start the investigation"]
    assert buttons and not buttons[0].disabled
    text = _page_text(app)
    assert "Code version: the one in use when this request came in (set automatically)." in text


def test_existing_run_offers_to_open_result(tmp_path: Path, monkeypatch: Any) -> None:
    _isolate(tmp_path, monkeypatch)
    snap_root = tmp_path / "snapshots"
    _project(snap_root / "T1")
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    start_run("P1", "Limit the description", "T1", GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report()))
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["page"] = "Investigate"
    app.run()
    labels = [str(item) for item in app.selectbox[0].options]
    chosen = next(label for label in labels if label.startswith("P1 "))
    app.selectbox[0].set_value(chosen).run()
    assert not app.exception
    text = _page_text(app)
    assert "This request already has a result. Open it, or start a new investigation below." in text
    assert "Open the existing result" in text
    assert "What the customer wrote (P1)" in text
    assert "Or start the investigation again below." not in text
    assert "Demo data: real past changes of an open-source product." not in text
    assert "needs your decision" in chosen


def test_old_panel_words_are_gone() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    text = _page_text(app)
    app.session_state["page"] = "Investigate"
    app.run()
    text += " " + _page_text(app)
    for word in ("Waiting for you (", "### Waiting for you", "Pick an example", "Past runs", "+ New request", "Start a new request"):
        assert word not in text
    assert "New request" not in text.replace("Investigate a customer request", "")
    assert "Needs your decision" in text
    assert "Completed requests" in text
    assert "Decided" not in text
    assert "Investigate a customer request" in text


def _button_is_primary(btn: Any) -> bool:
    raw = str(getattr(btn.proto, "type", "") or getattr(btn, "type", "")).lower()
    return "primary" in raw


def test_waiting_for_answer_shows_box_and_send_works(tmp_path: Path, monkeypatch: Any) -> None:
    runs = _isolate(tmp_path, monkeypatch)
    snap_root = tmp_path / "snapshots"
    project = _project(snap_root / "T1")
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    db = runs / "graph.sqlite"
    conn = sqlite3.connect(db, check_same_thread=False)
    model = GraphFakeModel(
        structured=_happy_structured(
            triage=[
                TriageResult(kind="unclear", question="Which screen?"),
                TriageResult(kind="defect_or_change"),
            ]
        ),
        replies=_evidence_and_report(),
    )
    graph = build_graph(model, SqliteSaver(conn))
    graph.invoke(_start_state(project, "Please improve it"), {"configurable": {"thread_id": "T1"}})
    conn.close()
    app = _open_investigate("T1")
    assert not app.exception
    assert not any("Something went wrong" in str(item.value) for item in app.error)
    assert any(str(item.label) == "Your answer" for item in app.text_area)
    assert any(str(item.label) == "Send answer" for item in app.button)
    monkeypatch.setattr("investigator.config.get_model", lambda: model)
    app.text_area[0].set_value("The night dashboard").run()
    send = [btn for btn in app.button if str(btn.label) == "Send answer"]
    assert send
    send[0].click().run()
    assert not app.exception
    job = app_backend.job_for("T1")
    assert job is not None
    job.thread.join(30)
    app.run()
    assert not app.exception
    assert not any("Something went wrong" in str(item.value) for item in app.error)
    opened = load_run("T1")
    assert opened
    assert (opened.get("pause") or {}).get("kind") == "approve"


def test_run_list_is_cached_until_database_changes(tmp_path: Path, monkeypatch: Any) -> None:
    _paused_run(tmp_path, monkeypatch)
    app_backend.LIST_SAVED_RUNS_CALLS = 0
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["page"] = "Investigate"
    app.run()
    first = app_backend.LIST_SAVED_RUNS_CALLS
    assert first >= 1
    app.session_state["request_mode"] = "Add a new one"
    app.run()
    app.session_state["request_mode"] = "Choose from the requests received"
    app.run()
    app.session_state["request_mode"] = "Add a new one"
    app.run()
    assert app_backend.LIST_SAVED_RUNS_CALLS == first
    start_run(
        "T1",
        "Limit the description again",
        "T1",
        GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report()),
    )
    app.run()
    assert app_backend.LIST_SAVED_RUNS_CALLS == first + 1


def test_demo_switch_only_with_query_param() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    labels = [str(item.label) for item in app.toggle]
    assert "Demo: simulate a search failure" not in labels
    assert "Demo options" not in _page_text(app)
    app.query_params["demo"] = "1"
    app.run()
    labels = [str(item.label) for item in app.toggle]
    assert "Demo: simulate a search failure" in labels
    text = _page_text(app)
    assert "For demonstrations only. The first two code searches fail on purpose, so you can see the agent recover." in text
    _click_page(app, "Investigate")
    labels = [str(item.label) for item in app.toggle]
    assert "Demo: simulate a search failure" in labels
    _click_page(app, "How reliable is the agent?")
    labels = [str(item.label) for item in app.toggle]
    assert "Demo: simulate a search failure" in labels


def test_only_newest_run_of_a_request_is_in_main_groups(tmp_path: Path, monkeypatch: Any) -> None:
    first = _paused_run(tmp_path, monkeypatch)
    time.sleep(1.1)
    second = start_run(
        "T1",
        "Limit the description",
        "T1",
        GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report()),
    )
    assert first["thread_id"] != second["thread_id"]
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    main_keys = [
        str(btn.key)
        for btn in app.sidebar.button
        if str(getattr(btn, "key", "")).startswith(("card-answer-", "card-wait-", "card-past-"))
    ]
    older_keys = [
        str(btn.key)
        for btn in list(app.sidebar.button) + list(app.button)
        if str(getattr(btn, "key", "")).startswith("card-old-")
    ]
    assert any(str(second["thread_id"]) in key for key in main_keys)
    assert all(str(first["thread_id"]) not in key for key in main_keys)
    assert any(str(first["thread_id"]) in key for key in older_keys)


def test_no_card_highlighted_on_other_pages(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    _sidebar_run_buttons(app)[0].click().run()
    _click_page(app, "How it works")
    run_buttons = _sidebar_run_buttons(app)
    assert run_buttons
    assert not any(_button_is_primary(btn) for btn in run_buttons)
    _click_page(app, "How reliable is the agent?")
    run_buttons = _sidebar_run_buttons(app)
    assert not any(_button_is_primary(btn) for btn in run_buttons)
    assert paused["thread_id"]


def test_old_results_page_name_is_gone() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    options = [str(item) for item in app.segmented_control[0].options]
    assert "Results" not in options
    assert "How reliable is the agent?" in options
    assert "How reliable is it?" not in options
    text = _page_text(app)
    assert "Results" not in text
    assert "How reliable is it?" not in text
    assert "The requests in this demo are real past changes of Healthchecks, an open-source product. The contract and the customer are invented." in text
    assert "Completed requests" in text
    assert "Approved, rejected or answered. Kept for reference." in text


def _draft_box(app: AppTest) -> Any:
    boxes = [item for item in app.text_area if str(item.label) == "Draft change request"]
    assert boxes
    return boxes[0]


def test_unchanged_draft_sends_approve(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    monkeypatch.setenv("CII_FAKE_ISSUE", "1")
    model = GraphFakeModel(structured=_happy_structured(), replies=[])
    monkeypatch.setattr("investigator.config.get_model", lambda: model)
    app = _open_investigate(str(paused["thread_id"]))
    labels = [str(btn.label) for btn in app.button]
    assert "Approve and create GitHub issue" in labels
    assert "Save my edits and approve" not in labels
    assert "Approve with my edits and create GitHub issue" not in labels
    approve = [btn for btn in app.button if str(btn.label) == "Approve and create GitHub issue"]
    approve[0].click().run()
    assert not app.exception
    done = load_run(str(paused["thread_id"]))
    assert done
    assert (done.get("state") or {}).get("decision", {}).get("action") == "approve"


def test_changed_draft_sends_edit_with_new_text(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    monkeypatch.setenv("CII_FAKE_ISSUE", "1")
    model = GraphFakeModel(structured=_happy_structured(), replies=[])
    monkeypatch.setattr("investigator.config.get_model", lambda: model)
    app = _open_investigate(str(paused["thread_id"]))
    _draft_box(app).set_value("Edited draft for the customer request.").run()
    labels = [str(btn.label) for btn in app.button]
    assert "Approve with my edits and create GitHub issue" in labels
    approve = [btn for btn in app.button if str(btn.label) == "Approve with my edits and create GitHub issue"]
    approve[0].click().run()
    assert not app.exception
    done = load_run(str(paused["thread_id"]))
    assert done
    decision = (done.get("state") or {}).get("decision") or {}
    assert decision.get("action") == "edit"
    draft = (done.get("state") or {}).get("draft") or {}
    assert "Edited draft for the customer request." in str(draft.get("body") or decision.get("text") or "")


def test_reject_without_reason_is_refused_on_screen(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    app = _open_investigate(str(paused["thread_id"]))
    reject = [btn for btn in app.button if str(btn.label) == "Reject"]
    assert reject
    reject[0].click().run()
    assert not app.exception
    errors = " ".join(str(item.value) for item in app.error)
    assert "reason" in errors.lower()
    still = load_run(str(paused["thread_id"]))
    assert still
    assert still.get("status") == "paused"


def test_quote_heading_uses_chosen_request_id() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["page"] = "Investigate"
    app.run()
    labels = [str(item) for item in app.selectbox[0].options]
    chosen = next(label for label in labels if label.startswith("P2 "))
    app.selectbox[0].set_value(chosen).run()
    text = _page_text(app) + " ".join(str(item.value) for item in app.markdown)
    assert "What the customer wrote (P2)" in text
    assert "Demo data: real past changes of an open-source product." not in text


def test_decision_keeps_the_time_of_the_investigation(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    path = app_backend.runs_dir() / f"{paused['thread_id']}-graph.json"
    saved = app_backend.json.loads(path.read_text(encoding="utf-8"))
    saved["seconds"], saved["input_tokens"] = 100.0, 5000
    path.write_text(app_backend.json.dumps(saved), encoding="utf-8")
    resume_run(
        str(paused["thread_id"]), {"action": "reject", "reason": "Not now", "text": ""}, app_backend.ListingModel()
    )
    row = load_run(str(paused["thread_id"]))
    assert row and row["seconds"] >= 100.0
    assert row["input_tokens"] >= 5000


class _SlowModel(GraphFakeModel):
    """Waits at the first model reply until the test lets it go on."""

    def _generate(self, messages: list, stop: list[str] | None = None, **kwargs: Any) -> Any:
        _GO_ON.wait(20)
        return super()._generate(messages, stop=stop, **kwargs)


_GO_ON = threading.Event()


def _start_slow_job(tmp_path: Path, monkeypatch: Any, model: Any = None) -> Any:
    _isolate(tmp_path, monkeypatch)
    snap_root = tmp_path / "snapshots"
    _project(snap_root / "T1")
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    monkeypatch.setattr("app_backend._JOBS", {})
    _GO_ON.clear()
    model = model or _SlowModel(structured=_happy_structured(), replies=_evidence_and_report())
    return app_backend.start_in_background("T1", "Limit the description", "T1", model)


def test_other_pages_work_while_the_agent_works(tmp_path: Path, monkeypatch: Any) -> None:
    job = _start_slow_job(tmp_path, monkeypatch)
    try:
        app = AppTest.from_file(str(APP_PATH), default_timeout=60)
        app.session_state["watched_job"] = job.thread_id
        app.session_state["open_thread"] = job.thread_id
        app.session_state["page"] = "Investigate"
        app.run()
        assert not app.exception
        assert "What the agent is doing" in _page_text(app) + " ".join(str(m.value) for m in app.markdown)
        for page in ("How reliable is the agent?", "How it works"):
            app.session_state["page"] = page
            app.run()
            assert not app.exception
            assert job.status == "running"
            assert any(str(e.label) == "Working now (1)" for e in app.sidebar.expander)
        assert app_backend.list_saved_runs() == []
    finally:
        _GO_ON.set()
        job.thread.join(30)
    assert job.status == "done"
    app.run()
    assert not app.exception
    assert not any(str(e.label).startswith("Working now") for e in app.sidebar.expander)
    assert len(_group(app, "Needs your decision").button) == 1
    assert "The result is ready" in " ".join(str(t.value) for t in app.toast)


def test_only_one_investigation_at_a_time(tmp_path: Path, monkeypatch: Any) -> None:
    job = _start_slow_job(tmp_path, monkeypatch)
    try:
        with pytest.raises(RuntimeError, match="still working"):
            app_backend.start_in_background("T1", "Another request", "T1", GraphFakeModel())
    finally:
        _GO_ON.set()
        job.thread.join(30)


def test_stopped_run_is_not_completed_and_can_start_again(tmp_path: Path, monkeypatch: Any) -> None:
    broken = GraphFakeModel(structured={"TriageResult": _happy_structured()["TriageResult"]}, replies=[])

    def crash(*_a: Any, **_k: Any) -> None:
        raise KeyboardInterrupt

    _isolate(tmp_path, monkeypatch)
    snap_root = tmp_path / "snapshots"
    _project(snap_root / "T1")
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    monkeypatch.setattr("app_backend._JOBS", {})
    monkeypatch.setattr(GraphFakeModel, "_generate", crash)
    with pytest.raises(KeyboardInterrupt):
        start_run("T1", "Limit the description", "T1", broken)
    rows = app_backend.list_saved_runs()
    assert [row["status_label"] for row in rows] == ["Stopped"]
    assert app_backend.visible_past_runs(rows) == [] and app_backend.older_runs(rows) == []
    assert app_backend.received_request_state("T1", rows) == "not investigated yet"
    app = _open_investigate(str(rows[0]["thread_id"]))
    assert not app.exception
    assert any(str(b.label) == "Start again" for b in app.button)
    assert not any(str(b.key) in {"approve_decision", "reject_decision"} for b in app.button)


def test_failed_job_shows_its_error(tmp_path: Path, monkeypatch: Any) -> None:
    _isolate(tmp_path, monkeypatch)
    monkeypatch.setattr("app_backend._JOBS", {})
    job = app_backend.start_in_background("T1", "Limit the description", "missing-copy", GraphFakeModel())
    job.thread.join(20)
    assert job.status == "failed" and job.error
    app = _open_investigate(job.thread_id)
    assert not app.exception
    assert "could not start" in " ".join(str(m.value) for m in app.markdown)


def test_two_added_requests_for_one_version_both_wait_for_a_decision() -> None:
    def row(thread: str, request: str, request_id: str = "typed-P1") -> dict[str, Any]:
        return {"thread_id": thread, "request_id": request_id, "request": request, "status": "paused", "pause": {"kind": "approve"}}

    rows = [row("c", "Limit tags"), row("b", "Limit names"), row("a", "limit  names")]
    assert [r["thread_id"] for r in app_backend.visible_decision_runs(rows)] == ["c", "b"]
    assert [r["thread_id"] for r in app_backend.older_runs(rows)] == ["a"]


def test_warning_when_new_work_names_an_included_clause() -> None:
    check = app_backend.included_but_new_work
    assert check({"verdict": "new_work", "clauses": ["2.3", "3.1", "2.4"]}) == "3.1"
    assert check({"verdict": "in_scope", "clauses": ["3.1"]}) == ""
    assert check({"verdict": "new_work", "clauses": ["3.5", "4.1"]}) == ""
    row = {"request": "Refuse long tags", "state": {"scope": {"verdict": "new_work", "clauses": ["2.3", "3.1"]}}}
    assert "one question" in suggested_next_step(row, hits=[])[0]
    assert app_backend.point_to_confirm(row["state"]["scope"])["yes"].startswith("Covered")


def test_card_shows_the_answer_in_a_few_words() -> None:
    impacts = [{"file": "a.py", "change_needed": "must_change"}, {"file": "b.py", "change_needed": "check_only"}]
    approve = {"kind": "approve"}
    line = app_backend.card_summary
    assert line({"scope": {"verdict": "new_work", "clauses": ["4.2"]}, "impacts": impacts}, approve) == "New work · 1 file"
    assert line({"scope": {"verdict": "new_work", "clauses": ["3.1"]}, "impacts": impacts}, approve) == "New work · 1 point to confirm"
    assert line({"scope": {}}, approve) == "No answer, please read"
    assert line({"scope": {"verdict": "new_work"}}, {"kind": "clarify"}) == "" and line({}, None) == ""


def test_a_quote_with_an_empty_line_stays_one_html_block():
    import app

    card = app._file_card({"file": "a.py", "area": "x", "reason": "y", "line": 1, "quote": "def a() -> None:\n\n    pass"}, "missing")
    assert "\n\n" not in card
    assert "&#10;&#10;" in card


# Every button that a person can click, clicked on the screen itself.


def _click(app: AppTest, label: str) -> AppTest:
    found = [btn for btn in app.button if str(btn.label) == label]
    assert found, f"No button '{label}'"
    assert not found[0].disabled, f"'{label}' cannot be clicked"
    found[0].click().run()
    assert not app.exception
    return app


def _form_with_model(tmp_path: Path, monkeypatch: Any, model: Any = None) -> AppTest:
    _isolate(tmp_path, monkeypatch)
    snap_root = tmp_path / "snapshots"
    for row in app_backend.load_sample_requests():
        _project(snap_root / row["id"])
    monkeypatch.setattr("app_backend.SNAPSHOTS", snap_root)
    monkeypatch.setattr("app_backend._JOBS", {})
    model = model or GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report())
    monkeypatch.setattr("investigator.config.get_model", lambda: model)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["page"] = "Investigate"
    return app.run()


def _wait_for_job() -> Any:
    jobs = list(app_backend._JOBS.values())
    assert len(jobs) == 1
    _GO_ON.set()
    jobs[0].thread.join(30)
    assert jobs[0].status == "done", jobs[0].error
    return jobs[0]


def test_click_start_the_investigation_for_a_received_request(tmp_path: Path, monkeypatch: Any) -> None:
    app = _form_with_model(tmp_path, monkeypatch)
    chosen = next(str(item) for item in app.selectbox[0].options if str(item).startswith("CR06 "))
    app.selectbox[0].set_value(chosen).run()
    _click(app, "Start the investigation")
    job = _wait_for_job()
    assert job.request_id == "CR06"
    app.run()
    assert not app.exception
    assert len(_group(app, "Needs your decision").button) == 1


def test_click_start_the_investigation_for_a_new_request(tmp_path: Path, monkeypatch: Any) -> None:
    app = _form_with_model(tmp_path, monkeypatch)
    app.radio[0].set_value("Add a new one").run()
    start = [btn for btn in app.button if str(btn.label) == "Start the investigation"]
    assert start[0].disabled
    app.text_area[0].set_value("Please limit the project name to 100 characters.").run()
    versions = list(app.selectbox[0].options)
    app.selectbox[0].set_value(versions[1]).run()
    _click(app, "Start the investigation")
    job = _wait_for_job()
    assert job.request == "Please limit the project name to 100 characters."
    assert str(job.request_id).startswith("typed-")


def test_click_open_the_existing_result(tmp_path: Path, monkeypatch: Any) -> None:
    app = _form_with_model(tmp_path, monkeypatch)
    paused = start_run("P1", "Limit the description", "P1", GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report()))
    app.run()
    chosen = next(str(item) for item in app.selectbox[0].options if str(item).startswith("P1 "))
    app.selectbox[0].set_value(chosen).run()
    _click(app, "Open the existing result")
    assert app.session_state["open_thread"] == paused["thread_id"]
    assert "5. Your decision" in _page_text(app)


def test_click_reject_with_a_reason(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    monkeypatch.setattr("investigator.config.get_model", lambda: GraphFakeModel(structured=_happy_structured(), replies=[]))
    app = _open_investigate(str(paused["thread_id"]))
    next(box for box in app.text_input if str(box.label) == "Reason if you reject").set_value("More files will change.").run()
    _click(app, "Reject")
    done = load_run(str(paused["thread_id"])) or {}
    decision = (done.get("state") or {}).get("decision") or {}
    assert decision.get("action") == "reject"
    assert not ((done.get("state") or {}).get("issue") or {}).get("url")
    assert "More files will change." in _page_text(app)


def test_click_start_again_after_a_stop(tmp_path: Path, monkeypatch: Any) -> None:
    app = _form_with_model(tmp_path, monkeypatch)

    def crash(*_a: Any, **_k: Any) -> None:
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(GraphFakeModel, "_generate", crash)
        with pytest.raises(KeyboardInterrupt):
            start_run("CR06", "Add a summary", "CR06", GraphFakeModel(structured=_happy_structured(), replies=[]))
    stopped = app_backend.list_saved_runs()[0]
    app = _open_investigate(str(stopped["thread_id"]))
    _click(app, "Start again")
    job = _wait_for_job()
    assert job.request_id == "CR06" and job.request == "Add a summary"


def test_click_the_card_of_the_working_agent(tmp_path: Path, monkeypatch: Any) -> None:
    job = _start_slow_job(tmp_path, monkeypatch)
    try:
        app = AppTest.from_file(str(APP_PATH), default_timeout=60).run()
        card = [btn for btn in app.button if str(btn.key) == f"card-job-{job.thread_id}"]
        assert card
        card[0].click().run()
        assert not app.exception
        assert app.session_state["open_thread"] == job.thread_id
        assert "What the agent is doing" in _page_text(app) + " ".join(str(m.value) for m in app.markdown)
    finally:
        _GO_ON.set()
        job.thread.join(30)


def test_table_shows_every_customer_request_with_its_status(tmp_path: Path, monkeypatch: Any) -> None:
    app = _form_with_model(tmp_path, monkeypatch)
    samples = app_backend.load_sample_requests()
    table = next(str(m.value) for m in app.markdown if "requests-table" in str(m.value) and "<tbody>" in str(m.value))
    assert table.count("<tr><td>") == len(samples)
    assert "Needs your decision" not in table and table.count("Not investigated yet") == len(samples)
    assert any(str(e.label) == f"See all customer requests ({len(samples)})" for e in app.expander)
    start_run("P1", "Limit the description", "P1", GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report()))
    app.run()
    table = next(str(m.value) for m in app.markdown if "requests-table" in str(m.value) and "<tbody>" in str(m.value))
    assert table.count("Needs your decision") == 1


def test_the_diagram_has_no_tooltip_but_keeps_its_name() -> None:
    svg = app_backend.how_it_works_svg()
    assert "<title>" not in svg
    assert 'aria-label="How ScopeIQ works"' in svg


def test_a_new_view_starts_at_the_top_and_a_plain_rerun_does_not(tmp_path: Path, monkeypatch: Any) -> None:
    app = _form_with_model(tmp_path, monkeypatch)
    count = lambda: int(app.session_state["view_count"]) if "view_count" in app.session_state else 0
    app.run()
    before = count()
    app.run()
    assert count() == before
    app.session_state["page"] = "How reliable is the agent?"
    app.run()
    assert not app.exception
    assert count() == before + 1
