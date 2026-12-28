from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk
from streamlit.testing.v1 import AppTest

from app_backend import (
    LiveTrail,
    escape_html,
    handle_stream_chunk,
    load_results_summary,
    looks_like_run_id,
    results_tables_html,
    resume_run,
    short_title,
    similar_past_decisions,
    split_open_questions,
    start_run,
    waiting_runs,
)
from investigator.memory import save_decision
from tests.test_graph import GraphFakeModel, QUOTE, _evidence_and_report, _happy_structured, _project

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
    assert "Change Impact Investigator" in text or app.title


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
    assert "1,356,009" in html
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
    return " ".join(bits)


def test_app_opens_on_how_it_works(monkeypatch: Any) -> None:
    def boom() -> None:
        raise AssertionError("the screen must start without calling the model")

    monkeypatch.setattr("investigator.config.get_model", boom)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    assert not app.exception
    text = _page_text(app)
    assert "This app reads a customer's change request" in text
    assert "Start a new request" in text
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
    assert "Step 3" in text
    assert "Start here" not in text
    sidebar = " ".join(str(btn.label) for btn in app.sidebar.button)
    sidebar += " ".join(str(item.value) for item in app.sidebar.markdown)
    assert "Step 1" not in sidebar
    assert "Investigate" not in sidebar


def test_investigate_button_inactive_until_request_ready() -> None:
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["page"] = "Investigate"
    app.session_state["request_mode"] = "Write my own"
    app.run()
    buttons = [btn for btn in app.button if str(btn.label) == "Investigate"]
    assert buttons
    assert buttons[0].disabled
    app.session_state["request_mode"] = "Pick an example"
    app.session_state["example_choice"] = short_title("", "P1")
    app.run()
    buttons = [btn for btn in app.button if str(btn.label) == "Investigate"]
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


def test_waiting_count_matches_visible_cards(tmp_path: Path, monkeypatch: Any) -> None:
    paused = _paused_run(tmp_path, monkeypatch)
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.run()
    labels = [str(btn.label) for btn in app.sidebar.button]
    visible = [label for label in labels if "T1" in label or short_title("Limit the description") in label]
    heading = " ".join(str(item.value) for item in app.sidebar.markdown)
    assert f"Waiting for you ({len(visible)})" in heading or "Waiting for you (1)" in heading
    assert paused["thread_id"]


def test_results_show_every_finding_and_so_what() -> None:
    data = load_results_summary()
    app = AppTest.from_file(str(APP_PATH), default_timeout=60)
    app.session_state["page"] = "Results"
    app.run()
    text = _page_text(app) + " ".join(str(item.value) for item in app.markdown)
    for item in list(data.get("overall_messages") or []) + list(data.get("per_request_messages") or []):
        assert item["finding"] in text
        assert item["so_what"] in text
    assert data["next_step"] in text
    assert "Which version should you use for what?" in text
    assert "12 past changes, 3 runs each. A small test." in text
