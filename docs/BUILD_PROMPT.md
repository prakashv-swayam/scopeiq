# Build prompts

Open this folder in your coding agent (Codex, Claude Code or Cursor). Paste **one stage at a time**. Move on only when its check passes, and commit after each stage. Keep a note of what you changed or asked again: the submission asks for prompts and iterations.

If your tool does not read `AGENTS.md` by itself, start with: *"Read AGENTS.md first and follow it."*

---

## Stage 1: Tools and investigator (Thursday)

> Read AGENTS.md, docs/ARCHITECTURE.md, docs/FRAMEWORK.md and examples/verified_patterns.py. Tell me your plan in 10 lines, then build this stage only.
>
> Create the package `investigator/`:
> - `config.py`: load `.env`; one `get_model()` returning `ChatOpenAI` with base URL, key, model, temperature 0, a timeout and 2 retries.
> - `schemas.py`: Pydantic models. `Impact` (file, area, reason, quote, line), `ImpactReport` (impacts, not_verified, summary).
> - `tools.py`: a function `make_tools(project_dir)` returning `list_files(pattern)`, `search_code(text, file_pattern)` and `read_file(path, start_line)`. Search is plain text, ignores case, returns at most 40 matches as `path:line: text`, and says when it was cut. Reads return at most 200 lines with line numbers. Skip images, fonts, minified files, translations, `CHANGELOG.md` and `*.html-fragment`. Refuse any path outside `project_dir`. Errors return a helpful message, not an exception.
> - `agent.py`: the investigator built with `create_agent`, `ToolStrategy(ImpactReport)`, a 25-call tool budget and a 30-call model budget. If the budget ends without a report, make one final structured call from the evidence gathered so far. The system prompt must tell it to: follow leads from each finding (who calls this? where else is the same rule applied? which screens, API, background commands, emails, docs and tests touch it?), report existing files only, quote exact text, and prefer leaving a file out over guessing.
> - `run_one.py`: `python -m investigator.run_one P1` prints every tool call as it happens, then the report, tokens and time.
>
> Write pytest tests for the tools (path escape, missing file, cut results) and one agent test with a fake model. Then run P1 and show me the result.

**Check:** tests pass; P1 lists real files with quotes you can find in the snapshot.

---

## Stage 2: Full workflow (Friday morning)

> Build `graph.py` following docs/ARCHITECTURE.md with LangGraph `StateGraph` and `SqliteSaver`: triage, clarify (interrupt), investigate, critic, scope, draft, approve (interrupt), create_issue, save_decision, and an answer step for questions.
> - Critic: first plain code that drops impacts whose file does not exist or whose quote is not in that file (ignore spacing), then one LLM call that names unchecked areas. Loop back once at most, passing the gaps and the findings so far. Merge the results.
> - Scope: give the LLM the whole `contract/support_agreement.md` and the confirmed impacts. Output verdict (`defect`, `in_scope`, `new_work`, `needs_clarification`, `question`), clauses, broken assumptions and a reason. Then plain code: check that clause and assumption numbers exist, count application files as defined in clause 1.3, and tell the LLM the count so it never counts itself.
> - Draft: follow section 6 of the contract. No effort or price.
> - Approve: approve, edit or reject with a reason. No side effects before `interrupt()` in the same node.
> - create_issue: GitHub REST API with `requests`. Put the run ID in the body and search for it before every create or retry. Dry run when there is no token.
> - `search_docs(question)` tool: combined keyword + meaning search over `templates/docs/*.md`, using BM25 and fastembed `BAAI/bge-small-en-v1.5` merged with reciprocal rank fusion. Cache embeddings by content hash. If the model cannot be downloaded, use BM25 only and say so.
> - Failed tools: use `ToolRetryMiddleware` (2 retries), then return a readable error so the agent tries another way.
> - `memory.py`: SQLite table `decisions` and a `past_decisions(text)` tool. Both switch off with `use_memory=False`.
> - Record every step in `trail` with time, tool, input and a short result.
>
> Tests with a fake model: unclear request pauses and continues; reject creates nothing; reopening the database resumes a paused run; a made-up quote is removed; the critic loops once only; an issue timeout does not create a duplicate.

**Check:** all tests pass; S1 asks a question; S2 gets an answer; P2 pauses for approval.

---

## Stage 3: Baselines and evaluation (Friday evening)

> Build `evaluate.py`: `python evaluate.py --version llm|rag|agent --set practice|scored`.
> - `llm` and `rag` as described in docs/ARCHITECTURE.md. For rag, split files into pieces of about 60 lines with 10 overlapping, and reuse the `search_docs` search code and its embedding cache, because snapshots are nearly identical.
> - Same model, same output schema and same scope step for all three. No memory, no human steps. For triage in this mode, record `needs_clarification` or `question` as the verdict and stop.
> - Read only `agent_input/change_requests.json`, `contract/` and `snapshots/<id>`.
> - Save `predictions/<version>.json` in the format described at the top of `score.py`, and `predictions/<version>_runs.json` with tokens, seconds, tool calls and errors.
> - Save after every request and skip finished ones, so a crash or rate limit loses nothing.
>
> Run the practice set for all three and show `score.py --practice`.

**Check:** improve prompts using P1 to P3 only. Then freeze them, commit, and run the scored set **once** for each version. Report whatever comes out.

---

## Stage 4: Screen and failure test (Saturday)

> Build `app.py` in Streamlit:
> - Left: pick a sample request or type one, and past runs, including those waiting for approval.
> - Main: the live investigation trail (what it checked and why), impacts grouped by area with quotes, contract verdict with the clause text, broken assumptions, and what was not verified.
> - Approval box: approve, edit the draft, or reject with a reason.
> - A Results tab that reads the prediction and run files and compares the three versions.
> - A "Simulate a search failure" switch that makes `search_code` time out twice, so the trail shows the retry and recovery.
>
> Keep it plain and readable. No keys on screen.

**Check:** close the app while it waits for approval, reopen it, and approve. Turn on the failure switch and watch it recover.

---

## Stage 5: Submission (Sunday morning)

> Write README.md: the problem, a 2-minute quick start, the architecture diagram, results table with honest limits, how to reproduce, and licence notes for Healthchecks. Make sure `.env`, `.venv`, `healthchecks/`, `snapshots/` and database files are ignored by Git, and check that no key was ever committed.

**Video, 5 minutes:** problem (30s) → a "small change" investigated live (90s) → failure and approval (60s) → three-version results (60s) → how you used AI coding tools, what didn't work and what's next (60s).

---

## If you fall behind, cut in this order
1. Results tab (show a table in the README)
2. fastembed (keyword search only)
3. GitHub issue (dry run)

**Never cut:** the critic's code checks, the approval step, failure handling, or the three-way comparison.
