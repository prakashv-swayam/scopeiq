from __future__ import annotations

from pathlib import Path

from langchain.tools import tool

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp", ".bmp"}
FONT_SUFFIXES = {".woff", ".woff2", ".ttf", ".otf", ".eot"}
TRANSLATION_SUFFIXES = {".po", ".mo"}
SKIP_DIR_NAMES = {"locale", "translations"}
SEARCH_LIMIT = 40
READ_LIMIT = 200
LIST_LIMIT = 150
TOO_MANY_FILES = "Too many files. Use a narrower pattern."


def _rel(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root).as_posix()


def skip_file(path: Path) -> bool:
    name = path.name.lower()
    if name == "changelog.md" or name.endswith(".html-fragment") or ".min." in name:
        return True
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES or suffix in FONT_SUFFIXES or suffix in TRANSLATION_SUFFIXES:
        return True
    return any(part.lower() in SKIP_DIR_NAMES for part in path.parts)


def resolve_in_project(root: Path, raw: str) -> Path | str:
    given = Path(raw)
    if given.is_absolute():
        return f"Refused: path is outside the project ({raw})"
    resolved = (root / given).resolve()
    if not resolved.is_relative_to(root):
        return f"Refused: path is outside the project ({raw})"
    return resolved


def _pattern_files(root: Path, pattern: str) -> list[Path] | str:
    given = Path(pattern)
    if given.is_absolute():
        return f"Refused: path is outside the project ({pattern})"
    files: list[Path] = []
    try:
        for path in root.glob(pattern):
            if not path.is_file():
                continue
            resolved = path.resolve()
            if not resolved.is_relative_to(root) or skip_file(resolved):
                continue
            files.append(resolved)
    except Exception as exc:
        return f"Could not list files for pattern {pattern!r}: {exc}"
    return sorted(files, key=lambda p: _rel(p, root))


def format_list_files(root: Path, files: list[Path]) -> str:
    if len(files) <= LIST_LIMIT:
        return "\n".join(_rel(p, root) for p in files)
    counts: dict[str, int] = {}
    for path in files:
        parent = path.parent
        folder = "." if parent == root else _rel(parent, root)
        counts[folder] = counts.get(folder, 0) + 1
    lines = [TOO_MANY_FILES]
    for folder, n in sorted(counts.items()):
        lines.append(f"{folder}: {n}")
    return "\n".join(lines)


def make_tools(project_dir: str | Path, extra: list | None = None) -> list:
    root = Path(project_dir).resolve()

    @tool
    def list_files(pattern: str) -> str:
        """List existing files in the project matching a glob pattern such as **/*.py."""
        try:
            found = _pattern_files(root, pattern)
            if isinstance(found, str):
                return found
            if not found:
                return f"No files matched pattern {pattern!r}."
            return format_list_files(root, found)
        except Exception as exc:
            return f"Could not list files: {exc}"

    @tool
    def search_code(text: str, file_pattern: str = "**/*") -> str:
        """Case-insensitive plain-text search. file_pattern is a glob such as **/*.py (default **/*)."""
        try:
            found = _pattern_files(root, file_pattern)
            if isinstance(found, str):
                return found
            needle = text.lower()
            hits: list[str] = []
            cut = False
            for path in found:
                try:
                    lines = path.read_text(encoding="utf-8").splitlines()
                except Exception:
                    continue
                rel = _rel(path, root)
                for i, line in enumerate(lines, start=1):
                    if needle not in line.lower():
                        continue
                    hits.append(f"{rel}:{i}: {line}")
                    if len(hits) >= SEARCH_LIMIT:
                        cut = True
                        break
                if cut:
                    break
            if not hits:
                return f"No matches for {text!r} in {file_pattern!r}."
            extra = "\nStopped after 40 matches (results were cut)." if cut else ""
            return "\n".join(hits) + extra
        except Exception as exc:
            return f"Could not search: {exc}"

    @tool
    def read_file(path: str, start_line: int = 1) -> str:
        """Read up to 200 lines of a project file, starting at start_line (1-based, default 1)."""
        try:
            resolved = resolve_in_project(root, path)
            if isinstance(resolved, str):
                return resolved
            if not resolved.exists() or not resolved.is_file():
                return f"File not found: {path}"
            if skip_file(resolved):
                return f"Skipped (not a source file we search): {path}"
            if start_line < 1:
                return "start_line must be 1 or greater."
            try:
                lines = resolved.read_text(encoding="utf-8").splitlines()
            except Exception as exc:
                return f"Could not read {path} as text: {exc}"
            if start_line > len(lines):
                return f"{path} has only {len(lines)} lines."
            chunk = lines[start_line - 1 : start_line - 1 + READ_LIMIT]
            numbered = [f"{start_line + i}: {line}" for i, line in enumerate(chunk)]
            last = start_line + len(chunk) - 1
            if last < len(lines):
                numbered.append(
                    f"Stopped after {READ_LIMIT} lines. Call again with start_line={last + 1} to continue."
                )
            return "\n".join(numbered)
        except Exception as exc:
            return f"Could not read file: {exc}"

    tools = [list_files, search_code, read_file]
    if extra:
        tools.extend(extra)
    return tools
