from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from pydantic import PrivateAttr

from evaluate import (
    AREA_HELP,
    _chunk_hash,
    embed_chunks,
    evaluate_one,
    evaluate_set,
    load_rag_chunks,
    load_requests,
    piece_index_text,
    prediction_paths,
    search_rag,
)
from investigator.graph import build_graph
from investigator.schemas import (
    CriticReview,
    DraftResult,
    Impact,
    ImpactReport,
    ScopeResult,
    TriageResult,
)
from tests.test_graph import GraphFakeModel, QUOTE, _evidence_and_report, _project, _start_state


def _write_project(root: Path, request_id: str) -> None:
    snap = root / "snapshots" / request_id
    snap.mkdir(parents=True)
    (snap / "README.md").write_text("Demo project.\n", encoding="utf-8")
    (snap / "views.py").write_text(QUOTE + "\n", encoding="utf-8")
    inp = root / "agent_input"
    inp.mkdir(parents=True, exist_ok=True)


def _requests(*ids: str) -> list[dict[str, Any]]:
    return [{"id": i, "set": "practice", "request": f"Change {i}"} for i in ids]


def _ok_impacts() -> list[Impact]:
    return [
        Impact(file="views.py", area="api", reason="needs edit", quote=QUOTE, line=1, change_needed="must_change"),
        Impact(
            file="README.md",
            area="docs",
            reason="related",
            quote="Demo project.",
            line=1,
            change_needed="check_only",
        ),
    ]


class RecordingModel(GraphFakeModel):
    _calls: list[dict[str, Any]] = PrivateAttr(default_factory=list)

    def __init__(
        self,
        structured: dict[str, list[Any]] | None = None,
        replies: list[Any] | None = None,
        **kwargs: Any,
    ):
        super().__init__(structured=structured, replies=replies, **kwargs)
        self._calls = []

    @property
    def calls(self) -> list[dict[str, Any]]:
        return self._calls

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        parent = self
        name = getattr(schema, "__name__", str(schema))

        class _Structured:
            def invoke(self, _input: Any, config: Any = None, **_kw: Any) -> Any:
                parent._calls.append({"kind": "structured", "schema": name, "messages": _input})
                queue = parent._structured.get(name) or []
                if not queue:
                    raise RuntimeError(f"no structured replies left for {name}")
                item = queue.pop(0)
                if isinstance(item, BaseException):
                    raise item
                return item

        return _Structured()

    def _generate(self, messages: list, stop: list[str] | None = None, **kwargs: Any) -> Any:
        dumped = []
        for msg in messages:
            dumped.append(
                {
                    "type": getattr(msg, "type", ""),
                    "content": msg.content if isinstance(getattr(msg, "content", ""), str) else str(msg.content),
                    "tool_calls": getattr(msg, "tool_calls", None),
                    "name": getattr(msg, "name", None),
                }
            )
        self._calls.append({"kind": "generate", "messages": dumped})
        return super()._generate(messages, stop=stop, **kwargs)


def _ok_model(files: list[Impact] | None = None) -> RecordingModel:
    impacts = files or _ok_impacts()
    return RecordingModel(
        structured={
            "TriageResult": [
                TriageResult(kind="defect_or_change", assumed="Keep the current screen.") for _ in range(12)
            ],
            "ImpactReport": [ImpactReport(impacts=impacts, summary="ok") for _ in range(12)],
            "ScopeResult": [
                ScopeResult(verdict="in_scope", clauses=["2.4"], broken_assumptions=[], reason="small")
                for _ in range(12)
            ],
            "CriticReview": [CriticReview(unchecked_areas=[]) for _ in range(12)],
        }
    )


def _impact_messages(model: RecordingModel) -> list[dict[str, Any]]:
    return [call for call in model.calls if call.get("schema") == "ImpactReport"]


