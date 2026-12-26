from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langchain.tools import tool

DEFAULT_DB = Path(__file__).resolve().parent.parent / "runs" / "memory.sqlite"


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request TEXT NOT NULL,
            files TEXT NOT NULL,
            verdict TEXT NOT NULL,
            human_decision TEXT NOT NULL,
            reason TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.commit()
    return conn


def save_decision(
    request: str,
    files: list[str],
    verdict: str,
    human_decision: str,
    reason: str,
    db_path: str | Path | None = None,
    use_memory: bool = True,
) -> None:
    if not use_memory:
        return
    path = Path(db_path) if db_path else DEFAULT_DB
    conn = _connect(path)
    try:
        conn.execute(
            "INSERT INTO decisions (request, files, verdict, human_decision, reason, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                request,
                ", ".join(files),
                verdict,
                human_decision,
                reason,
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def lookup_decisions(text: str, db_path: str | Path | None = None, use_memory: bool = True) -> str:
    if not use_memory:
        return "Memory is switched off."
    path = Path(db_path) if db_path else DEFAULT_DB
    if not path.is_file():
        return "No past decisions."
    needle = (text or "").strip().lower()
    conn = _connect(path)
    try:
        rows = conn.execute(
            "SELECT request, files, verdict, human_decision, reason, created_at FROM decisions "
            "ORDER BY id DESC"
        ).fetchall()
    finally:
        conn.close()
    hits: list[str] = []
    for request, files, verdict, human, reason, created in rows:
        blob = " ".join([request, files, verdict, human, reason]).lower()
        if needle and needle not in blob:
            continue
        hits.append(
            f"{created}: {request} | files={files} | verdict={verdict} | "
            f"human={human} | reason={reason}"
        )
        if len(hits) >= 8:
            break
    return "\n".join(hits) if hits else "No matching past decisions."


def make_past_decisions_tool(
    db_path: str | Path | None = None,
    use_memory: bool = True,
):
    path = Path(db_path) if db_path else DEFAULT_DB

    @tool
    def past_decisions(text: str) -> str:
        """Look up earlier decisions whose request, files, verdict or reason match the text."""
        try:
            return lookup_decisions(text, path, use_memory=use_memory)
        except Exception as exc:
            return f"Could not read past decisions: {exc}"

    return past_decisions


def memory_enabled_tools(use_memory: bool, db_path: str | Path | None = None) -> list[Any]:
    if not use_memory:
        return []
    return [make_past_decisions_tool(db_path, use_memory=True)]
