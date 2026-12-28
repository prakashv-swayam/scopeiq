from __future__ import annotations

import os
import traceback
from typing import Any

import streamlit as st

from app_backend import (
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
    start_run,
    suggested_next_step,
    verdict_words,
    visible_answer_runs,
    visible_decision_runs,
    visible_past_runs,
)

ACCENT = "#0F6E56"
PAGES = ["How it works", "Investigate", "How reliable is the agent?"]
RELIABLE_INTRO = (
    "This page is about the agent itself, not about one customer request. "
    "We tested it on 12 past changes where the real answer is known, to see how far you can trust it. "
    "To see the result of one request, click it in the left panel."
)


def _inject_style() -> None:
    st.markdown(
        f"""
        <style>
        header[data-testid="stHeader"] {{ display: none; }}
        [data-testid="stMainBlockContainer"], .block-container {{
            padding-top: 0.2rem; padding-bottom: 2rem; padding-left: 3rem; padding-right: 1.5rem;
            max-width: 1250px; margin-left: 0; margin-right: auto;
        }}
        div[data-testid="stSidebar"] {{ background: #04342C; }}
        div[data-testid="stSidebar"] * {{ color: #F4F7F6; }}
        div[data-testid="stSidebar"] .stCaption, div[data-testid="stSidebar"] small {{ color: #D5E6E0 !important; }}
        div[data-testid="stSidebar"] button,
        div[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"],
        div[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"],
        section[data-testid="stSidebar"] button {{
            width: 100%; text-align: left !important; white-space: pre-wrap;
            justify-content: flex-start !important; align-items: flex-start !important; display: flex !important;
            background: #0A4A3E; color: #F4F7F6; border: 1px solid #1F5A4C; border-radius: 12px;
        }}
        div[data-testid="stSidebar"] button > div,
        div[data-testid="stSidebar"] button span,
        div[data-testid="stSidebar"] button [data-testid="stMarkdownContainer"],
        div[data-testid="stSidebar"] button [data-testid="stMarkdownContainer"] p,
        div[data-testid="stSidebar"] button p {{
            text-align: left !important; justify-content: flex-start !important;
            align-items: flex-start !important; width: 100% !important;
            margin: 0 !important; line-height: 1.2 !important;
        }}
        div[data-testid="stSidebar"] button p strong {{
            display: block; margin: 0 0 0.12rem 0;
        }}
        div[data-testid="stSidebar"] [data-testid="stButton"],
        div[data-testid="stSidebar"] [data-testid="stElementContainer"] {{
            width: 100% !important;
        }}
        section[data-testid="stSidebar"] button[kind="primary"],
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"],
        div[data-testid="stSidebar"] button[kind="primary"],
        div[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {{
            background: #E1F5EE !important; background-color: #E1F5EE !important;
            color: #04342C !important;
            border-left: 5px solid {ACCENT} !important;
        }}
        section[data-testid="stSidebar"] button[kind="primary"] *,
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] *,
        div[data-testid="stSidebar"] button[kind="primary"] *,
        div[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] * {{
            color: #04342C !important;
            background: transparent !important;
            background-color: transparent !important;
        }}
        div.st-key-investigate_customer_btn button,
        div.st-key-investigate_customer_btn button * {{
            background: {ACCENT} !important; color: #FFFFFF !important;
            border: 1px solid {ACCENT} !important; width: 100%;
        }}
        .sticky-head {{
            position: sticky; top: 0; z-index: 1000;
            background: #F6F8F7; padding: 0.15rem 0 0.7rem 0; margin: 0 0 0.8rem 0;
        }}
        .card, .metric-card, .file-card, .version-card, .finding-card {{
            background: #FFFFFF; border: 1px solid #D5DDD9; border-radius: 12px;
            padding: 0.9rem 1rem; margin-bottom: 0.7rem; height: 100%;
        }}
        .run-head {{
            background: #FFFFFF; border: 1px solid #D5DDD9; border-radius: 12px;
            padding: 0.55rem 0.9rem; margin-bottom: 0.55rem;
            display: flex; justify-content: space-between; align-items: center; gap: 0.8rem;
        }}
        .run-head h2 {{ margin: 0; font-size: 1.35rem; line-height: 1.25; }}
        .run-head p {{ margin: 0.15rem 0 0 0; color: #3D4A45; }}
        .state-pill {{
            border-radius: 999px; padding: 0.18rem 0.65rem; font-size: 0.8rem;
            white-space: nowrap; font-weight: 600;
        }}
        .state-pill.answer {{ background: #FFF4D6; color: #6B4E00; }}
        .state-pill.approval {{ background: #FDE8D0; color: #8A3B00; }}
        .state-pill.done {{ background: #DDF3E8; color: #0F6E56; }}
        .state-pill.reject {{ background: #F8D7DA; color: #B42318; }}
        .step-card {{
            background: #FFFFFF; border: 1px solid #D5DDD9; border-radius: 12px;
            padding: 0.7rem 1rem 0.4rem 1rem; margin: 0.4rem 0 0.8rem 0;
        }}
        .step-card ol {{ margin: 0.2rem 0 0.5rem 1.2rem; padding: 0; }}
        .exist-box, .decision-card {{
            background: #FFFFFF; border: 1px solid #D5DDD9; border-radius: 12px;
            padding: 0.85rem 1rem; margin: 0.5rem 0 0.7rem 0; color: #1B2421;
            min-height: 210px; height: 100%;
        }}
        .exist-box {{ min-height: 0; }}
        .decision-card h3 {{ margin: 0 0 0.45rem 0; font-size: 1.1rem; }}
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
        .metric-card .n {{ font-size: 1.6rem; font-weight: 700; color: {ACCENT}; }}
        .file-card {{ min-height: 180px; }}
        .file-card pre, .code-quote {{
            font-family: Consolas, "Courier New", monospace;
            background: #F0F2F1; padding: 0.5rem 0.6rem; border-radius: 8px;
            white-space: pre-wrap; color: #1B2421;
        }}
        .guide-box {{
            background: #FFFFFF; border: 1px solid #D5DDD9; border-radius: 12px;
            padding: 0.9rem 1rem; margin: 0.6rem 0 1rem 0; color: #1B2421;
        }}
        .section-help {{ color: #5C6B66; margin: 0 0 0.7rem 0; }}
        .clause-decided {{ background: #DDF3E8; font-weight: 700; }}
        .area-label {{
            display: inline-block; background: #E7F4EF; color: #0F6E56;
            border-radius: 999px; padding: 0.1rem 0.55rem; font-size: 0.8rem;
        }}
        .step-row {{ display: flex; gap: 0.4rem; flex-wrap: wrap; margin: 0.6rem 0 1rem 0; }}
        .step {{
            background: #FFFFFF; border: 1px solid #D5DDD9; border-radius: 12px;
            padding: 0.4rem 0.7rem; color: #1B2421;
        }}
        .step.done {{ background: #DDF3E8; }}
        .step.current {{ background: #0F6E56; color: #FFFFFF; }}
        .trail-fail {{
            background: #FFF4D6; border-left: 4px solid #D9A441; padding: 0.35rem 0.6rem;
            border-radius: 8px; margin: 0.2rem 0;
        }}
        .result-table {{
            width: 100%; border-collapse: collapse; background: #FFFFFF;
            border: 1px solid #D5DDD9; border-radius: 12px; overflow: hidden; margin-bottom: 1rem;
        }}
        .result-table th {{
            background: #04342C; color: #FFFFFF; text-align: left; padding: 0.55rem 0.6rem;
        }}
        .result-table th small {{ color: #D5E6E0; font-weight: 400; }}
        .result-table td {{ padding: 0.45rem 0.6rem; border-top: 1px solid #E3EAE7; color: #1B2421; }}
        .result-table td.best {{ background: #DDF3E8; font-weight: 700; }}
        .svg-wrap {{ width: 100%; }}
        .svg-wrap svg {{ width: 100%; height: auto; }}
        div[data-testid="stButton"] button {{ border-radius: 12px; }}
        .approve-main button, .green-main button {{ background: {ACCENT} !important; color: white !important; }}
        div.st-key-approve_decision button,
        div.st-key-start_investigate_btn button,
        div.st-key-investigate_btn button {{
            background: {ACCENT} !important; color: #FFFFFF !important;
            border: 1px solid {ACCENT} !important;
        }}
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
            background: #0F6E56 !important; color: #FFFFFF !important;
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
    return f"**{title}**  \n{second}"


def _run_cards(rows: list[dict[str, Any]], prefix: str, open_thread: Any, with_state: bool = False) -> None:
    for row in rows:
        selected = bool(open_thread) and str(row.get("thread_id")) == str(open_thread)
        st.sidebar.button(
            _run_button_label(row, with_state=with_state),
            key=f"card-{prefix}-{row['thread_id']}",
            type="primary" if selected else "secondary",
            on_click=_open_run,
            args=(str(row["thread_id"]),),
        )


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

    answers = visible_answer_runs(rows)
    if answers:
        st.sidebar.markdown(f"### Needs your answer ({len(answers)})")
        st.sidebar.caption("The agent has a question before it can continue.")
        _run_cards(answers, "answer", open_thread)

    visible = visible_decision_runs(rows)
    st.sidebar.markdown(f"### Needs your decision ({len(visible)})")
    st.sidebar.caption("The agent has finished these. Open one, read the result, then approve or reject it.")
    if not visible:
        st.sidebar.caption("Nothing needs a decision.")
    _run_cards(visible, "wait", open_thread)

    st.sidebar.markdown("### Completed requests")
    st.sidebar.caption("Approved, rejected or answered. Kept for reference.")
    past = visible_past_runs(rows)
    if not past:
        st.sidebar.caption("No finished runs yet.")
    _run_cards(past, "past", open_thread, with_state=True)

    older = older_runs(rows)
    if older:
        with st.sidebar.expander("Show older runs"):
            for row in older:
                selected = bool(open_thread) and str(row.get("thread_id")) == str(open_thread)
                finished = str(row.get("status") or "") != "paused"
                st.button(
                    _run_button_label(row, with_state=finished),
                    key=f"card-old-{row['thread_id']}",
                    type="primary" if selected else "secondary",
                    on_click=_open_run,
                    args=(str(row["thread_id"]),),
                )


def _header() -> str:
    with st.container(key="app_header"):
        st.markdown('<div class="sticky-head">', unsafe_allow_html=True)
        st.title("Change Impact Investigator")
        st.caption("See what a customer request would change, whether the contract covers it, and approve the draft.")
        page = st.segmented_control(
            "Page",
            PAGES,
            key="page",
            label_visibility="collapsed",
        )
        if _demo_enabled():
            st.toggle("Demo: simulate a search failure", value=False, key="simulate_failure")
            st.caption("For demonstrations only. The first two code searches fail on purpose, so you can see the agent recover.")
        st.markdown("</div>", unsafe_allow_html=True)
    return str(page or "How it works")


def _live_start() -> None:
    pending = st.session_state.pop("pending_start", None)
    if not pending:
        return
    st.subheader("How the agent got here")
    trail_box = st.empty()
    steps: list[dict[str, str]] = []

    def on_event(step: dict[str, str]) -> None:
        steps.append(step)
        trail_box.markdown(_trail_html(steps), unsafe_allow_html=True)

    try:
        result = start_run(
            pending["request_id"],
            pending["request"],
            pending["snapshot"],
            _model(),
            simulate_failure=bool(pending.get("simulate")),
            issue_fn=_issue_fn(),
            on_event=on_event,
        )
        st.session_state["open_thread"] = result.get("thread_id")
        st.session_state["last_live"] = result
        st.session_state["action_lock"] = False
        st.session_state["show_form"] = False
        _refresh_lists()
        st.rerun()
    except Exception as exc:
        _show_error(exc)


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
    if status == "Rejected":
        return "reject"
    return "done"


def _show_header_block(row: dict[str, Any]) -> None:
    title = escape_html(row.get("title") or short_title(str(row.get("request") or ""), str(row.get("request_id") or "")))
    meta = escape_html(f"{row.get('request_id') or ''} · {card_when(str(row.get('when') or ''))}")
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
        (row.get("seconds") if row.get("seconds") is not None else "—", "Time in seconds"),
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


def _file_card(item: dict[str, Any], project_dir: str) -> str:
    found = quote_found(project_dir, str(item.get("file") or ""), str(item.get("quote") or ""))
    found_text = "Quote found in the file" if found else "Quote not found in the file"
    icon = "✅" if found else "⚠️"
    return (
        '<div class="file-card">'
        f"<strong>{escape_html(item.get('file'))}</strong> "
        f"<span class='area-label'>{escape_html(item.get('area') or 'Other')}</span>"
        f"<p>{escape_html(item.get('reason'))}</p>"
        f"<pre class='code-quote'>Line {escape_html(item.get('line'))}: {escape_html(item.get('quote'))}</pre>"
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
        '<div class="guide-box"><strong>What you need to do here</strong>',
        f"<p>{escape_html(need)}</p>",
    ]
    if extra:
        bits.append(f"<p>{escape_html(extra)}</p>")
    if next_step:
        bits.append(f"<p><strong>Suggested next step:</strong> {escape_html(next_step)}</p>")
        if why:
            bits.append(f"<p>{escape_html(why)}</p>")
    bits.append("</div>")
    st.markdown("".join(bits), unsafe_allow_html=True)


def _clarify_box(row: dict[str, Any]) -> None:
    pause = row.get("pause") or {}
    st.write(pause.get("question") or "Please clarify the request.")
    st.write("Your answer is added to the request. The agent then investigates the code.")
    answer = st.text_area("Your answer", key=f"answer-box-{row['thread_id']}")
    if st.button("Send answer", key=f"send-answer-{row['thread_id']}"):
        if not str(answer or "").strip():
            st.error("Please type an answer first.")
            return
        try:
            result = resume_run(
                str(row["thread_id"]),
                {"action": "answer", "text": str(answer).strip(), "reason": ""},
                _model(),
                issue_fn=_issue_fn(),
            )
            st.session_state["last_live"] = result
            _refresh_lists()
            st.rerun()
        except Exception as exc:
            _show_error(exc)


def _draft_height(body: str) -> int:
    lines = max(1, str(body or "").count("\n") + 1)
    return min(900, max(280, lines * 24 + 48))


def _approval_box(row: dict[str, Any]) -> None:
    pause = row.get("pause") or {}
    draft = pause.get("draft") or (row.get("state") or {}).get("draft") or {}
    if pause.get("pause_reason"):
        st.warning(str(pause.get("pause_reason")))
    body_text = str(draft.get("body") or "")
    body = st.text_area(
        "Draft change request",
        value=body_text,
        height=_draft_height(body_text),
        key=f"draft-{row['thread_id']}",
    )
    locked = bool(st.session_state.get("action_lock"))
    changed = str(body or "") != body_text
    approve_label = (
        "Approve with my edits and create GitHub issue" if changed else "Approve and create GitHub issue"
    )
    col_a, col_r = st.columns(2)
    with col_a:
        st.markdown(
            '<div class="decision-card"><h3>Approve</h3>'
            "<p>You agree with the answer and the file list. This creates a real GitHub issue.</p></div>",
            unsafe_allow_html=True,
        )
        approve = st.button(approve_label, disabled=locked, type="primary", key="approve_decision")
    with col_r:
        st.markdown(
            '<div class="decision-card"><h3>Reject</h3>'
            "<p>The answer or the file list is wrong, or you need more facts. Nothing is created. "
            "Your reason is saved and shown when a similar request comes in.</p></div>",
            unsafe_allow_html=True,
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
    live_data = st.session_state.get("last_live") or {}
    if live_data.get("thread_id") == row.get("thread_id") and live_data.get("live_steps"):
        steps = list(live_data.get("live_steps") or [])
    else:
        steps = saved_trail_steps(row.get("state") or {})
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
def _request_form() -> None:
    samples = _cached_requests()
    snaps = [row["id"] for row in samples if row.get("id")]
    runs = _saved_runs()
    _cached_contract()
    st.markdown("## Investigate a customer request")
    st.write("Choose a request, check it, and let the agent find out what it would change and whether the contract covers it.")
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
                st.markdown(
                    '<div class="exist-box">This request already has a result. '
                    "Open it, or start a new investigation below.</div>",
                    unsafe_allow_html=True,
                )
                st.button(
                    "Open the existing result",
                    key="open_existing_result",
                    on_click=_open_run,
                    args=(str(existing["thread_id"]),),
                )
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
    if not ready and not missing:
        missing = "Finish step 1 first."
    if missing:
        st.caption(missing)
    clicked = st.button("Start the investigation", disabled=not ready, type="primary", key="investigate_btn")
    st.caption("Takes about 1 to 2 minutes.")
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
    thread_id = st.session_state.get("open_thread")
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
    _show_progress(row)
    if state.get("scope") or state.get("answer") or pause.get("kind") == "approve":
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
        _section("5. Your decision", "This draft becomes the change request. You can edit the text before you approve.")
        if pause.get("kind") == "approve":
            _approval_box(row)
        elif row.get("status") == "finished":
            _after_decision(state)
            draft = state.get("draft") or {}
            if draft.get("body"):
                st.text_area(
                    "Draft change request",
                    value=str(draft.get("body") or ""),
                    height=_draft_height(str(draft.get("body") or "")),
                    disabled=True,
                    key=f"draft-done-{row['thread_id']}",
                )
    _show_trail(row, live=bool(live or pause))


def _finding_cards(items: list[dict[str, Any]]) -> None:
    for i, item in enumerate(items, start=1):
        st.markdown(
            '<div class="finding-card">'
            f"<p><strong>{i}. {escape_html(item.get('finding'))}</strong></p>"
            f"<p>What this means for you: {escape_html(item.get('so_what'))}</p>"
            "</div>",
            unsafe_allow_html=True,
        )


def _results_tab() -> None:
    try:
        data = _cached_results()
    except Exception as exc:
        _show_error(exc)
        return
    st.markdown(f'<div class="card"><p>{escape_html(RELIABLE_INTRO)}</p></div>', unsafe_allow_html=True)
    st.markdown(
        '<div class="card"><h2>Which version should you use for what?</h2>'
        "<p>12 past changes, 3 runs each. A small test.</p></div>",
        unsafe_allow_html=True,
    )
    names = data.get("version_names") or {}
    cols = st.columns(3)
    for col, key in zip(cols, ("llm", "rag", "agent")):
        block = names.get(key) or {}
        col.markdown(
            '<div class="version-card">'
            f"<h3>{escape_html(block.get('name') or key)}</h3>"
            f"<p><small>{escape_html(key)}</small></p>"
            f"<p>{escape_html(block.get('explain') or '')}</p>"
            "</div>",
            unsafe_allow_html=True,
        )
    st.markdown('<div class="card"><h3>Overall</h3></div>', unsafe_allow_html=True)
    _finding_cards(list(data.get("overall_messages") or []))
    tables = results_tables_html(data)
    parts = tables.split("<table")
    overall = "<table" + parts[1] if len(parts) > 1 else tables
    average = "<table" + parts[2] if len(parts) > 2 else ""
    runs = "<table" + parts[3] if len(parts) > 3 else ""
    st.markdown(overall, unsafe_allow_html=True)
    st.markdown('<div class="card"><h3>Request by request</h3></div>', unsafe_allow_html=True)
    _finding_cards(list(data.get("per_request_messages") or []))
    st.markdown(average, unsafe_allow_html=True)
    with st.expander("Numbers from the 3 single runs"):
        st.markdown(runs, unsafe_allow_html=True)
    st.markdown(
        f'<div class="card"><p>{escape_html(data.get("next_step") or "")}</p></div>',
        unsafe_allow_html=True,
    )


def _how_tab() -> None:
    st.write(
        "This app reads a customer request, checks what it would touch in the code and whether the contract covers it, and leaves the decision to you."
    )
    try:
        svg = how_it_works_svg()
        st.markdown(f'<div class="svg-wrap">{svg}</div>', unsafe_allow_html=True)
    except Exception as exc:
        _show_error(exc)
    st.button(
        "Investigate a customer request",
        key="start_investigate_btn",
        type="primary",
        on_click=_new_request,
    )
    st.markdown(
        '<p class="demo-note">The requests in this demo are real past changes of Healthchecks, '
        "an open-source product. The contract and the customer are invented.</p>",
        unsafe_allow_html=True,
    )


def main() -> None:
    st.set_page_config(page_title="Change Impact Investigator", layout="wide")
    try:
        if "page" not in st.session_state:
            st.session_state["page"] = "How it works"
        _apply_wanted_page()
        _inject_style()
        _left_panel()
        page = _header()
        if page == "How reliable is the agent?":
            _results_tab()
        elif page == "Investigate":
            _investigate_tab()
        else:
            _how_tab()
    except Exception:
        traceback.print_exc()
        st.error("Something went wrong. Please refresh the page and try again.")


main()
