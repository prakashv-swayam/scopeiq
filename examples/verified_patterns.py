"""Small working example of every LangChain / LangGraph feature this project relies on.
It uses a fake model, so it needs no API key. Tested with the versions in requirements.txt.
Coding agents: copy these patterns rather than older ones you may remember."""
from __future__ import annotations
import operator, sqlite3, tempfile, pathlib
from typing import Annotated, Any, TypedDict
from pydantic import BaseModel
from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain.agents.structured_output import ToolStrategy
from langchain.tools import tool
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class Impact(BaseModel):
    file: str
    reason: str
    quote: str


class ImpactReport(BaseModel):
    impacts: list[Impact]


@tool
def search_code(query: str) -> str:
    """Search the project for a piece of text."""
    return f"hc/api/views.py:63: desc: str | None = None   (matched {query})"


class FakeModel(GenericFakeChatModel):
    """Plays back scripted replies. The real app uses ChatOpenAI instead."""
    def bind_tools(self, tools: Any, **kwargs: Any) -> "FakeModel":
        return self


def fake_model() -> FakeModel:
    return FakeModel(messages=iter([
        AIMessage("", tool_calls=[{"name": "search_code", "args": {"query": "desc"}, "id": "1"}]),
        AIMessage("", tool_calls=[{"name": "ImpactReport", "id": "2", "args": {"impacts": [
            {"file": "hc/api/views.py", "reason": "API accepts any length", "quote": "desc: str | None = None"}]}}]),
    ]))


# 1. The investigator: a ReAct loop with a budget and a typed final answer.
def build_investigator(model: Any):
    return create_agent(
        model, tools=[search_code],
        system_prompt="Find every existing file this change affects. Quote evidence for each.",
        middleware=[ToolCallLimitMiddleware(run_limit=25, exit_behavior="continue"),
                    ModelCallLimitMiddleware(run_limit=30, exit_behavior="end")],
        response_format=ToolStrategy(ImpactReport),
    )


# 2. The outer workflow: fixed steps, saved state, a pause for approval.
class State(TypedDict, total=False):
    request: str
    impacts: list[dict]
    decision: dict
    issue_url: str
    trail: Annotated[list[str], operator.add]


def build_graph(model: Any, checkpointer: Any):
    investigator = build_investigator(model)

    def investigate(state: State) -> State:
        result = investigator.invoke({"messages": [{"role": "user", "content": state["request"]}]})
        report = result.get("structured_response")  # missing if the budget ran out: handle it
        return {"impacts": [i.model_dump() for i in report.impacts] if report else [], "trail": ["investigated"]}

    def approve(state: State) -> State:
        # A node restarts from its first line on resume, so do nothing with side effects before interrupt().
        answer = interrupt({"question": "Create this change request?", "impacts": state["impacts"]})
        return {"decision": answer, "trail": [f"human: {answer['action']}"]}

    def create_issue(state: State) -> State:
        return {"issue_url": "dry-run", "trail": ["issue created"]}

    g = StateGraph(State)
    for name, fn in (("investigate", investigate), ("approve", approve), ("create_issue", create_issue)):
        g.add_node(name, fn)
    g.add_edge(START, "investigate")
    g.add_edge("investigate", "approve")
    g.add_conditional_edges("approve", lambda s: "create_issue" if s["decision"]["action"] != "reject" else END,
                            ["create_issue", END])
    g.add_edge("create_issue", END)
    return g.compile(checkpointer=checkpointer)


def run() -> list[str]:
    config = {"configurable": {"thread_id": "demo-1"}}
    with tempfile.TemporaryDirectory() as d:
        db = pathlib.Path(d) / "runs.sqlite"
        conn = sqlite3.connect(db, check_same_thread=False)
        paused = build_graph(fake_model(), SqliteSaver(conn)).invoke({"request": "Limit the description"}, config)
        assert paused["__interrupt__"][0].value["impacts"][0]["file"] == "hc/api/views.py"
        conn.close()
        # Reopen the database, as if the app had been restarted, and carry on from the pause.
        conn = sqlite3.connect(db, check_same_thread=False)
        done = build_graph(fake_model(), SqliteSaver(conn)).invoke(Command(resume={"action": "approve"}), config)
        conn.close()
    return done["trail"]


if __name__ == "__main__":
    print(run())
