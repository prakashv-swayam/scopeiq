"""Texts for an agent that starts from the results of a first search."""
from __future__ import annotations

from typing import Any

from investigator.checks import norm_path

# Only for the guided version. Added after the first scored run, before the follow-up requests were run.
START_LIST_PREFIX = (
    "\n\nStarting list from a first search. It is not checked and may contain wrong files or miss files.\n"
    "1. Open every file on this list and compare it with the request.\n"
    "2. Put every file on this list in your report: must_change if it has to be edited, "
    "check_only if it does not, with the reason.\n"
    "Use must_change only if the request cannot be met without editing the file, or if the file is a test that must "
    "cover the new behaviour. An edit that would only be a nice extra is check_only.\n"
    "3. Then follow the leads from these files and add the files the list missed.\n"
)
UNDECIDED_PREFIX = "Files from the starting list without a decision. Open them and decide on each one: "


def undecided_files(suggested: list[str], impacts: list[dict[str, Any]]) -> list[str]:
    """Suggested files the agent left out of its report, neither must_change nor check_only."""
    decided = {norm_path(str(item.get("file") or "")) for item in impacts}
    return [rel for rel in suggested if rel not in decided]
