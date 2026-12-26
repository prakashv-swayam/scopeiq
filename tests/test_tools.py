from __future__ import annotations

from pathlib import Path

from investigator.tools import make_tools


def _tools(root: Path) -> dict:
    return {t.name: t for t in make_tools(root)}


def test_refuses_parent_and_absolute_paths(tmp_path: Path) -> None:
    inside = tmp_path / "proj"
    inside.mkdir()
    (inside / "ok.py").write_text("x = 1\n", encoding="utf-8")
    outside = tmp_path / "secret.txt"
    outside.write_text("secret\n", encoding="utf-8")
    tools = _tools(inside)
    parent = tools["read_file"].invoke({"path": "../secret.txt", "start_line": 1})
    assert "Refused" in parent
    assert "secret" not in parent.lower() or "Refused" in parent
    abs_path = tools["read_file"].invoke({"path": str(inside / "ok.py"), "start_line": 1})
    assert "Refused" in abs_path
    listed = tools["list_files"].invoke({"pattern": str(inside / "*.py")})
    assert "Refused" in listed


def test_missing_file(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("x = 1\n", encoding="utf-8")
    tools = _tools(tmp_path)
    out = tools["read_file"].invoke({"path": "missing.py", "start_line": 1})
    assert "not found" in out.lower()


def test_search_and_read_are_cut(tmp_path: Path) -> None:
    lines = [f"needle {i}" for i in range(50)]
    (tmp_path / "many.py").write_text("\n".join(lines) + "\n", encoding="utf-8")
    long = "\n".join(f"line {i}" for i in range(1, 251)) + "\n"
    (tmp_path / "long.py").write_text(long, encoding="utf-8")
    tools = _tools(tmp_path)
    search = tools["search_code"].invoke({"text": "needle", "file_pattern": "*.py"})
    assert search.count("needle") == 40
    assert "cut" in search.lower()
    read = tools["read_file"].invoke({"path": "long.py", "start_line": 1})
    assert "1: line 1" in read
    assert "200: line 200" in read
    assert "line 201" not in read.split("Stopped")[0]
    assert "start_line=201" in read


def test_list_files_caps_at_150_with_folder_counts(tmp_path: Path) -> None:
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    for i in range(80):
        (a / f"f{i}.py").write_text("x\n", encoding="utf-8")
    for i in range(71):
        (b / f"g{i}.py").write_text("x\n", encoding="utf-8")
    tools = _tools(tmp_path)
    out = tools["list_files"].invoke({"pattern": "**/*.py"})
    assert "Too many files. Use a narrower pattern." in out
    assert "a: 80" in out
    assert "b: 71" in out
    assert out.count(".py") == 0


def test_search_and_read_defaults(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("hello world\n", encoding="utf-8")
    tools = _tools(tmp_path)
    search = tools["search_code"].invoke({"text": "hello"})
    assert "a.py:1:" in search
    read = tools["read_file"].invoke({"path": "a.py"})
    assert "1: hello world" in read