def test_resume_skips_finished_requests(tmp_path: Path) -> None:
    _write_project(tmp_path, "T1")
    _write_project(tmp_path, "T2")
    evaluate_set("llm", "practice", 1, model=_ok_model(), root=tmp_path, requests=_requests("T1"), retry_wait=0)
    second = _ok_model()
    evaluate_set("llm", "practice", 1, model=second, root=tmp_path, requests=_requests("T1", "T2"), retry_wait=0)
    pred_path, _ = prediction_paths(tmp_path, "llm", "practice", 1)
    pred = json.loads(pred_path.read_text(encoding="utf-8"))
    assert set(pred) == {"T1", "T2"}
    leftover = second._structured.get("TriageResult") or []
    assert len(leftover) == 11


def test_only_must_change_files_are_scored(tmp_path: Path) -> None:
    _write_project(tmp_path, "T1")
    evaluate_set("llm", "practice", 1, model=_ok_model(), root=tmp_path, requests=_requests("T1"), retry_wait=0)
    pred_path, detail_path = prediction_paths(tmp_path, "llm", "practice", 1)
    pred = json.loads(pred_path.read_text(encoding="utf-8"))
    details = json.loads(detail_path.read_text(encoding="utf-8"))
    assert pred["T1"]["files"] == ["views.py"]
    assert "README.md" not in pred["T1"]["files"]
    assert details["T1"]["check_only"] == ["README.md"]


def test_error_does_not_stop_the_run(tmp_path: Path) -> None:
    _write_project(tmp_path, "T1")
    _write_project(tmp_path, "T2")
    fails = [RuntimeError("triage failed") for _ in range(6)]
    model = RecordingModel(
        structured={
            "TriageResult": fails + [TriageResult(kind="defect_or_change")],
            "ImpactReport": [
                ImpactReport(
                    impacts=[
                        Impact(
                            file="views.py",
                            area="api",
                            reason="needs edit",
                            quote=QUOTE,
                            line=1,
                        )
                    ]
                )
            ],
            "ScopeResult": [
                ScopeResult(verdict="new_work", clauses=["2.3"], broken_assumptions=[], reason="other")
            ],
        }
    )
    evaluate_set("llm", "practice", 1, model=model, root=tmp_path, requests=_requests("T1", "T2"), retry_wait=0)
    pred_path, detail_path = prediction_paths(tmp_path, "llm", "practice", 1)
    pred = json.loads(pred_path.read_text(encoding="utf-8"))
    details = json.loads(detail_path.read_text(encoding="utf-8"))
    assert "T1" not in pred
    assert "T2" in pred
    assert details["T1"]["errors"]
    assert details["T1"]["tries"] == 3
    assert pred["T2"]["files"] == ["views.py"]
    assert details["T2"]["errors"] == []


def test_failed_request_is_retried_on_the_next_run(tmp_path: Path) -> None:
    _write_project(tmp_path, "T1")
    fail = RecordingModel(structured={"TriageResult": [RuntimeError("no") for _ in range(6)]})
    evaluate_set("llm", "practice", 1, model=fail, root=tmp_path, requests=_requests("T1"), retry_wait=0)
    pred_path, _ = prediction_paths(tmp_path, "llm", "practice", 1)
    pred = json.loads(pred_path.read_text(encoding="utf-8")) if pred_path.is_file() else {}
    assert "T1" not in pred
    evaluate_set("llm", "practice", 1, model=_ok_model(), root=tmp_path, requests=_requests("T1"), retry_wait=0)
    pred = json.loads(pred_path.read_text(encoding="utf-8"))
    assert pred["T1"]["files"] == ["views.py"]


def test_retry_waits_twenty_seconds(tmp_path: Path, monkeypatch: Any) -> None:
    _write_project(tmp_path, "T1")
    waits: list[float] = []
    monkeypatch.setattr("evaluate.time.sleep", lambda seconds: waits.append(seconds))
    model = RecordingModel(structured={"TriageResult": [RuntimeError("no") for _ in range(6)]})
    evaluate_set("llm", "practice", 1, model=model, root=tmp_path, requests=_requests("T1"))
    assert waits == [20, 20]


