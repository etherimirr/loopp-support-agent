# Nimbus Support Agent

A fullstack customer support agent for a fictional SaaS company, Nimbus Cloud. It handles streaming chat and live voice in one conversation, answers from a policy knowledge base with citations, escalates when it is not confident, and runs a multi-step tool chain (verify identity, look up tier, check contract, pull tier docs, execute an action) while streaming every step to the UI. A collapsible observability drawer shows the prompt, retrieved chunks with scores, tool calls, latency, tokens and cost for every turn.

- Live demo: https://nimbus-support-frontend.onrender.com (backend: https://nimbus-support-backend.onrender.com/api/health). Hosted on Render's free plan in offline mode (no API key), so the first request after idle can take about a minute to wake up.
- Loom walkthrough: `<add Loom URL>`

The whole thing runs with zero API keys. Without `ANTHROPIC_API_KEY` the backend switches to a deterministic offline model, so the demo, the tests and every failure path work on a fresh laptop. With a key it uses Claude (`claude-sonnet-5-5` by default) for routing and answer writing.

## Quick start

Requirements: Python 3.11+, Node 18+.

```bash
make install      # backend venv + frontend node_modules
make dev          # FastAPI on :8000, Next.js on :3000
```

Open http://localhost:3000. Use Chrome or Edge for live speech recognition.

Manual alternative:

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.example .env                      # optional: add ANTHROPIC_API_KEY
.venv/bin/uvicorn app.main:app --port 8000

cd frontend && npm install && cp .env.example .env.local && npm run dev
```

Try this sequence in the UI:

1. "How long do card refunds take?" (RAG answer with citations)
2. "I want a refund for my last invoice", then click **Demo accounts** and pick Ava Chen (identity, tier, contract, docs, refund)
3. Switch to **Voice**, say "cancel my plan", then "yes" (confirmation gate, same session)
4. "Does Nimbus integrate with Salesforce?" (low confidence, escalated with a ticket)
5. Turn on **Failure injection** and repeat any request (retries, fallbacks, degraded mode)

## How each requirement is covered

| Requirement | Where it lives |
|---|---|
| Streaming chat with live step status | `POST /api/chat` streams SSE; `frontend/components/StepTimeline.tsx` renders `step` events as they arrive |
| Voice toggle, waveform, live transcript, interruption | `frontend/lib/useVoice.ts` (Web Speech API + Web Audio AnalyserNode + energy VAD), `components/VoicePanel.tsx` |
| Observability drawer (prompt traces, latency, tokens, cost) | `frontend/components/ObservabilityDrawer.tsx`, fed by `trace` and `metrics` events |
| Vector DB over support policies | Qdrant (`backend/app/rag/store.py`), 8 policy docs in `backend/kb/` |
| Confidence threshold + secondary verification + escalation | `orchestrator.policy_flow` and `guardrails.py` (score gate, query term coverage, citation and grounding check) |
| Autonomous loop chaining 3+ tools | `backend/app/orchestrator.py` state machine, tools in `tools.py`, eligibility rules in `policy_engine.py` |
| Fallbacks for LLM timeouts, rate limits, tool failures | `llm.generate()` and `Turn.call_tool()`; fault injection from the UI or env |
| Session memory across chat and voice | `backend/app/session.py`, one server-side session per `session_id` |

## Architecture

```mermaid
flowchart LR
  subgraph Browser["Next.js 14 (Vercel)"]
    UI[Chat UI + StepTimeline]
    V[Voice: SpeechRecognition, speechSynthesis, AnalyserNode VAD]
    OD[Observability drawer]
  end
  subgraph API["FastAPI (Render, Docker)"]
    RL[Token bucket rate limiter]
    SM[Agent state machine]
    G[Guardrails: injection, scope, grounding]
    LLM[LLM layer: Claude or offline stub]
    T[Mock tools + idempotent action ledger]
    S[(Session store)]
  end
  Q[(Qdrant: in-process or Cloud)]
  E[fastembed bge-small-en-v1.5]
  C[Claude API]

  UI -- "POST /api/chat (SSE)" --> RL --> SM
  V -- "same endpoint, mode=voice" --> RL
  SM --> G
  SM --> LLM --> C
  SM --> T
  SM -- retrieve --> Q
  E -. embeddings .-> Q
  SM <--> S
  SM -- "step / token / citation / escalation / metrics / trace" --> UI
  UI --> OD
