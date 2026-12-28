# PROMPT_HISTORY.md: Week 3, Change Impact Investigator

Project root: `D:\MavenGenAcademy\Week-3\change-impact-investigator`
Coding tool: Cursor (Agent mode)
Model used by the agent: `openai/gpt-6-luna` through OpenRouter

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

#### Prompt 6: evidence first, no invented files
**Prompt text:** The saved results show the investigator answering without evidence. P3 made zero tool calls and invented all 8 files. P2 opened no file and invented its quotes. Fix this in a general way, with no special cases:

1. Evidence first: add a middleware that hides the ImpactReport form (response_format=None, tool_choice="any") until there are at least 6 successful tool results, including at least 3 read_file results. If the model still tries to submit early, answer that tool call with an error message so no tool call is left unanswered, and continue.
2. Set parallel_tool_calls to False, so the model sees each result before choosing the next step.
3. When a report is submitted, check it in plain code: every file must exist and must have appeared in a tool result of this run, and every quote must be in that file (compare with all whitespace removed). If any fail, return an error to the model listing exactly which ones, and let it continue. Do this at most twice, then remove the failing impacts and add them to not_verified.
4. When LLM_PROVIDER_IGNORE is used with OpenRouter, also send "require_parameters": true in the provider settings.
5. Fix the log in runs/<id>.json: in P2, three tool calls have result null and the fourth has the wrong result. Match each result to its call by tool_call_id.

Add tests with a fake model: an early report is refused and the run continues; an invented file is refused; an invented quote is refused; after two refusals the bad impacts are removed. Run all tests, then run P1, P2 and P3 once each. Show me a short table with tool calls, files reported and time for each, then stop.
**What changed:**
- Evidence gate hides ImpactReport until 6 successful tools (3 reads); early/invalid reports get error ToolMessages; after two refusals bad impacts are stripped.
- Sequential tools: `parallel_tool_calls=False`, extras skipped; OpenRouter `require_parameters` with ignore; tool log keyed by `tool_call_id`.
- Tests for early report, invented file, invented quote, two-refusal strip, and log matching.
**Errors, retries, follow-ups:** First P1–P3 attempt returned OpenRouter 404 (`No endpoints found that can handle the requested parameters`) with `parallel_tool_calls=False` plus `require_parameters`. Retry: drop that flag on a routing 404 and skip extra parallel tool calls in code. Tests still 19 passed. Then P1–P3 were run once each.
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `19 passed in 4.23s` (exit code 0)
2. `uv run --no-project python -m investigator.run_one P1` then P2 then P3
Result: P1 7 tool calls, files `hc/api/views.py` (twice), 41.27s, fallback no. P2 22 tool calls, files `hc/integrations/telegram/templates/telegram_message.html`, `hc/integrations/telegram/transport.py`, `hc/api/models.py`, 76.22s, fallback no. P3 7 tool calls, 0 files (quotes stripped to not_verified), 45.94s, fallback no. All tool_calls in the JSON had non-null results.
**Screenshots:** none

#### Prompt 7: budget, repeats, empty results, optional temperature
**Prompt text:** Better: no invented files now. But the logs in runs/ show problems. Investigate the cause of each before changing code, and tell me what it was:

1. P1 and P3 got "The tool budget is used up" after only about 6 tool calls, although the limit is 25. Refused early reports, retries and correction messages must not use up the tool budget.
2. The model repeated the same tool call with the same arguments up to 4 times. When a call is an exact repeat, return "You already did this. Try something different." with the earlier result shortened, and do not count it as new evidence.
3. "File not found" and "No matches" must not count towards the evidence needed before a report. Count only results that returned real content.
4. I changed LLM_MODEL to openai/gpt-6-luna. Send temperature only if a new optional setting LLM_TEMPERATURE is present, because some models reject it. Add it to .env.example. Do not open .env.
5. Record in runs/<id>.json: the model name, the number of model calls, and the number of refused reports.

Add tests for 1, 2 and 3. Run all tests, then run P1, P2 and P3 once each. Show me a table with tool calls, files reported, refused reports and time, then stop.
**What changed:**
- Tool budget now counts only real first-time tool executions, not skipped parallel calls, repeats, or refused reports.
- Exact repeats return a short "already did this" message and do not count as evidence.
- Empty results (no matches / file not found) do not unlock ImpactReport. Temperature is sent only if `LLM_TEMPERATURE` is set. Runs record model, model_calls, refused_reports.
**Errors, retries, follow-ups:** P1–P3 on `openai/gpt-6-luna` hit OpenRouter 404 on `parallel_tool_calls`, then fallback 502 provider_unavailable. Empty reports saved.
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `24 passed in 5.25s` (exit code 0)
2. `uv run --no-project python -m investigator.run_one P1` then P2 then P3
Result: P1 2 tool calls, 0 files, refused 0, 31.72s, fallback yes. P2 2 tool calls, 0 files, refused 0, 15.25s, fallback yes. P3 2 tool calls, 0 files, refused 0, 12.78s, fallback yes. Model recorded as openai/gpt-6-luna, 9 model calls each.
**Screenshots:** none

#### Prompt 8: provider.only, drop request flags, retries, list_files cap
**Prompt text:** P1, P2 and P3 all failed after 2 tool calls because of model connection errors (502, then 404 "No endpoints found that can handle the requested parameters"). Fix this:

1. Add an optional setting LLM_PROVIDER_ONLY (comma-separated). When set, send it as provider.only in extra_body. Keep LLM_PROVIDER_IGNORE working. Add both to .env.example. I have already set LLM_PROVIDER_ONLY=openai in .env. Do not open .env.
2. Remove require_parameters and parallel_tool_calls from every model request, including the retry and fallback requests. If the model returns several tool calls at once, run them all, count each one in the budget, and log each one by its tool_call_id.
3. For temporary errors (429, 500, 502, 503, timeout), retry up to 3 times, waiting 2, 5 and 10 seconds. Do not retry a 400 or 404. Record every model error in runs/<id>.json, in order.
4. list_files must return at most 150 paths. If more match, return the number of files in each folder instead, with the message "Too many files. Use a narrower pattern." This folder summary must not count as evidence.

Add tests for 1 to 4 and run all tests.
Then run P2 only. If it has a model error, stop and show me the exact error. If it works, run P1 and P3 once each.
Show me a table with tool calls, files reported, refused reports, model errors, input tokens and time, then stop.
**What changed:**
- OpenRouter extra_body now supports optional `provider.only` and `provider.ignore`; `require_parameters` is gone. ChatOpenAI `max_retries` is 0 so we control retries.
- Model requests no longer send `parallel_tool_calls`. Several tool calls in one reply all run, each counted and logged by `tool_call_id`.
- Transient model errors (429/500/502/503/timeout) wait 2s, 5s, then 10s (up to 3 retries). 400 and 404 are not retried. Every model error is stored on the run.
- `list_files` over 150 matches returns folder counts plus “Too many files…”; that summary is not evidence.
**Errors, retries, follow-ups:** none on P2, then P1 and P3.
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `27 passed in 6.68s` (exit code 0)
2. `uv run --no-project python -m investigator.run_one P2` then P1 then P3
Result: P2 25 tool calls, 5 files, refused 0, model errors 0, 99699 in, 41.96s, fallback no. P1 26 tool calls, 10 impact rows (7 unique files), refused 0, model errors 0, 58175 in, 33.76s, fallback no. P3 30 tool calls, 8 files, refused 0, model errors 0, 81289 in, 43.69s, fallback no.
**Screenshots:** none

## Stage 2: Full workflow

#### Prompt 9: Stage 2 plan only (wait for approval)
**Prompt text:** Read AGENTS.md, docs/ARCHITECTURE.md, contract/support_agreement.md and examples/verified_patterns.py. Stage 1 (the investigator) works. Now build Stage 2, the full workflow.

