from __future__ import annotations

from pathlib import Path
from typing import Any

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from investigator.agent import build_investigator


class FakeModel(GenericFakeChatModel):
    def bind_tools(self, tools: Any, **kwargs: Any) -> FakeModel:
        return self


def test_investigator_returns_report_with_fake_model(tmp_path: Path) -> None:
    (tmp_path / "hc").mkdir()
    (tmp_path / "hc" / "views.py").write_text("desc: str | None = None\n", encoding="utf-8")
    model = FakeModel(
        messages=iter(
            [
                AIMessage(
                    "",
                    tool_calls=[
                        {
                            "name": "search_code",
                            "args": {"text": "desc", "file_pattern": "**/*.py"},
                            "id": "1",
                        }
                    ],
                ),
                AIMessage(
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
                ),
            ]
        )
    )
    agent = build_investigator(model, tmp_path)
    result = agent.invoke({"messages": [{"role": "user", "content": "Limit the description"}]})
    report = result["structured_response"]
    assert report.impacts[0].file == "hc/views.py"
    assert report.impacts[0].quote == "desc: str | None = None"
    assert "tests" in report.not_verified