```

### Request lifecycle

1. The browser sends `POST /api/chat` with `session_id`, `message`, `mode` (chat or voice), optional `faults`, and a client generated `turn_id`.
2. The token bucket for that session either admits the request or returns `429` with `Retry-After`.
3. The server starts the turn as an asyncio task and streams its events from a queue as SSE. If the client disconnects (barge-in, Stop button, tab closed) the task is cancelled, which also closes the upstream Claude stream. `POST /api/turns/{id}/cancel` does the same explicitly.
4. The state machine runs: guard, route, then either the policy answer path or the account action path (diagram below). Each transition emits a `step` event.
5. Tokens stream as `token` events. After generation the verifier checks citations and grounding, then emits `citation` events, and `escalation` if needed.
6. The turn ends with `metrics` (latency breakdown, tokens, cost), the full `trace`, the new session `state`, and `done`.

### SSE event contract

| Event | Payload | Used for |
|---|---|---|
| `meta` | turn id, provider, model | header badge |
| `step` | id, name, label, status (`start`, `retry`, `degraded`, `end`, `error`), latency, attempt, detail | live step timeline |
| `token` | text delta | streaming answer and sentence level TTS |
| `citation` | chunk id, doc title, section, score | source chips |
| `escalation` | reason, category, ticket id, explanation | escalation card |
| `degraded` | reason | "Degraded mode" badge |
| `error` | code, message, recoverable | inline error |
| `metrics` | latency breakdown, token counts, cost | footer line and drawer |
| `trace` | full per turn trace | observability drawer |
| `state` | verified identity, tier, pending intent, modes used | header pills |
| `done` | turn id | end of turn |

## RAG and chunking

The knowledge base is 8 markdown policies for Nimbus Cloud: refunds, billing and plans, data retention and privacy, SLA and uptime credits, account security and 2FA, cancellation and contract terms, setup guides per plan, and support escalation. Each file has front matter with `doc_id`, `title`, `tiers` and `updated`.

**Chunking choice: one chunk per policy section, heading aware, capped at about 220 tokens.**

- Support policies are already written as small self-contained rules ("Pro monthly plans", "Lost 2FA device"). A section is the unit a human agent would quote, so I keep it whole instead of slicing at a fixed token count. Most sections land between 30 and 170 tokens.
- The cap only matters for long sections. When a section is split, paragraphs are packed greedily and the next chunk starts with the last sentence of the previous one as overlap, so a rule that crosses the boundary is still retrievable. Bullet lists stay attached to the sentence that introduces them, because "credits are tiered as follows:" is useless without the tiers.
- I embed `Title > Section` plus the text. Policy paragraphs often say "this plan" or "it"; the heading carries the missing subject.
- Every chunk keeps metadata: doc id, title, section, tiers, updated date. Tiers come from front matter and are narrowed by the heading ("Enterprise plans" becomes `["enterprise"]`) or an explicit `<!-- tier: pro -->` comment. `fetch_tier_docs` uses this as a Qdrant payload filter.
- One line intro paragraphs ("This policy explains...") are dropped. In testing they matched almost every query and answered none of them.
- I went smaller than the common 300 to 500 token default on purpose: bge-small has a 512 token window, and with short, dense policies, smaller chunks gave cleaner top-1 hits and more precise citations. With longer source docs (contracts, manuals) I would raise the cap and keep the same heading logic.

**Embeddings and store.** `fastembed` runs `BAAI/bge-small-en-v1.5` locally on CPU (384 dims, no API key). Qdrant runs in-process (`QdrantClient(":memory:")`) by default and switches to Qdrant Cloud when `QDRANT_URL` is set; the code path is identical. If the embedding model cannot be downloaded, the store falls back to a hashed TF-IDF embedding so the app still boots offline. Each embedder has its own calibrated threshold because cosine scores are not comparable across embedding spaces.

## Confidence and guardrails

A question only gets an automated answer if it clears four checks.

1. **Input guard (before any LLM call).** Pattern checks for prompt injection ("ignore previous instructions", "reveal your system prompt", fake `<system>` tags, "refund regardless of policy"). Blocked messages get a polite refusal and never reach the model. A second guard catches medical, legal and financial advice requests. If the request mentions our product (for example "can I sue Nimbus over lost data") it is escalated with a ticket; if not, it is politely declined.
2. **Retrieval score threshold.** For bge-small I calibrated 0.62 on a small labelled set: in-domain questions scored 0.71 to 0.89 at top-1, unrelated questions 0.42 to 0.55.
3. **Query term coverage (secondary check).** Dense retrievers return a "close enough" chunk for anything in the neighborhood. "Does Nimbus integrate with Salesforce CRM?" scores 0.72 against a privacy chunk, which clears the threshold. So I also require that at least half of the query's content words appear in the retrieved evidence. "salesforce" and "crm" appear nowhere, so it escalates with a ticket and the trace lists the missing terms.
4. **Grounding verification (after generation).** The answer must cite chunk ids, every cited id must be one that was actually retrieved, and each sentence must have enough lexical overlap with the evidence. If the check fails, the answer is flagged in the UI and a review ticket is opened.

Retrieved text and user input are wrapped in tags and the system prompt tells the model to treat them as data. Money-moving decisions never depend on model output: eligibility is computed by `policy_engine.py` from tool facts.

## Orchestration

I wrote an explicit state machine instead of letting the model call tools freely. Refunds and cancellations need hard gates (identity first, eligibility from facts, confirmation before cancelling, idempotent execution), and every path has to be replayable from a trace. The LLM does what it is good at, understanding the request and writing the reply, and the graph decides what is allowed.

```mermaid
stateDiagram-v2
  [*] --> GUARD
  GUARD --> REFUSE: prompt injection
  GUARD --> ESCALATE: medical / legal / financial
  GUARD --> ROUTE
  ROUTE --> SMALLTALK: greeting
  ROUTE --> ESCALATE: asks for a human
  ROUTE --> RETRIEVE: policy question
  ROUTE --> VERIFY_IDENTITY: account action
  RETRIEVE --> CONFIDENCE_GATE
  CONFIDENCE_GATE --> ESCALATE: low score or low term coverage
  CONFIDENCE_GATE --> GENERATE
  VERIFY_IDENTITY --> ASK_FOR_ID: email or PIN missing (intent saved in session)
  VERIFY_IDENTITY --> GET_TIER: verified
  GET_TIER --> GET_CONTRACT
  GET_CONTRACT --> FETCH_TIER_DOCS
  FETCH_TIER_DOCS --> DECIDE
  DECIDE --> AWAIT_CONFIRMATION: cancel_plan
  AWAIT_CONFIRMATION --> GET_TIER: user says yes (facts re-fetched)
  DECIDE --> EXECUTE_ACTION: eligible
  DECIDE --> ESCALATE: needs account manager or admin
  DECIDE --> GENERATE: not eligible (explain why)
  EXECUTE_ACTION --> GENERATE
  GENERATE --> VERIFY
  VERIFY --> DONE
  VERIFY --> ESCALATE: grounding check failed
