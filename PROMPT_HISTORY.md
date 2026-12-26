# PROMPT_HISTORY.md: Week 3, Change Impact Investigator

Project root: `D:\MavenGenAcademy\Week-3\change-impact-investigator`
Coding tool: Cursor (Agent mode)
Model used by the agent: `openai/gpt-oss-120b` through OpenRouter

---

## Stage 0: Starter kit (Claude, before any application code)

The test data, scoring script, fictional contract, design documents and stage prompts were created in a conversation with Claude. The prompts, results and decisions are in `docs/STARTER_KIT.md`.

All application code from Stage 1 onwards is generated in Cursor from the prompts below.

## Stage 1: Tools and investigator

*(Cursor adds entries below in this format)*

<!--
#### Prompt N: short title
**Prompt text:** exactly what I typed
**What changed:** files created or edited, in 2 to 5 bullets
**Errors, retries, follow-ups:** what failed, why, and the fix. Write "none" if none.
**Verification:** command run and its real result
**Screenshots:** numbers from docs/CAPTURE_GUIDE.md
-->

#### Prompt 1: add PROMPT_HISTORY logging rule
**Prompt text:** Read AGENTS.md and PROMPT_HISTORY.md. Add this rule to AGENTS.md: "After completing each user prompt, append an entry to PROMPT_HISTORY.md in the format shown there: the user's prompt word for word, what changed, errors and fixes, and the verification command with its real result. Never invent results, and never include keys." Then follow it from now on.
**What changed:**
- Added the logging rule as a new bullet at the end of `AGENTS.md`.
- Appended this Stage 1 Prompt 1 entry to `PROMPT_HISTORY.md`.
**Errors, retries, follow-ups:** none
**Verification:** `uv run --no-project python -c "from pathlib import Path; text = Path('AGENTS.md').read_text(encoding='utf-8'); needle = 'After completing each user prompt, append an entry to PROMPT_HISTORY.md'; print('FOUND' if needle in text else 'MISSING'); print('lines', len(text.splitlines()))"`
Result: `FOUND` and `lines 12` (exit code 0)
**Screenshots:** none

#### Prompt 2: Stage 1 plan only (wait for approval)
**Prompt text:** Read AGENTS.md, docs/ARCHITECTURE.md, docs/FRAMEWORK.md and examples/verified_patterns.py. Tell me your plan in 10 lines, then build this stage only.

Create the package `investigator/`:
- `config.py`: load `.env`; one `get_model()` returning `ChatOpenAI` with base URL, key, model, temperature 0, a timeout and 2 retries.
- `schemas.py`: Pydantic models. `Impact` (file, area, reason, quote, line), `ImpactReport` (impacts, not_verified, summary).
- `tools.py`: a function `make_tools(project_dir)` returning `list_files(pattern)`, `search_code(text, file_pattern)` and `read_file(path, start_line)`. Search is plain text, ignores case, returns at most 40 matches as `path:line: text`, and says when it was cut. Reads return at most 200 lines with line numbers. Skip images, fonts, minified files, translations, `CHANGELOG.md` and `*.html-fragment`. Refuse any path outside `project_dir`. Errors return a helpful message, not an exception.
- `agent.py`: the investigator built with `create_agent`, `ToolStrategy(ImpactReport)`, a 25-call tool budget and a 30-call model budget. If the budget ends without a report, make one final structured call from the evidence gathered so far. The system prompt must tell it to: follow leads from each finding (who calls this? where else is the same rule applied? which screens, API, background commands, emails, docs and tests touch it?), report existing files only, quote exact text, and prefer leaving a file out over guessing.
- `run_one.py`: `python -m investigator.run_one P1` prints every tool call as it happens, then the report, tokens and time.

Write pytest tests for the tools (path escape, missing file, cut results) and one agent test with a fake model. Then run P1 and show me the result.

Show me only the 10-line plan now. Wait for my approval before writing any code.
**What changed:**
- No application code written; Stage 1 package not created.
- Appended this Stage 1 Prompt 2 entry to `PROMPT_HISTORY.md`.
**Errors, retries, follow-ups:** none. (I will not write investigator code until you approve.)
**Verification:** `uv run --no-project python -c "from pathlib import Path; print('investigator exists', Path('investigator').exists())"`
Result: `investigator exists False` (exit code 0)
**Screenshots:** none

#### Prompt 3: build Stage 1 after approval
**Prompt text:** go, with these additions:
1. In tools.py, resolve every path fully and check it with is_relative_to(project_dir), so "../" and absolute paths are both refused.
2. For the final fallback call in agent.py, build a clean text summary of the tool results and send that. Do not resend the raw message list. Use with_structured_output(ImpactReport, method="function_calling").
3. If the model call itself fails (rate limit, timeout, bad key), print a short clear message without the key. No long traceback.
4. In run_one.py, save the full run (tool calls, report, tokens, time) to runs/<id>.json and add runs/ to .gitignore.
5. Do not open the answer key, build_key.py or healthchecks/. Do not tune anything for P1. I want to see its first honest result.

Build it, run the tests, run P1, then stop and show me both results.
**What changed:**
- Created `investigator/` (`config.py`, `schemas.py`, `tools.py`, `agent.py`, `run_one.py`).
- Added pytest tests in `tests/test_tools.py` and `tests/test_agent.py`.
- Added `runs/` to `.gitignore`. First P1 run saved to `runs/P1.json`.
**Errors, retries, follow-ups:** none
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `4 passed in 0.78s` (exit code 0)
2. `uv run --no-project python -m investigator.run_one P1`
Result: exit code 0; Tokens: 121088 in / 4547 out; Time: 63.09s; saved `runs/P1.json`. Report named `hc/front/validators.py` (twice) and `hc/front/views.py`. Quotes mixed in proposed `+` lines rather than only existing text.
**Screenshots:** none (06 tests, 07 P1 trail, 08 P1 report still to capture)

## Stage 2: Full workflow

## Stage 3: Three-version comparison

## Stage 4: Screen and failure test

## Stage 5: Submission
