from __future__ import annotations

import re
from pathlib import Path

from investigator.checks import norm_path, quote_in_file, squeeze
from investigator.tools import resolve_in_project, skip_file

FROM_IMPORT_RE = re.compile(r"^\s*from\s+([\w.]+)\s+import\s+(.+)$", re.M)
IMPORT_RE = re.compile(r"^\s*import\s+([\w.]+)", re.M)
LOAD_RE = re.compile(r"\{%\s*load\s+([^%]+)%\}")
SCRIPT_RE = re.compile(r"""(?:src|href)=['"]([^'"]+\.(?:js|ts))['"]""", re.I)
STATIC_RE = re.compile(r"""\{%\s*static\s+['"]([^'"]+\.(?:js|ts))['"]""")
TEST_NAME = re.compile(r"(^test_|_tests?\.py$|tests\.py$)")
GAP_LIMIT = 8
NEAR_LINES = 8
SKIP_FEATURE_PARTS = {"templates", "static", "tests", "templatetags"}


def drop_bad_impacts(impacts: list[dict], project_dir: str | Path) -> tuple[list[dict], list[str]]:
    root = Path(project_dir).resolve()
    kept: list[dict] = []
    removed: list[str] = []
    for item in impacts:
        rel = norm_path(str(item.get("file") or ""))
        quote = str(item.get("quote") or "")
        resolved = resolve_in_project(root, rel)
        exists = not isinstance(resolved, str) and resolved.is_file()
        if not exists:
            removed.append(f"{rel}: file does not exist")
            continue
        if not quote_in_file(root, rel, quote):
            removed.append(f"{rel}: quote not found in the file")
            continue
        kept.append(item)
    return kept, removed


def _is_test_file(rel: str) -> bool:
    path = Path(rel)
    parts = [p.lower() for p in path.parts]
    name = path.name.lower()
    return "tests" in parts or name.startswith("test_") or bool(TEST_NAME.search(name))


def _project_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        resolved = path.resolve()
        if not resolved.is_relative_to(root) or skip_file(resolved):
            continue
        files.append(resolved)
    return files


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def _is_empty(path: Path) -> bool:
    return not _read(path).strip()


def _module_to_candidates(module: str) -> list[str]:
    clean = module.strip().lstrip("./").replace("\\", "/")
    if not clean:
        return []
    dotted = clean.replace(".", "/")
    return [
        f"{dotted}.py",
        f"{dotted}.js",
        clean if Path(clean).suffix else f"{clean}.py",
    ]


def _feature_key(rel: str) -> str:
    parts = list(Path(norm_path(rel)).parts)
    if parts:
        parts = parts[:-1]
    while parts and parts[-1].lower() in SKIP_FEATURE_PARTS:
        parts = parts[:-1]
    return "/".join(parts)


def _same_feature(left: str, right: str) -> bool:
    a = _feature_key(left)
    b = _feature_key(right)
    return bool(a) and a == b


def _imported_names(clause: str) -> list[str]:
    names: list[str] = []
    for part in clause.split(","):
        token = part.strip().strip("()")
        if not token or token == "*":
            continue
        if " as " in token:
            token = token.split(" as ", 1)[1].strip()
        names.append(token.split(".")[0])
    return names


def _near_quote(text: str, quote: str) -> str:
    if not quote.strip():
        return text
    lines = text.splitlines()
    squeezed_quote = squeeze(quote)
    hit = None
    for i, line in enumerate(lines):
        if squeezed_quote and squeezed_quote in squeeze(line):
            hit = i
            break
    if hit is None and squeezed_quote and squeezed_quote in squeeze(text):
        return text
    if hit is None:
        return text
    start = max(0, hit - NEAR_LINES)
    end = min(len(lines), hit + NEAR_LINES + 1)
    return "\n".join(lines[start:end])


def _name_used(window: str, name: str) -> bool:
    if not name:
        return False
    return re.search(rf"\b{re.escape(name)}\b", window) is not None


