# AI Helpdesk Agent

[![tests](https://github.com/PulkitB30/ai-helpdesk-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/PulkitB30/ai-helpdesk-agent/actions/workflows/tests.yml)

An IT-helpdesk agent for a small company. Employees ask IT questions in a chat. The agent answers from internal docs with source citations, checks their account, and creates and routes tickets. It **never takes a write action without the user's yes**.

Built in Python with LLM tool calling (Gemini API), RAG (Chroma), SQLite and a Streamlit UI. **28/28 eval cases pass** on the latest run.

![Chat UI: answer from the docs with a citation, then a ticket proposal that waits for the user's yes](docs/screenshot.png)

## What it does

| Ask | What happens |
|---|---|
| "Which server do I enter in FortiClient?" | Searches the IT docs (RAG) and answers with a citation, e.g. `[source: vpn.md#Setup]` |
| "My account is locked" | Checks the logged-in user's account status with a tool |
| "My laptop won't start" | Gives the documented first steps, then proposes a ticket. The LLM picks category and priority, the code picks the team. The ticket is created only after the user confirms |
| The same problem again | Finds the similar open ticket (semantic match) and asks: add to it or create a new one? |
| A question the docs don't cover | Says it doesn't know instead of guessing, and logs the question into a knowledge-gap report for IT |

## How it works

```mermaid
flowchart LR
    U[Employee<br/>Streamlit chat] --> A[Agent loop]
    A <--> L[LLM<br/>Gemini API]
    A --> T{Tool call}
    T -->|read| R[search_docs<br/>RAG over IT docs]
    T -->|read| S[check_account_status<br/>get_ticket_status]
    T -->|write| C[Confirmation gate<br/>user must say yes]
    C --> W[create_ticket<br/>reset_password]
    W --> RT[Routing rule<br/>category to team]
    A --> G[log_knowledge_gap]
```

1. **Agent loop** (`app/agent.py`): the LLM decides which tool to call, the code runs it, and the result goes back to the LLM. This repeats until it answers, with a step limit so it can never loop forever.
2. **RAG** (`app/rag.py`): IT docs are split into chunks and embedded with `gemini-embedding-001` into Chroma. A content hash per chunk means unchanged chunks are not re-embedded.
3. **Routing** (`app/routing.py`): the LLM classifies category and priority, because that needs language understanding. A plain dictionary picks the team, because a company rule must be exact and testable. Invalid LLM values fall back to safe defaults.
4. **Duplicates** (`app/duplicates.py`): a new ticket is compared with the user's open tickets by embedding similarity (threshold 0.85).

## Security by design

- **Tools act only as the logged-in user.** The LLM never passes an email or user id, so "I'm Ben, reset my password" from Anna's session cannot touch Ben's account.
- **Write actions need confirmation, enforced in code, not in the prompt.** `create_ticket` and `reset_password` wait as *pending* until the user says yes.
- **A real bug I found and fixed:** when the LLM requested a write tool twice in one turn, the second call skipped confirmation. It's fixed, and `tests/test_confirmation.py` checks it with a fake LLM (no API calls, same result every run). GitHub Actions runs it on every push.
- The agent may not claim "ticket created" before a tool result says so (eval case #27).

## Evaluation

`evals/run_evals.py` runs 28 test cases against a **separate database**, so real tickets are never touched. Each case checks which tool was called, which source was cited, and what the answer contains. Results are saved per run in `evals/results/`.

| Group | Cases | What is checked |
|---|---|---|
| RAG answers | 10 | right doc, correct fact, citation |
| Ticket routing | 7 | category, priority and team |
| Account checks | 3 | logged-in user only |
| Knowledge gaps | 5 | no guessing, question logged; no false gap when the docs partly answer |
| Off-topic | 3 | non-IT questions are not logged |
| **Total** | **28** | **28/28 on the latest run** (first baseline: 24/26) |

What the evals caught along the way:
- the agent gave the documented first steps only *after* the ticket confirmation instead of before;
- priorities were inconsistent;
- "account" and "software" problems were mixed up;
- "my laptop won't start" was logged as a knowledge gap although `laptop.md` gives the next step (ticket + loaner laptop). New case `gap-partial-laptop`: 0/3 before the fix, 3/3 after.

Each was fixed and re-checked with the full suite.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env              # put your Gemini API key in .env
streamlit run streamlit_app.py    # chat UI with simulated login (demo users)
```

```bash
python -m evals.run_evals          # 28 eval cases (needs the API key)
GEMINI_API_KEY=dummy python -m tests.test_confirmation  # regression test (no real key needed, also runs in CI)
```

## Project structure

```
app/          agent loop, tools, RAG, routing, duplicates, LLM wrapper, SQLite
data/docs/    8 IT docs (VPN, Wi-Fi, MFA, passwords, printer, email, laptop, software)
evals/        test cases (cases.jsonl), runner, results per run
tests/        regression test for the confirmation gate
scripts/      key check, knowledge-gap report, ticket view
```

## Next

- Docker image and a hosted demo
- MCP server so other AI tools can use the helpdesk tools