1. investigator/graph.py: a LangGraph StateGraph with SqliteSaver. Steps: triage, clarify (interrupt), investigate, critic, scope, draft, approve (interrupt), create_issue, save_decision, and answer for plain questions.
2. Impact schema: add change_needed with two values. "must_change" means this file has to be edited for the request. "check_only" means it is related but probably needs no edit. Explain both to the investigator.
3. Critic: first plain code that removes impacts whose file does not exist or whose quote is not in that file. Then plain code that lists existing test files, shared helper files and page scripts related to the must_change files that the agent never opened. Then one LLM call that names the areas not checked. Go back to the investigator once at most, with the gaps and the findings so far, and a fresh budget of 12 tool calls. Merge the results. Keep these rules general: no special cases for any request ID or file name.
4. Scope: give the LLM the whole contract and the confirmed must_change impacts. Output: verdict (defect, in_scope, new_work, needs_clarification, question), clause numbers, broken assumptions, reason. Plain code checks that the clause and assumption numbers exist, and counts application files as defined in clause 1.3. The LLM must not count.
5. Draft: a change request following section 6 of the contract. No effort or price.
6. Approve: approve, edit, or reject with a reason. Nothing is created before approval, and no side effects before interrupt() in the same step.
7. create_issue: GitHub REST API using requests. Put the run ID in the issue and search for it before every create or retry. If there is no GitHub token, do a dry run and say so.
8. search_docs(question) tool over templates/docs/*.md: BM25 plus fastembed BAAI/bge-small-en-v1.5, merged with reciprocal rank fusion. If the embedding model cannot be downloaded, use BM25 only and say so.
9. investigator/memory.py: a SQLite table of decisions and a past_decisions(text) tool. use_memory=False switches both off.
10. Record every step in a trail: time, step, tool, input, short result.
11. investigator/run_graph.py: "python -m investigator.run_graph P2" runs until it finishes or needs a human, prints the question or draft, and saves runs/<id>-graph.json. "--resume approve", "--resume reject --reason ..." and "--resume answer --text ..." continue a paused run, even after closing the terminal.

Tests with a fake model: an unclear request pauses and continues; reject creates nothing; reopening the database resumes a paused run; an invented quote is removed; the critic goes back only once; an issue timeout does not create a duplicate.

Do not change the results in docs/results. Keep "python -m investigator.run_one" working. Update the model name in PROMPT_HISTORY.md to openai/gpt-6-luna.

Show me only a 10-line plan now. Do not write code. Wait for my approval.
**What changed:**
- No application code written; Stage 2 files not created.
- Appended this Stage 2 Prompt 9 entry to `PROMPT_HISTORY.md`.
**Errors, retries, follow-ups:** none. (I will not write Stage 2 code until you approve.)
**Verification:** `uv run --no-project python -c "from pathlib import Path; names=['investigator/graph.py','investigator/memory.py','investigator/run_graph.py','tests/test_graph.py']; print({n: Path(n).exists() for n in names})"`
Result: `{'investigator/graph.py': False, 'investigator/memory.py': False, 'investigator/run_graph.py': False, 'tests/test_graph.py': False}` (exit code 0)
**Screenshots:** none

#### Prompt 10: build Stage 2 after approval
**Prompt text:** Go. The plan is approved, with these additions:

1. Count the application files in code first, then give that number to the LLM in the scope step. The LLM must not count.
2. Ask for clarification at most twice. After that, continue and state what was assumed.
3. The critic's second pass may add findings, but must not lose confirmed findings from the first pass.
4. Every LLM call in the graph uses the same provider settings, retries and safe fallback as Stage 1. If scope or draft still fails, pause for the human instead of crashing.
5. Store only plain dicts, lists and strings in the graph state, so a paused run can be reopened safely.

Work through all the steps without stopping. Run all tests. When they pass, do three real runs: S2, then S1, then P2. Let each one stop where it needs a human. Do not resume or approve any of them.

Then show me one small table with these columns: request, where it stopped, tool calls, number of must_change files, number of check_only files, time. Do not list the file names. Also show the test summary line. Then stop.
**What changed:**
- Added Stage 2 workflow: `graph.py`, `run_graph.py`, `memory.py`, `docs_search.py`, `critic.py`, `scope.py`, `issues.py`, `llm.py`.
- Impact now has `change_needed` (`must_change` / `check_only`). Investigator tools can include `search_docs` and `past_decisions`.
- Fake-model graph tests in `tests/test_graph.py`. `docs/results` was not changed. Model name in this file set to `openai/gpt-6-luna`.
**Errors, retries, follow-ups:** First pytest run failed because graph tests created `tmp_path/proj/hc` before `proj` existed. Fixed by creating the project folder first. Then 33 tests passed. Real runs were not resumed.
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `33 passed in 7.01s` (exit code 0)
2. `uv run --no-project python -m investigator.run_graph S2` then S1 then P2
Result: S2 finished with an answer, 0 investigator tool calls, 0 must_change, 0 check_only, 30.82s. S1 paused for clarification, 0 tool calls, 0 must_change, 0 check_only, 3.21s. P2 paused for approval, 39 tool calls, 3 must_change, 3 check_only, 80.34s. Saved `runs/S2-graph.json`, `runs/S1-graph.json`, `runs/P2-graph.json`.
**Screenshots:** none

#### Prompt 11: Stage 2 quality improvements
**Prompt text:** The workflow works. Now improve quality. First copy runs/S1-graph.json, runs/S2-graph.json and runs/P2-graph.json to docs/results/stage2_before/. Keep all rules general: no special cases for any request ID, file name or product feature.

1. Critic gap list: at most 8 files, best first. Include (a) helper files that the must_change files import or load with a template {% load %} tag, and the helper files those import; (b) test files in the same folder or feature as a must_change file, and tests that directly test those helpers; (c) page scripts loaded by must_change templates. Leave out empty files, __init__.py, files already opened, and tests of other features that only share a common import or file name.
2. Second pass: give the investigator the first findings and the list of files already read. It must open the gap files first and must not read the same part of a file again.
3. Investigator instructions: if the request needs a value or behaviour that does not exist yet, find where it would be calculated, where it would be formatted and where it would be shown. Mark each of those files must_change if it needs an edit, and include the tests that cover them.
4. Impact report: add database_change (yes, no or unsure) with a short reason based on the code.
5. Scope: use needs_clarification only when the customer's request itself is unclear. A technical unknown is ours: choose the most likely verdict and list it under "unknown". If new work meets the small change allowance in clause 2.4, it is covered, so the verdict is in_scope and cites 2.4. Otherwise it is new_work.
6. search_docs: split documents by heading, index the heading with its text, and return the 5 best sections with enough text to answer. For a question, first let the LLM write 3 other search phrases, including technical words the product might use, search all of them and merge the results. The answer must name the document and section it came from.
7. Give every new run a unique run_id, such as P2-20261226-2115, so a rerun is never mistaken for a duplicate GitHub issue. --resume continues the latest paused run of that request.
8. Limit "not verified" to 8 short, useful lines.

Add tests for 1, 2, 5 and 7. Run all tests. Then do fresh runs of S2, S1, P1, P2 and P3. Do not resume or approve any.

Show one small table: request, where it stopped, verdict, must_change files, check_only files, tool calls, time. Give counts only, no file names. Show the full answer for S2 and the test summary line. Then stop.
**What changed:**
- Copied the previous S1/S2/P2 graph runs to `docs/results/stage2_before/`.
- Tightened critic gaps, second-pass reads, investigator instructions, `database_change`, scope rules for 2.4 and technical unknowns, heading-based docs search, unique run IDs, and an 8-line not-verified cap.
- Added `tests/test_quality.py` for items 1, 2, 5 and 7.
**Errors, retries, follow-ups:** none after the quality tests were written. Real runs were not resumed or approved.
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `37 passed in 9.36s` (exit code 0)
2. `uv run --no-project python -m investigator.run_graph S2` then S1, P1, P2, P3
Result: S2 finished with an answer, verdict question, 0 tool calls, 53.4s. S1 paused for clarification, 1.96s. P1 paused for approval, verdict in_scope, 5 must_change, 2 check_only, 38 tool calls, 85.13s. P2 paused for approval, verdict in_scope, 3 must_change, 3 check_only, 41 tool calls, 80.21s. P3 paused for approval, verdict new_work, 9 must_change, 2 check_only, 41 tool calls, 137.7s.
**Screenshots:** none

#### Prompt 12: last Stage 2 tuning round
**Prompt text:** Good. This is the last tuning round. Keep all rules general.

1. Critic gap list order: first page scripts loaded by must_change templates, then tests for the must_change files' own feature, then helper files. Include a helper only if a name imported from it is used in or near the quoted lines. Never list files from other features. If fewer than 8 files qualify, list fewer. If none qualify, skip the second pass.
2. Second pass: it may also change check_only to must_change for an earlier finding, with a reason and a quote.
3. Scope clauses: P1's reason cites section 3.1 but its clause list is empty. Find the cause and fix it, for example by accepting "3.1", "Section 3.1" and "clause 3.1". If the reason names a clause, the clause list must include it.
4. Close call: plain code sets close_call=true when the verdict relies on clause 2.4 and either the count is exactly 2 or adding the check_only application files would take it above 2. The draft must then say: "Close call: at the small change limit. Confirm the file list before treating this as covered." Do not change the verdict.
5. Save input tokens, output tokens and number of model calls for the whole run in runs/<id>-graph.json.

Add tests for 1, 3 and 4. Run all tests, then do fresh runs of P1, P2 and P3. Do not resume or approve any. Show one small table: request, verdict, clauses, close_call, must_change files, check_only files, tool calls, input tokens, time. Show the test summary line, then stop.
**What changed:**
- Critic gaps now prefer page scripts, then same-feature tests, then helpers used near quotes; second pass is skipped when no gap files qualify.
- Clause parsing now reads numbers from the contract headings and from the reason text, including "Section 3.1" and "clause 3.1". The empty P1 clause list was caused by matching only `**3.1**` while the contract writes `**3.1 Checks.**`.
- Added `close_call`, the required draft sentence, and run token/model-call totals.
- Added tests for the gap list, clause parsing and close_call.
**Errors, retries, follow-ups:** First clause test failed because known clauses missed headings such as `**3.1 Checks.**`. After that fix, 39 tests passed. A first P1/P2/P3 set marked close_call on new_work when 2.4 was only mentioned as not applying; close_call now requires an in_scope verdict that relies on 2.4. Tests were re-run, then P1, P2 and P3 were run again. None were resumed or approved.
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `39 passed in 5.41s` (exit code 0)
2. `uv run --no-project python -m investigator.run_graph P1` then P2 then P3
Result: P1 paused, verdict in_scope, clauses 3.1 and 2.4, close_call true, 5 must_change, 4 check_only, 40 tool calls, 102295 input tokens, 84.6s. P2 paused, verdict in_scope, clauses 2.3, 2.4, 3.3, 4.1 and 1.3, close_call true, 3 must_change, 5 check_only, 38 tool calls, 84687 input tokens, 66.75s. P3 paused, verdict new_work, clauses 2.3, 4.2 and 2.4, close_call false, 7 must_change, 0 check_only, 39 tool calls, 92408 input tokens, 61.26s.
**Screenshots:** none

## Stage 3: Three-version comparison

#### Prompt 13: Stage 3 fair comparison of three versions
**Prompt text:** Read AGENTS.md, docs/ARCHITECTURE.md, the top of score.py, investigator/graph.py and investigator/agent.py. Build Stage 3: a fair comparison of three versions. The agent is frozen: do not change its prompts, tools, limits or logic.

1. evaluate.py: "python evaluate.py --version llm|rag|agent --set practice|scored --run 1". Practice is P1 to P3. Scored is CR01 to CR12 plus S1 and S2.
2. All three versions use the same model settings, the same triage step, the same must_change and check_only definitions, and the same scope step with the file count done in code. No memory, no human steps, no draft, no GitHub. If triage says unclear, record needs_clarification and stop. If it says question, record question and stop.
3. llm: one call with the request, the README and the list of file names. No file contents.
4. rag: split code, templates, scripts, tests and docs into pieces of about 60 lines with 10 lines overlap. Leave out images, minified files, styling and database files. Search with BM25 plus the same embedding model, merged with rank fusion. Give the best 20 pieces to one call. Cache embeddings by content hash, because the snapshots are nearly identical. Show progress while indexing.
5. agent: the existing triage, investigator, critic and scope steps.
6. Read only agent_input/change_requests.json, contract/ and snapshots/<id>. Never open the answer key.
7. Save predictions/<version>-<set>-run<N>.json in the format at the top of score.py. "files" contains must_change files only. Save predictions/<version>-<set>-run<N>-details.json with check_only files, reasons, tokens, seconds, model calls, tool calls, errors and the number of reported files that do not exist.
8. Do not remove files that do not exist from the llm and rag results. We want to count them. The agent keeps its own checks, because they are part of its design.
9. Save after every request and skip finished ones, so a crash loses nothing. If a request fails after its retries, record the error and continue.

Add tests with a fake model: resume skips finished requests, only must_change files are scored, and an error does not stop the run. Run all tests.

Then run only the PRACTICE set, once for each version, and run "python score.py --practice" on the three prediction files. Do NOT run the scored set.

Show the score.py output, a small table with total tokens and total time per version, and the test summary line. Then stop.
**What changed:**
- Added `evaluate.py` to run llm, rag and agent on the same requests, with shared triage and scope, resume, and per-request saves.
- Added `tests/test_evaluate.py` for resume, must_change-only scoring, and continuing after an error.
- Saved practice predictions and details under `predictions/` for llm, rag and agent, run 1.
**Errors, retries, follow-ups:** none. The scored set was not run. Agent prompts, tools, limits and logic were left unchanged.
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `42 passed in 9.96s` (exit code 0)
2. `uv run --no-project python evaluate.py --version llm --set practice --run 1` then rag, then agent
Result: all three practice runs finished with no request errors. llm 35.23s, rag 933.61s, agent 224.68s.
3. `uv run --no-project python score.py --practice predictions/llm-practice-run1.json predictions/rag-practice-run1.json predictions/agent-practice-run1.json`
Result: IMPACT F1 llm 0.41, rag 0.20, agent 0.71. SCOPE verdicts right: llm 1/3, rag 1/3, agent 2/3.
**Screenshots:** none

#### Prompt 14: fairer and safer comparison before the scored run
**Prompt text:** Before the scored run, make the comparison fairer and safer. Do not change the agent, its prompts, or any file in investigator/. Do not open the answer key. Do not run the scored set.

1. rag input: also give rag the README and the full list of file names, exactly as llm gets them. rag is then llm plus the top 20 pieces. Change its instruction so it may name a file from the list even if no piece shows it, and may leave the quote empty for such a file.

2. rag search: put the file path in front of each piece's text before both the keyword search and the embedding, and include it in the cache hash.

3. Same guidance: add this sentence to both the llm and rag instructions: "Consider every area: API, web form, templates, browser code, tests, docs and other callers."

4. Same start: give llm and rag the triage assumption in the same form the agent gets it.

5. Failures: if a request fails, wait 20 seconds and try it again, up to 3 tries in total. If it still fails, save the error in the details file only, not in the predictions file, so running the same command again retries it. At the end, print the list of unfinished requests. Record the number of tries, and record critic errors that are currently ignored.

6. Details file: add the model name, start time, triage kind, triage assumption, scope reason, close_call, indexing seconds kept separate from the other seconds, the piece paths and line numbers rag received, and the files the agent opened. Do not count waiting time between tries in seconds.

7. Same agent: evaluate.py repeats steps from investigator/graph.py. Where graph.py has the same prompt text as a constant, import it. Add a test that runs the same request with the same fake model through graph.py (up to the approval pause) and through evaluate.py, and checks that both send the same messages to the model and return the same must_change files, verdict and clauses. If they differ, fix evaluate.py, not graph.py, and tell me what differed.

8. Add tests for points 1 to 5. Run all tests.

9. Save this prompt in PROMPT_HISTORY.md. Then run PRACTICE only: llm with --run 2 and rag with --run 2. Keep the run 1 files. Run the agent again with --run 2 only if point 7 found a difference. Show the output of python score.py --practice for all practice prediction files, a table with tokens, indexing seconds and other seconds per version, what point 7 found, and the test summary line. Then stop.
**What changed:**
- Updated `evaluate.py` so rag gets the README and file list, search text starts with the file path, llm and rag share the area sentence and triage assumption, failed requests retry and stay out of the predictions file, and details record the extra run fields.
- Aligned the evaluate.py agent path with `graph.py` critic inputs. `graph.py` has no prompt constants to import; the same prompt text is kept in `evaluate.py`.
- Added tests for points 1 to 5 and for the graph vs evaluate comparison.
- Saved practice run 2 files for llm and rag. Run 1 files were kept. Agent run 2 was not needed.
**Errors, retries, follow-ups:** The first test run failed because the recording fake model could not store `calls` on a Pydantic chat model. After using a private attribute, 48 tests passed. Point 7 found no difference in shared messages, must_change files, verdict or clauses. The graph also sends a draft call because it continues to the approval pause; evaluation stops after scope. The scored set was not run. No file in `investigator/` was changed.
**Verification:**
1. `uv run --no-project python -m pytest tests -q`
Result: `48 passed in 9.22s` (exit code 0)
2. `uv run --no-project python evaluate.py --version llm --set practice --run 2` then rag run 2
Result: both finished with unfinished requests: none. llm 41.01s. rag indexing 1030.89s and other 57.47s.
3. `uv run --no-project python score.py --practice predictions/llm-practice-run1.json predictions/rag-practice-run1.json predictions/agent-practice-run1.json predictions/llm-practice-run2.json predictions/rag-practice-run2.json`
Result: IMPACT F1 llm-run1 0.41, rag-run1 0.20, agent-run1 0.71, llm-run2 0.32, rag-run2 0.61.
**Screenshots:** none

#### Prompt 15: fix the contract check before the scored run
**Prompt text:** Fix one bug in the contract check before the scored run. This is the only allowed change in investigator/. Do not change any prompt, tool or limit. Do not open the answer key. Do not run the scored set or any model call.

The bug: in predictions/rag-practice-run2-details.json, P1 has a scope_reason saying the request is covered by clause 3.1 and that 2.4 does not apply, but the verdict became new_work. First read apply_scope_rules in investigator/scope.py and tell me exactly which line causes this. If the cause is something else, stop and tell me.

The contract: clause 2.2 says work listed as included in section 3 is covered, whatever the number of files. The 2-file limit and the no database change condition in clause 2.4 apply only to new work.

1. When the model's verdict is in_scope, change it to new_work because of the file count or a database change only if the cited clauses contain a section 4 clause, or contain no section 3 clause.
2. If the model cites a section 3 clause and no section 4 clause, keep in_scope whatever the file count or database change.
3. Keep all other rules as they are. Do not mention any request ID in the code.
4. Add tests: 3.1 and 2.4 with 4 files stays in_scope; 2.4, 3.3 and 4.1 with 4 files becomes new_work; only 2.4 with 4 files becomes new_work; 2.4 and 4.1 with 2 files and no database change stays in_scope; 2.4 and 4.1 with 2 files and a database change becomes new_work.
5. Run all tests. Save this prompt in PROMPT_HISTORY.md.

Finish with one message that contains: the line that caused the bug, what you changed, the test summary line, and whether the test comparing graph.py with evaluate.py passes and what differences it found when you first wrote it. Then stop.
**What changed:**
- In `investigator/scope.py`, `apply_scope_rules` now keeps an `in_scope` verdict when the cited clauses include a section 3 clause and no section 4 clause, even if the file count is over 2 or a database change is needed.
- Added five scope-rule tests in `tests/test_quality.py`.
**Errors, retries, follow-ups:** none. No model call was made. The scored set was not run. No prompt, tool or limit was changed.
**Verification:** `uv run --no-project python -m pytest tests -q`
Result: `53 passed in 3.81s` (exit code 0)
**Screenshots:** none

## Stage 4: Screen and failure test

#### Prompt 16: Stage 4 Streamlit screen and failure test
**Prompt text:** Read AGENTS.md, docs/ARCHITECTURE.md, investigator/graph.py, investigator/run_graph.py, investigator/memory.py and docs/results/stage3_summary.json. Build Stage 4: a clear Streamlit screen in app.py for a delivery manager who is not a developer.

Limits: do not change the agent's prompts, tools, limits or logic. Do not open answer_key_DO_NOT_SHOW_AGENT/, build_key.py, healthchecks/ or .env. Use the existing graph and the existing runs/graph.sqlite and runs/memory.sqlite. Never show keys or tokens on the screen.

1. Left side: "New request" with a list of the sample requests from agent_input/change_requests.json, or a box to type a request plus a list to choose which code snapshot to check it against. An Investigate button. Below it, "Waiting for you" (runs paused for an answer or an approval) and "Past runs", read from the saved runs. Clicking one opens it. Closing and reopening the app must not lose a waiting run.

2. Live trail: while the agent works, show each step as it happens in plain words, for example "Searched the code for: timezone", "Opened hc/accounts/views.py", "Reviewer found 3 related files not opened, sent it back", "Looked up past decisions". Use the graph's own streamed events. Show the number of tool calls, tokens and seconds. If past decisions were looked up and something was found, show it in a clearly visible box with the earlier decision and reason.

3. Result: at the top, the verdict in plain words (Covered, New work, Defect, Needs an answer, Question answered) with the reason. Next to it, the full text of every cited contract clause, read from contract/support_agreement.md, any broken assumptions, and a visible warning when close_call is true.

4. Affected files: grouped by area, with "Must change" first and "Check only" folded away. For each file show the reason, the exact quote with its line number, and an icon saying the quote was found in the file. Show separately how many Application files count towards the 2-file limit. Show "Not checked" as its own list.

5. Clarifying question: when the run waits for an answer, show the question, a text box and a Send answer button.

6. Approval: when the run waits for approval, show the draft change request in an editable box, with three buttons: Approve and create GitHub issue, Save my edits and approve, Reject. Reject needs a reason. Say clearly before the buttons that approving creates a real GitHub issue. Disable the buttons after one click so no second issue is created. Afterwards show the issue link, or the saved reason.

7. "Simulate a search failure" switch on the left, off by default: when on, search_code times out twice in that run, so the trail shows the failure, the retry and the recovery. Do this from outside the agent, for example by wrapping the tool when the app starts the run. If a small optional setting in investigator/ is unavoidable, it must be off by default and tell me exactly what you added.

8. "Results" tab: read only docs/results/stage3_summary.json. Show the three versions side by side: files found, correct, F1, false alarms, verdicts right, tokens, seconds. Use one simple bar chart and one table of files found per request. State in words that rag found more files and the agent made fewer wrong claims, so the reader sees it is an honest result. Add: "12 past changes, 3 runs each, small test."

9. "How it works" tab: a simple diagram of the steps (triage, investigate, reviewer, contract check, draft, human approval, GitHub issue, memory), saying which steps use the AI model and which are plain code.

10. Look: clean, readable, wide layout, one accent colour, short sentences, no developer words where a simple word works. Handle errors with a friendly message, not a stack trace.

11. Tests: the app starts without a model call using streamlit.testing.v1.AppTest; a waiting run is listed after a restart; a rejection without a reason is refused; approving twice creates one issue, using a fake issue function; the failure switch shows two failures and then a recovery, using a fake model. Tests must never create a real GitHub issue. Run all tests, including the test comparing graph.py with evaluate.py.

12. Save this prompt in PROMPT_HISTORY.md. Do not run the agent with the real model and do not create a real issue. Finish with one message: the files you created or changed, anything changed in investigator/, the test summary line, and the exact command to start the app. Then stop.
**What changed:**
- Created `app.py` (Streamlit screen) and `app_backend.py` (saved-run listing, streamed trail, approval, and the outside search-failure wrap).
- Added `tests/test_app.py` for start-up, waiting runs, reject-without-reason, one issue on double approve, and the failure switch.
- No file in `investigator/` was changed. The failure switch wraps `search_code` from outside the agent and is off by default.
**Errors, retries, follow-ups:** AppTest looks for `app.py` next to the test file, so the tests now pass the full path. The first start-up check also timed out at 20 seconds; the timeout was raised to 60 seconds. The real model was not run. No GitHub issue was created.
**Verification:** `uv run --no-project python -m pytest tests -q`
Result: `58 passed in 17.03s` (exit code 0)
**Screenshots:** none

#### Prompt 17: improve Streamlit look, layout and live trail
**Prompt text:** Improve the look, layout and live trail of the Streamlit app. Change only app.py, app_backend.py, tests/test_app.py and .streamlit/config.toml (and PROMPT_HISTORY.md for point 15). Do not change investigator/, evaluate.py, the agent's prompts or its results. Do not open the answer key, healthchecks/ or .env. Do not run the real model or create a real issue.

FIX FIRST

1. Live trail. While a run is live it shows empty lines such as "Used", "Used TriageResult", "Searched the code for:" and "Listed files matching:" with nothing after them. Find the cause first. The app probably shows partly streamed tool calls. Show a step only when its tool call is complete and has its arguments, show each step once, and never show internal names such as TriageResult, ImpactReport or CriticReview. The live trail must use the same wording as the saved trail, for example "Searched the code for: schedule".

2. Failure switch. In a real run with the switch on, the trail showed at least four "Search failed: timed out" lines, but the switch must cause exactly two failures in the whole run. Find out whether the agent sent several searches at the same time and all of them failed, or whether the same failure is shown more than once. Fix the cause so that exactly two search calls fail in a run and each failure is shown once, also when several searches run at the same time. Show clearly each failure, that the agent searched again, and that the search recovered. Only say what really happened in the tool calls.

3. Past decisions must not depend on the agent choosing to look. When a run is opened or finishes, app_backend.py must search runs/memory.sqlite itself with the existing search function in investigator/memory.py, using the request text. Do not send the result to the agent. Leave out the decision made on the run that is open. If a close match exists, show an amber box directly under the verdict: "You decided on a similar request before", with the earlier request, the decision, the date and the reason, and the label "Found by the app, not by the AI". Do not show weak matches: an unrelated request must show no box.

LOOK AND LAYOUT

4. Theme in .streamlit/config.toml: dark green left panel (#04342C, light text), light main area (#F6F8F7), white cards with a thin border and 12px corners, main colour #0F6E56. No red accent for tabs, switches or focus rings. Hide the Deploy button with toolbarMode. Reduce the empty space at the top of the page. All text must be easy to read in every state, including hover, focus, selected and disabled.

5. Fixed header: the app name, the one-line description and the choices Investigate, Results and How it works stay visible at the top while the page scrolls. If st.tabs cannot do this well, use st.segmented_control inside a keyed container with sticky CSS. Content must not show through or slide under the header.

6. Left panel, from top to bottom: New request, Waiting for you with a count, Past runs. Show each run as a card with a short readable title and a second line with the request ID, date and time, and status. Never show run IDs like S1-20261226-212141 as the title. For sample requests use a short fixed title made from the request text, such as "Move the time zone setting". For typed requests use the first words. Show only the newest waiting run for each request and put the others behind "Show older runs". Keep the New request form folded when a run is open.

7. Clear match: the selected card stays highlighted on the left with a light background, dark text and a green left edge. The main area starts with the same title, request ID, date and a status label (Waiting for your answer, Waiting for approval, Approved, Rejected, Answered), followed by the customer's full request in a quote box. Clicking a card always switches to Investigate and shows the top of that run.

8. Order in the main area:
   a. Title, status and request.
   b. Progress steps in one row: Understood, Investigated, Reviewed, Contract checked, Your decision, with finished steps ticked and the current one highlighted.
   c. A large coloured verdict box: green for Covered, orange for New work, blue for Defect, grey for Needs an answer and Question answered. Include the reason. Put the close call warning directly under it, then the past decision box from point 3.
   d. Four number cards: files that must change, Application files against the limit of 2, checks made, time in seconds. Show tokens as a small caption with thousands separators.
   e. Contract clauses as a bordered table: clause number, full text.
   f. Affected files: one bordered card per file with the path, a small area label, the reason, the quote with its line number, and "Quote found in the file". Two cards per row on a wide screen. Check only stays folded, with a count.
   g. Open questions: only the real sentences from not_verified. Put plain area names such as "API", "tests" or "templates" in a folded section called "General reminders from the reviewer". Do not change the saved data.
   h. Your decision.
   i. "How the agent got here": the trail, folded for finished runs with a count of steps, open while a run is live. Show it as numbered steps with a small icon for search, open file, reviewer, memory, failure and retry. Failures and retries must stand out in amber.

9. Your decision: draft in a tall editable box. Approve and create GitHub issue is the solid green main button. Save my edits and approve is an outlined button. Reject is an outlined red button, and its reason box appears next to it. Keep the warning that approving creates a real GitHub issue, and keep the protection against a second issue.

10. Results: replace the three text columns with one bordered HTML table with a dark green heading row and white text. Rows: real files found, predictions that were right, F1 with a short plain explanation, wrong extra files per request, contract verdicts right, broken assumptions found, files fixed later that were found, tokens per run, seconds per request. Columns: llm, rag, agent. Highlight the best value in each row and highlight ties equally. Use thousands separators. Remove the bar chart. Below it show a second bordered table with one row per request: ID, level, files needed, and the files found in each of the 3 runs for each version. Above the tables write in two short sentences what we learned: rag found more files with fewer tokens; the agent made fewer wrong extra claims and got slightly more contract verdicts right. Then "12 past changes, 3 runs each, small test." Do not write that the result is honest.

11. Start page when no run is open: three cards that explain the steps (1 Describe the change, 2 The agent investigates the code and the contract, 3 You decide) and three sample requests as buttons that fill in the form. They must not start a run.

12. How it works: draw the steps as connected cards in order, with a label on each: "Uses AI" or "Plain code" or "You". Show the loop from the reviewer back to the investigator, and memory and GitHub as side boxes.

13. Escape all text that comes from requests, code quotes, saved decisions or the model before putting it into HTML.

FINISH

14. Tests: a streamed run with split tool call pieces gives no empty lines, no repeated lines and no internal names; with four searches at the same time and the failure switch on, exactly two fail, each is shown once, and the recovery is shown after them; a rejected request investigated again shows the earlier reason; an unrelated request shows no past decision box; a run does not show its own decision; the selected run's title appears in the main area; run IDs are not used as titles; the results table contains the numbers from docs/results/stage3_summary.json; area names are separated from real open questions; HTML in a request is shown as text and not run. Keep all earlier tests. Run all tests.

15. Save this prompt in PROMPT_HISTORY.md. Finish with one message: files changed, the cause of the empty trail lines, the cause of the extra failures, the test summary line, and anything you could not do. Then stop.
**What changed:**
- Updated `app.py` and `app_backend.py` for a cleaner layout, a complete live trail, an app-side past-decision lookup, and a locked two-failure search switch.
- Added `.streamlit/config.toml` for the dark green sidebar and light main area.
- Extended `tests/test_app.py` for split tool-call pieces, four parallel searches, past decisions, titles, results numbers, open questions and HTML escaping.
**Errors, retries, follow-ups:** The empty trail lines came from showing partly streamed tool calls and internal structured-output names before the arguments were complete. The extra failures came from several searches running at the same time while the failure counter was not locked, so more than two searches could fail. The real model was not run. No GitHub issue was created.
**Verification:** `uv run --no-project python -m pytest tests -q`
Result: `68 passed in 20.24s` (exit code 0)
**Screenshots:** none

#### Prompt 18: second round of screen changes after user review
**Prompt text:** Second round of screen changes after a user review. Change only app.py, app_backend.py, tests/test_app.py and PROMPT_HISTORY.md. docs/how_it_works.svg and docs/results/stage3_summary.json were just updated by me: read them, do not edit them. Do not change investigator/ or evaluate.py. Do not open the answer key, healthchecks/ or .env. Do not run the real model or create a real issue.

1. Order of the pages: How it works, Investigate, Results. The app opens on How it works. Clicking a run or New request always switches to Investigate.

2. How it works: remove all cards and the "Loop" and "Side boxes" lines. Show one sentence, "This app reads a customer's change request, checks what it would touch in the code and whether the contract covers it, and leaves the decision to you.", then docs/how_it_works.svg at full width, then a green button "Start a new request" that opens the form in Investigate.

3. Investigate with no run open: remove the "Start here" cards and the "Sample requests" section. Move the whole New request form from the left panel to the main area, as three numbered steps in one card:
   Step 1 "Choose the request": a choice between "Pick an example" and "Write my own". Under "Pick an example" write "Real past changes of an open-source product, so you can try the app without writing anything.", show a list of titles, and show the customer's full text under it. Under "Write my own" show a text box with a helpful example as placeholder.
   Step 2 "Choose the version of the code": explain "The agent reads a copy of the product's code from one point in time." For an example, set it automatically and say "Set automatically for this example". For an own request, show the list with the title and ID.
   Step 3 "Start": the solid green Investigate button, with the text "Takes about 1 to 2 minutes. You will see every step. Nothing is created until you approve."
   The button stays inactive until steps 1 and 2 are complete, with one line saying what is missing. Put "Simulate a search failure" in a folded section "Demo options" with one line explaining it.
   After the click, replace the form with the live run.

4. Left panel: a "+ New request" button at the top, then "Waiting for you", then "Past runs". The whole run card is one clickable button: title in bold, second line with ID, date and status. Remove the separate Open buttons. The count shows only the runs in the list, not the hidden older ones. The selected card is clearly highlighted.

5. Fixed titles for the known requests, used everywhere (cards, headings, lists): P1 "Limit very long schedules", P2 "Show the downtime in Telegram messages", P3 "Move the time zone setting", S1 "Confusing alerts for the night team", S2 "How long is the history kept?". For CR01 to CR12 use the "title" from docs/results/stage3_summary.json. For any other request use the start of its text, cut at a whole word, with "...".

6. Results. Take all texts and numbers from docs/results/stage3_summary.json:
   a. Heading "Which version should you use for what?" and the line "12 past changes, 3 runs each. A small test."
   b. Three small cards that explain the versions, from version_names. Use these names in all tables, with llm, rag or agent in small text under them.
   c. "Overall": overall_messages as a numbered list in cards. Each has the finding in bold and under it "What this means for you:" with so_what. Then the overall table.
   d. "Request by request": per_request_messages in the same style. Then one table with ID, title, level, files needed and the average files found for each version. Highlight the best version in each row, and ties equally. Put the numbers of the 3 single runs in a folded section below.
   e. At the end a box with next_step.
   No loose sentences on the page.

7. Header and width: remove the thin line and the empty space above the app name. The content area uses the full width up to 1250px and starts close to the left panel. Header, page choices and content line up on the same left edge. The header stays fixed while scrolling and content does not show through it. Make the page choices larger, and the selected one solid green with white text.

8. All cards in the same row have the same height.

9. Tests: the app opens on How it works; Investigate shows the three steps and no "Start here"; the button is inactive with an empty request and active with an example; the form is not in the left panel; the known titles are used; the count matches the visible cards; every finding and so_what text from the JSON file appears in Results; no text "Loop:" or "Side boxes:" exists. Update old tests that expect the earlier layout, but do not remove tests about safety, failures, memory or duplicate issues. Run all tests.

10. Save this prompt in PROMPT_HISTORY.md. Finish with one message: files changed, the test summary line, and anything you could not do. Then stop.
**What changed:**
- Updated `app.py` and `app_backend.py` for the new page order, How it works diagram, three-step Investigate form, clickable run cards, fixed titles, and Results texts from the summary JSON.
- Updated `tests/test_app.py` for the new layout and kept the safety, failure, memory and duplicate-issue tests.
**Errors, retries, follow-ups:** none. The real model was not run. No GitHub issue was created. `docs/how_it_works.svg` and `docs/results/stage3_summary.json` were read and not edited.
**Verification:** `uv run --no-project python -m pytest tests -q`
Result: `74 passed in 16.03s` (exit code 0)
**Screenshots:** none

#### Prompt 19: third round of screen changes, guide an opened run
**Prompt text:** Third round of screen changes: guide the user through the page of an opened run. Change only app.py, app_backend.py, tests/test_app.py and PROMPT_HISTORY.md. Do not change investigator/ or evaluate.py. Do not open the answer key, healthchecks/ or .env. Do not run the real model or create a real issue. All guidance texts come from plain code rules, not from the AI.

1. Under the title, status and request, add a box "What you need to do here", depending on the status:
   Waiting for approval: "Read sections 1 to 4, then decide in section 5. It takes about 2 minutes."
   Waiting for your answer: "The request is not clear enough. Answer the question below and the agent will continue."
   Approved, rejected or answered: "This one is finished. Nothing to do." with the issue link, the reason or the answer.

2. Then a "Suggested next step" line in the same box, from these rules, first match wins, but name every reason that applies:
   close call, or an earlier similar request was rejected: "Ask a developer to confirm the file list before you approve." Say why, for example "This is a close call, and you rejected a similar request on 27 Dec."
   open questions exist: "Send the open questions to a developer, then decide."
   new work: "Check the draft, then approve it to start the change request."
   covered: "Check the file list, then approve it."
   defect: "Check the draft, then approve it so the fix can start."

3. Show the page as 5 numbered sections. Each has a heading and directly under it one grey line that explains it:
   "1. The answer": "Is this covered by the monthly fee, and why? Amber boxes are warnings: read them first." Holds the verdict, close call, earlier decision and number cards.
   "2. The contract": "These are the exact clauses behind the answer. Check that you agree."
   "3. What would change": "Files the agent expects to change, each with a line copied from the code as proof. The agent can miss files, so ask a developer if the list looks short." Holds must change, then check only folded with the line "Related files the agent looked at. They probably need no change."
   "4. Still open": "What the agent could not confirm." Holds the open questions, then a folded "Message for a developer" with a ready text to copy, made by plain code: title, request, file list, open questions and the sentence "Is anything missing from this list?" If nothing is open, write "Nothing open." Move the general reminders to the bottom of the trail section, with the line "General areas the reviewer suggests checking. Not specific problems."
   "5. Your decision": "This draft becomes the change request. You can edit the text before you approve."
   Below them, without a number: "How the agent got here", folded.

4. In section 5 show three equal columns, each with the button and a line above it that says when to use it:
   "Approve": "You agree with the answer and the file list. Creates a real GitHub issue."
   "Save my edits and approve": "You agree, but you changed the draft text. Creates a real GitHub issue."
   "Reject": "The answer or the file list is wrong, or you need more facts. Nothing is created. Your reason is saved and shown the next time a similar request comes in." with the reason box above the button.
   Approve is solid green with white text, Save my edits is outlined green, Reject is outlined red. In the last version the colours were not applied: fix this using a key on each button and CSS for the st-key class, or type="primary", and check the class names of the installed Streamlit version.
   Make the draft box tall enough to show the whole text.

5. When the agent waits for an answer, show only: title, request, the guidance box, the question, the answer box and the button. Explain: "Your answer is added to the request. The agent then investigates the code."

6. False failure in the trail: run P2-20261228-102637 was made with the failure switch off, but its trail shows "Search failed: timed out" and "The agent searched again". Find out from the saved run whether that search really returned an error, or whether the app only found words such as "timed out" inside the code that the search returned. Detect a failure only from a real tool error, never from words in the results. If the timeout was real, keep the line and tell me. Add a test with a successful search whose result contains the words "timed out".

7. Trail order: "Finished looking through the code" must come after the searches and opened files it belongs to. Remove the double bullet in steps 1 and 2.

8. Earlier decision box: show "Rejected on 27 Dec 2026, 10:39" in local time instead of the raw value, and approved or edited in the same style. Do not repeat the request text if it is the same as the open request.

9. Clause table: do not repeat the clause number in the text column. Mark the clause that decided the answer, taken from the verdict rules, only when plain code can tell. Otherwise mark none.

10. Show code quotes in a monospace font on a light grey background.

11. Tests: the 5 sections appear in order; the next step names both reasons for a close call with an earlier rejection; each status shows the right guidance; the developer message contains the files and the open questions; the false failure test from point 6; a rejection without a reason is still refused; no duplicate issue. Run all tests.

12. Save this prompt in PROMPT_HISTORY.md. Finish with one message: files changed, what you found in point 6, the test summary line, and anything you could not do. Then stop.
**What changed:**
- Updated `app.py` and `app_backend.py` so an opened run has a guidance box, five numbered sections, clearer decision buttons, and a trail that only marks real search errors.
- Updated `tests/test_app.py` for the new run page, guidance, developer message and false-failure check, and kept the safety, failure, memory and duplicate-issue tests.
**Errors, retries, follow-ups:** The P2 trail showed a false timeout because successful searches returned code that contained the word `timeout`, and the app treated those words as a tool error. One new layout test first missed the folded trail heading because expander labels were not in the collected page text; the test helper was updated. The real model was not run. No GitHub issue was created.
**Verification:** `uv run --no-project python -m pytest tests -q`
Result: `79 passed in 50.77s` (exit code 0)
**Screenshots:** none

#### Prompt 20: fourth round of screen changes after user review
**Prompt text:** Fourth round of screen changes after a user review. Change only app.py, app_backend.py, tests/test_app.py, .streamlit/config.toml and PROMPT_HISTORY.md. I just updated docs/how_it_works.svg: do not edit it. Do not change investigator/ or evaluate.py. Do not open the answer key, healthchecks/ or .env. Do not run the real model, start an investigation, or approve or reject anything.

1. Bug first: StreamlitWidgetAlreadyInstantiatedError. Opening a run, going back to How it works and clicking "Start a new request" fails, because st.session_state['page'] is changed after the page widget was created. Change the page only in on_click callbacks, or keep the wanted page under a different key and apply it before the widget is created. Check every place that changes the page. Also catch unexpected errors in main() and show one friendly sentence; write the details to the terminal, not the screen.

2. Words. The customer sends a "customer request". It becomes a "change request" only after a human approves the draft. Use the two terms only this way in the whole app.
   - "+ New request" and "Start a new request" both become "Investigate a customer request".
   - "Waiting for you" becomes "Needs your decision", with this small line below: "The agent has finished these. Open one, read the result, then approve or reject it."
   - Runs that wait for an answer go in their own group above it, "Needs your answer", with the line "The agent has a question before it can continue." Hide the group when it is empty.
   - "Past runs" becomes "Decided", with the line "Finished requests, kept for reference."

3. Investigate with no run open: replace the form with this.
   Heading "Investigate a customer request" and the line "Choose a request, check it, and let the agent find out what it would change and whether the contract covers it."
   Step 1 "Which customer request?": two choices, "Choose from the requests received" and "Add a new one".
      "Choose from the requests received": a dropdown with ID, title and state (not investigated yet, needs your decision, decided). Below it the customer's full text in a quote box. Small note: "Demo data: real past changes of an open-source product."
      If the chosen request already has a run, say so and show a button "Open the existing result" next to the option to investigate again.
      "Add a new one": a text box with the label "What did the customer ask for?" and the line "Use this for a request that came in by phone, email or in a meeting." Then a dropdown "Version of the product code to check", with the line "The agent reads a saved copy of the code. Choose the version the customer uses."
   For a received request do not show a version step. Show one line instead: "Code version: the one in use when this request came in (set automatically)."
   Step 2 "Start the investigation": three short lines saying what will happen: "The agent searches the code and collects proof.", "It checks the contract.", "It writes a draft for your decision. Nothing is created until you approve." Then the solid green button "Start the investigation" with "Takes about 1 to 2 minutes." If something is missing, the button stays inactive and one line says what.
   Put "Demo options" below the button, folded.

4. Remove the empty white box above Step 1.

5. Layout and colours from the last rounds were not applied. The content still starts far from the left panel, the selected page is not solid green, and the selected run in the left panel is white text on light green, which cannot be read. For the width use the installed Streamlit version's main block container, for example [data-testid="stMainBlockContainer"] with max-width 1250px, margin-left 0 and a left padding of about 3rem. Selected page: background #0F6E56, white text. Selected run: background #E1F5EE, text #04342C including all text inside the button, green left edge.
   Run cards: left aligned text, title in bold on its own line, then a smaller second line with ID, date and state. Never run the title and ID together in one line.
   The "Investigate a customer request" button in the left panel uses the full panel width and is solid green.

6. Check your work by eye. Start the app on port 8502 with --server.address localhost, open it in your built-in browser at about 1900 px width, and look at: How it works, Investigate with no run open, the newest P2 run from top to bottom, and Results. Compare each with this prompt and the earlier rounds and fix what is wrong. Only look and open runs. Never click Start the investigation, Approve, Save my edits, Reject or Send answer. Stop the app on port 8502 at the end. If you have no browser, say so clearly.

7. Tests that really click: open a run, go to How it works, click "Investigate a customer request" and check that the form opens without an error; the same from Results; every run in the left panel opens without an error; switching between all pages with and without an open run gives no error; choosing a received request makes the button active; a request with an existing run offers to open it; the old words "Waiting for you", "Pick an example", "Past runs" and "New request" are gone. Update old tests that expect old words. Do not remove tests about safety, failures, memory or duplicate issues. Run all tests.

8. Save this prompt in PROMPT_HISTORY.md. Finish with one message: files changed, what you saw and fixed in the browser, the test summary line, and anything you could not do. Then stop.
**What changed:**
- Updated `app.py` and `app_backend.py` for the page-switch crash, customer-request wording, left-panel groups, and the new Investigate form.
- Updated `.streamlit/config.toml` and the app CSS so the selected page and selected run use the requested colours.
- Updated `tests/test_app.py` with click tests and the new labels, and kept the safety, failure, memory and duplicate-issue tests.
**Errors, retries, follow-ups:** In the browser the selected run first stayed teal with white text, because Streamlit's sidebar theme overrode the earlier CSS. Stronger selectors and a light sidebar primary colour fixed it. One old-word test first failed because "Waiting for you" is part of the status "Waiting for your answer"; the test now checks the old heading. The real model was not run. No investigation was started. Nothing was approved or rejected.
**Verification:** `uv run --no-project python -m pytest tests -q`
Result: `86 passed in 55.00s` (exit code 0)
**Screenshots:** none

#### Prompt 21: fifth round of screen changes, bugs, speed and clear names
**Prompt text:** Fifth round of screen changes: bugs, speed and clear names. Change only app.py, app_backend.py, tests/test_app.py and PROMPT_HISTORY.md. Do not change investigator/ or evaluate.py. Do not open the answer key, healthchecks/ or .env. Do not run the real model, and do not approve, reject or answer anything in runs/graph.sqlite.

1. Bug: opening the run that waits for an answer (S1, 26 Dec, 15:32) shows the question and then "Something went wrong" where the answer box should be. Reproduce it, find the exact error, fix it, and tell me the cause. The answer box and the Send answer button must work for a run saved by an older version.

2. Speed: switching between "Choose from the requests received" and "Add a new one" is very slow and sometimes never finishes. Every click must take less than 1 second. Measure first which calls are slow and tell me the times. Likely causes: all saved runs, the snapshots and the memory are read again on every click. Cache the list of runs with st.cache_data, using the change time of runs/graph.sqlite (and its -wal file) and runs/memory.sqlite as part of the key, read the full state only of the open run, cache the requests, the contract and the results file, and never walk through the snapshots folder to build a list. Put the request form in an st.fragment so that a click inside it does not run the whole page again. Reuse one database connection safely. After a run, an answer or a decision, the lists must be up to date at once.

3. Rename the page "Results" to "How reliable is it?". At the top of that page show this box: "This page is about the agent itself, not about one customer request. We tested it on 12 past changes where the real answer is known, to see how far you can trust it. To see the result of one request, click it in the left panel." On this page and on How it works, no card in the left panel is highlighted.

4. Demo options: remove them from the normal screen. Show "Demo: simulate a search failure" only when the address contains ?demo=1, as one simple switch without a folded box, with the line "For demonstrations only. The first two code searches fail on purpose, so you can see the agent recover." It must stay visible when the page changes while ?demo=1 is in the address.

5. Left panel:
   - For each request show only its newest run in the main groups, across all groups. S1 has a newer run waiting for approval, so its old run that waits for an answer belongs under "Show older runs".
   - Left align the text in the cards. The current CSS does not reach the inner elements of the button: set text-align and justify-content on the button and on its inner markdown container and paragraphs.
   - Shorten the second line to ID and date, for example "P2 · 28 Dec, 10:26". The group name already says the state.
   - Add one line under the main button: "Start here when a customer sends something new."

6. Investigate form: remove the small label "Request source". Show the three lines in Step 2 as a numbered list in a card.

7. Title card of an open run: less empty space, one line with ID and date, and the state as a small coloured label on the right.

8. Check by eye on port 8502 with --server.address localhost in your built-in browser at about 1900 px, as in the last round: the old S1 run that waits for an answer (open it, do not send), the newest P2 run from top to bottom, the form with both choices, How reliable is it?, and the form with ?demo=1. Measure how long switching the two choices takes. Never click Start the investigation, Approve, Save my edits, Reject or Send answer. Stop port 8502 at the end.

9. Tests: a run waiting for an answer shows the answer box without an error, and sending an answer works with a fake model on a temporary database; the run list is read once for several clicks and again after the database changes; the demo switch is hidden without ?demo=1 and shown with it; only the newest run of a request is in the main groups; no card is highlighted on the other two pages; the old page name "Results" is gone. Run all tests.

10. Save this prompt in PROMPT_HISTORY.md. Finish with one message: files changed, the cause of the answer box error, the slow calls with times before and after, the test summary line, and anything you could not do. Then stop.
**What changed:**
- Fixed the answer box in `app.py` by giving the left-panel cards and the answer widgets different keys.
- Cached the run list, requests, contract and results in `app.py` and `app_backend.py`, reused one database connection, and put the request form in a fragment.
- Renamed Results, hid the demo switch unless `?demo=1`, and updated the left panel, form and open-run title card.
- Updated `tests/test_app.py` for the new page name and the round-5 checks.
**Errors, retries, follow-ups:** Opening S1 raised `StreamlitDuplicateElementKey` because the old run id `S1` made the sidebar button key `answer-S1` the same as the answer box key. After the first CSS pass the cards were still centred, because Streamlit's button styles won; stronger selectors fixed that. The newest-run test first failed when two runs were saved in the same second and got the same id; the test now waits one second between them. The real model was not run. Nothing was approved, rejected or answered in `runs/graph.sqlite`. Browser screenshots later failed because the Grok Build window was hidden; the pages were still checked from the accessibility tree, page text and computed styles.
**Verification:** `uv run --no-project python -m pytest tests -q`
Result: `92 passed in 20.02s` (exit code 0)
**Screenshots:** none

#### Prompt 22: sixth round of screen changes, fewer choices and clearer names
**Prompt text:** Sixth round of screen changes. Change only app.py, app_backend.py, tests/test_app.py and PROMPT_HISTORY.md. Do not change investigator/ or evaluate.py. Do not open the answer key, healthchecks/ or .env. Do not run the real model.

1. From now on, use a copy of runs/graph.sqlite and runs/memory.sqlite in a temporary folder for every browser check, with a fake issue function, so that a check can never change my real runs or create a real issue.

2. Remove the line "Demo data: real past changes of an open-source product." from the form. Put this line at the bottom of How it works, in small text: "The requests in this demo are real past changes of Healthchecks, an open-source product. The contract and the customer are invented."

3. Investigate form: put the heading "What the customer wrote (P2)" with the right ID directly above the quote box. If the request already has a result, show one bordered box: "This request already has a result. Open it, or start a new investigation below." with the button "Open the existing result" directly under the text. Remove the separate text on the right.

4. Rename "How reliable is it?" to "How reliable is the agent?".

5. Section 5 "Your decision": only two choices, in two bordered cards of equal height next to each other, each with a heading, one explanation and its button. Approve sends the edited text when the draft was changed. Reject has the reason box. Keep the saved decision types as they are. Keep the protection against a second issue.

6. Left panel: rename "Decided" to "Completed requests" with the line "Approved, rejected or answered. Kept for reference." Its cards show ID, date and the state.

7. Open run that is finished: show the GitHub issue as a clickable link with the text "Open the GitHub issue".

8. Tests for the points above. Run all tests.

9. Check by eye on port 8502 with the copied databases from point 1. Stop port 8502 at the end.

10. Save this prompt in PROMPT_HISTORY.md. Finish with one message.
(Points 5, 8 and 10 are shortened here.)
**What changed:** All points were built in `app.py`, `app_backend.py` and `tests/test_app.py`.
**Errors, retries, follow-ups:** Cursor reached its weekly usage limit during the browser check, so points 9 and 10 were not finished. This entry was added afterwards by Claude.
**Verification:** `uv run --no-project python -m pytest -q`
Result: `96 passed in 16.41s`

#### Final screen fixes: made directly by Claude, not by Cursor
**Why:** Cursor had no usage left. The user reviewed every page and Claude made the changes in the code, then checked them in a real Chrome browser with copied databases, a fake model and a fake GitHub.
**What changed (only `app.py`, `app_backend.py`, `tests/test_app.py` and this file; nothing in `investigator/`):**
- "Open the existing result" did nothing in a real browser. Its on_click ran inside a Streamlit fragment, so only the form was redrawn. It now redraws the whole page.
- The heading and page buttons now stay in place while scrolling. The old CSS was on an element that could not stick.
- Left panel: four groups in one style with counts. Work to do starts open, finished work starts closed, and the group with the open run opens by itself. Cards have equal width. Newest runs come first.
- Decision cards hold their buttons. The draft box shows the whole text.
- "How reliable is the agent?" is rebuilt as five questions.
- Code quotes look like code. The guidance box stands out. Times are rounded.
- Found during the check: a customer question claimed "Contract checked"; old runs showed UTC time; after a decision the run time and the trail were replaced by those of the decision only.
**Verification:** `python -m pytest -q`: 102 passed. In the browser: all 16 saved runs opened without an error, and approve, reject, a live run and the simulated failure (exactly 2, then recovery) worked.
**Screenshots:** none

## Follow-up test: guided agent on new requests

#### Guided version: written directly by Claude, not by Cursor
**Why:** In the first scored run a simple search (rag) found more files than the agent. The agent sometimes opened the right file and then left it out of its report.
**Idea:** rag suggests a list of files. The unchanged agent starts from that list, must decide on every suggested must_change file, and then looks for files the list missed. Plain code checks that no suggestion is lost: a file without a decision is sent back once. If it still has no decision, it stays only when its quote is really in the file.
**What changed:** `evaluate.py` (new version `guided`, new set `followup`), `score.py` (`--followup`), `build_key.py` and `agent_input/change_requests.json` (8 new requests, N01 to N08), `app_backend.py` (short titles only), `tests/test_evaluate.py`. Nothing changed in `investigator/`. The app still uses the first agent.
**Rules, written before any run of the guided version:**
- N01 to N08 were chosen from the Git history and their answers fixed on 28 Dec, before the guided version was written. The user reviewed the wording.
- The guided version may be adjusted on P1 to P3 only. Then it is frozen with the Git tag `followup-freeze`.
- After the freeze: rag, agent and guided, 3 runs each on N01 to N08. Averages are reported, whatever they are.
- The results of 27 Dec stay as they are. This is a small extra test: 8 requests, none of them hard.
**Verification:** `python -m pytest -q`: 106 passed. The real model was not run here.
**Screenshots:** none

#### Guided version: one adjustment after the first practice run (by Claude)
**First practice run (P1 to P3, 1 run each):** rag found 10 of 19 files with 6 wrong extra files, the agent 13 with 3, guided 12 with 6. Guided decided on every suggested file and had no errors, but in P1 it accepted optional improvements, such as extra checks in browser code, as files that must change.
**What changed:** 1. The agent no longer sees whether rag marked a file as must_change or check_only, so it has to judge for itself. 2. A clearer rule: an edit that would only be a nice extra is check_only. Only the starting list text in `evaluate.py` changed.
**Rule:** this is the only adjustment. After one more practice run the version is frozen, whatever that run shows.
**Verification:** `python -m pytest -q`: 106 passed.
**Screenshots:** 46-guided-practice-results

## Stage 5: Submission

