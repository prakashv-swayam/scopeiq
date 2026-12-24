# Agent framework (Week 3 handout)

**One-liner:** My agent helps a software delivery manager triage customer change requests in a web app, replacing hours of asking around to find out what a "small change" really touches. It investigates the code, tests, documents and contract on its own using 6 tools, hands off to the manager when a request is unclear and before any change request is created, and I'll know it works when a manager can get an evidence-backed impact report in under 10 minutes that finds clearly more of the really affected files than a single LLM call or RAG, on 12 real past changes.

| Field | Answer |
|---|---|
| Agent goal | Turn a customer's change request into an evidence-backed impact report and a draft change request. |
| Where people use it | Web app (Streamlit). |
| Steps, in order | 1. Classify the request; ask if unclear. 2. Investigate the impact. 3. Challenge the evidence. 4. Judge contract scope and broken assumptions. 5. Draft the change request. 6. Get human approval. 7. Create the issue and remember the decision. |
| What it can do | **Look up:** list files, search code, read a file, search documents, look up past decisions. **Change something:** create a GitHub issue. |
| What it remembers | *This run:* request, findings, tool calls, decision (saved, survives a restart). *Across runs:* past requests, verdicts and human corrections. *Fixed facts:* the contract. |
| What it must never do | Create an issue without approval, estimate effort or price, run or edit the project's code, read outside the project folder, or state an impact without evidence. |
| Human in the loop | When the request is unclear, and before the issue is created: approve, edit or reject with a reason. |
| When something breaks | Retry a failed tool twice, then try another tool, then report the area as "not verified". Stop at the tool-call budget and say what was not checked. |
| How we know it worked | Files found and false alarms on 12 real changes, against two simpler versions; correct scope verdicts on 14 requests. |

## Why an agent, and where not
| Step | Tool chosen | Reason |
|---|---|---|
| Classify, scope, draft | One LLM call each | The input is known and fits in the prompt |
| Order of steps | Fixed workflow | It never changes |
| Contract lookup | Whole contract in the prompt | Two pages; RAG would add risk for no gain |
| Project documentation | RAG (keyword + meaning search) | 35 pages, worded differently from the request |
| **Impact investigation** | **Agent** | What to check next depends on what the last check found |
| MCP, A2A | Not used yet | One app and one team; planned once Jira or other systems connect |
