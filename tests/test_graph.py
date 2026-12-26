from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from pydantic import PrivateAttr

from investigator.critic import drop_bad_impacts
from investigator.graph import build_graph
from investigator.issues import create_issue
from investigator.schemas import (
    AnswerResult,
    CriticReview,
    DraftResult,
    Impact,
    ImpactReport,
    ScopeResult,
    TriageResult,
)


class GraphFakeModel(BaseChatModel):
    _structured: dict[str, list[Any]] = PrivateAttr(default_factory=dict)
    _replies: list[Any] = PrivateAttr(default_factory=list)

    def __init__(
        self,
        structured: dict[str, list[Any]] | None = None,
        replies: list[Any] | None = None,
        **kwargs: Any,
    ):
        super().__init__(**kwargs)
        self._structured = {k: list(v) for k, v in (structured or {}).items()}
        self._replies = list(replies or [])

    def bind_tools(self, tools: Any, **kwargs: Any) -> GraphFakeModel:
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        parent = self
        name = getattr(schema, "__name__", str(schema))

        class _Structured:
            def invoke(self, _input: Any, config: Any = None, **_kw: Any) -> Any:
                queue = parent._structured.get(name) or []
                if not queue:
                    raise RuntimeError(f"no structured replies left for {name}")
                item = queue.pop(0)
                if isinstance(item, BaseException):
                    raise item
                return item

        return _Structured()

    @property
    def _llm_type(self) -> str:
        return "graph-fake"

    def _generate(self, messages: list, stop: list[str] | None = None, **kwargs: Any) -> ChatResult:
        if not self._replies:
            raise RuntimeError("no model replies left")
        item = self._replies.pop(0)
        if isinstance(item, BaseException):
            raise item
        return ChatResult(generations=[ChatGeneration(message=item)])


QUOTE = "desc: str | None = None"


def _project(tmp_path: Path) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "hc").mkdir()
    (tmp_path / "hc" / "views.py").write_text(QUOTE + "\n" * 5, encoding="utf-8")
    docs = tmp_path / "templates" / "docs"
    docs.mkdir(parents=True)
    (docs / "help.md").write_text("History is kept for a limited time.\n", encoding="utf-8")
    return tmp_path


def _report_call(call_id: str, quote: str = QUOTE, file: str = "hc/views.py") -> AIMessage:
    return AIMessage(
        "",
        tool_calls=[
            {
                "name": "ImpactReport",
                "id": call_id,
                "args": {
                    "impacts": [
                        {
                            "file": file,
                            "area": "api",
                            "reason": "API accepts any length",
                            "quote": quote,
                            "line": 1,
                            "change_needed": "must_change",
                        }
                    ],
                    "not_verified": [],
                    "summary": "Found the API field.",
                },
            }
        ],
    )


def _evidence_and_report(prefix: str = "") -> list[AIMessage]:
    steps: list[AIMessage] = []
    patterns = ["**/*.py", "**/*", "hc/**/*.py"]
    for i, pattern in enumerate(patterns):
        steps.append(
            AIMessage(
                "",
                tool_calls=[
                    {
                        "name": "search_code",
                        "args": {"text": "desc", "file_pattern": pattern},
                        "id": f"{prefix}s{i}",
                    }
                ],
            )
        )
    for i in range(3):
        steps.append(
            AIMessage(
                "",
                tool_calls=[
                    {
                        "name": "read_file",
                        "args": {"path": "hc/views.py", "start_line": i + 1},
                        "id": f"{prefix}r{i}",
                    }
                ],
            )
        )
    steps.append(_report_call(f"{prefix}rep"))
    return steps


def _happy_structured(triage: list[Any] | None = None, critic: list[Any] | None = None) -> dict[str, list[Any]]:
    return {
        "TriageResult": triage
        or [TriageResult(kind="defect_or_change")],
        "CriticReview": critic or [CriticReview(unchecked_areas=[])],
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
        "AnswerResult": [AnswerResult(answer="History is kept for a limited time.")],
        "ImpactReport": [
            ImpactReport(
                impacts=[
                    Impact(
                        file="hc/views.py",
                        area="api",
                        reason="x",
                        quote=QUOTE,
                        line=1,
                    )
                ]
            )
        ],
    }


def _start_state(project: Path, request: str = "Limit the description") -> dict[str, Any]:
    return {
        "request_id": "T1",
        "run_id": "run-t1",
        "request": request,
        "project_dir": str(project),
        "use_memory": "false",
        "clarify_count": "0",
        "critic_loops": "0",
        "trail": [],
        "tool_log": [],
        "impacts": [],
        "opened_files": [],
    }


def _compile(model: Any, db: Path, issue_fn: Any | None = None):
    conn = sqlite3.connect(db, check_same_thread=False)
    graph = build_graph(model, SqliteSaver(conn), issue_fn=issue_fn)
    return conn, graph


def test_unclear_request_pauses_and_continues(tmp_path: Path) -> None:
    project = _project(tmp_path / "proj")
    db = tmp_path / "g.sqlite"
    model = GraphFakeModel(
        structured=_happy_structured(
            triage=[
                TriageResult(kind="unclear", question="Which screen?"),
                TriageResult(kind="defect_or_change"),
            ]
        ),
        replies=_evidence_and_report(),
    )
    conn, graph = _compile(model, db)
    config = {"configurable": {"thread_id": "unclear-1"}}
    paused = graph.invoke(_start_state(project, "Please improve it"), config)
    assert paused["__interrupt__"][0].value["kind"] == "clarify"
    assert "Which screen?" in paused["__interrupt__"][0].value["question"]
    continued = graph.invoke(Command(resume={"text": "The API form"}), config)
    conn.close()
    assert continued["__interrupt__"][0].value["kind"] == "approve"
    assert continued["human_answer"] == "The API form"


