from __future__ import annotations

import os
import time
import traceback
from pathlib import Path
from typing import Any

import streamlit as st

from app_backend import (
    ONE_AT_A_TIME,
    answer_in_background,
    job_for,
    running_job,
    application_count,
    assumption_texts,
    cache_stamp,
    card_when,
    clause_texts,
    contract_text,
    deciding_clause,
    decision_action_words,
    developer_message,
    escape_html,
    finished_detail,
    format_decision_stamp,
    format_int,
    friendly_error,
    how_it_works_svg,
    point_to_confirm,
    list_saved_runs,
    load_results_summary,
    load_run,
    load_sample_requests,
    must_change_count,
    need_to_do_text,
    newest_run_for_request,
    older_runs,
    progress_steps,
    quote_found,
    received_request_state,
    redact,
    results_tables_html,
    resume_run,
    saved_trail_steps,
    short_title,
    similar_past_decisions,
    split_open_questions,
    start_in_background,
    stopped_runs,
    suggested_next_step,
    verdict_words,
    visible_answer_runs,
    visible_decision_runs,
    visible_past_runs,
)

ACCENT = "#1D5FBF"
PAGES = ["How it works", "Investigate", "How reliable is the agent?"]
RELIABLE_INTRO = (
    "This page shows how well the agent did in three tests. It is not about any customer request. "
    "To read the result of a request, click its card in the left panel. Any card works, waiting or completed."
)


