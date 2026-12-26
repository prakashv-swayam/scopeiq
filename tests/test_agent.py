from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import PrivateAttr

from investigator.agent import (
    ALLOWED_TOOLS,
    EARLY_REPORT,
    Investigation,
    REPEAT_NOTICE,
    build_investigator,
    investigate,
)
from investigator.run_one import record_tool_event
from investigator.schemas import Impact, ImpactReport


class FakeModel(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> FakeModel:
        return self


class ScriptedModel(BaseChatModel):
    """Plays back replies, and can raise, for retry and fallback tests."""

    _replies: list[Any] = PrivateAttr(default_factory=list)
    _structured: list[Any] = PrivateAttr(default_factory=list)

    def __init__(self, replies: list[Any], structured: list[Any] | None = None, **kwargs: Any):
        super().__init__(**kwargs)
        self._replies = list(replies)
        self._structured = list(structured or [])

    def bind_tools(self, tools: Any, **kwargs: Any) -> ScriptedModel:
        return self

    def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
        parent = self

        class _Structured:
            def invoke(self, _input: Any, config: Any = None, **_kw: Any) -> Any:
                if not parent._structured:
                    raise RuntimeError("no structured replies left")
                item = parent._structured.pop(0)
                if isinstance(item, BaseException):
                    raise item
                return item

        return _Structured()

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _generate(self, messages: list, stop: list[str] | None = None, **kwargs: Any) -> ChatResult:
        if not self._replies:
            raise RuntimeError("no model replies left")
        item = self._replies.pop(0)
        if isinstance(item, BaseException):
            raise item
        return ChatResult(generations=[ChatGeneration(message=item)])


def _report_call(
    call_id: str,
    file: str = "hc/views.py",
    quote: str = "desc: str | None = None",
    summary: str = "Description has no length limit in the API.",
) -> AIMessage:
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
                        }
                    ],
                    "not_verified": ["tests"],
                    "summary": summary,
                },
            }
        ],
    )


def _evidence_calls() -> list[AIMessage]:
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
                        "id": f"s{i}",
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
                        "id": f"r{i}",
                    }
                ],
            )
        )
    return steps


def _sample_report() -> ImpactReport:
    return ImpactReport(
        impacts=[
            Impact(
                file="hc/views.py",
                area="api",
                reason="API accepts any length",
                quote="desc: str | None = None",
                line=1,
            )
        ],
        not_verified=["tests"],
        summary="From fallback evidence.",
    )


def _project(tmp_path: Path) -> Path:
    (tmp_path / "hc").mkdir()
    (tmp_path / "hc" / "views.py").write_text("desc: str | None = None\n" * 5, encoding="utf-8")
    return tmp_path


def test_investigator_returns_report_with_fake_model(tmp_path: Path) -> None:
    _project(tmp_path)
    replies = _evidence_calls() + [_report_call("rep")]
    model = FakeModel(messages=iter(replies))
    agent = build_investigator(model, tmp_path)
    result = agent.invoke({"messages": [{"role": "user", "content": "Limit the description"}]})
    got = result["structured_response"]
    assert got.impacts[0].file == "hc/views.py"
    assert got.impacts[0].quote == "desc: str | None = None"