def related_unopened(
    project_dir: str | Path,
    must_change: list[str] | list[dict],
    opened: list[str],
) -> list[str]:
    root = Path(project_dir).resolve()
    opened_set = {norm_path(p) for p in opened}
    files = _project_files(root)
    rels = [p.resolve().relative_to(root).as_posix() for p in files]
    by_rel = {rel: path for rel, path in zip(rels, files)}
    impacts: list[dict] = []
    for item in must_change:
        if isinstance(item, dict):
            impacts.append(item)
        else:
            impacts.append({"file": item, "quote": ""})
    must_files = [norm_path(str(i.get("file") or "")) for i in impacts if i.get("file")]
    scripts: list[str] = []
    tests: list[str] = []
    helpers: list[str] = []
    seen: set[str] = set()

    def consider(bucket: list[str], rel: str) -> None:
        rel = norm_path(rel)
        path = by_rel.get(rel)
        if path is None or rel in seen or rel in opened_set:
            return
        if path.name == "__init__.py" or _is_empty(path):
            return
        seen.add(rel)
        bucket.append(rel)

    def resolve_module(module: str) -> list[str]:
        return [cand for cand in _module_to_candidates(module) if cand in by_rel]

    for impact in impacts:
        rel = norm_path(str(impact.get("file") or ""))
        path = by_rel.get(rel)
        if path is None:
            resolved = resolve_in_project(root, rel)
            if isinstance(resolved, str) or not resolved.is_file():
                continue
            path = resolved
        text = _read(path)
        window = _near_quote(text, str(impact.get("quote") or ""))
        if Path(rel).suffix.lower() in {".html", ".htm"}:
            for match in list(SCRIPT_RE.finditer(text)) + list(STATIC_RE.finditer(text)):
                raw = match.group(1).lstrip("/")
                consider(scripts, raw)
                for other in rels:
                    if other.endswith("/" + Path(raw).name) or other.endswith(raw):
                        consider(scripts, other)
        for match in FROM_IMPORT_RE.finditer(text):
            module = match.group(1)
            names = _imported_names(match.group(2))
            if not any(_name_used(window, name) for name in names):
                continue
            for cand in resolve_module(module):
                if _same_feature(cand, rel) or Path(cand).parent.as_posix().endswith("templatetags"):
                    consider(helpers, cand)
        for match in IMPORT_RE.finditer(text):
            module = match.group(1)
            stem = module.split(".")[-1]
            if not _name_used(window, stem):
                continue
            for cand in resolve_module(module):
                if _same_feature(cand, rel):
                    consider(helpers, cand)
        for match in LOAD_RE.finditer(text):
            for tag in match.group(1).replace(",", " ").split():
                tag = tag.strip()
                if not tag or tag == "static":
                    continue
                if not (_name_used(window, tag) or "{%" in window):
                    continue
                for other in rels:
                    if other.endswith(f"/templatetags/{tag}.py") or other == f"templatetags/{tag}.py":
                        if _same_feature(other, rel) or "/templatetags/" in other:
                            consider(helpers, other)

    for other in rels:
        if not _is_test_file(other):
            continue
        if any(_same_feature(other, src) for src in must_files):
            consider(tests, other)

    ordered = scripts + tests + helpers
    return ordered[:GAP_LIMIT]


def merge_impacts(first: list[dict], second: list[dict]) -> list[dict]:
    by_file: dict[str, dict] = {}
    order: list[str] = []
    extras: list[dict] = []
    for item in first:
        key = norm_path(str(item.get("file") or ""))
        if key not in by_file:
            by_file[key] = dict(item)
            order.append(key)
        else:
            extras.append(dict(item))
    for item in second:
        key = norm_path(str(item.get("file") or ""))
        if key not in by_file:
            by_file[key] = dict(item)
            order.append(key)
            continue
        old = by_file[key]
        upgraded = (
            str(old.get("change_needed") or "") == "check_only"
            and str(item.get("change_needed") or "") == "must_change"
            and str(item.get("reason") or "").strip()
            and str(item.get("quote") or "").strip()
        )
        if upgraded:
            by_file[key] = dict(item)
    merged = [by_file[key] for key in order]
    seen = {
        norm_path(str(item.get("file") or "")) + "\n" + squeeze(str(item.get("quote") or ""))
        for item in merged
    }
    for item in extras:
        key = norm_path(str(item.get("file") or "")) + "\n" + squeeze(str(item.get("quote") or ""))
        if key not in seen:
            merged.append(item)
            seen.add(key)
    return merged


def opened_from_tool_log(tool_log: list[dict]) -> list[str]:
    opened: list[str] = []
    seen: set[str] = set()
    for row in tool_log:
        if row.get("name") != "read_file":
            continue
        args = row.get("args") or {}
        path = norm_path(str(args.get("path") or ""))
        result = str(row.get("result") or "")
        if not path or path in seen:
            continue
        if result.lower().startswith("file not found") or result.lower().startswith("refused"):
            continue
        seen.add(path)
        opened.append(path)
    return opened


def read_ranges_from_tool_log(tool_log: list[dict]) -> list[str]:
    ranges: list[str] = []
    seen: set[str] = set()
    for row in tool_log:
        if row.get("name") != "read_file":
            continue
        args = row.get("args") or {}
        path = norm_path(str(args.get("path") or ""))
        start = str(args.get("start_line") or 1)
        key = f"{path}:{start}"
        if not path or key in seen:
            continue
        seen.add(key)
        ranges.append(key)
    return ranges


def trim_not_verified(items: list[str], limit: int = 8) -> list[str]:
    out: list[str] = []
    for item in items:
        line = " ".join(str(item).split())[:160]
        if line and line not in out:
            out.append(line)
        if len(out) >= limit:
            break
    return out
