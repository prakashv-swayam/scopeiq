from __future__ import annotations

from typing import Any

import streamlit as st

from app_backend import (
    application_count,
    assumption_texts,
    clause_texts,
    escape_html,
    format_int,
    friendly_error,
    how_it_works_svg,
    load_results_summary,
    load_run,
    load_sample_requests,
    must_change_count,
    newest_and_older,
    past_runs,
    progress_steps,
    quote_found,
    redact,
    results_tables_html,
    resume_run,
    saved_trail_steps,
    short_title,
    similar_past_decisions,
    snapshot_ids,
    split_open_questions,
    start_run,
    verdict_words,
    visible_waiting_runs,
    waiting_runs,
)

ACCENT = "#0F6E56"
PAGES = ["How it works", "Investigate", "Results"]


def _inject_style() -> None:
    st.markdown(
        f"""
        <style>
        header[data-testid="stHeader"] {{ display: none; }}
        .block-container {{
            padding-top: 0.2rem; padding-bottom: 2rem; padding-left: 1.1rem; padding-right: 1.1rem;
            max-width: 1250px;
        }}
        div[data-testid="stSidebar"] {{ background: #04342C; }}
        div[data-testid="stSidebar"] * {{ color: #F4F7F6; }}
        div[data-testid="stSidebar"] .stCaption, div[data-testid="stSidebar"] small {{ color: #D5E6E0 !important; }}
        div[data-testid="stSidebar"] button {{
            width: 100%; text-align: left; white-space: pre-wrap; font-weight: 700;
            background: #0A4A3E; color: #F4F7F6; border: 1px solid #1F5A4C; border-radius: 12px;
        }}
        div[data-testid="stSidebar"] button[kind="primary"],
        div[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {{
            background: #E7F4EF !important; color: #1B2421 !important;
            border-left: 5px solid {ACCENT} !important;
        }}
        .sticky-head {{
            position: sticky; top: 0; z-index: 1000;
            background: #F6F8F7; padding: 0.15rem 0 0.7rem 0; margin: 0 0 0.8rem 0;
        }}
        .card, .metric-card, .file-card, .version-card, .finding-card {{
            background: #FFFFFF; border: 1px solid #D5DDD9; border-radius: 12px;
            padding: 0.9rem 1rem; margin-bottom: 0.7rem; height: 100%;
        }}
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
        div[data-testid="stButton"] button:disabled {{
            color: #3D4A45 !important; background: #E6E8E7 !important; border: 1px solid #C5D0CB !important;
        }}
        .approve-main button, .green-main button {{ background: {ACCENT} !important; color: white !important; }}
        div[data-testid="stSegmentedControl"] button {{
            font-size: 1.15rem !important; padding: 0.65rem 1.2rem !important;
        }}
        div[data-testid="stSegmentedControl"] button[aria-checked="true"],
        div[data-testid="stSegmentedControl"] button[kind="primary"] {{
            background: {ACCENT} !important; color: #FFFFFF !important;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def _model():
    from investigator.config import get_model

    return get_model()


def _show_error(exc: BaseException | str) -> None:
    st.error(friendly_error(exc) if not isinstance(exc, str) else redact(exc))


def _open_run(thread_id: str) -> None:
    st.session_state["open_thread"] = thread_id
    st.session_state["action_lock"] = False
    st.session_state["page"] = "Investigate"
    st.session_state["show_form"] = False


def _new_request() -> None:
    st.session_state["open_thread"] = None
    st.session_state["page"] = "Investigate"
    st.session_state["show_form"] = True
    st.session_state["pending_start"] = None


def _run_button_label(row: dict[str, Any]) -> str:
    title = str(row.get("title") or short_title(str(row.get("request") or ""), str(row.get("request_id") or "")))
    second = f"{row.get('request_id') or ''} · {row.get('when') or ''} · {row.get('status_label') or ''}"
    return f"{title}\n{second}"


def _left_panel() -> None:
    open_thread = st.session_state.get("open_thread")
    if st.sidebar.button("+ New request", key="new_request_btn"):
        _new_request()
        st.rerun()

    visible = visible_waiting_runs()
    _newest, older_wait = newest_and_older(waiting_runs())
    st.sidebar.markdown(f"### Waiting for you ({len(visible)})")
    if not visible:
        st.sidebar.caption("Nothing is waiting.")
    for row in visible:
        selected = str(row.get("thread_id")) == str(open_thread)
        if st.sidebar.button(
            _run_button_label(row),
            key=f"wait-{row['thread_id']}",
            type="primary" if selected else "secondary",
        ):
            _open_run(str(row["thread_id"]))
            st.rerun()
    if older_wait:
        with st.sidebar.expander("Show older runs"):
            for row in older_wait:
                selected = str(row.get("thread_id")) == str(open_thread)
                if st.button(
                    _run_button_label(row),
                    key=f"wait-old-{row['thread_id']}",
                    type="primary" if selected else "secondary",
                ):
                    _open_run(str(row["thread_id"]))
                    st.rerun()

    st.sidebar.markdown("### Past runs")
    past = past_runs()
    if not past:
        st.sidebar.caption("No finished runs yet.")
    for row in past:
        selected = str(row.get("thread_id")) == str(open_thread)
        if st.sidebar.button(
            _run_button_label(row),
            key=f"past-{row['thread_id']}",
            type="primary" if selected else "secondary",
        ):
            _open_run(str(row["thread_id"]))
            st.rerun()


def _header() -> str:
    with st.container(key="app_header"):
        st.markdown('<div class="sticky-head">', unsafe_allow_html=True)
        st.title("Change Impact Investigator")
        st.caption("See what a request would change, whether the contract covers it, and approve the draft.")
        page = st.segmented_control(
            "Page",
            PAGES,
            key="page",
            label_visibility="collapsed",
        )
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
            on_event=on_event,
        )
        st.session_state["open_thread"] = result.get("thread_id")
        st.session_state["last_live"] = result
        st.session_state["action_lock"] = False
        st.session_state["show_form"] = False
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
        parts.append(f'<div class="{klass}">{i}. {icons.get(kind, "•")} {text}</div>')
    return "".join(parts) or "<p>No steps recorded yet.</p>"


def _show_header_block(row: dict[str, Any]) -> None:
    title = escape_html(row.get("title") or short_title(str(row.get("request") or ""), str(row.get("request_id") or "")))
    meta = escape_html(f"{row.get('request_id') or ''} · {row.get('when') or ''}")
    status = escape_html(row.get("status_label") or "")
    request = escape_html(row.get("request") or "")
    st.markdown(
        f'<div class="card"><h2>{title}</h2><p>{meta}</p><p><strong>{status}</strong></p></div>',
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
        st.markdown(
            '<div class="memory-box"><strong>You decided on a similar request before</strong>'
            f'<p>{escape_html(hit.get("request"))}</p>'
            f'<p>Decision: {escape_html(hit.get("human"))} · {escape_html(hit.get("created"))}</p>'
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
    if clauses:
        rows = "".join(
            f"<tr><td>{escape_html(number)}</td><td>{escape_html(text)}</td></tr>"
            for number, text in clause_texts(clauses)
        )
        st.markdown(
            "<table class='result-table'><thead><tr><th>Clause</th><th>Full text</th></tr></thead>"
            f"<tbody>{rows}</tbody></table>",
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
        f"<pre>Line {escape_html(item.get('line'))}: {escape_html(item.get('quote'))}</pre>"
        f"<p>{icon} {escape_html(found_text)}</p></div>"
    )


def _show_files(state: dict[str, Any]) -> None:
    impacts = list(state.get("impacts") or [])
    must = [item for item in impacts if str(item.get("change_needed") or "must_change") == "must_change"]
    check = [item for item in impacts if str(item.get("change_needed") or "") == "check_only"]
    project_dir = str(state.get("project_dir") or "")
    st.markdown("### Affected files")
    if not must:
        st.caption("No files marked as must change.")
    cols = st.columns(2)
    for i, item in enumerate(must):
        cols[i % 2].markdown(_file_card(item, project_dir), unsafe_allow_html=True)
    with st.expander(f"Check only ({len(check)})", expanded=False):
        if not check:
            st.caption("None.")
        check_cols = st.columns(2)
        for i, item in enumerate(check):
            check_cols[i % 2].markdown(_file_card(item, project_dir), unsafe_allow_html=True)


def _show_questions(state: dict[str, Any]) -> None:
    questions, reminders = split_open_questions(list(state.get("not_verified") or []))
    st.markdown("### Open questions")
    if not questions:
        st.caption("None.")
    for line in questions:
        st.write(f"- {line}")
    with st.expander("General reminders from the reviewer", expanded=False):
        if not reminders:
            st.caption("None.")
        for line in reminders:
            st.write(f"- {line}")


def _clarify_box(row: dict[str, Any]) -> None:
    pause = row.get("pause") or {}
    st.subheader("Your decision")
    st.write(pause.get("question") or "Please clarify the request.")
    answer = st.text_area("Your answer", key=f"answer-{row['thread_id']}")
    if st.button("Send answer", key=f"send-{row['thread_id']}"):
        if not str(answer or "").strip():
            st.error("Please type an answer first.")
            return
        try:
            result = resume_run(
                str(row["thread_id"]),
                {"action": "answer", "text": str(answer).strip(), "reason": ""},
                _model(),
            )
            st.session_state["last_live"] = result
            st.rerun()
        except Exception as exc:
            _show_error(exc)


def _approval_box(row: dict[str, Any]) -> None:
    pause = row.get("pause") or {}
    draft = pause.get("draft") or (row.get("state") or {}).get("draft") or {}
    st.subheader("Your decision")
    if pause.get("pause_reason"):
        st.warning(str(pause.get("pause_reason")))
    st.write("Approving creates a real GitHub issue.")
    body = st.text_area(
        "Draft change request",
        value=str(draft.get("body") or ""),
        height=320,
        key=f"draft-{row['thread_id']}",
    )
    locked = bool(st.session_state.get("action_lock"))
    st.markdown('<div class="approve-main">', unsafe_allow_html=True)
    approve = st.button("Approve and create GitHub issue", disabled=locked, key=f"appr-{row['thread_id']}")
    st.markdown("</div>", unsafe_allow_html=True)
    edit = st.button("Save my edits and approve", disabled=locked, key=f"edit-{row['thread_id']}")
    col_r, col_reason = st.columns([1, 2])
    reject = col_r.button("Reject", disabled=locked, key=f"rej-{row['thread_id']}")
    reason = col_reason.text_input("Reason if you reject", key=f"reason-{row['thread_id']}")
    if not (approve or edit or reject):
        return
    if reject and not str(reason or "").strip():
        st.error("Please give a reason before rejecting.")
        return
    st.session_state["action_lock"] = True
    try:
        if approve:
            payload = {"action": "approve", "reason": "", "text": body}
        elif edit:
            payload = {"action": "edit", "reason": "", "text": body}
        else:
            payload = {"action": "reject", "reason": str(reason).strip(), "text": body}
        result = resume_run(str(row["thread_id"]), payload, _model())
        st.session_state["last_live"] = result
        st.rerun()
    except Exception as exc:
        st.session_state["action_lock"] = False
        _show_error(exc)


def _after_decision(state: dict[str, Any]) -> None:
    issue = state.get("issue") or {}
    decision = state.get("decision") or {}
    if issue.get("url"):
        url = str(issue.get("url"))
        st.success("Issue link:")
        if url.startswith("http"):
            st.markdown(f"[{escape_html(url)}]({url})")
        else:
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
    with st.expander(label, expanded=live):
        st.markdown(_trail_html(steps), unsafe_allow_html=True)


def _snapshot_label(snapshot_id: str) -> str:
    samples = {row["id"]: row["request"] for row in load_sample_requests()}
    title = short_title(samples.get(snapshot_id, ""), snapshot_id)
    return f"{title} ({snapshot_id})"


def _request_form() -> None:
    samples = load_sample_requests()
    snaps = snapshot_ids()
    st.markdown('<div class="card">', unsafe_allow_html=True)
    st.markdown("### Step 1. Choose the request")
    mode = st.radio("Request source", ["Pick an example", "Write my own"], key="request_mode", horizontal=True)
    request_id = ""
    request_text = ""
    snapshot = ""
    missing = ""
    if mode == "Pick an example":
        st.write("Real past changes of an open-source product, so you can try the app without writing anything.")
        labels = [short_title(row["request"], row["id"]) for row in samples]
        choice = st.selectbox("Examples", ["Choose an example"] + labels, key="example_choice")
        if choice != "Choose an example":
            row = samples[labels.index(choice)]
            request_id = row["id"]
            request_text = row["request"]
            snapshot = row["id"]
            st.markdown(f'<div class="quote-box">{escape_html(request_text)}</div>', unsafe_allow_html=True)
        else:
            missing = "Choose an example, or write your own request."
    else:
        request_text = st.text_area(
            "Your request",
            key="typed_request",
            placeholder="For example: Please limit a check's description to 10,000 characters.",
        ).strip()
        request_id = "typed"
        if not request_text:
            missing = "Write your request, or pick an example."

    st.markdown("### Step 2. Choose the version of the code")
    st.write("The agent reads a copy of the product's code from one point in time.")
    if mode == "Pick an example":
        if snapshot:
            st.write("Set automatically for this example")
        elif not missing:
            missing = "Choose an example so the code version can be set."
    else:
        options = snaps or []
        labels = [_snapshot_label(item) for item in options]
        if labels:
            picked = st.selectbox("Code version", labels, key="typed_snapshot")
            snapshot = options[labels.index(picked)]
            request_id = f"typed-{snapshot}"
        else:
            missing = missing or "No code version is available."
        if request_text and not snapshot:
            missing = "Choose the version of the code."

    st.markdown("### Step 3. Start")
    with st.expander("Demo options"):
        st.write("Turn this on to make the first two code searches fail, so you can see the retry.")
        simulate = st.toggle("Simulate a search failure", value=False, key="simulate_failure")
    ready = bool(request_text and snapshot and snapshot in snaps)
    if not ready and not missing:
        missing = "Finish steps 1 and 2 first."
    if missing:
        st.caption(missing)
    st.markdown('<div class="green-main">', unsafe_allow_html=True)
    clicked = st.button("Investigate", disabled=not ready, key="investigate_btn")
    st.markdown("</div>", unsafe_allow_html=True)
    st.caption("Takes about 1 to 2 minutes. You will see every step. Nothing is created until you approve.")
    st.markdown("</div>", unsafe_allow_html=True)
    if clicked and ready:
        st.session_state["pending_start"] = {
            "request_id": request_id,
            "request": request_text,
            "snapshot": snapshot,
            "simulate": bool(simulate),
        }
        st.session_state["page"] = "Investigate"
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
    _show_progress(row)
    pause = row.get("pause") if isinstance(row.get("pause"), dict) else {}
    state = row.get("state") or {}
    live = row.get("status") != "finished" and not pause
    if pause and pause.get("kind") == "clarify":
        _show_result(row)
        _show_trail(row, live=True)
        _clarify_box(row)
        return
    if state.get("scope") or state.get("answer") or pause.get("kind") == "approve":
        _show_result(row)
        _show_numbers(row)
        _show_clauses(state, pause)
        _show_files(state)
        _show_questions(state)
    if pause.get("kind") == "approve":
        _approval_box(row)
    if row.get("status") == "finished":
        st.subheader("Your decision")
        _after_decision(state)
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
        data = load_results_summary()
    except Exception as exc:
        _show_error(exc)
        return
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
        "This app reads a customer's change request, checks what it would touch in the code and whether the contract covers it, and leaves the decision to you."
    )
    try:
        svg = how_it_works_svg()
        st.markdown(f'<div class="svg-wrap">{svg}</div>', unsafe_allow_html=True)
    except Exception as exc:
        _show_error(exc)
    st.markdown('<div class="green-main">', unsafe_allow_html=True)
    if st.button("Start a new request", key="start_new_request"):
        _new_request()
        st.rerun()
    st.markdown("</div>", unsafe_allow_html=True)


def main() -> None:
    st.set_page_config(page_title="Change Impact Investigator", layout="wide")
    if "page" not in st.session_state:
        st.session_state["page"] = "How it works"
    _inject_style()
    _left_panel()
    page = _header()
    if page == "Results":
        _results_tab()
    elif page == "Investigate":
        _investigate_tab()
    else:
        _how_tab()


main()