def test_llm_and_rag_share_area_guidance_and_assumption(tmp_path: Path, monkeypatch: Any) -> None:
    _write_project(tmp_path, "T1")
    monkeypatch.setattr("evaluate._embed_texts", lambda texts: [[1.0, 0.0] for _ in texts])
    monkeypatch.setattr("evaluate.RAG_CACHE", tmp_path / "cache")
    llm = _ok_model()
    evaluate_one("llm", _requests("T1")[0], llm, tmp_path)
    rag = _ok_model()
    evaluate_one("rag", _requests("T1")[0], rag, tmp_path)
    llm_msg = _impact_messages(llm)[0]["messages"]
    rag_msg = _impact_messages(rag)[0]["messages"]
    assert AREA_HELP in llm_msg[0]["content"]
    assert AREA_HELP in rag_msg[0]["content"]
    assert "Assumed: Keep the current screen." in llm_msg[1]["content"]
    assert "Assumed: Keep the current screen." in rag_msg[1]["content"]


def test_rag_gets_readme_file_list_and_pieces(tmp_path: Path, monkeypatch: Any) -> None:
    _write_project(tmp_path, "T1")
    monkeypatch.setattr("evaluate._embed_texts", lambda texts: [[1.0, 0.0] for _ in texts])
    monkeypatch.setattr("evaluate.RAG_CACHE", tmp_path / "cache")
    rag = _ok_model()
    evaluate_one("rag", _requests("T1")[0], rag, tmp_path)
    messages = _impact_messages(rag)[0]["messages"]
    system = messages[0]["content"]
    user = messages[1]["content"]
    assert "README:" in user
    assert "Demo project." in user
    assert "File names:" in user
    assert "views.py" in user
    assert "Pieces:" in user
    assert "may name a file from the list even if no piece shows it" in system
    assert "leave the quote empty" in system


def test_rag_search_puts_path_in_front_and_in_hash(tmp_path: Path, monkeypatch: Any) -> None:
    project = tmp_path / "proj"
    project.mkdir()
    (project / "views.py").write_text("alpha\n" + QUOTE + "\n", encoding="utf-8")
    chunks = load_rag_chunks(project)
    assert chunks
    indexed = piece_index_text(chunks[0])
    assert indexed.startswith("views.py\n")
    other = dict(chunks[0])
    other["path"] = "other.py"
    assert _chunk_hash(chunks[0]) != _chunk_hash(other)
    seen: list[str] = []

    def fake_embed(texts: list[str]) -> list[list[float]]:
        seen.extend(texts)
        return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr("evaluate._embed_texts", fake_embed)
    monkeypatch.setattr("evaluate.RAG_CACHE", tmp_path / "cache")
    vectors = embed_chunks(chunks, "T1")
    assert seen
    assert all(text.startswith("views.py\n") for text in seen)
    search_rag(chunks, "views", vectors)
    assert any(text.startswith("views.py\n") for text in seen)


def _agent_structured() -> dict[str, list[Any]]:
    report = ImpactReport(
        impacts=[
            Impact(file="hc/views.py", area="api", reason="API accepts any length", quote=QUOTE, line=1)
        ],
        summary="Found the API field.",
    )
    return {
        "TriageResult": [TriageResult(kind="defect_or_change", assumed="Limit the field.")],
        "CriticReview": [CriticReview(unchecked_areas=["tests"]), CriticReview(unchecked_areas=[])],
        "ScopeResult": [
            ScopeResult(verdict="new_work", clauses=["2.3"], broken_assumptions=[], reason="Not listed as included.")
        ],
        "DraftResult": [
            DraftResult(
                title="Limit description",
                asked="Limit the description",
                coverage="Not covered, clause 2.3",
                affects="hc/views.py",
                assumptions="None",
                unknown="None",
                body="Change request body",
            )
        ],
        "ImpactReport": [report, report],
    }


