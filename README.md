# Scope*IQ*: the agentic change impact investigator

ScopeIQ helps a delivery manager decide on a customer change request. The agent searches the code, checks the contract and writes a draft change request: is it covered, a defect or new work, and which files would change? A person must approve the draft before a GitHub issue is created.

**What makes it different.** ScopeIQ does not judge a request by its words alone. It connects the contract with the real code, because one missed file can turn "covered" into "new work". And it does not trust the AI blindly: plain code checks that every file and every quote is real, counts the files for the contract limit and brings back earlier rejections. If the answer is a close call, the app warns the manager.

![The first page of ScopeIQ, with the steps from the request to the decision](docs/images/how-it-works.png)

**[Watch the demo video](https://drive.google.com/file/d/1gYVtKVRg_Plga5sRjljw2kbe3KtjsGWY/view?usp=drive_link)** (4 and a half minutes) · **[Read the project report](docs/report/scopeiq-project-report.pdf)** (PDF)

**Built by** Swayam Prakash Vemuri for Week 3 of Mastering Agentic AI (The Gen Academy), December 2026.

## The problem

A customer sends a change request in one or two sentences. Before anyone answers, a delivery manager has to know two things: which parts of the software would change, and whether the contract already covers it. In my experience, this takes a few hours for a small change and 2 to 3 days for a complex one. If nobody has that time, it is a guess. A wrong guess means unpaid work or an unhappy customer.

## Goal and result

The agent should help the manager find out, as accurately as possible and in a short time, which parts of the software a request would change and whether the contract covers it. In my tests, the contract answer was right in 83 of 90 cases, and the agent found 73% of the files that really had to change.

I tested one product with about 70,000 lines of code, where a run took about 70 seconds on average. A larger one could take longer. The next idea is to give the agent a short map of the whole project before it starts.

## Results in short

I tested the agent on 28 real past changes of [Healthchecks](https://github.com/healthchecks/healthchecks), an open-source monitoring product. The developers' own commits show which files really changed. Every request ran 3 times.

| Measure (28 requests, 3 runs each) | LLM + search (RAG) | Agent (used in the app) |
|---|---|---|
| Real files found | 71% | **73%** |
| Named files that were right | 73% | **80%** |
| Balance of both (F1, 1 is perfect) | 0.72 | **0.76** |
| Wrong files per request | 1.6 | **1.1** |
| Contract answers right | 83 of 90 | 83 of 90 |
| Tokens per request | **28,637** | 104,514 |
| Cost per request (list price, December 2026) | **$0.004** | $0.013 |

- **Where the agent is better:** it names fewer wrong files, above all on medium and hard requests.
- **Where it is not better:** for the contract answer alone, a simple search is equally good and cheaper.
- **What this means for you:** neither finds every file. Ask a developer to confirm the list before you tell a customer that a change is covered.

The 90 contract answers come from the 28 requests and 2 special requests that I had also used while building. Without those two, both are right in 77 of 84.

## How it works

1. **Understand.** Is it a change, a question or unclear? If it is unclear, the agent asks up to 2 questions and waits for the answer.
2. **Investigate.** The agent chooses each search and each file to open, up to 25 tool calls.
3. **Review.** Plain code checks that every file and every quote is real. If related files were never opened, the agent goes back once.
4. **Check the contract.** The AI judges the request against the contract. Plain code counts the files and applies the limits.
5. **Write the draft.** What was asked, whether it is covered, what it affects, and what is still unknown.
6. **Human decision.** Approve creates one GitHub issue. Reject needs a reason, which is shown when a similar request comes in.

While it works, the agent can only read files, not change them.

![A finished investigation that waits for a decision](docs/images/investigate.png)

*This result is wrong, and it shows why a person decides. The agent answered "Covered", but the developers changed more files than the contract allows for free, so it was new work. The app warns of a close call.*

**Built with** LangChain, LangGraph, Streamlit, SQLite, BM25 and bge-small for search, Pydantic and pytest. The model is `openai/gpt-6-luna` through OpenRouter. The exact package versions are in `requirements.txt`.

## Run it on your computer

You need [Git](https://git-scm.com), [uv](https://docs.astral.sh/uv/) (it also installs Python) and a key for an AI model that supports tool calling. The commands are for PowerShell on Windows.

**1. Get the project**

```powershell
git clone https://github.com/prakashv-swayam/scopeiq
cd scopeiq
```

**2. Install the packages**

```powershell
uv venv --python 3.13
uv pip install -r requirements.txt
```

**3. Get the test data.** This downloads Healthchecks and saves its code as it was before each change.

```powershell
git clone https://github.com/healthchecks/healthchecks
uv run --no-project python make_snapshots.py healthchecks snapshots
```

**4. Add your key**

```powershell
copy .env.example .env
```

Open `.env` and fill in these three lines. Never share or commit this file.

```
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=your key
LLM_MODEL=openai/gpt-6-luna
```

`GITHUB_TOKEN` and `GITHUB_REPO` are optional. Without them, approving does not create a real issue.

**5. Start the app**

```powershell
uv run --no-project python -m streamlit run app.py --server.address localhost
```

**Run the automatic tests** (144 tests, no key needed)

```powershell
uv run --no-project python -m pytest -q
```

`SETUP.md` has more help if something is missing.

## What is in this repository

| Folder or file | What it is |
|---|---|
| `app.py`, `app_backend.py` | The screen |
| `investigator/` | The agent, its tools, the checks and the workflow |
| `agent_input/` | The customer requests that the agent gets |
| `contract/` | The invented support contract |
| `evaluate.py`, `score.py` | Run the tests and score the answers |
| `predictions/` | The saved answers of all scored runs |
| `answer_key_DO_NOT_SHOW_AGENT/` | The right answers. The agent never sees this folder. |
| `PROMPT_HISTORY.md` | The prompts that I used in Cursor, and what changed after each one |
| `docs/report/` | The full project report as PDF |
| `docs/screenshots/` | Screenshots from the building process |
| `docs/ARCHITECTURE.md`, `docs/FRAMEWORK.md`, `docs/BUILD_PROMPT.md`, `docs/STARTER_KIT.md` | The plan from before the build. The final app differs in some points. |

## How I tested it

- **Real changes.** Each request belongs to a past change of Healthchecks. The agent gets the code as it was before the change, without Git history, so it cannot look up the answer.
- **Frozen code.** The code was frozen before each test. The Git tags `evaluation-freeze`, `followup-freeze` and `final-freeze` mark the exact versions.
- **New requests for each test.** 12 requests in the first test, then 8 new ones, then 8 more.
- **Failed ideas are included.** I built two more versions of the agent. The last one lost against the first version, so the app keeps the first version. All runs are in `predictions/`.

To score the saved answers of the first test again:

```powershell
uv run --no-project python score.py predictions/agent-scored-run1.json predictions/rag-scored-run1.json predictions/llm-scored-run1.json
```

![The page that shows how reliable the agent is](docs/images/reliability.png)

## Limits

- 28 requests from one product are a small sample. Small differences can be chance.
- The contract is invented. Claude prepared the right contract answers, and I checked them.
- Claude chose the past changes and wrote the customer requests from the developers' commits. No real customer wrote them.
- Healthchecks is public, so the model may already know parts of it. That is true for both approaches.
- The agent sends pieces of code to an outside AI model. For private code, a company would need an agreement or its own model.
- The sample requests come from a file, and you can also type a new one. In a real team, they would come from a tool such as Jira. That connection is not built yet.
- The app runs on one computer for one person. It has no login.

## Credits

- **Test data:** [Healthchecks](https://github.com/healthchecks/healthchecks) by Pēteris Caune and contributors. Its code is not part of this repository, but the saved answers contain short quotes from it. In the invented contract it is called "PulseWatch". The authors of Healthchecks have no part in this project.
- **AI coding tools:** Cursor (Grok 4.6 and 4.7) wrote most of the code. Claude prepared the test data, the contract and the scoring script, the last screen changes, and the guided and improved agents. I decided what to build, tested every version and sent corrections.
