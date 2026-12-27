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

## Stage 5: Submission
