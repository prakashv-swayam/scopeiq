from __future__ import annotations

import re
from pathlib import Path

from investigator.checks import norm_path
from investigator.schemas import ScopeResult

ROOT = Path(__file__).resolve().parent.parent
CONTRACT_PATH = ROOT / "contract" / "support_agreement.md"

CLAUSE_RE = re.compile(r"\*\*(\d+\.\d+)\b")
ASSUMPTION_RE = re.compile(r"\*\*(A\d+)\*\*")
CLAUSE_IN_TEXT = re.compile(
    r"(?:(?:section|clause)\s+)?(\d+\.\d+)",
    re.I,
)
CLOSE_CALL_TEXT = (
    "Close call: at the small change limit. Confirm the file list before treating this as covered."
)
TEST_NAME = re.compile(r"(^test_|_test\.py$|tests\.py$)")
CODE_SUFFIXES = {".py", ".js", ".ts", ".jsx", ".tsx", ".html"}
SKIP_SUFFIXES = {".css", ".scss", ".md", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".ico", ".webp"}


def load_contract() -> str:
    return CONTRACT_PATH.read_text(encoding="utf-8")


def known_clauses(contract: str | None = None) -> set[str]:
    text = contract if contract is not None else load_contract()
    return set(CLAUSE_RE.findall(text))


def known_assumptions(contract: str | None = None) -> set[str]:
    text = contract if contract is not None else load_contract()
    return set(ASSUMPTION_RE.findall(text))


def is_application_file(rel: str) -> bool:
    path = Path(norm_path(rel))
    parts = [p.lower() for p in path.parts]
    name = path.name.lower()
    suffix = path.suffix.lower()
    if suffix in SKIP_SUFFIXES:
        return False
    if "tests" in parts or "docs" in parts or name.startswith("test_") or TEST_NAME.search(name):
        return False
    if suffix in CODE_SUFFIXES:
        return True
    return False


def application_files(impacts: list[dict]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for item in impacts:
        if str(item.get("change_needed") or "must_change") != "must_change":
            continue
        rel = norm_path(str(item.get("file") or ""))
        if not rel or rel in seen or not is_application_file(rel):
            continue
        seen.add(rel)
        found.append(rel)
    return found


def count_application_files(impacts: list[dict]) -> int:
    return len(application_files(impacts))


def normalize_clause(raw: str, clauses_ok: set[str]) -> str | None:
    text = (raw or "").strip()
    if text in clauses_ok:
        return text
    match = CLAUSE_IN_TEXT.search(text)
    if match and match.group(1) in clauses_ok:
        return match.group(1)
    return None


def clauses_from_text(text: str, clauses_ok: set[str]) -> list[str]:
    found: list[str] = []
    for match in CLAUSE_IN_TEXT.finditer(text or ""):
        num = match.group(1)
        if num in clauses_ok and num not in found:
            found.append(num)
    return found


def sanitize_scope(result: ScopeResult, contract: str | None = None) -> dict:
    clauses_ok = known_clauses(contract)
    assumptions_ok = known_assumptions(contract)
    clauses: list[str] = []
    for raw in result.clauses:
        num = normalize_clause(str(raw), clauses_ok)
        if num and num not in clauses:
            clauses.append(num)
    for num in clauses_from_text(result.reason, clauses_ok) + clauses_from_text(result.unknown, clauses_ok):
        if num not in clauses:
            clauses.append(num)
    assumptions = [a.strip() for a in result.broken_assumptions if a.strip() in assumptions_ok]
    return {
        "verdict": result.verdict,
        "clauses": clauses,
        "broken_assumptions": assumptions,
        "reason": result.reason,
        "unknown": result.unknown,
    }


def cites_section(clauses: list[str], section: int) -> bool:
    prefix = f"{section}."
    return any(str(clause).startswith(prefix) for clause in clauses)


def apply_scope_rules(
    cleaned: dict,
    application_file_count: int,
    database_change: str,
    request_unclear: bool = False,
) -> dict:
    verdict = str(cleaned.get("verdict") or "new_work")
    clauses = list(cleaned.get("clauses") or [])
    unknown = str(cleaned.get("unknown") or "")
    reason = str(cleaned.get("reason") or "")
    db = (database_change or "unsure").strip().lower()
    if verdict == "needs_clarification" and not request_unclear:
        unknown = unknown or reason or "A technical detail is still unknown."
        if application_file_count <= 2 and db == "no":
            verdict = "in_scope"
        else:
            verdict = "new_work"
        reason = (reason + " Chose the most likely verdict because the request itself is clear.").strip()
    covered_by_allowance = application_file_count <= 2 and db == "no"
    if verdict == "new_work" and covered_by_allowance:
        verdict = "in_scope"
        if "2.4" not in clauses:
            clauses.append("2.4")
        reason = (reason + " Covered by the small change allowance in clause 2.4.").strip()
    included_without_exclusion = cites_section(clauses, 3) and not cites_section(clauses, 4)
    if (
        verdict == "in_scope"
        and "2.4" in clauses
        and not covered_by_allowance
        and not included_without_exclusion
    ):
        verdict = "new_work"
        reason = (reason + " Clause 2.4 does not apply.").strip()
    if verdict == "needs_clarification" and request_unclear:
        pass
    clauses_ok = known_clauses()
    for num in clauses_from_text(reason, clauses_ok) + clauses_from_text(unknown, clauses_ok):
        if num not in clauses:
            clauses.append(num)
    cleaned = dict(cleaned)
    cleaned["verdict"] = verdict
    cleaned["clauses"] = clauses
    cleaned["reason"] = reason
    cleaned["unknown"] = unknown
    return cleaned


def check_only_application_files(impacts: list[dict]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for item in impacts:
        if str(item.get("change_needed") or "") != "check_only":
            continue
        rel = norm_path(str(item.get("file") or ""))
        if not rel or rel in seen or not is_application_file(rel):
            continue
        seen.add(rel)
        found.append(rel)
    return found


def set_close_call(cleaned: dict, impacts: list[dict]) -> dict:
    clauses = list(cleaned.get("clauses") or [])
    must_count = count_application_files(impacts)
    extra = len(check_only_application_files(impacts))
    relies = str(cleaned.get("verdict") or "") == "in_scope" and "2.4" in clauses
    close = bool(relies and (must_count == 2 or must_count + extra > 2))
    cleaned = dict(cleaned)
    cleaned["close_call"] = "true" if close else "false"
    return cleaned
