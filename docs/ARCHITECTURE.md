# Architecture

```mermaid
flowchart TD
    A[Change request] --> B[Triage: 1 LLM call]
    B -->|question| Q[Answer from docs] --> Z[End]
    B -->|unclear| H1[/Ask the human/] --> B
    B -->|change or defect| C[Investigator agent: ReAct loop]
    C <--> T[list_files · search_code · read_file · search_docs · past_decisions]
    C --> D{Critic: code checks + 1 LLM call}
    D -->|gaps, first time only| C
    D -->|ok, or second pass| E[Scope analyst: 1 LLM call + rule check]
    E --> F[Draft change request]
    F --> H2[/Human: approve, edit, reject/]
    H2 -->|reject| M[Save decision]
    H2 -->|approve or edit| G[Create GitHub issue, safely] --> M
    M --> Z
```

## Parts
| Part | Job | Notes |
|---|---|---|
| **Triage** | `defect_or_change`, `question` or `unclear` | It does not decide scope; that needs the impact first. At most 2 clarifying rounds, then continue and state what was assumed. |
| **Investigator** | Finds affected existing files with a reason and an exact quote | `create_agent`, budget 25 tool calls |
| **Critic** | Removes weak evidence, names gaps | First plain code: does the file exist, is the quote really in it? Then one LLM call: which area (API, web form, templates, browser code, tests, docs, other callers) was not looked at? Sends back once only. |
| **Scope analyst** | Verdict, clause numbers, broken assumptions | Contract in the prompt. Plain code checks clause numbers exist and applies the 2-file rule (clause 2.4), so the LLM does not count. |
| **Issue creator** | One write action | Puts a run ID in the issue and searches for it before creating, so a timeout never causes a duplicate. No token means dry run. |

## State and memory
- **Working:** the investigator's messages. Large file reads are cut to 200 lines a time.
- **Run state:** LangGraph `SqliteSaver`, one `thread_id` per request. A run paused for approval survives closing the app.
- **Episodic:** a `decisions` table: request, files, verdict, human decision and reason, time.
- **Semantic:** the contract.
- **Switched off during evaluation**, otherwise one test would leak into another.

## Failure handling
| Failure | Response |
|---|---|
| Tool error or timeout | 2 retries, then return a readable error to the agent so it tries another way |
| Made-up file or quote | Critic's code check removes it and logs it |
| Loop or budget used up | Stop, keep what was found, list areas as "not verified" |
| Model returns bad structure | One retry, then ask the human |
| Unknown result when creating an issue | Search for the run ID first, then retry |

## Three versions for the comparison
All use the same model, the same output format and the same scope step.
1. **llm:** one call with the README and the list of file names.
2. **rag:** one combined keyword + meaning search over code, templates and docs (top 20 pieces), then one call.
3. **agent:** the design above, with triage, human steps and memory switched off.

## Known limits
Reads code as text (no dependency graph yet). One project. The contract is invented. The sample is small.