```

**Routing.** With a key, Claude classifies the intent with a structured output (JSON schema) call and writes a standalone search query that resolves pronouns from the conversation. Offline, or if that call fails, a rule based router takes over. Email and PIN are always extracted deterministically as well, because voice transcripts say "ava at example dot com, 4 8 2 1".

**Tools** (all async, with simulated latency and fault injection):

| Tool | Purpose |
|---|---|
| `verify_identity(email, pin)` | matches the account email and 4 digit PIN |
| `get_subscription_tier(account_id)` | tier, billing cycle, seats, last invoice, incidents |
| `get_contract_status(account_id)` | active, past due, expired, committed term end, early termination fee |
| `fetch_tier_docs(tier, topic)` | Qdrant search filtered to the customer's tier |
| `execute_action(action, account_id, params, idem_key)` | `issue_refund`, `apply_credit`, `cancel_plan`, `reset_2fa`; idempotent |

Mock customers (click **Demo accounts** in the UI):

| Customer | Email / PIN | Situation |
|---|---|---|
| Ava Chen | ava@example.com / 4821 | Pro monthly, invoice 6 days old: refund is eligible |
| Marcus Lee | marcus@globex.example / 1357 | Enterprise in a committed term: cancel blocked, SLA credit applies, SSO blocks 2FA reset |
| Priya Patel | priya@example.com / 2468 | Free plan: nothing to refund or cancel |
| Diego Ramos | diego@example.com / 9753 | Pro annual, past due: refund refused, goodwill outage credit applies |
| Sam Okafor | sam@initech.example / 8642 | Enterprise, expired contract: 2FA reset needs admin approval |

## Resilience matrix

| Failure | What happens | What the user sees |
|---|---|---|
| Tool timeout or 5xx (transient) | Up to 3 attempts with exponential backoff and jitter (0.25s, 0.5s) | Step shows "retrying in 0.27s (2/3)", then succeeds |
| Tool down (all retries fail) | Chain stops before any side effect, ticket created | "I stopped before changing anything on your account", ticket id |
| `fetch_tier_docs` down | Degrades to an unfiltered vector search instead of failing | Extra step "Fallback: general policy search" |
| Retry after a partial `execute_action` | Idempotency key per account, action and reference returns the original result | "already processed earlier, so nothing was duplicated" |
| LLM rate limited (429) | Honors `retry-after`, otherwise backoff; retries only before the first token | Step shows the retry, answer streams normally |
| LLM slow (no first token in time) or 5xx after retries | Falls back to the offline extractive answerer over the same retrieved chunks | Amber "Degraded mode" badge, answer still cited |
| Non-retryable LLM error (400, auth) | Immediate fallback, no retries | Degraded mode badge |
| Model refusal | Server-side fallback (`fallbacks: "default"`), then offline fallback if still empty | Normal answer or degraded badge |
| Stream drops mid-answer | Keeps the partial text and stops cleanly (no duplicate output) | Degraded badge |
| Whole turn exceeds `REQUEST_TIMEOUT_S` | Turn cancelled, error event | "That took longer than expected" |
| Client sends too fast | Token bucket per session returns 429 + Retry-After | "Too many messages, try again in Ns" |
| Client disconnects / barge-in | Server task cancelled, Claude stream closed, partial reply saved as interrupted | "Interrupted" under the message |
| Backend unreachable | Health check banner with retry | Red banner |

Every fault can be injected from the **Failure injection** menu (transient or persistent failure on any tool, LLM timeout, LLM 429), or randomly with `RANDOM_TOOL_FAILURE_RATE`.

## Memory across chat and voice

The browser stores only a `session_id` (localStorage). The server keeps history, verified identity, tier, the pending intent waiting for identity, the pending confirmation, and the last 30 traces. Chat and voice call the same endpoint with a different `mode`, so a refund that starts in chat can be finished by voice without re-verifying, and reloading the page restores the conversation from the server. Sessions live in memory, with optional JSON file persistence (`SESSION_STORE_PATH`). For multiple instances I would move this to Redis.

## Voice

Everything is browser native, so there are no extra keys:

- **Speech to text:** `SpeechRecognition` (continuous, interim results) shows the live transcript and sends final results as `mode=voice` turns.
- **Text to speech:** `speechSynthesis`, fed sentence by sentence as tokens stream, so audio starts before the answer is finished. Citation markers are stripped before speaking.
- **Waveform:** the mic stream goes through a Web Audio `AnalyserNode` and is drawn on a canvas. While the assistant talks, a second synthetic wave shows its state (browser TTS audio is not exposed to Web Audio).
- **Interruption (barge-in):** an energy VAD on the analyser triggers when the user speaks for about 220ms over an adaptive threshold (ambient floor, and the TTS echo level learned in the first 350ms of speaking). Two or more interim words that are not an echo of what the assistant just said also count. Barge-in cancels TTS, aborts the SSE request with `AbortController`, and posts a cancel for the turn so the server stops generating. An echo filter drops transcripts that mostly repeat the assistant's own words. Headphones make this much more reliable.

## Observability

Each turn produces one trace: state machine path with timestamps, guard result, route (intent and whether the LLM or rules decided), retrieval (query, tier filter, threshold, every hit with score, term coverage, missing terms), each tool call (args with the PIN masked, result or error, attempts, latency), the exact system prompt and messages sent to the model, the LLM call (provider, attempts, retries, TTFT, total time, tokens), the eligibility decision, verification result and escalation.

Metrics per turn: guard, route, retrieval, tools, LLM time to first token, LLM total, first token for the whole turn, and total. Token counts come from the API `usage` when Claude is used and are estimated (and labelled as estimated) in offline mode. Cost uses a configurable price table (`PRICE_TABLE_JSON`, defaults to $2 / $10 per million input / output tokens for `claude-sonnet-5-5`).

## Trade-offs

- **State machine over a free tool calling loop.** Less "agentic" on paper, but I can guarantee identity before account data, eligibility from facts, confirmation before destructive actions, and exactly-once side effects. Adding a new intent means adding one branch and one rule.
- **Deterministic eligibility.** The LLM never decides whether money moves. That costs flexibility for edge cases, which is what the escalation path is for.
- **Browser speech APIs instead of a hosted STT/TTS.** Zero keys and zero audio infrastructure, at the cost of browser support (Chrome and Edge for recognition) and voice quality. The interface (`feed`, `flush`, `cancelSpeech`) would let me swap in Deepgram or OpenAI Realtime over a WebSocket later.
- **Lexical grounding check.** Cheap, fast and explainable, but it can be fooled by paraphrase. A stronger version would use an NLI model or a second LLM judge on flagged answers only.
- **Pattern based injection guard.** Catches common attacks with zero latency. It will miss creative ones, which is why retrieved text is fenced as data and actions are gated by rules rather than model output.
- **In-memory sessions and Qdrant.** Fine for one instance and a demo. Horizontal scaling needs Redis for sessions and Qdrant Cloud (already supported via `QDRANT_URL`).
- **Retry only before the first token.** Restarting a stream after text is on screen would duplicate output, so mid-stream failures keep the partial answer and mark degraded mode.

## What I would do next

- Evaluation set: 100 labelled questions (answerable, unanswerable, adversarial) to tune the threshold and coverage cutoff, plus regression runs in CI.
- Hybrid retrieval (BM25 plus dense) and a cross-encoder reranker; it would make the coverage check less necessary.
- Swap browser speech for streaming STT/TTS over WebSockets with server-side VAD for lower latency and better barge-in.
- Persist traces to OpenTelemetry and a real store, with per-intent latency and cost dashboards.
- Human handoff inbox that receives the ticket with the full trace attached.

## Tests

```bash
make test
# or
cd backend && .venv/bin/python -m pytest -q                    # fastembed embeddings
cd backend && EMBEDDINGS=hash .venv/bin/python -m pytest -q    # fully offline embeddings
cd frontend && npm run build                                   # type check + production build
```

32 backend tests cover: query routing (questions vs requests), follow-up questions, chunking and tier metadata, retrieval thresholds and tier filters, injection and scope guards, grounding verification, the RAG answer path with citations, low confidence and out-of-scope escalation, the full refund chain in the right order, idempotency, the confirmation gate, enterprise escalation, transient and persistent tool failures, LLM timeout fallback, LLM 429 retry, a provider that always times out, session continuity across chat and voice (including spoken email and PIN), mid-stream cancellation, the SSE event sequence, the rate limiter, and the real Anthropic code path against a mocked HTTP transport (request shape, streaming, usage accounting, 429 retry).

## Deploy in 10 minutes

1. **Push to GitHub.** Create an empty repo and push this folder.
2. **Backend on Render.** New, then Blueprint, then pick the repo. Render reads `render.yaml` and builds `backend/Dockerfile` (the embedding model is baked into the image). In the service's Environment tab set `ANTHROPIC_API_KEY` (or leave it empty for offline mode) and add your Vercel URL to `CORS_ORIGINS` (any `*.vercel.app` origin is already allowed). Wait for `/api/health` to go green. The free plan has 512MB; if memory is tight, set `EMBEDDINGS=hash`.
3. **Frontend on Vercel.** New Project, import the repo, set Root Directory to `frontend`, framework Next.js (auto detected). Add `NEXT_PUBLIC_API_URL=https://<your-render-service>.onrender.com`. Deploy.
4. **Optional: Qdrant Cloud.** Create a free cluster, then set `QDRANT_URL` and `QDRANT_API_KEY` on Render. The knowledge base is re-indexed at boot.
5. Open the Vercel URL in Chrome, allow the microphone, and run the five step demo above.

