from pathlib import Path

from langchain_core.messages import AIMessage, ToolMessage

from investigator.checks import evidence_ready, files_from_tool_results, report_problems
from investigator.schemas import Impact, ImpactReport


def test_evidence_ready_needs_reads_and_count(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    search = [
        ToolMessage(content="a.py:1: x = 1", name="search_code", tool_call_id="s1")
        for _ in range(6)
    ]
    assert evidence_ready(search) is False
    reads = [
        ToolMessage(content="1: x = 1", name="read_file", tool_call_id=f"r{i}")
        for i in range(3)
    ]
    more_search = [
        ToolMessage(content="a.py:1: x = 1", name="search_code", tool_call_id=f"s{i}")
        for i in range(3)
    ]
    assert evidence_ready(more_search + reads) is True


def test_files_from_search_and_read() -> None:
    messages = [
        AIMessage("", tool_calls=[{"name": "read_file", "args": {"path": "hc/views.py"}, "id": "r1"}]),
        ToolMessage(content="hc/api/views.py:10: desc = None", name="search_code", tool_call_id="s1"),
        ToolMessage(content="1: desc = None", name="read_file", tool_call_id="r1"),
    ]
    files = files_from_tool_results(messages)
    assert "hc/api/views.py" in files
    assert "hc/views.py" in files


def test_folder_summary_is_not_evidence() -> None:
    summary = [
        ToolMessage(
            content="Too many files. Use a narrower pattern.\nhc: 200",
            name="list_files",
            tool_call_id=f"l{i}",
        )
        for i in range(8)
    ]
    assert evidence_ready(summary) is False
    from investigator.checks import files_from_tool_results

    assert files_from_tool_results(summary) == set()


def test_empty_and_repeat_results_are_not_evidence() -> None:
    empty = [
        ToolMessage(content="No matches for 'zzz' in '**/*.py'.", name="search_code", tool_call_id="s1"),
        ToolMessage(content="File not found: missing.py", name="read_file", tool_call_id="r1"),
        ToolMessage(
            content="You already did this. Try something different.\na.py:1: x",
            name="search_code",
            tool_call_id="s2",
            status="error",
        ),
    ]
    assert evidence_ready(empty) is False
    assert evidence_ready(empty * 4) is False


def test_report_problems_invented_file(tmp_path: Path) -> None:
    (tmp_path / "hc").mkdir()
    (tmp_path / "hc" / "views.py").write_text("hello\n", encoding="utf-8")
    report = ImpactReport(
        impacts=[Impact(file="hc/nope.py", area="api", reason="x", quote="hello", line=1)]
    )
    problems = report_problems(report, [], tmp_path)
    assert any("does not exist" in p for p in problems)
