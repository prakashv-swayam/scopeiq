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

#### Prompt 4: P2 recovery after interruption
**Prompt text:** You were interrupted by a usage limit before finishing. Continue with the P2 fix from my previous message. First check which parts, if any, are already done. Then complete all 5 points and the tests, log the pytest problem in PROMPT_HISTORY.md, run the tests, run P2 once, show me both results and stop.

Previous message (the work this continues): P2 failed. After the 25-call tool budget was used, the model tried to call a tool named "json" that does not exist. The provider returned a 400 error, and the run ended without a report, so all the evidence was lost.

Fix this in a general way, with no special case for P2:
1. Keep the messages and tool results collected so far while the agent runs, so a model error never loses them.
2. If a model call fails during the loop, retry it once. If it fails again, go to the existing fallback: one structured call built from a clean text summary of the evidence.
3. If the fallback call fails, retry it once. If it still fails, save the run with an empty report, list the areas as not verified, and print a short clear message.
4. When the tool budget is used up, tell the model clearly that searching is over and it must now submit ImpactReport.
5. Record in runs/<id>.json whether the fallback was used, and why.

Add tests with a fake model for: an error in the middle of the loop, and a fallback that fails once and then works. Also log the earlier pytest problem in PROMPT_HISTORY.md: pytest collected tests from healthchecks/ and snapshots/ (2125 errors), fixed by adding pytest.ini with testpaths = tests.

Run the tests, then run P2 once. Show me both results and stop.
**What changed:**
- `investigator/agent.py`: keep last stream state on error; retry a failed model call once; search-budget message when 25 evidence tools are used; fallback retry then empty report; record fallback reason.
- `investigator/run_one.py`: save `fallback_used`, `fallback_reason`, and any error; never drop tool_log.
- `tests/test_agent.py`: fake-model tests for a mid-loop error and a fallback that fails once then works.
**Errors, retries, follow-ups:**
- Earlier pytest run collected tests from `healthchecks/` and `snapshots/` (2125 errors). Fixed by adding `pytest.ini` with `testpaths = tests`.
- Previous turn was interrupted by a usage limit before this code was written. Nothing of the 5-point fix was in the tree except `pytest.ini`.
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `6 passed in 2.35s` (exit code 0)
2. `uv run --no-project python -m investigator.run_one P2`
Result: exit code 0; Time: 13.37s; Tokens: 362 in / 162 out; Fallback used: True; reason: `model_error_after_retry: OpenAIInvalidRequestError: Error code: 400 - Upstream error from Groq: Tool call validation failed: tool call validation failed: parameters for tool search_code did not match schema: errors: [missing properties: 'file_pattern', additionalProperties 'path' not allowed]`. Report had 0 impacts; `not_verified` listed Telegram construction, tests, and docs. Saved `runs/P2.json`.
**Screenshots:** none

#### Prompt 5: Groq 400 tool-call slips
**Prompt text:** The fallback works, but P2 ended after 13 seconds with little evidence. The provider (Groq) rejects any small tool-call slip with a 400 error, so the model never gets to correct itself. Fix this in a general way:

1. In config.py, read an optional comma-separated setting LLM_PROVIDER_IGNORE. If it is set and the base URL is OpenRouter, pass extra_body={"provider": {"ignore": [...]}} to ChatOpenAI. Add the setting to .env.example with a short comment. Do not open .env.
2. In tools.py, make file_pattern optional with the default "**/*", and give start_line the default 1.
3. When a tool is called with wrong arguments or a wrong name, the error must go back to the model so it can try again. It must not end the run.
4. If a model call still fails with a 400 tool-validation error, add a short message saying what was wrong and which tools and arguments are allowed, then retry, up to 3 times, before using the fallback.
5. Count tokens for the whole run, including calls before a failure.

Add tests for a wrong tool name, a missing argument, and a 400 error that recovers after the correction message. Run all tests, then run P2 once, show me both results and stop.
**What changed:**
- `config.py` + `.env.example`: optional `LLM_PROVIDER_IGNORE` for OpenRouter `extra_body`.
- `tools.py`: `file_pattern` defaults to `**/*`, `start_line` defaults to 1.
- `agent.py`: bad tool name/args become error tool messages; 400 validation errors get a correction hint and up to 3 retries; tokens kept across failures.
**Errors, retries, follow-ups:** none
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `11 passed in 1.59s` (exit code 0)
2. `uv run --no-project python -m investigator.run_one P2`
Result: exit code 0; Time: 10.83s; Tokens: 2211 in / 745 out; Fallback used: False. Report named `hc/integrations/telegram/transport.py` three times and `hc/api/serializers.py`. Saved `runs/P2.json`.
**Screenshots:** none

## Stage 2: Full workflow

## Stage 3: Three-version comparison

## Stage 4: Screen and failure test

## Stage 5: Submission