Render free instances sleep after inactivity, so the first request can take about a minute. Open `/api/health` once before a live demo.

## Configuration

All settings are environment variables, documented in `backend/.env.example` and `frontend/.env.example`. The key ones: `LLM_PROVIDER` (auto, anthropic, mock), `LLM_MODEL`, `LLM_TTFT_TIMEOUT_S`, `LLM_MAX_RETRIES`, `EMBEDDINGS`, `QDRANT_URL`, `RETRIEVAL_MIN_SCORE`, `MIN_QUERY_COVERAGE`, `TOOL_MAX_ATTEMPTS`, `RATE_LIMIT_CAPACITY`, `SESSION_STORE_PATH`, `PRICE_TABLE_JSON`.

## Project layout

```
backend/
  app/
    main.py            FastAPI app, SSE endpoint, rate limiting, cancellation
    orchestrator.py    agent state machine, step streaming, traces, metrics
    llm.py             Claude provider, offline stub, router, retries and fallback
    guardrails.py      injection and scope guards, term coverage, grounding check
    policy_engine.py   deterministic eligibility rules with policy citations
    tools.py           mock tools, fault injection, idempotent actions, tickets
    mockdb.py          5 mock customers
    session.py         shared chat/voice session memory
    ratelimit.py       token bucket
    rag/               chunker, embeddings, Qdrant store
  kb/                  8 Nimbus Cloud policy documents
  tests/               pytest suite
frontend/
  app/page.tsx         main screen
  components/          message list, step timeline, voice panel, drawer, fault controls
  lib/                 SSE client, useAgent (session + streaming), useVoice (STT, TTS, VAD)
render.yaml            Render blueprint for the backend
LOOM_SCRIPT.md         walkthrough talk track
```