def test_reject_creates_nothing(tmp_path: Path) -> None:
    project = _project(tmp_path / "proj")
    db = tmp_path / "g.sqlite"
    created: list[str] = []

    def fake_issue(title: str, body: str, run_id: str) -> dict[str, str]:
        created.append(run_id)
        return {"status": "created", "url": "http://example", "detail": "created"}

    model = GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report())
    conn, graph = _compile(model, db, issue_fn=fake_issue)
    config = {"configurable": {"thread_id": "reject-1"}}
    paused = graph.invoke(_start_state(project), config)
    assert paused["__interrupt__"][0].value["kind"] == "approve"
    done = graph.invoke(Command(resume={"action": "reject", "reason": "not now"}), config)
    conn.close()
    assert created == []
    assert not done.get("issue")
    assert done["decision"]["action"] == "reject"


def test_reopening_database_resumes_paused_run(tmp_path: Path) -> None:
    project = _project(tmp_path / "proj")
    db = tmp_path / "g.sqlite"
    model = GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report())
    conn, graph = _compile(model, db)
    config = {"configurable": {"thread_id": "resume-1"}}
    paused = graph.invoke(_start_state(project), config)
    assert paused["__interrupt__"][0].value["kind"] == "approve"
    conn.close()
    def fake_issue(title: str, body: str, run_id: str) -> dict[str, str]:
        return {"status": "dry_run", "url": "dry-run", "detail": "dry run"}

    model2 = GraphFakeModel(structured=_happy_structured(), replies=_evidence_and_report())
    conn2, graph2 = _compile(model2, db, issue_fn=fake_issue)
    done = graph2.invoke(Command(resume={"action": "approve"}), config)
    conn2.close()
    assert done["decision"]["action"] == "approve"
    assert done.get("issue")


def test_invented_quote_is_removed(tmp_path: Path) -> None:
    project = _project(tmp_path / "proj")
    kept, removed = drop_bad_impacts(
        [
            {
                "file": "hc/views.py",
                "area": "api",
                "reason": "x",
                "quote": "this quote is invented zzz",
                "line": 1,
                "change_needed": "must_change",
            }
        ],
        project,
    )
    assert kept == []
    assert any("quote" in item for item in removed)

    db = tmp_path / "g.sqlite"
    model = GraphFakeModel(
        structured=_happy_structured(),
        replies=_evidence_and_report()[:-1] + [_report_call("bad", quote="invented quote zzz")],
    )
    conn, graph = _compile(model, db)
    paused = graph.invoke(_start_state(project), {"configurable": {"thread_id": "quote-1"}})
    conn.close()
    quotes = [item.get("quote") for item in (paused.get("impacts") or [])]
    assert "invented quote zzz" not in quotes


def test_critic_goes_back_only_once(tmp_path: Path) -> None:
    project = _project(tmp_path / "proj")
    tests_dir = project / "hc" / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_views.py").write_text("def test_desc():\n    assert True\n", encoding="utf-8")
    db = tmp_path / "g.sqlite"
    model = GraphFakeModel(
        structured=_happy_structured(
            critic=[
                CriticReview(unchecked_areas=["tests"]),
                CriticReview(unchecked_areas=["docs"]),
                CriticReview(unchecked_areas=["api"]),
            ]
        ),
        replies=_evidence_and_report("a") + _evidence_and_report("b") + _evidence_and_report("c"),
    )
    conn, graph = _compile(model, db)
    paused = graph.invoke(_start_state(project), {"configurable": {"thread_id": "critic-1"}})
    conn.close()
    assert paused["__interrupt__"][0].value["kind"] == "approve"
    assert paused.get("second_pass_done") == "yes"
    critic_steps = [row for row in paused.get("trail") or [] if row.get("step") == "critic"]
    investigate_steps = [
        row for row in paused.get("trail") or [] if row.get("step") == "investigate" and row.get("tool") == ""
    ]
    assert len(investigate_steps) == 2
    assert len(critic_steps) >= 2


def test_issue_timeout_does_not_create_duplicate(monkeypatch) -> None:
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("GITHUB_REPO", "example/repo")
    posts: list[int] = []
    searches = {"n": 0}

    class Resp:
        def __init__(self, code: int, data: dict):
            self.status_code = code
            self._data = data

        def json(self) -> dict:
            return self._data

    def getter(*_a: Any, **_k: Any) -> Resp:
        searches["n"] += 1
        if searches["n"] == 1:
            return Resp(200, {"items": []})
        return Resp(
            200,
            {"items": [{"body": "Run ID: run-timeout", "html_url": "https://example.test/1", "number": 1}]},
        )

    def poster(*_a: Any, **_k: Any) -> Resp:
        posts.append(1)
        raise TimeoutError("timed out")

    result = create_issue("Title", "Body", "run-timeout", http_get=getter, http_post=poster)
    assert posts == [1]
    assert result["url"] == "https://example.test/1"
    assert result["status"] == "exists"
