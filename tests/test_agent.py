from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import PrivateAttr

from investigator.agent import ALLOWED_TOOLS, Investigation, build_investigator, investigate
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


def _search_then_report() -> tuple[AIMessage, AIMessage]:
    search = AIMessage(
        "",
        tool_calls=[
            {"name": "search_code", "args": {"text": "desc", "file_pattern": "**/*.py"}, "id": "1"}
        ],
    )
    report = AIMessage(
        "",
        tool_calls=[
            {
                "name": "ImpactReport",
                "id": "2",
                "args": {
                    "impacts": [
                        {
                            "file": "hc/views.py",
                            "area": "api",
                            "reason": "API accepts any length",
                            "quote": "desc: str | None = None",
                            "line": 1,
                        }
                    ],
                    "not_verified": ["tests"],
                    "summary": "Description has no length limit in the API.",
                },
            }
        ],
    )
    return search, report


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
    (tmp_path / "hc" / "views.py").write_text("desc: str | None = None\n", encoding="utf-8")
    return tmp_path


def test_investigator_returns_report_with_fake_model(tmp_path: Path) -> None:
    _project(tmp_path)
    search, report = _search_then_report()
    model = FakeModel(messages=iter([search, report]))
    agent = build_investigator(model, tmp_path)
    result = agent.invoke({"messages": [{"role": "user", "content": "Limit the description"}]})
    got = result["structured_response"]
    assert got.impacts[0].file == "hc/views.py"
    assert got.impacts[0].quote == "desc: str | None = None"
    assert "tests" in got.not_verified


def test_model_error_in_loop_retries_and_keeps_evidence(tmp_path: Path) -> None:
    _project(tmp_path)
    search, report = _search_then_report()
    model = ScriptedModel(replies=[search, RuntimeError("mid-loop"), report])
    result = investigate(model, tmp_path, "Limit the description")
    assert isinstance(result, Investigation)
    assert result.fallback_used is False
    assert result.report.impacts[0].file == "hc/views.py"
    tool_hits = [
        m for m in result.messages if isinstance(m, ToolMessage) and m.name == "search_code"
    ]
    assert tool_hits
    assert "desc" in tool_hits[0].content


def test_fallback_fails_once_then_works(tmp_path: Path) -> None:
    _project(tmp_path)
    search, _report = _search_then_report()
    model = ScriptedModel(
        replies=[search, RuntimeError("loop-1"), RuntimeError("loop-2")],
        structured=[RuntimeError("fallback-1"), _sample_report()],
    )
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is True
    assert result.fallback_reason is not None
    assert "model_error_after_retry" in result.fallback_reason
    assert result.error is None
    assert result.report.summary == "From fallback evidence."
    assert result.report.impacts[0].file == "hc/views.py"
    tool_hits = [
        m for m in result.messages if isinstance(m, ToolMessage) and m.name == "search_code"
    ]
    assert tool_hits


def test_wrong_tool_name_goes_back_to_the_model(tmp_path: Path) -> None:
    _project(tmp_path)
    search, report = _search_then_report()
    bad = AIMessage("", tool_calls=[{"name": "json", "args": {"query": "x"}, "id": "bad"}])
    model = ScriptedModel(replies=[bad, search, report])
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is False
    errors = [m for m in result.messages if isinstance(m, ToolMessage) and m.name == "json"]
    assert errors
    assert result.report.impacts[0].file == "hc/views.py"


def test_missing_argument_goes_back_to_the_model(tmp_path: Path) -> None:
    _project(tmp_path)
    search, report = _search_then_report()
    bad = AIMessage("", tool_calls=[{"name": "search_code", "args": {}, "id": "miss"}])
    model = ScriptedModel(replies=[bad, search, report])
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


def test_tool_validation_400_recovers_after_correction(tmp_path: Path) -> None:
    _project(tmp_path)
    search, report = _search_then_report()
    search.usage_metadata = {"input_tokens": 11, "output_tokens": 7}
    err = RuntimeError(
        "Error code: 400 - Tool call validation failed: missing properties: 'file_pattern'"
    )
    model = ScriptedModel(replies=[search, err, report])
    result = investigate(model, tmp_path, "Limit the description")
    assert result.fallback_used is False
    assert result.report.impacts[0].file == "hc/views.py"
    assert result.tokens["input"] >= 11
    assert result.tokens["output"] >= 7
    assert "search_code" in ALLOWED_TOOLS
