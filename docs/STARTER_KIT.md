# How the starter kit was created

**In one line:** I created the starter kit in a conversation with Claude before writing any application code. I chose the problem, set the direction and reviewed the requests; Claude researched, wrote the files and tested them.

The kit is everything needed to **define and measure** the project. It contains no agent: the agent is generated in Cursor from the stage prompts in `docs/BUILD_PROMPT.md`.

## The prompts I used (Claude chat, 24 Dec 2026)

**Prompt 1, choosing the problem** (word for word)
> how about - Requirements, Scope & Change-Impact Triage

*Result:* Claude compared the idea with existing tools, ran it through the class decision tree, and proposed linking contract scope to technical impact.

**Prompt 2, asking for a stronger project** (word for word, link and quoted text removed)
> there is a builder of the week award that will be given to the best project, I just don't want to do this project for name sake [...] see the kind of projects and kind of testing others are doing. I don't want to be too idealistic and at same time too simple also. Once the cohort is over, I want to fully dedicate more time and make use of this project to understand every nuance of agentic ai solution building and want to add more aspects to the solution

*Result:* the fictional sample project was dropped. Claude compared four open-source projects (Healthchecks, django-oscar, pretix, InvenTree) and proposed Healthchecks, with the agent scored against changes its developers really made.

**Prompt 3, creating the test data** (word for word)
> ok go ahead

*This approved Claude's proposal to:* pick 12 to 15 real changes, write each as a customer request, record the files really changed, and note the project version just before each change.
*Result:* `agent_input/`, `answer_key_DO_NOT_SHOW_AGENT/`, `build_key.py`, `make_snapshots.py`, `score.py`, `keyword_baseline.py`, `predictions/`

**Prompt 4, creating the contract, design and setup** (word for word)
> CRs look fine. you can go ahead with next steps. note that i need langchain related setup in my laptop. how to check if my laptop has all required setup, first need to check and if there is any gap i need to install those required stuff

*This approved Claude's proposal to:* write the fictional contract with scope answers, the architecture and the build prompts.
*Result:* `contract/`, `docs/`, `examples/`, `check_setup.py`, `requirements.txt`, `.env.example`, `AGENTS.md`, `SETUP.md`

## Who did what

| Me | Claude |
|---|---|
| Chose the problem, from my delivery management experience | Researched similar tools and showed the overlaps |
| Asked for a real, measurable project, not a quick demo | Proposed testing against real past changes |
| Reviewed the change requests | Selected the changes and wrote the requests, answer key and contract |
| Set up the environment and model access | Wrote the setup checker and tested the scripts |

## What each part is for

| Part | Purpose |
|---|---|
| `agent_input/change_requests.json` | The questions: 15 requests based on real changes, plus 2 invented ones that test scope only |
| `answer_key_DO_NOT_SHOW_AGENT/` | The correct answers, taken from Git history; scope answers judged against the contract |
| `build_key.py` | Rebuilds the questions and answers from Git history |
| `make_snapshots.py`, `snapshots/` | The project as it was just before each change, without history, so the agent cannot look up the answer |
| `score.py` | Marks predictions: files found, false alarms, scope verdicts |
| `keyword_baseline.py`, `predictions/` | A search with no AI. It finds 23% of the files: the floor to beat |
| `contract/support_agreement.md` | Fictional support contract used to judge scope |
| `docs/` | Agent framework, architecture and stage prompts |
| `examples/verified_patterns.py` | Small tested LangGraph example for the coding tool to follow |
| `check_setup.py`, `requirements.txt` | Environment check and exact package versions |
| `AGENTS.md`, `CLAUDE.md`, `.cursorignore` | Rules for the coding tool, including not reading the answers |
| `healthchecks/` | The real open-source project, downloaded from GitHub. Not my work |

## Important decisions
1. **Real changes instead of invented ones**, so results can be checked.
2. **Practice and scored sets are separate**, so prompts are not tuned on the test.
3. **History is removed from the snapshots**, so the answer cannot leak.
4. **Easy requests are included**, to catch an agent that says everything is affected.
5. **The contract is fictional**, because real ones are confidential.