def test_model_error_in_loop_retries_and_keeps_evidence(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("investigator.agent.time.sleep", lambda _s: None)
    _project(tmp_path)
    first, *rest = _evidence_calls()
    err = RuntimeError("Error code: 502 - Bad Gateway")
    model = ScriptedModel(replies=[first, err, *rest, _report_call("rep")])
    result = investigate(model, tmp_path, "Limit the description")
    assert isinstance(result, Investigation)
    assert result.fallback_used is False
    assert result.report.impacts[0].file == "hc/views.py"
    assert any("502" in e for e in result.model_errors)
    tool_hits = [m for m in result.messages if isinstance(m, ToolMessage) and m.name == "search_code"]
    assert tool_hits
    assert "desc" in tool_hits[0].content


def test_fallback_fails_once_then_works(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("investigator.agent.time.sleep", lambda _s: None)
    _project(tmp_path)
    first = _evidence_calls()[0]
    loop_err = RuntimeError(
        "Error code: 404 - No endpoints found that can handle the requested parameters"
    )
    model = ScriptedModel(
        replies=[first, loop_err],
        structured=[RuntimeError("Error code: 502"), _sample_report()],
    )
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is True
    assert result.fallback_reason is not None
    assert "model_error_after_retry" in result.fallback_reason
    assert result.report.impacts[0].file == "hc/views.py"
    assert any("404" in e for e in result.model_errors)
    assert any("502" in e for e in result.model_errors)


def test_wrong_tool_name_goes_back_to_the_model(tmp_path: Path) -> None:
    _project(tmp_path)
    bad = AIMessage("", tool_calls=[{"name": "json", "args": {"query": "x"}, "id": "bad"}])
    model = ScriptedModel(replies=[bad, *_evidence_calls(), _report_call("rep")])
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is False
    errors = [m for m in result.messages if isinstance(m, ToolMessage) and m.name == "json"]
    assert errors
    assert result.report.impacts[0].file == "hc/views.py"


def test_missing_argument_goes_back_to_the_model(tmp_path: Path) -> None:
    _project(tmp_path)
    bad = AIMessage("", tool_calls=[{"name": "search_code", "args": {}, "id": "miss"}])
    model = ScriptedModel(replies=[bad, *_evidence_calls(), _report_call("rep")])
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is False
    errors = [
        m
        for m in result.messages
        if isinstance(m, ToolMessage)
        and m.name == "search_code"
        and (
            "error" in str(m.content).lower()
            or "text" in str(m.content).lower()
            or "required" in str(m.content).lower()
            or "argument" in str(m.content).lower()
        )
    ]
    assert errors
    assert result.report.impacts[0].file == "hc/views.py"


def test_400_and_404_are_not_retried(tmp_path: Path, monkeypatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("investigator.agent.time.sleep", lambda s: sleeps.append(s))
    _project(tmp_path)
    first = _evidence_calls()[0]
    first.usage_metadata = {"input_tokens": 11, "output_tokens": 7}
    err = RuntimeError(
        "Error code: 400 - Tool call validation failed: missing properties: 'file_pattern'"
    )
    model = ScriptedModel(replies=[first, err], structured=[_sample_report()])
    result = investigate(model, tmp_path, "Limit the description")
    assert sleeps == []
    assert result.fallback_used is True
    assert any("400" in e for e in result.model_errors)
    assert result.tokens["input"] >= 11
    assert "search_code" in ALLOWED_TOOLS


def test_transient_errors_retry_2_5_10_seconds(tmp_path: Path, monkeypatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("investigator.agent.time.sleep", lambda s: sleeps.append(s))
    _project(tmp_path)
    err = RuntimeError("Error code: 502 - Bad Gateway")
    model = ScriptedModel(replies=[err, err, err, *_evidence_calls(), _report_call("rep")])
    result = investigate(model, tmp_path, "Limit the description")
    assert sleeps == [2, 5, 10]
    assert result.fallback_used is False
    assert len([e for e in result.model_errors if "502" in e]) == 3


def test_early_report_is_refused_and_run_continues(tmp_path: Path) -> None:
    _project(tmp_path)
    model = ScriptedModel(replies=[_report_call("early"), *_evidence_calls(), _report_call("ok")])
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is False
    refused = [
        m
        for m in result.messages
        if isinstance(m, ToolMessage) and m.name == "ImpactReport" and "not available yet" in m.content
    ]
    assert refused
    assert EARLY_REPORT.split(".")[0] in refused[0].content
    assert result.report.impacts[0].file == "hc/views.py"


def test_invented_file_is_refused(tmp_path: Path) -> None:
    _project(tmp_path)
    model = ScriptedModel(
        replies=[
            *_evidence_calls(),
            _report_call("bad", file="hc/missing.py"),
            _report_call("ok"),
        ]
    )
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is False
    refused = [
        m
        for m in result.messages
        if isinstance(m, ToolMessage) and m.name == "ImpactReport" and "rejected" in m.content.lower()
    ]
    assert refused
    assert "hc/missing.py" in refused[0].content
    assert result.report.impacts[0].file == "hc/views.py"


def test_invented_quote_is_refused(tmp_path: Path) -> None:
    _project(tmp_path)
    model = ScriptedModel(
        replies=[
            *_evidence_calls(),
            _report_call("bad", quote="this quote is not in the file xyz"),
            _report_call("ok"),
        ]
    )
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is False
    refused = [
        m
        for m in result.messages
        if isinstance(m, ToolMessage) and m.name == "ImpactReport" and "quote" in m.content.lower()
    ]
    assert refused
    assert result.report.impacts[0].quote == "desc: str | None = None"


def test_after_two_refusals_bad_impacts_are_removed(tmp_path: Path) -> None:
    _project(tmp_path)
    model = ScriptedModel(
        replies=[
            *_evidence_calls(),
            _report_call("bad1", file="hc/missing.py"),
            _report_call("bad2", quote="not a real quote zzz"),
            _report_call("bad3", file="hc/still-missing.py"),
        ]
    )
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is False
    assert result.report.impacts == []
    joined = " ".join(result.report.not_verified)
    assert "hc/still-missing.py" in joined


def test_tool_log_matches_result_by_tool_call_id() -> None:
    log: list[dict] = []
    by_id: dict[str, int] = {}
    record_tool_event(
        log,
        by_id,
        AIMessage(
            "",
            tool_calls=[
                {"name": "search_code", "args": {"text": "a"}, "id": "a"},
                {"name": "search_code", "args": {"text": "b"}, "id": "b"},
            ],
        ),
    )
    record_tool_event(log, by_id, ToolMessage(content="result-b", name="search_code", tool_call_id="b"))
    record_tool_event(log, by_id, ToolMessage(content="result-a", name="search_code", tool_call_id="a"))
    assert log[0]["result"] == "result-a"
    assert log[1]["result"] == "result-b"


def test_parallel_tool_calls_all_run_and_count(tmp_path: Path) -> None:
    _project(tmp_path)
    parallel = AIMessage(
        "",
        tool_calls=[
            {"name": "search_code", "args": {"text": "desc", "file_pattern": "**/*.py"}, "id": "pa"},
            {"name": "search_code", "args": {"text": "str", "file_pattern": "**/*.py"}, "id": "pb"},
            {"name": "search_code", "args": {"text": "None", "file_pattern": "**/*.py"}, "id": "pc"},
        ],
    )
    reads = [
        AIMessage(
            "",
            tool_calls=[
                {"name": "read_file", "args": {"path": "hc/views.py", "start_line": i + 1}, "id": f"r{i}"}
            ],
        )
        for i in range(3)
    ]
    model = ScriptedModel(replies=[parallel, *reads, _report_call("ok")])
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is False
    by_id = {
        m.tool_call_id: m
        for m in result.messages
        if isinstance(m, ToolMessage) and m.tool_call_id in {"pa", "pb", "pc"}
    }
    assert set(by_id) == {"pa", "pb", "pc"}
    assert all("Call one tool at a time" not in str(m.content) for m in by_id.values())
    assert result.report.impacts[0].file == "hc/views.py"


def test_exact_repeat_is_not_new_evidence(tmp_path: Path) -> None:
    _project(tmp_path)
    first = _evidence_calls()[0]
    dup = AIMessage(
        "",
        tool_calls=[
            {
                "name": "search_code",
                "args": {"text": "desc", "file_pattern": "**/*.py"},
                "id": "s0dup",
            }
        ],
    )
    model = ScriptedModel(replies=[first, dup, *_evidence_calls()[1:], _report_call("ok")])
    result = investigate(model, tmp_path, "Limit the description")
    repeats = [m for m in result.messages if isinstance(m, ToolMessage) and REPEAT_NOTICE in str(m.content)]
    assert repeats
    assert result.report.impacts[0].file == "hc/views.py"


def test_no_matches_and_missing_files_do_not_unlock_report(tmp_path: Path) -> None:
    _project(tmp_path)
    empty_searches = [
        AIMessage(
            "",
            tool_calls=[
                {
                    "name": "search_code",
                    "args": {"text": f"zzz_none_{i}", "file_pattern": "**/*.py"},
                    "id": f"z{i}",
                }
            ],
        )
        for i in range(6)
    ]
    missing_reads = [
        AIMessage(
            "",
            tool_calls=[{"name": "read_file", "args": {"path": "nope.py", "start_line": 1}, "id": f"m{i}"}],
        )
        for i in range(3)
    ]
    model = ScriptedModel(replies=[*empty_searches, *missing_reads, _report_call("early")])
    result = investigate(model, tmp_path, "Limit the description")
    refused = [
        m
        for m in result.messages
        if isinstance(m, ToolMessage) and m.name == "ImpactReport" and "not available yet" in m.content
    ]
    assert refused
    assert result.report.impacts == [] or result.fallback_used is True