def _shared_calls(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [call for call in calls if call.get("schema") != "DraftResult"]


def test_agent_eval_matches_graph_messages_and_results(tmp_path: Path) -> None:
    project = _project(tmp_path / "proj")
    tests_dir = project / "hc" / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_views.py").write_text("def test_desc():\n    assert True\n", encoding="utf-8")
    root = tmp_path / "eval"
    snap = root / "snapshots" / "T1"
    snap.mkdir(parents=True)
    for path in project.rglob("*"):
        if path.is_file():
            dest = snap / path.relative_to(project)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    replies = _evidence_and_report("a") + _evidence_and_report("b")
    graph_model = RecordingModel(structured=_agent_structured(), replies=list(replies))
    eval_model = RecordingModel(structured=_agent_structured(), replies=list(replies))
    db = tmp_path / "g.sqlite"
    conn = sqlite3.connect(db, check_same_thread=False)
    graph = build_graph(graph_model, SqliteSaver(conn))
    paused = graph.invoke(
        _start_state(project, "Limit the description"),
        {"configurable": {"thread_id": "cmp-1"}},
    )
    conn.close()
    pred, detail = evaluate_one(
        "agent",
        {"id": "T1", "request": "Limit the description"},
        eval_model,
        root,
    )
    graph_calls = _shared_calls(graph_model.calls)
    eval_calls = _shared_calls(eval_model.calls)
    assert graph_calls == eval_calls
    graph_must = [
        item["file"]
        for item in (paused.get("impacts") or [])
        if str(item.get("change_needed") or "must_change") == "must_change"
    ]
    assert pred["files"] == graph_must
    assert pred["verdict"] == (paused.get("scope") or {}).get("verdict")
    assert pred["clauses"] == (paused.get("scope") or {}).get("clauses")
    assert detail["opened_files"]


def _two_file_root(tmp_path: Path, monkeypatch: Any) -> Path:
    root = tmp_path / "eval"
    snap = _project(root / "snapshots" / "T1")
    (snap / "hc" / "forms.py").write_text("class NameForm:\n    pass\n", encoding="utf-8")
    monkeypatch.setattr("evaluate._embed_texts", lambda texts: [[1.0, 0.0] for _ in texts])
    monkeypatch.setattr("evaluate.RAG_CACHE", tmp_path / "cache")
    return root


def _rag_guess(*files: tuple[str, str]) -> ImpactReport:
    return ImpactReport(
        impacts=[Impact(file=name, area="api", reason="first guess", quote=quote, line=1) for name, quote in files]
    )


def _guided_model(guess: ImpactReport, replies: list[Any]) -> RecordingModel:
    structured = _agent_structured()
    structured["ImpactReport"] = [guess]
    return RecordingModel(structured=structured, replies=replies)


def _first_user_message(call: dict[str, Any]) -> str:
    return next(msg["content"] for msg in call["messages"] if msg["type"] == "human")


def test_guided_agent_gets_the_suggested_files(tmp_path: Path, monkeypatch: Any) -> None:
    root = _two_file_root(tmp_path, monkeypatch)
    model = _guided_model(_rag_guess(("hc/views.py", QUOTE), ("hc/invented.py", "x")), _evidence_and_report("a"))
    pred, detail = evaluate_one("guided", {"id": "T1", "request": "Limit the description"}, model, root)
    asked = _first_user_message([call for call in model.calls if call["kind"] == "generate"][0])
    assert "Starting list from a first search" in asked and '"hc/views.py"' in asked
    assert "hc/invented.py" not in asked, "a file that does not exist must not reach the agent"
    assert "Assumed: Limit the field." in asked
    assert "must_change" not in asked.split("the files the list missed.")[1], "the agent must not see rag's own guess"
    assert pred["files"] == ["hc/views.py"]
    assert detail["guided"]["undecided_at_the_end"] == []


def test_guided_sends_the_agent_back_for_a_file_without_a_decision(tmp_path: Path, monkeypatch: Any) -> None:
    root = _two_file_root(tmp_path, monkeypatch)
    guess = _rag_guess(("hc/views.py", QUOTE), ("hc/forms.py", ""))
    model = _guided_model(guess, _evidence_and_report("a") + _evidence_and_report("b"))
    pred, detail = evaluate_one("guided", {"id": "T1", "request": "Limit the description"}, model, root)
    asked = [_first_user_message(call) for call in model.calls if call["kind"] == "generate"]
    assert any("Files from the starting list without a decision" in text and "hc/forms.py" in text for text in asked)
    assert detail["guided"]["undecided_after_first_pass"] == ["hc/forms.py"]
    assert pred["files"] == ["hc/views.py"], "without a decision and without proof the file is left out"
    assert detail["guided"]["undecided_at_the_end"] == ["hc/forms.py"]


def test_guided_keeps_a_suggested_file_with_a_real_quote(tmp_path: Path, monkeypatch: Any) -> None:
    root = _two_file_root(tmp_path, monkeypatch)
    guess = _rag_guess(("hc/views.py", QUOTE), ("hc/forms.py", "class NameForm:"))
    model = _guided_model(guess, _evidence_and_report("a") + _evidence_and_report("b"))
    pred, detail = evaluate_one("guided", {"id": "T1", "request": "Limit the description"}, model, root)
    assert pred["files"] == ["hc/views.py", "hc/forms.py"]
    assert detail["guided"]["kept_without_decision"] == ["hc/forms.py"]


def test_request_sets_do_not_mix(tmp_path: Path) -> None:
    folder = tmp_path / "agent_input"
    folder.mkdir()
    rows = [{"id": "P1", "set": "practice"}, {"id": "CR01", "set": "scored"}, {"id": "S1", "set": "scope_only"}]
    rows.append({"id": "N01", "set": "followup"})
    (folder / "change_requests.json").write_text(json.dumps(rows), encoding="utf-8")
    from evaluate import load_requests

    ids = {name: [row["id"] for row in load_requests(tmp_path, name)] for name in ("practice", "scored", "followup")}
    assert ids == {"practice": ["P1"], "scored": ["CR01", "S1"], "followup": ["N01"]}


def test_improved_double_checks_the_contract_answer(tmp_path: Path, monkeypatch: Any) -> None:
    from investigator.contract import AssumptionCheck, ContractReading, RequestPart
    from investigator.second_opinion import DecidingQuestion

    quote = "Included: adding sensible length limits to existing text fields when the Customer asks."
    root = _two_file_root(tmp_path, monkeypatch)
    model = _guided_model(_rag_guess(("hc/views.py", QUOTE)), _evidence_and_report("a"))
    model._structured["ScopeResult"] = [ScopeResult(verdict="new_work", clauses=["4.2"], reason="other")]
    model._structured["ContractReading"] = [ContractReading(parts=[RequestPart(part="limit", quote=quote, answer="included")])]
    model._structured["AssumptionCheck"] = [AssumptionCheck()]
    model._structured["DecidingQuestion"] = [
        DecidingQuestion(question="Is it 3.1?", if_yes="new_work", if_no="in_scope", why="w", likely="no")
    ]
    pred, detail = evaluate_one("improved", {"id": "T1", "request": "Limit the description"}, model, root)
    assert pred["files"] == ["hc/views.py"] and pred["verdict"] == "in_scope"
    assert detail["double_check"]["status"] == "question" and detail["first_contract_answer"] == "new_work"
    assert pred["asked"] == ["new_work", "in_scope"]


def test_final_set_is_kept_apart() -> None:
    root = Path(__file__).resolve().parent.parent
    assert [row["id"] for row in load_requests(root, "final")] == [f"T0{i}" for i in range(1, 9)]
    assert not any(row["id"].startswith("T") for row in load_requests(root, "scored"))
