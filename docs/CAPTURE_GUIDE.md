# What to capture, and when

**Screenshot on Windows:** `Win + Shift + S`, select the area, open the pop-up and save it.
**Save in:** `docs/screenshots/`, named with the number below, for example `07-p1-trail.png`.
**Never show:** API keys, `.env`, promo codes, the answer key folder.

**★ = must have.** The others are useful if you have time.

## Setup (optional)
- [ ] **01** `check_setup.py` output ending in READY
- [ ] **02** Project folder open in Cursor, with the file list visible

## Stage 1: Tools and investigator
- [ ] ★ **03** Stage 1 prompt pasted in Cursor
- [ ] ★ **04** Cursor's 10-line plan, before it writes code
- [ ] **05** Cursor creating or editing a file (diff view)
- [ ] ★ **06** Tests passing in the terminal
- [ ] ★ **07** P1 run: the agent's search steps, one after another
- [ ] ★ **08** P1 final report: files with reasons and quotes

## Stage 2: Full workflow
- [ ] ★ **09** Stage 2 prompt and plan
- [ ] ★ **10** Tests passing
- [ ] ★ **11** S1 (vague request): the agent stops and asks a question
- [ ] ★ **12** P2: paused, waiting for approval
- [ ] **13** Rejecting with a reason: nothing is created
- [ ] **14** Critic removing weak evidence or sending the agent back

## Stage 3: Three-version comparison
- [ ] ★ **15** Practice scores BEFORE you improve the prompt. Easy to forget, impossible to recreate later
- [ ] ★ **16** The prompt change you made (diff view)
- [ ] ★ **17** Practice scores AFTER the change
- [ ] ★ **18** Git commit that freezes the prompts, before the scored run
- [ ] ★ **19** Final results: llm, rag and agent side by side

## Stage 4: Screen and failure test
- [ ] ★ **20** App main screen
- [ ] ★ **21** Live investigation trail
- [ ] ★ **22** Contract verdict with clause and broken assumptions
- [ ] ★ **23** Approval box
- [ ] ★ **24** Simulated search failure, retry and recovery
- [ ] **25** App reopened with the paused run still waiting
- [ ] **26** Results tab

## Stage 5: Submission
- [ ] ★ **27** GitHub repository page (public, no `.env`)
- [ ] **28** OpenRouter activity page showing total cost
- [ ] **29** GitHub issue created by the agent, if you connect it

## Any time something breaks
- [ ] ★ Screenshot the error **before** fixing it, then the fixed result. Name them `err-1-before.png`, `err-1-after.png`.
Two or three honest failures are worth more in the document than ten perfect screens.

## After every stage: 5 minutes
1. Check `PROMPT_HISTORY.md`: is every prompt there, in your exact words? Correct anything Cursor got wrong.
2. Add one line yourself: *What surprised me?* These become your "Learnings" section.
3. Commit: `git add .` then `git commit -m "Stage 1 complete"`

---

## Where each piece goes in the submission document
Same structure as your Week 1 and Week 2 documents.

| Section | Source |
|---|---|
| 1. Deliverables and status | Handout, page 10 |
| 2. Problem statement and overview | One-liner in `docs/FRAMEWORK.md` |
| 3. Why it stands out | Real changes, three-version comparison, contract linked to code |
| 4. Why an agent (decision tree) | Table in `docs/FRAMEWORK.md` |
| 5. Repository and tech stack | Shot 27, `requirements.txt` |
| 6. Agent framework | `docs/FRAMEWORK.md` |
| 7. Architecture | Diagram in `docs/ARCHITECTURE.md` (GitHub draws it; screenshot it there) |
| 8. Datasets | 15 real changes, 2 scope-only requests, the fictional contract, Healthchecks |
| 9. Concept coverage | Tools, ReAct, state, memory, human in the loop, critic, failure handling |
| 10. Step-by-step prompts and iterations | `PROMPT_HISTORY.md` with shots 03 to 26 |
| 11. Test results | Shots 15, 17 and 19 |
| 12. Failures and fixes | `err-` screenshots and shot 24 |
| 13. Learnings | Your "What surprised me?" lines |
| 14. Limits | List in `README.md` |
| 15. Roadmap | Weeks 4 to 6 and after the cohort |

**Say plainly which AI tools you used:** Claude for research, test data, contract, design and prompts; Cursor for the code. The handout asks for this.

## Video (5 minutes or less)
Record on Sunday morning, after the scored run. Rehearse once with a request that you know works, and keep one finished run open in case the live one is slow.