def _inject_style() -> None:
    st.markdown(
        f"""
        <style>
        header[data-testid="stHeader"] {{ display: none; }}
        [data-testid="stMainBlockContainer"], .block-container {{
            padding-top: 0; padding-bottom: 2rem; padding-left: 3rem; padding-right: 1.5rem;
            max-width: 1250px; margin-left: 0; margin-right: auto;
        }}
        section[data-testid="stSidebar"] [data-testid="stSidebarContent"] {{ padding-top: 0.4rem; }}
        section[data-testid="stSidebar"] [data-testid="stSidebarHeader"] {{ height: 1.6rem; min-height: 0; padding: 0; }}
        section[data-testid="stSidebar"] [data-testid="stCaptionContainer"],
        section[data-testid="stSidebar"] [data-testid="stCaptionContainer"] * {{ color: #D3DFEE !important; opacity: 1 !important; }}
        section[data-testid="stSidebar"] [data-testid="stElementContainer"],
        section[data-testid="stSidebar"] [data-testid="stButton"] {{ width: 100% !important; }}
        section[data-testid="stSidebar"] [data-testid="stButton"] button {{
            width: 100% !important; display: flex !important; justify-content: flex-start !important;
            text-align: left !important; padding: 0.5rem 0.75rem !important;
            background: #14325C; color: #F4F7F6; border: 1px solid #2A4A78; border-radius: 12px;
        }}
        section[data-testid="stSidebar"] [data-testid="stButton"] button:hover {{ border-color: #A9CDF7; }}
        section[data-testid="stSidebar"] [data-testid="stButton"] button > div,
        section[data-testid="stSidebar"] [data-testid="stButton"] button span,
        section[data-testid="stSidebar"] [data-testid="stButton"] button [data-testid="stMarkdownContainer"] {{
            width: 100% !important; justify-content: flex-start !important; text-align: left !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stButton"] button p {{
            text-align: left !important; white-space: normal !important; margin: 0 !important;
            font-size: 0.82rem !important; line-height: 1.45 !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stButton"] button p strong {{ font-size: 0.92rem; }}
        section[data-testid="stSidebar"] [data-testid="stButton"] button[data-testid="stBaseButton-primary"] {{
            background: #E4EFFC !important; border: 1px solid #E4EFFC !important;
            border-left: 6px solid #5AA2F5 !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stButton"] button[data-testid="stBaseButton-primary"] * {{
            color: #0B1F3A !important; background: transparent !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stExpander"] details {{
            border: none !important; background: transparent !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stExpander"] summary {{
            padding: 0.35rem 0 !important; background: transparent !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stExpander"] details > *,
        section[data-testid="stSidebar"] [data-testid="stExpander"] summary {{ border: none !important; }}
        section[data-testid="stSidebar"] [data-testid="stExpander"] summary p {{
            font-size: 1.05rem !important; font-weight: 700 !important; color: #FFFFFF !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stExpanderDetails"] {{ padding: 0 0 0.6rem 0 !important; }}
        section[data-testid="stSidebar"] .st-key-investigate_customer_btn button {{
            background: #5AA2F5 !important; border: 1px solid #5AA2F5 !important; justify-content: center !important;
        }}
        section[data-testid="stSidebar"] .st-key-investigate_customer_btn button p {{
            color: #06172E !important; font-weight: 700; font-size: 0.95rem !important; text-align: center !important;
        }}
        [data-testid="stLayoutWrapper"]:has(> .st-key-app_header) {{
            position: sticky; top: 0; z-index: 1000; background: #14325C;
            padding: 1.3rem 0 0.9rem 0;
            box-shadow: 0 0 0 100vmax #14325C, 0 -40px 0 100vmax #14325C;
            clip-path: inset(-40px -100vmax 0 -100vmax);
        }}
        .st-key-app_header h1, .st-key-app_header h1 * {{ color: #FFFFFF !important; }}
        .st-key-app_header [data-testid="stButtonGroup"] button {{
            background: transparent !important; border-color: #4C6C99 !important;
        }}
        .st-key-app_header [data-testid="stButtonGroup"] button * {{ color: #E4EFFC !important; }}
        .st-key-app_header [data-testid="stButtonGroup"] button:hover {{ background: #2A4A78 !important; }}
        .st-key-app_header [data-testid="stButtonGroup"] button[aria-checked="true"] {{ background: #E4EFFC !important; }}
        .st-key-app_header [data-testid="stButtonGroup"] button[aria-checked="true"] * {{ color: #0B1F3A !important; }}
        .st-key-app_header {{ gap: 0.45rem !important; }}
        .st-key-app_header h1 {{ font-size: 2.5rem !important; letter-spacing: -0.01em; padding: 0 !important; line-height: 1.2; }}
        .st-key-app_header [data-testid="stMarkdownContainer"] {{ margin-bottom: 0 !important; }}
        .app-line {{ color: #CFDDEF; margin: 0 !important; font-size: 0.95rem; }}
        .card, .metric-card, .file-card, .version-card, .finding-card, .run-head, .step-card, .quote-box,
        .st-key-approve_card, .st-key-reject_card, .st-key-exist_card {{
            box-shadow: 0 1px 2px rgba(11, 31, 58, 0.08), 0 6px 18px rgba(11, 31, 58, 0.07);
        }}
        .card, .metric-card, .file-card, .version-card, .finding-card {{
            background: #FFFFFF; border: 1px solid #E4E9F1; border-radius: 12px;
            padding: 0.9rem 1rem; margin-bottom: 0.7rem; height: 100%;
        }}
        .run-head {{
            background: #FFFFFF; border: 1px solid #E4E9F1; border-radius: 12px;
            padding: 0.55rem 0.9rem; margin-bottom: 0.55rem;
            display: flex; justify-content: space-between; align-items: center; gap: 0.8rem;
        }}
        .run-head h2 {{ margin: 0; padding: 0; font-size: 1.35rem; line-height: 1.25; }}
        .run-head p {{ margin: 0.15rem 0 0 0; color: #3D4A45; }}
        .state-pill {{
            border-radius: 999px; padding: 0.18rem 0.65rem; font-size: 0.8rem;
            white-space: nowrap; font-weight: 600;
        }}
        .state-pill.answer {{ background: #FFF4D6; color: #6B4E00; }}
        .state-pill.approval {{ background: #FDE8D0; color: #8A3B00; }}
        .state-pill.done {{ background: #DDF3E8; color: #0F6E56; }}
        .state-pill.working {{ background: #E4EFFC; color: #0B1F3A; }}
        .state-pill.reject {{ background: #F8D7DA; color: #B42318; }}
        .step-card {{
            background: #FFFFFF; border: 1px solid #D5DDD9; border-radius: 12px;
            padding: 0.7rem 1rem 0.4rem 1rem; margin: 0.4rem 0 0.8rem 0;
        }}
        .step-card ol {{ margin: 0.2rem 0 0.5rem 1.2rem; padding: 0; }}
        .st-key-approve_card, .st-key-reject_card, .st-key-exist_card {{
            background: #FFFFFF; border: 1px solid #C5D0CB !important; border-radius: 12px;
        }}
        .st-key-approve_card h4, .st-key-reject_card h4 {{ margin: 0; padding: 0; }}
        .st-key-approve_card {{ border-top: 4px solid #1D5FBF !important; }}
        .st-key-reject_card {{ border-top: 4px solid #B42318 !important; }}
        .quote-head {{ margin: 0.7rem 0 0.25rem 0; font-weight: 700; }}
        .demo-note {{ color: #5C6B66; font-size: 0.85rem; margin-top: 1.2rem; }}
        .quote-box {{
            background: #FFFFFF; border-left: 5px solid {ACCENT}; border-radius: 12px;
            padding: 0.8rem 1rem; margin: 0.6rem 0 1rem 0;
        }}
        .verdict {{
            border-radius: 12px; padding: 1.1rem 1.2rem; margin: 0.6rem 0; color: #1B2421;
            border: 1px solid #D5DDD9;
        }}
        .verdict.covered {{ background: #DDF3E8; }}
        .verdict.newwork {{ background: #FDE8D0; }}
        .verdict.defect {{ background: #D9E8FB; }}
        .verdict.neutral {{ background: #E6E8E7; }}
        .warn-box {{
            background: #FFF4D6; border: 1px solid #E0C36A; border-radius: 12px;
            padding: 0.8rem 1rem; margin: 0.5rem 0; color: #1B2421;
        }}
        .memory-box {{
            background: #FBE7C6; border: 1px solid #D9A441; border-radius: 12px;
            padding: 0.8rem 1rem; margin: 0.5rem 0; color: #1B2421;
        }}
        .metric-card {{ text-align: center; }}
        .metric-card.tall {{ min-height: 9.2rem; }}
        .finding {{ color: #1D5FBF; font-weight: 700; margin-bottom: 0.3rem !important; }}
        .finding-card p {{ margin: 0; }}
        .metric-card .d {{ color: #5C6B66; font-size: 0.9rem; }}
        .metric-card .n {{ font-size: 1.6rem; font-weight: 700; color: {ACCENT}; }}
        .file-card {{ min-height: 180px; }}
        .code-quote {{
            font-family: Consolas, "Courier New", monospace; font-size: 0.85rem;
            background: #EDF1EF; border: 1px solid #DCE4E0; padding: 0.5rem 0.6rem; border-radius: 8px;
            white-space: pre-wrap; overflow-wrap: anywhere; color: #1B2421; margin: 0.5rem 0;
        }}
        .code-line {{ color: #5C6B66; }}
        .file-name {{ font-weight: 700; overflow-wrap: anywhere; }}
        .file-card p {{ margin: 0.4rem 0; }}
        .guide-box {{
            background: #EAF2FB; border: 1px solid #A9C6E8; border-left: 6px solid #185FA5;
            border-radius: 12px; padding: 0.9rem 1.1rem; margin: 0.2rem 0 0.6rem 0; color: #0C2A47;
        }}
        .guide-box p {{ margin: 0.25rem 0 0 0; }}
        .guide-box .guide-title {{ font-size: 1.1rem; font-weight: 700; color: #0C447C; margin: 0; }}
        .guide-box .next {{ margin-top: 0.6rem; }}
        .guide-box a {{ color: #0C447C; font-weight: 700; }}
        .read-line {{ color: #1B2421; margin: 0.2rem 0 0.8rem 0; }}
        .so-what {{
            background: #EAF2FB; border-left: 5px solid #185FA5; border-radius: 10px;
            padding: 0.65rem 0.9rem; margin: 0.2rem 0 0.8rem 0; color: #0C2A47;
        }}
        .use-list {{ margin: 0.2rem 0 0.2rem 1.1rem; padding: 0; }}
        .use-list li {{ margin: 0.45rem 0; }}
        .section-help {{ color: #5C6B66; margin: 0 0 0.7rem 0; }}
        .clause-decided {{ background: #DDF3E8; font-weight: 700; }}
        .area-label {{
            display: inline-block; background: #E6EFFB; color: #1D5FBF;
            border-radius: 999px; padding: 0.1rem 0.55rem; font-size: 0.8rem;
        }}
        .step-row {{ display: flex; gap: 0.4rem; flex-wrap: wrap; margin: 0.6rem 0 1rem 0; }}
        .step {{
            background: #FFFFFF; border: 1px solid #D5DDD9; border-radius: 12px;
            padding: 0.4rem 0.7rem; color: #1B2421;
        }}
        .step.done {{ background: #DDF3E8; }}
        .step.current {{ background: #1D5FBF; color: #FFFFFF; }}
        .trail-fail {{
            background: #FFF4D6; border-left: 4px solid #D9A441; padding: 0.35rem 0.6rem;
            border-radius: 8px; margin: 0.2rem 0;
        }}
        .result-table {{
            width: 100%; border-collapse: collapse; background: #FFFFFF;
            border: 1px solid #D5DDD9; border-radius: 12px; overflow: hidden; margin-bottom: 1rem;
        }}
        .result-table th {{
            background: #0B1F3A; color: #FFFFFF; text-align: left; padding: 0.55rem 0.6rem;
        }}
        .result-table th small {{ color: #D3DFEE; font-weight: 400; }}
        .result-table td {{ padding: 0.45rem 0.6rem; border-top: 1px solid #E3EAE7; color: #1B2421; }}
        .requests-table td {{ vertical-align: top; }}
        .requests-table td:first-child {{ white-space: nowrap; font-weight: 600; }}
        .requests-table td:last-child, .requests-table th:last-child {{ width: 11.5rem; }}
        .status-chip {{ display: inline-block; padding: 0.15rem 0.6rem; border-radius: 999px; font-size: 0.85rem; white-space: nowrap; }}
        .status-open {{ background: #FFF1D6; color: #7A4B00; }}
        .status-done {{ background: #DDF3E8; color: #14532D; }}
        .status-new {{ background: #E9EEF5; color: #33465F; }}
        .result-table td.best {{ background: #DDF3E8; font-weight: 700; }}
        [data-testid="stMainBlockContainer"]:has(div.st-key-how_page) {{ max-width: 100%; }}
        div.st-key-how_page {{ max-width: 1250px; margin: 0 auto; align-items: center; text-align: center; }}
        div.st-key-how_page p {{ text-align: center !important; }}
        div.st-key-how_page div.st-key-start_investigate_btn {{ display: flex; justify-content: center; }}
        .svg-wrap {{ width: 100%; margin-bottom: 1rem; }}
        textarea:disabled {{ color: #1B2421 !important; -webkit-text-fill-color: #1B2421 !important; opacity: 1 !important; }}
        .svg-wrap svg {{ width: 100%; height: auto; }}
        .svg-wrap svg rect[height="92"] {{ filter: drop-shadow(0 2px 4px rgba(11, 31, 58, 0.14)); }}
        div[data-testid="stButton"] button {{ border-radius: 12px; }}
        .approve-main button, .green-main button {{ background: {ACCENT} !important; color: white !important; }}
        div.st-key-approve_decision button,
        div.st-key-investigate_btn button {{
            background: {ACCENT} !important; color: #FFFFFF !important;
            border: 1px solid {ACCENT} !important;
        }}
        div.st-key-start_investigate_btn button {{
            background: #FFFFFF !important; color: {ACCENT} !important; border: 1.5px solid {ACCENT} !important;
        }}
        div.st-key-start_investigate_btn button:hover {{ background: #E4EFFC !important; }}
        div.st-key-reject_decision button {{
            background: #FFFFFF !important; color: #B42318 !important;
            border: 2px solid #B42318 !important;
        }}
        div[data-testid="stButton"] button:disabled {{
            color: #3D4A45 !important; background: #E6E8E7 !important; border: 1px solid #C5D0CB !important;
        }}
        div[data-testid="stSegmentedControl"] button,
        div[data-testid="stButtonGroup"] button {{
            font-size: 1.15rem !important; padding: 0.65rem 1.2rem !important;
        }}
        div[data-testid="stSegmentedControl"] button[aria-checked="true"],
        div[data-testid="stSegmentedControl"] button[aria-pressed="true"],
        div[data-testid="stSegmentedControl"] button[kind="primary"],
        div[data-testid="stButtonGroup"] button[aria-checked="true"],
        div[data-testid="stButtonGroup"] button[aria-pressed="true"],
        div[data-testid="stButtonGroup"] button[kind="primary"],
        div.st-key-page button[aria-checked="true"],
        div.st-key-page button[aria-pressed="true"] {{
            background: #1D5FBF !important; color: #FFFFFF !important;
        }}
        div[data-testid="stSegmentedControl"] button[aria-checked="true"] *,
        div[data-testid="stSegmentedControl"] button[aria-pressed="true"] *,
        div[data-testid="stButtonGroup"] button[aria-checked="true"] *,
        div[data-testid="stButtonGroup"] button[aria-pressed="true"] *,
        div.st-key-page button[aria-checked="true"] *,
        div.st-key-page button[aria-pressed="true"] * {{
            color: #FFFFFF !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_data(show_spinner=False)
def _cached_runs(stamp: tuple[str, int, int, str, int]) -> list[dict[str, Any]]:
    return list_saved_runs()


@st.cache_data(show_spinner=False)
def _cached_requests() -> list[dict[str, str]]:
    return load_sample_requests()


@st.cache_data(show_spinner=False)
def _cached_results() -> dict[str, Any]:
    return load_results_summary()


@st.cache_data(show_spinner=False)
def _cached_contract() -> str:
    return contract_text()


def _saved_runs() -> list[dict[str, Any]]:
    return _cached_runs(cache_stamp())


def _refresh_lists() -> None:
    _cached_runs.clear()


def _demo_enabled() -> bool:
    value = st.query_params.get("demo")
    if isinstance(value, list):
        value = value[0] if value else ""
    return str(value or "") == "1"


def _model():
    from investigator.config import get_model

    return get_model()


def _issue_fn():
    if os.environ.get("CII_FAKE_ISSUE") != "1":
        return None

    def fake_issue(title: str, body: str, run_id: str) -> dict[str, str]:
        return {
            "status": "created",
            "url": "https://example.test/issues/demo",
            "detail": "Check copy: no real GitHub issue was created.",
        }

    return fake_issue


def _show_error(exc: BaseException | str) -> None:
    st.error(friendly_error(exc) if not isinstance(exc, str) else redact(exc))


def _queue_page(name: str) -> None:
    st.session_state["wanted_page"] = name


def _apply_wanted_page() -> None:
    wanted = st.session_state.pop("wanted_page", None)
    if wanted in PAGES:
        st.session_state["page"] = wanted


def _open_run(thread_id: str) -> None:
    st.session_state["open_thread"] = thread_id
    st.session_state["action_lock"] = False
    _queue_page("Investigate")
    st.session_state["show_form"] = False


def _new_request() -> None:
    st.session_state["open_thread"] = None
    _queue_page("Investigate")
    st.session_state["show_form"] = True
    st.session_state["pending_start"] = None


def _run_button_label(row: dict[str, Any], with_state: bool = False) -> str:
    title = str(row.get("title") or short_title(str(row.get("request") or ""), str(row.get("request_id") or "")))
    second = f"{row.get('request_id') or ''} · {card_when(str(row.get('when') or ''))}"
    if with_state and row.get("status_label"):
        second = f"{second} · {row.get('status_label')}"
    lines = [f"**{title}**", str(row.get("summary") or ""), second]
    return "  \n".join(line for line in lines if line)


def _left_panel() -> None:
    page = str(st.session_state.get("page") or "How it works")
    open_thread = st.session_state.get("open_thread") if page == "Investigate" else None
    rows = _saved_runs()
    st.sidebar.button(
        "Investigate a customer request",
        key="investigate_customer_btn",
        on_click=_new_request,
    )
    st.sidebar.caption("Start here when a customer sends something new.")

    job = running_job()
    if job:
        with st.sidebar.expander("Working now (1)", expanded=True):
            st.caption("The agent is investigating this request. You can visit other pages.")
            _working_card(job.thread_id)
    answers = visible_answer_runs(rows)
    if answers:
        _run_group(
            "Needs your answer", "The agent has a question before it can continue.", answers, "answer", open_thread, True
        )
    _run_group(
        "Needs your decision",
        "The agent has investigated these requests. Open each one, read the result, then approve or reject it.",
        visible_decision_runs(rows),
        "wait",
        open_thread,
        True,
        "Nothing needs a decision.",
    )
    stopped = stopped_runs(rows)
    if stopped:
        _run_group(
            "Stopped", "These investigations did not finish. Open one to start it again.", stopped, "stop", open_thread, True
        )
    _run_group(
        "Completed requests",
        "Approved, rejected or answered. Kept for reference.",
        visible_past_runs(rows),
        "past",
        open_thread,
        False,
        "No finished requests yet.",
        with_state=True,
    )
    older = older_runs(rows)
    if older:
        _run_group(
            "Older runs",
            "Earlier investigations of the same requests.",
            older,
            "old",
            open_thread,
            False,
            with_state=True,
        )


def _run_group(
    title: str,
    help_text: str,
    rows: list[dict[str, Any]],
    prefix: str,
    open_thread: Any,
    start_open: bool,
    empty_text: str = "",
    with_state: bool = False,
) -> None:
    """One foldable group. Work to do starts open. A group that holds the open run opens by itself."""
    holds_open_run = bool(open_thread) and any(str(row.get("thread_id")) == str(open_thread) for row in rows)
    with st.sidebar.expander(f"{title} ({len(rows)})", expanded=start_open or holds_open_run):
        st.caption(help_text)
        if not rows and empty_text:
            st.caption(empty_text)
        for row in rows:
            selected = bool(open_thread) and str(row.get("thread_id")) == str(open_thread)
            st.button(
                _run_button_label(row, with_state=with_state),
                key=f"card-{prefix}-{row['thread_id']}",
                type="primary" if selected else "secondary",
                on_click=_open_run,
                args=(str(row["thread_id"]),),
            )


def _header() -> str:
    with st.container(key="app_header"):
        st.title("Scope*IQ*", anchor=False)
        st.markdown(
            '<p class="app-line"><strong>The agentic change impact investigator.</strong> See what a customer request would change, whether the contract covers it, '
            "and approve the draft.</p>",
            unsafe_allow_html=True,
        )
        page = st.segmented_control(
            "Page",
            PAGES,
            key="page",
            label_visibility="collapsed",
        )
        if _demo_enabled():
            st.toggle("Demo: simulate a search failure", value=False, key="simulate_failure")
            st.caption("For demonstrations only. The first two code searches fail on purpose, so you can see the agent recover.")
    return str(page or "How it works")


def _live_start() -> None:
    pending = st.session_state.pop("pending_start", None)
    if not pending:
        return
    try:
        job = start_in_background(
            pending["request_id"],
            pending["request"],
            pending["snapshot"],
            _model(),
            simulate_failure=bool(pending.get("simulate")),
            issue_fn=_issue_fn(),
        )
    except Exception as exc:
        st.session_state["start_error"] = friendly_error(exc)
        return
    _watch(job)
    st.rerun()


def _watch(job: Any) -> None:
    """Remember the investigation that this browser started, and open its page."""
    st.session_state["watched_job"] = job.thread_id
    st.session_state["open_thread"] = job.thread_id
    st.session_state["action_lock"] = False
    st.session_state["show_form"] = False
    _refresh_lists()


def _finish_watched_job() -> None:
    """Runs on every page: tell the user once when the investigation is over."""
    job = job_for(st.session_state.get("watched_job"))
    if job is None or job.status == "running":
        return
    st.session_state["watched_job"] = None
    _refresh_lists()
    if job.status == "failed":
        st.toast(f"The investigation stopped: {job.title}", icon="⚠️", duration="infinite")
        return
    st.session_state["last_live"] = job.result
    on_its_page = (
        st.session_state.get("page") == "Investigate" and st.session_state.get("open_thread") == job.thread_id
    )
    if not on_its_page:
        st.toast(f"The result is ready: {job.title.rstrip('.')}. Open it in the left panel.", icon="✅", duration="infinite")


def _working_text(job: Any) -> str:
    seconds = int(time.time() - job.started)
    clock = f"{seconds // 60} min {seconds % 60} s" if seconds >= 60 else f"{seconds} s"
    noun = "step" if len(job.steps) == 1 else "steps"
    return f"Working for {clock} · {len(job.steps)} {noun}"


@st.fragment(run_every=2)
def _working_card(thread_id: str) -> None:
    job = job_for(thread_id)
    if job is None or job.status != "running":
        st.rerun()
    page_open = st.session_state.get("page") == "Investigate" and st.session_state.get("open_thread") == thread_id
    if st.button(
        f"**{job.title}**  \n{job.request_id} · {_working_text(job)}",
        key=f"card-job-{thread_id}",
        type="primary" if page_open else "secondary",
    ):
        _open_run(thread_id)
        st.rerun()


@st.fragment(run_every=1.5)
def _live_steps(thread_id: str) -> None:
    job = job_for(thread_id)
    if job is None or job.status != "running":
        st.rerun()
    st.caption(_working_text(job))
    st.markdown(_trail_html(list(job.steps)) if job.steps else "<p>Reading the request…</p>", unsafe_allow_html=True)


def _show_working(job: Any) -> None:
    _show_header_block(
        {
            "title": job.title,
            "request": job.request,
            "request_id": job.request_id,
            "status_label": "Working",
            "when": "",
        }
    )
    st.markdown(
        '<div class="guide-box"><p class="guide-title">What you need to do here</p>'
        "<p>Nothing right now. The agent usually needs 1 to 2 minutes, and the result opens here by itself.</p>"
        "<p>You can visit other pages while it works. Just keep the app running.</p></div>",
        unsafe_allow_html=True,
    )
    _section("What the agent is doing", "Every search and every file it opens, as it happens.")
    _live_steps(job.thread_id)


def _start_again_box(row: dict[str, Any]) -> None:
    job = job_for(str(row.get("thread_id")))
    if job is not None and job.error:
        _show_error(job.error)
    busy = running_job() is not None
    if busy:
        st.caption(ONE_AT_A_TIME)
    if st.button("Start again", type="primary", disabled=busy, key="start_again"):
        st.session_state["pending_start"] = {
            "request_id": row.get("request_id"),
            "request": row.get("request"),
            "snapshot": Path(str((row.get("state") or {}).get("project_dir") or "")).name,
            "simulate": False,
        }
        st.rerun()


def _trail_html(steps: list[dict[str, str]]) -> str:
    icons = {
        "search": "🔎",
        "file": "📄",
        "reviewer": "🧐",
        "memory": "🗂️",
        "failure": "⚠️",
        "retry": "↻",
        "step": "•",
    }
    parts = []
    for i, step in enumerate(steps, start=1):
        kind = step.get("kind") or "step"
        text = escape_html(step.get("text") or "")
        klass = "trail-fail" if kind in {"failure", "retry"} else ""
        icon = "" if kind == "step" else f"{icons.get(kind, '')} "
        parts.append(f'<div class="{klass}">{i}. {icon}{text}</div>')
    return "".join(parts) or "<p>No steps recorded yet.</p>"


def _state_pill_class(status: str) -> str:
    if status == "Waiting for your answer":
        return "answer"
    if status == "Waiting for approval":
        return "approval"
    if status in {"Rejected", "Stopped"}:
        return "reject"
    if status == "Working":
        return "working"
    return "done"


def _show_header_block(row: dict[str, Any]) -> None:
    title = escape_html(row.get("title") or short_title(str(row.get("request") or ""), str(row.get("request_id") or "")))
    meta = escape_html(" · ".join(x for x in (str(row.get("request_id") or ""), card_when(str(row.get("when") or ""))) if x))
    status = str(row.get("status_label") or "")
    request = escape_html(row.get("request") or "")
    st.markdown(
        '<div class="run-head"><div>'
        f"<h2>{title}</h2><p>{meta}</p></div>"
        f'<span class="state-pill {_state_pill_class(status)}">{escape_html(status)}</span></div>',
        unsafe_allow_html=True,
    )
    st.markdown(f'<div class="quote-box">{request}</div>', unsafe_allow_html=True)


def _show_progress(row: dict[str, Any]) -> None:
    bits = []
    for name, state in progress_steps(row):
        mark = "✓ " if state == "done" else ""
        bits.append(f'<div class="step {state}">{mark}{escape_html(name)}</div>')
    st.markdown('<div class="step-row">' + "".join(bits) + "</div>", unsafe_allow_html=True)


def _verdict_class(words: str) -> str:
    return {"Covered": "covered", "New work": "newwork", "Defect": "defect"}.get(words, "neutral")


def _show_result(row: dict[str, Any]) -> None:
    state = row.get("state") or {}
    pause = row.get("pause") if isinstance(row.get("pause"), dict) else {}
    scope = state.get("scope") or pause.get("scope") or {}
    if state.get("answer"):
        words = "Question answered"
        reason = str(state.get("answer") or "")
    elif pause.get("kind") == "clarify":
        words = "Needs an answer"
        reason = str(pause.get("question") or state.get("clarify_question") or "")
    else:
        words = verdict_words(str(scope.get("verdict") or ""))
        reason = str(scope.get("reason") or state.get("summary") or "")
    st.markdown(
        f'<div class="verdict {_verdict_class(words)}"><h3>{escape_html(words)}</h3><p>{escape_html(reason)}</p></div>',
        unsafe_allow_html=True,
    )
    if str(scope.get("close_call") or state.get("close_call") or "") == "true":
        st.markdown(
            '<div class="warn-box"><strong>Close call.</strong> This sits on the small-change limit. Confirm the file list before treating it as covered.</div>',
            unsafe_allow_html=True,
        )
    parts = list(scope.get("parts") or [])
    if len(parts) > 1:
        words_for = {"included": "Covered", "allowance": "Covered as a small change", "defect": "Defect", "new_work": "New work"}
        lines = "".join(
            f"<li>{escape_html(part.get('part'))}: <strong>{escape_html(words_for.get(str(part.get('result')), ''))}</strong>"
            + (f" (see {escape_html(part.get('clause'))})" if part.get("clause") else "")
            + "</li>"
            for part in parts
        )
        note = " If one part is new work, the whole request needs the customer's approval." if words == "New work" else ""
        st.markdown(
            f'<div class="card"><strong>This request has {len(parts)} parts.</strong>{note}<ol class="use-list">{lines}</ol></div>',
            unsafe_allow_html=True,
        )
    point = point_to_confirm(scope)
    if point:
        likely = (
            f"<p>The agent expects <strong>{escape_html(point['likely'])}</strong>. {escape_html(point['why'])}</p>"
            if point["likely"]
            else f"<p>{escape_html(point['why'])}</p>"
        )
        st.markdown(
            '<div class="guide-box"><p class="guide-title">One point for you to confirm</p>'
            f"<p>{escape_html(point['question'])}</p>"
            f'<ul class="use-list"><li><strong>Yes:</strong> {escape_html(point["yes"])}</li>'
            f'<li><strong>No:</strong> {escape_html(point["no"])}</li></ul>{likely}</div>',
            unsafe_allow_html=True,
        )
    elif (scope.get("double_check") or {}).get("status") == "agreed":
        st.markdown(
            '<p class="read-line">✓ Double-checked: two separate contract checks came to this answer.</p>',
            unsafe_allow_html=True,
        )
    hits = similar_past_decisions(str(row.get("request") or ""), row)
    if hits:
        hit = hits[0]
        action = decision_action_words(str(hit.get("human") or ""))
        when = format_decision_stamp(str(hit.get("created") or ""))
        earlier = str(hit.get("request") or "").strip()
        current = str(row.get("request") or "").strip()
        request_html = ""
        if earlier and earlier != current:
            request_html = f"<p>{escape_html(earlier)}</p>"
        st.markdown(
            '<div class="memory-box"><strong>You decided on a similar request before</strong>'
            f"{request_html}"
            f"<p>{escape_html(action)} on {escape_html(when)}</p>"
            f'<p>Reason: {escape_html(hit.get("reason"))}</p>'
            "<p><em>Found by the app, not by the AI</em></p></div>",
            unsafe_allow_html=True,
        )


def _show_numbers(row: dict[str, Any]) -> None:
    state = row.get("state") or {}
    impacts = list(state.get("impacts") or [])
    cols = st.columns(4)
    values = [
        (must_change_count(impacts), "Files that must change"),
        (f"{application_count(impacts)} / 2", "Application files against the limit"),
        (row.get("tool_calls") or 0, "Checks made"),
        (f"{round(float(row['seconds']))} s" if row.get("seconds") is not None else "—", "Time"),
    ]
    for col, (number, label) in zip(cols, values):
        col.markdown(
            f'<div class="metric-card"><div class="n">{escape_html(number)}</div><div>{escape_html(label)}</div></div>',
            unsafe_allow_html=True,
        )
    tokens = int(row.get("input_tokens") or 0) + int(row.get("output_tokens") or 0)
    st.caption(f"Tokens: {format_int(tokens)}")


def _show_clauses(state: dict[str, Any], pause: dict[str, Any]) -> None:
    scope = state.get("scope") or pause.get("scope") or {}
    clauses = list(scope.get("clauses") or [])
    decided = deciding_clause(scope, state)
    if clauses:
        rows = []
        for number, text in clause_texts(clauses):
            mark = " clause-decided" if decided and number == decided else ""
            note = " · decided the answer" if decided and number == decided else ""
            rows.append(
                f"<tr><td class='{mark.strip()}'>{escape_html(number)}{escape_html(note)}</td>"
                f"<td class='{mark.strip()}'>{escape_html(text)}</td></tr>"
            )
        st.markdown(
            "<table class='result-table'><thead><tr><th>Clause</th><th>Full text</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>",
            unsafe_allow_html=True,
        )
    broken = list(scope.get("broken_assumptions") or [])
    if broken:
        st.write("**Broken assumptions**")
        for number, text in assumption_texts(broken):
            st.write(f"- {text}")


def _quote_html(quote: Any) -> str:
    """Escape a code quote and keep its line breaks. A real empty line would end the HTML block early."""
    return escape_html(str(quote or "").replace("\r\n", "\n")).replace("\n", "&#10;")


def _file_card(item: dict[str, Any], project_dir: str) -> str:
    found = quote_found(project_dir, str(item.get("file") or ""), str(item.get("quote") or ""))
    found_text = "Quote found in the file" if found else "Quote not found in the file"
    icon = "✅" if found else "⚠️"
    return (
        '<div class="file-card">'
        f"<span class='file-name'>{escape_html(item.get('file'))}</span> "
        f"<span class='area-label'>{escape_html(item.get('area') or 'Other')}</span>"
        f"<p>{escape_html(item.get('reason'))}</p>"
        f"<div class='code-quote'><span class='code-line'>Line {escape_html(item.get('line'))}:</span> "
        f"{_quote_html(item.get('quote'))}</div>"
        f"<p>{icon} {escape_html(found_text)}</p></div>"
    )


def _section(title: str, help_text: str) -> None:
    st.markdown(f"### {title}")
    st.markdown(f'<p class="section-help">{escape_html(help_text)}</p>', unsafe_allow_html=True)


def _show_files(state: dict[str, Any]) -> None:
    impacts = list(state.get("impacts") or [])
    must = [item for item in impacts if str(item.get("change_needed") or "must_change") == "must_change"]
    check = [item for item in impacts if str(item.get("change_needed") or "") == "check_only"]
    project_dir = str(state.get("project_dir") or "")
    if not must:
        st.caption("No files marked as must change.")
    cols = st.columns(2)
    for i, item in enumerate(must):
        cols[i % 2].markdown(_file_card(item, project_dir), unsafe_allow_html=True)
    with st.expander(f"Check only ({len(check)})", expanded=False):
        st.write("Related files the agent looked at. They probably need no change.")
        if not check:
            st.caption("None.")
        check_cols = st.columns(2)
        for i, item in enumerate(check):
            check_cols[i % 2].markdown(_file_card(item, project_dir), unsafe_allow_html=True)


def _show_questions(row: dict[str, Any]) -> None:
    state = row.get("state") or {}
    questions, _reminders = split_open_questions(list(state.get("not_verified") or []))
    if not questions:
        st.write("Nothing open.")
    for line in questions:
        st.write(f"- {line}")
    with st.expander("Message for a developer", expanded=False):
        st.code(developer_message(row), language=None)


def _guidance_box(row: dict[str, Any]) -> None:
    need = need_to_do_text(row)
    if not need:
        return
    extra = finished_detail(row)
    next_step, why = ("", "")
    if str(row.get("status_label") or "") == "Waiting for approval":
        next_step, why = suggested_next_step(row)
    bits = [
        '<div class="guide-box"><p class="guide-title">What you need to do here</p>',
        f"<p>{escape_html(need)}</p>",
    ]
    if extra.startswith("https://"):
        bits.append(f'<p class="next"><a href="{escape_html(extra)}" target="_blank">Open the GitHub issue</a></p>')
    elif extra and str(row.get("status_label") or "") != "Answered":
        label = "Your reason: " if str(row.get("status_label") or "") == "Rejected" else ""
        bits.append(f'<p class="next">{label}{escape_html(extra)}</p>')
    if next_step:
        bits.append(f'<p class="next"><strong>Suggested next step:</strong> {escape_html(next_step)}</p>')
        if why:
            bits.append(f"<p>{escape_html(why)}</p>")
    bits.append("</div>")
    st.markdown("".join(bits), unsafe_allow_html=True)


def _clarify_box(row: dict[str, Any]) -> None:
    pause = row.get("pause") or {}
    question = str(pause.get("question") or "Please clarify the request.")
    st.markdown("### The agent's question")
    st.markdown(f'<div class="quote-box"><strong>{escape_html(question)}</strong></div>', unsafe_allow_html=True)
    st.write("Your answer is added to the request. The agent then investigates the code.")
    answer = st.text_area("Your answer", key=f"answer-box-{row['thread_id']}")
    if st.button("Send answer", type="primary", key=f"send-answer-{row['thread_id']}"):
        if not str(answer or "").strip():
            st.error("Please type an answer first.")
            return
        try:
            job = answer_in_background(row, str(answer).strip(), _model(), issue_fn=_issue_fn())
        except Exception as exc:
            _show_error(exc)
            return
        _watch(job)
        st.rerun()


def _approval_box(row: dict[str, Any]) -> None:
    pause = row.get("pause") or {}
    draft = pause.get("draft") or (row.get("state") or {}).get("draft") or {}
    if pause.get("pause_reason"):
        st.warning(str(pause.get("pause_reason")))
    body_text = str(draft.get("body") or "")
    body = st.text_area(
        "Draft change request",
        value=body_text,
        height="content",
        key=f"draft-{row['thread_id']}",
    )
    locked = bool(st.session_state.get("action_lock"))
    changed = str(body or "") != body_text
    approve_label = (
        "Approve with my edits and create GitHub issue" if changed else "Approve and create GitHub issue"
    )
    col_a, col_r = st.columns(2)
    with col_a:
        with st.container(border=True, key="approve_card", height="stretch"):
            st.markdown("#### Approve")
            st.write("You agree with the answer and the file list. This creates a real GitHub issue.")
            approve = st.button(approve_label, disabled=locked, type="primary", key="approve_decision")
    with col_r:
        with st.container(border=True, key="reject_card", height="stretch"):
            st.markdown("#### Reject")
            st.write(
                "The answer or the file list is wrong, or you need more facts. Nothing is created. "
                "Your reason is saved and shown when a similar request comes in."
            )
            reason = st.text_input("Reason if you reject", key=f"reason-{row['thread_id']}")
            reject = st.button("Reject", disabled=locked, key="reject_decision")
    if not (approve or reject):
        return
    if reject and not str(reason or "").strip():
        st.error("Please give a reason before rejecting.")
        return
    st.session_state["action_lock"] = True
    try:
        if approve:
            action = "edit" if changed else "approve"
            payload = {"action": action, "reason": "", "text": body}
        else:
            payload = {"action": "reject", "reason": str(reason).strip(), "text": body}
        result = resume_run(str(row["thread_id"]), payload, _model(), issue_fn=_issue_fn())
        st.session_state["last_live"] = result
        _refresh_lists()
        st.rerun()
    except Exception as exc:
        st.session_state["action_lock"] = False
        _show_error(exc)


def _after_decision(state: dict[str, Any]) -> None:
    issue = state.get("issue") or {}
    decision = state.get("decision") or {}
    if str(decision.get("action") or "") in {"approve", "edit"}:
        st.markdown("**You approved this request" + (" with your edits.**" if decision.get("action") == "edit" else ".**"))
    if issue.get("url"):
        url = str(issue.get("url"))
        if url.startswith("http"):
            st.markdown(f"[Open the GitHub issue]({url})")
        else:
            st.write("Open the GitHub issue")
            st.write(url)
        if issue.get("detail"):
            st.caption(str(issue.get("detail")))
    elif decision.get("action") == "reject":
        st.write(f"Rejected. Reason: {decision.get('reason') or ''}")


def _show_trail(row: dict[str, Any], live: bool) -> None:
    steps: list[dict[str, str]] = []
    live_data = st.session_state.get("last_live") or {}
    if live_data.get("thread_id") == row.get("thread_id") and live_data.get("live_steps"):
        steps = list(live_data.get("live_steps") or [])
    saved = saved_trail_steps(row.get("state") or {})
    if len(saved) > len(steps):
        # After an answer or a decision the live part holds only the last steps.
        steps = saved
    label = f"How the agent got here ({len(steps)} steps)"
    _questions, reminders = split_open_questions(list((row.get("state") or {}).get("not_verified") or []))
    with st.expander(label, expanded=live):
        st.markdown(_trail_html(steps), unsafe_allow_html=True)
        if reminders:
            st.write("General areas the reviewer suggests checking. Not specific problems.")
            for line in reminders:
                st.write(f"- {line}")


def _snapshot_label(snapshot_id: str) -> str:
    samples = {row["id"]: row["request"] for row in _cached_requests()}
    title = short_title(samples.get(snapshot_id, ""), snapshot_id)
    return f"{title} ({snapshot_id})"


def _received_label(row: dict[str, str], runs: list[dict[str, Any]]) -> str:
    title = short_title(row["request"], row["id"])
    return f"{row['id']} · {title} · {received_request_state(row['id'], runs)}"


@st.fragment
def _requests_table(samples: list[dict[str, str]], runs: list[dict[str, Any]]) -> str:
    """All customer requests in one table: number, title with the full text, and status."""
    rows = []
    for row in samples:
        state = received_request_state(row["id"], runs)
        klass = "status-open" if state.startswith("needs") else "status-done" if state == "completed" else "status-new"
        rows.append(
            f"<tr><td>{escape_html(row['id'])}</td>"
            f"<td><strong>{escape_html(short_title(row['request'], row['id']))}</strong><br>{escape_html(row['request'])}</td>"
            f"<td><span class='status-chip {klass}'>{escape_html(state[:1].upper() + state[1:])}</span></td></tr>"
        )
    return (
        "<table class='result-table requests-table'><thead><tr><th>No.</th><th>Customer request</th><th>Status</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _request_form() -> None:
    samples = _cached_requests()
    snaps = [row["id"] for row in samples if row.get("id")]
    runs = _saved_runs()
    _cached_contract()
    st.markdown("## Investigate a customer request")
    st.write("Choose a request, check it, and let the agent find out what it would change and whether the contract covers it.")
    with st.expander(f"See all customer requests ({len(samples)})", expanded=False):
        st.caption("In a real team, these requests would come from a tool such as Jira. In this demo, they come from a file.")
        with st.container(height=440, border=False):
            st.markdown(_requests_table(samples, runs), unsafe_allow_html=True)
    st.markdown("### Step 1. Which customer request?")
    mode = st.radio(
        "Which customer request?",
        ["Choose from the requests received", "Add a new one"],
        key="request_mode",
        horizontal=True,
        label_visibility="collapsed",
    )
    request_id = ""
    request_text = ""
    snapshot = ""
    missing = ""
    existing = None
    if mode == "Choose from the requests received":
        labels = [_received_label(row, runs) for row in samples]
        choice = st.selectbox("Requests received", ["Choose a customer request"] + labels, key="example_choice")
        if choice != "Choose a customer request":
            row = samples[labels.index(choice)]
            request_id = row["id"]
            request_text = row["request"]
            snapshot = row["id"]
            st.markdown(
                f'<p class="quote-head">What the customer wrote ({escape_html(request_id)})</p>',
                unsafe_allow_html=True,
            )
            st.markdown(f'<div class="quote-box">{escape_html(request_text)}</div>', unsafe_allow_html=True)
            st.write("Code version: the one in use when this request came in (set automatically).")
            existing = newest_run_for_request(request_id, runs)
            if existing:
                with st.container(border=True, key="exist_card"):
                    st.write("This request already has a result. Open it, or start a new investigation below.")
                    # Not on_click: inside a fragment that would redraw only the form, not the page.
                    if st.button("Open the existing result", key="open_existing_result"):
                        _open_run(str(existing["thread_id"]))
                        st.rerun()
        else:
            missing = "Choose a customer request, or add a new one."
    else:
        st.write("Use this for a request that came in by phone, email or in a meeting.")
        request_text = st.text_area(
            "What did the customer ask for?",
            key="typed_request",
            placeholder="For example: Please limit a check's description to 10,000 characters.",
        ).strip()
        request_id = "typed"
        if not request_text:
            missing = "Write what the customer asked for, or choose a received request."
        st.write("The agent reads a saved copy of the code. Choose the version the customer uses.")
        options = snaps or []
        labels = [_snapshot_label(item) for item in options]
        if labels:
            picked = st.selectbox("Version of the product code to check", labels, key="typed_snapshot")
            snapshot = options[labels.index(picked)]
            request_id = f"typed-{snapshot}"
        else:
            missing = missing or "No code version is available."
        if request_text and not snapshot:
            missing = "Choose the version of the product code to check."

    st.markdown("### Step 2. Start the investigation")
    st.markdown(
        '<div class="step-card"><ol>'
        "<li>The agent searches the code and collects proof.</li>"
        "<li>It checks the contract.</li>"
        "<li>It writes a draft for your decision. Nothing is created until you approve.</li>"
        "</ol></div>",
        unsafe_allow_html=True,
    )
    ready = bool(request_text and snapshot and snapshot in snaps)
    if running_job():
        ready = False
        missing = ONE_AT_A_TIME
    if not ready and not missing:
        missing = "Finish step 1 first."
    if missing:
        st.caption(missing)
    clicked = st.button("Start the investigation", disabled=not ready, type="primary", key="investigate_btn")
    st.caption("Takes about 1 to 2 minutes. You can visit other pages while the agent works.")
    simulate = bool(st.session_state.get("simulate_failure")) if _demo_enabled() else False
    if clicked and ready:
        st.session_state["pending_start"] = {
            "request_id": request_id,
            "request": request_text,
            "snapshot": snapshot,
            "simulate": simulate,
        }
        _queue_page("Investigate")
        st.rerun()


def _investigate_tab() -> None:
    _live_start()
    start_error = st.session_state.pop("start_error", None)
    if start_error:
        _show_error(str(start_error))
    thread_id = st.session_state.get("open_thread")
    job = job_for(thread_id)
    if job is not None and job.status == "running":
        _show_working(job)
        return
    show_form = bool(st.session_state.get("show_form")) or not thread_id
    if show_form and not thread_id:
        _request_form()
        return
    if not thread_id:
        _request_form()
        return
    try:
        row = load_run(str(thread_id))
    except Exception as exc:
        _show_error(exc)
        return
    if not row and job is not None and job.error:
        _show_error(job.error)
        st.write("The investigation could not start. No GitHub issue was created. Please try again.")
        return
    if not row:
        st.write("That run could not be opened.")
        return
    _show_header_block(row)
    pause = row.get("pause") if isinstance(row.get("pause"), dict) else {}
    state = row.get("state") or {}
    live = row.get("status") != "finished" and not pause
    if pause and pause.get("kind") == "clarify":
        _guidance_box(row)
        _clarify_box(row)
        return
    _guidance_box(row)
    if row.get("status") == "stopped":
        _start_again_box(row)
        if state.get("tool_log"):
            _show_trail(row, live=False)
        return
    question_only = bool(state.get("answer")) and not state.get("scope")
    if not question_only:
        _show_progress(row)
    if question_only:
        # A question needs no contract check, file list or decision.
        _section("The answer", "The customer asked a question, so there is nothing to change or approve.")
        _show_result(row)
    elif state.get("scope") or pause.get("kind") == "approve":
        _section(
            "1. The answer",
            "Is this covered by the monthly fee, and why? Amber boxes are warnings: read them first.",
        )
        _show_result(row)
        _show_numbers(row)
        _section("2. The contract", "These are the exact clauses behind the answer. Check that you agree.")
        _show_clauses(state, pause)
        _section(
            "3. What would change",
            "Files the agent expects to change, each with a line copied from the code as proof. The agent can miss files, so ask a developer if the list looks short.",
        )
        _show_files(state)
        _section("4. Still open", "What the agent could not confirm.")
        _show_questions(row)
        if pause.get("kind") == "approve":
            _section(
                "5. Your decision",
                "This draft becomes the change request. Read it to the end. You can edit the text before you approve.",
            )
        else:
            _section("5. Your decision", "What you decided, and the draft as it was saved.")
        if pause.get("kind") == "approve":
            _approval_box(row)
        elif row.get("status") == "finished":
            _after_decision(state)
            draft = state.get("draft") or {}
            if draft.get("body"):
                st.text_area(
                    "Draft change request",
                    value=str(draft.get("body") or ""),
                    height="content",
                    disabled=True,
                    key=f"draft-done-{row['thread_id']}",
                )
    _show_trail(row, live=live)


def _finding_cards(items: list[dict[str, Any]]) -> None:
    for i, item in enumerate(items, start=1):
        st.markdown(
            '<div class="finding-card">'
            f"<p class='finding'>{i}. {escape_html(item.get('finding'))}</p>"
            f"<p><strong>What this means for you:</strong> {escape_html(item.get('so_what'))}</p>"
            "</div>",
            unsafe_allow_html=True,
        )


def _so_what(text: str) -> None:
    st.markdown(
        f'<div class="so-what"><strong>What this means for you:</strong> {escape_html(text)}</div>',
        unsafe_allow_html=True,
    )


def _test_table(block: dict[str, Any]) -> None:
    """One table from the results file, with the best value of each row in green, and what it means for the user."""
    head = "".join(f"<th>{escape_html(name)}</th>" for name in block.get("columns") or [])
    body = ""
    for row in block.get("rows") or []:
        best = row.get("best") or []
        cells = "".join(
            f"<td{' class=best' if i in best else ''}>{escape_html(value)}</td>"
            for i, value in enumerate(row.get("values") or [])
        )
        body += f"<tr><td>{escape_html(row.get('measure'))}</td>{cells}</tr>"
    st.markdown(
        f"<table class='result-table'><thead><tr><th>Measure</th>{head}</tr></thead><tbody>{body}</tbody></table>",
        unsafe_allow_html=True,
    )
    _finding_cards(list(block.get("messages") or []))


def _next_versions_section(followup: dict[str, Any], final: dict[str, Any]) -> None:
    _section(
        "5. What did we try next?",
        "We built two new versions of the agent and tested each one on 8 new requests, 3 times each.",
    )
    st.markdown("**The guided agent** starts from the search results. None of these 8 requests is hard.")
    _test_table(followup)
    st.markdown("**The improved agent** also double-checks the contract answer. 3 of these 8 requests are hard.")
    _test_table(final)


def _results_tab() -> None:
    try:
        data = _cached_results()
    except Exception as exc:
        _show_error(exc)
        return
    overall = data.get("overall") or {}
    main = overall.get("numbers") or {}
    names = data.get("version_names") or {}
    tables = ["<table" + part for part in results_tables_html(data).split("<table")[1:]]
    st.markdown(f'<div class="guide-box"><p>{escape_html(RELIABLE_INTRO)}</p></div>', unsafe_allow_html=True)

    _section("1. How did we test it?", "Where the numbers on this page come from.")
    st.markdown(
        '<p class="read-line">We took 28 changes that the developers of a real product made in the past, so we know '
        "exactly which files they changed. We gave the agent only the customer request and the code as it was before the "
        "change, and compared its answer with what the developers really did. We ran each request 3 times. "
        "These are three small tests: 12 requests, and then twice 8 new ones.</p>",
        unsafe_allow_html=True,
    )

    _section("2. How often is the agent right?", "Three numbers to remember, from all three tests together.")
    numbers = [
        (f"{main.get('found_of_10')} of 10", "files found", "Of 10 files that really had to change, it found about this many."),
        (
            str(main.get("wrong_per_request")),
            "wrong files per request",
            "Files it listed that did not have to change.",
        ),
        (
            str(main.get("verdicts")),
            "contract answers right",
            "Covered, new work or defect. This includes 6 answers for 2 special requests used while building the agent.",
        ),
    ]
    for col, (number, label, detail) in zip(st.columns(3), numbers):
        col.markdown(
            f'<div class="metric-card tall"><div class="n">{escape_html(number)}</div>'
            f'<div><strong>{escape_html(label)}</strong></div><div class="d">{escape_html(detail)}</div></div>',
            unsafe_allow_html=True,
        )
    _so_what("Trust the contract answer more than the file list. The file list is a good start, but it is not complete.")

    _section(
        "3. Is an agent worth it?",
        "This app uses the agent. We gave the same requests to two simpler ways, to see if the extra effort pays off. "
        "The best value in each row is green.",
    )
    for col, key in zip(st.columns(3), ("llm", "rag", "agent")):
        block = names.get(key) or {}
        used = " <span class='area-label'>used in this app</span>" if key == "agent" else ""
        col.markdown(
            '<div class="version-card">'
            f"<strong>{escape_html(block.get('card_name') or block.get('name') or key)}</strong>{used}"
            f"<p>{escape_html(block.get('explain') or '')}</p></div>",
            unsafe_allow_html=True,
        )
    _test_table(overall)
    with st.expander("The first test with all three versions, also LLM only (12 requests)"):
        st.markdown(tables[0], unsafe_allow_html=True)
        _finding_cards(list(data.get("overall_messages") or []))

    _section(
        "4. Where is it strong, and where is it weak?",
        "The 12 requests of the first test, one row each. The numbers are files found on average, so compare them with the column Files needed.",
    )
    st.markdown(tables[1], unsafe_allow_html=True)
    _finding_cards(list(data.get("per_request_messages") or []))
    with st.expander("Numbers from the 3 single runs"):
        st.markdown(tables[2], unsafe_allow_html=True)

    _next_versions_section(data.get("followup") or {}, data.get("final") or {})

    _section("6. So how should you use the agent?", "Keep this list in mind when you decide on a request.")
    st.markdown(
        '<div class="card"><ol class="use-list">'
        "<li><strong>Use it as a first check</strong>, not as the final word. It takes 1 to 2 minutes and shows proof for every file.</li>"
        "<li><strong>Ask a developer to confirm the file list</strong> before you tell the customer that a change is covered. "
        "Section 4 of every result has a message you can copy.</li>"
        "<li><strong>Take extra care with a close call or a very short file list.</strong> One missed file can turn "
        "&ldquo;covered&rdquo; into &ldquo;new work&rdquo;.</li>"
        "<li><strong>If a result looks odd, run it again.</strong> The same request can give a different result.</li>"
        "</ol></div>",
        unsafe_allow_html=True,
    )


def _how_tab() -> None:
    with st.container(key="how_page"):
        st.write(
            "This app reads a customer request, checks what it would touch in the code and whether the contract covers it, and leaves the decision to you."
        )
        try:
            svg = how_it_works_svg()
            st.markdown(f'<div class="svg-wrap">{svg}</div>', unsafe_allow_html=True)
        except Exception as exc:
            _show_error(exc)
        st.button(
            "Get started: Investigate a customer request →",
            key="start_investigate_btn",
            type="secondary",
            on_click=_new_request,
        )
        st.markdown(
            '<p class="demo-note">The requests in this demo are real past changes of Healthchecks, '
            "an open-source product. The contract and the customer are invented.</p>",
            unsafe_allow_html=True,
        )


def _scroll_to_top_on_new_view(page: str) -> None:
    """A newly opened page or request, or a new decision, starts at the top. Other reruns keep the position."""
    thread = str(st.session_state.get("open_thread") or "") if page == "Investigate" else ""
    row = load_run(thread) if thread else None
    view = f"{page}|{thread}|{(row or {}).get('status_label') or (row or {}).get('status') or ''}"
    if st.session_state.get("last_view") != view:
        st.session_state["last_view"] = view
        st.session_state["view_count"] = int(st.session_state.get("view_count") or 0) + 1
    # The browser runs the script only when its text changes, so the number makes it run once per view.
    st.html(
        f"<script>/* view {st.session_state['view_count']} */"
        "(() => { const top = () => { const m = document.querySelector('[data-testid=\"stMain\"]');"
        " if (m) m.scrollTo(0, 0); }; top(); setTimeout(top, 150); setTimeout(top, 400); })();</script>",
        unsafe_allow_javascript=True,
    )


def main() -> None:
    st.set_page_config(page_title="ScopeIQ", layout="wide")
    try:
        if "page" not in st.session_state:
            st.session_state["page"] = "How it works"
        _apply_wanted_page()
        _inject_style()
        _finish_watched_job()
        _left_panel()
        page = _header()
        if page == "How reliable is the agent?":
            _results_tab()
        elif page == "Investigate":
            _investigate_tab()
        else:
            _how_tab()
        _scroll_to_top_on_new_view(str(page))
    except Exception:
        traceback.print_exc()
        st.error("Something went wrong. Please refresh the page and try again.")


main()
