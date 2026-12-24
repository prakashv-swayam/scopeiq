# Change Impact Investigator: starter kit

15 real changes from the open-source project Healthchecks: 3 for practice, 12 for scoring.

## Start here
1. `SETUP.md`: get your laptop ready.
2. `contract/support_agreement.md`: the fictional contract.
3. `docs/FRAMEWORK.md` and `docs/ARCHITECTURE.md`: what we are building.
4. `docs/BUILD_PROMPT.md`: paste into your coding agent, one stage at a time.

## About the test data
`make_snapshots.py` creates `snapshots/CR01` and so on: the project as it was just before each change, with no Git history.

## Scoring
1. For each request in `agent_input/change_requests.json`, let your version look only inside `snapshots/<id>`.
2. Save its answer as `predictions/<version>.json`:

       {"CR01": {"files": ["hc/api/views.py"], "verdict": "in_scope", "clauses": ["3.1"], "assumptions": ["A2"]}}

3. Score it:

       python score.py predictions/llm.json predictions/rag.json predictions/agent.json

`python keyword_baseline.py` creates a no-AI keyword search result to compare against.

## Rules that keep the test honest
- Tune prompts on P1 to P3 only (`score.py --practice`). Don't adjust them by looking at CR01 to CR12 misses.
- Never give the agent the folder `answer_key_DO_NOT_SHOW_AGENT`, the `healthchecks` clone, or web search during scoring. The real commits are public.
- Tell your coding agent (Codex, Claude Code) not to open the answer key either.
- Use the same LLM and the same output format for all three versions.
- Ask for existing files only. New files are listed in the key for information but are not scored.

## Known limits (say these in your write-up)
- The contract and its scope answers are invented. S1 and S2 are invented requests that test scope only.
- Always answering "new_work" gets 8 of 14 verdicts right, so a good verdict score must be well above that.
- The key is what the developers changed, not proof of everything that should have changed. Review false alarms by hand.
- 12 changes is a small sample. Treat small differences between versions as noise.
- The requests were rewritten from commit messages; no real customer wrote them.
- CR12 is from June 2025, so a model may remember it from training. The rest are from December 2025 onwards.
- Not scored: changelog, styling, images, auto-generated pages, and two edits that only changed spacing or a comment.
