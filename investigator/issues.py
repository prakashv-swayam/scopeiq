from __future__ import annotations

import os
from typing import Any, Callable

import requests

from investigator.config import load_settings

HttpFn = Callable[..., Any]


def _headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def search_issue_by_run_id(
    repo: str,
    token: str,
    run_id: str,
    http: HttpFn | None = None,
) -> dict[str, str] | None:
    getter = http or requests.get
    query = f'repo:{repo} "{run_id}" in:body'
    response = getter(
        "https://api.github.com/search/issues",
        headers=_headers(token),
        params={"q": query},
        timeout=30,
    )
    if getattr(response, "status_code", 200) >= 400:
        return None
    data = response.json() if hasattr(response, "json") else {}
    for item in data.get("items") or []:
        body = str(item.get("body") or "")
        if run_id in body:
            return {"url": str(item.get("html_url") or ""), "number": str(item.get("number") or "")}
    return None


def create_issue(
    title: str,
    body: str,
    run_id: str,
    http_get: HttpFn | None = None,
    http_post: HttpFn | None = None,
) -> dict[str, str]:
    load_settings()
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPO", "").strip()
    marked = body if run_id in body else f"{body}\n\nRun ID: {run_id}"
    if not token or not repo:
        return {
            "status": "dry_run",
            "url": "dry-run",
            "detail": "No GitHub token or repo; dry run, nothing was created.",
        }
    getter = http_get or requests.get
    poster = http_post or requests.post
    found = search_issue_by_run_id(repo, token, run_id, http=getter)
    if found:
        return {"status": "exists", "url": found["url"], "detail": "Issue already exists for this run ID."}

    def _post() -> Any:
        return poster(
            f"https://api.github.com/repos/{repo}/issues",
            headers=_headers(token),
            json={"title": title, "body": marked},
            timeout=30,
        )

    last_error = ""
    for _ in range(2):
        try:
            response = _post()
            if getattr(response, "status_code", 500) < 300:
                data = response.json()
                return {
                    "status": "created",
                    "url": str(data.get("html_url") or ""),
                    "detail": "Issue created.",
                }
            last_error = f"GitHub returned {getattr(response, 'status_code', '?')}"
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"[:200]
        found = search_issue_by_run_id(repo, token, run_id, http=getter)
        if found:
            return {
                "status": "exists",
                "url": found["url"],
                "detail": "Found the issue after a timeout or error; no duplicate created.",
            }
    return {"status": "error", "url": "", "detail": last_error or "Could not create the issue."}
