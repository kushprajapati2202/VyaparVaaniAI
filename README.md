# VyaparVaani AI (વેપારવાણી / व्यापारवाणी)
### Voice-driven agentic workflow automation for Indian kirana & MSME counters
**Track:** PS 02 – Voice-Driven Agentic Workflow Automation · Build with Google Gemini: Voice & Conversational AI Challenge

> The shopkeeper speaks in Gujarati, Hindi, Hinglish or English while serving customers. Gemini Live listens to the
> raw audio, calls tools against the shop's real ledger, stock and order systems, reads the transaction back, executes it
> after a spoken "haan", routes policy breaches to the owner, and confirms the outcome by voice.
>
> The owner, away from the shop, works with a second agent inside **Gemini Enterprise** (Google ADK on Vertex AI
> Agent Engine). It gives the day's briefing, decides the credit orders the counter agent escalated (the decision is
> spoken at the counter seconds later), chases udhaar and audits every voice transaction.

### Live deployment (Google Cloud)
| Component | Where |
|---|---|
| Counter app + API + Gemini Live WebSocket | **https://vyaparvaani-4zj7fv2fpa-el.a.run.app** (Cloud Run, asia-south1, Gemini Live via **Vertex AI**) |
| Owner agent | Vertex AI **Agent Engine**, `us-central1`, `reasoningEngines/1533734333230088192` (Google ADK; model on Vertex `global`) |

Verified 29 Nov 2026 & re-verified 10 Dec 2026:
- The live E2E suite passes **10/10** against the Cloud Run URL (`VV_BASE_URL=<url> python tests/qa_manual_verification.py`; 10 Dec 2026 run: avg **1.49 s** latency, `₹3.09` AI cost/txn).
- The deployed owner agent answers through Agent Engine using the same backend: briefing, credit recommendation.
- Note: Gemini Enterprise app registration (`.deploy_state/ge_register.json`) requires an active Gemini Enterprise license on the GCP user before `scripts/deploy_gcp.sh register` can succeed.

The service scales to zero when idle, so the first request after a pause takes a few seconds, and the demo SQLite
database re-seeds on a cold start. Set `MIN_INSTANCES=1` while recording.

---

## 1. Submission summary

### Target user & setting
The owner or counter staff of a neighbourhood **kirana / FMCG retail-wholesale shop** in Gujarat (demo shop: *Shree Ganesh
Kirana, Station Road, Ahmedabad*). They stand at a crowded **shop counter**, phone or laptop on the counter, often with
hands full or dusty, traffic and customers talking in the background. They speak Gujarati/Hindi/Hinglish, not English menus.

### Operational friction automated
Every credit sale and every payment is written twice today: once in the red **bahi-khata (credit ledger)** and once in
a billing app. Before that the shopkeeper checks stock behind the counter and does credit-limit arithmetic in their head.
That's roughly 1.5 minutes per transaction, entries are missed in rush hours, credit limits get breached ("he's a regular"),
and the owner finds out at night. VyaparVaani turns one spoken sentence into the complete, validated transaction.

### Action execution path
```
 Mic (browser) ──16 kHz PCM16──► FastAPI WebSocket ──► Gemini Live (gemini-3.8-live, native audio)
                                                        │  server VAD · barge-in · transcription
                                                        ▼
                                           tool call (function calling)
                                                        ▼
  AgentToolkit ── propose_order / propose_payment ──► validate: customer resolution (ambiguity!), stock,
                                                       credit policy, duplicates ── nothing written yet
             ◄─ read-back data ─┘
  Gemini speaks the read-back ("Rahulbhai ne 15 kilo chawal… ₹1,125 khata ma. Confirm karun?")
  user: "haan" ─► confirm_action ─► DB transaction: order + stock movement + khata entry + delivery task + audit log
                                   └─ policy breach ─► order PENDING_APPROVAL ─► Approval Center (owner)
                                                       owner decides ─► event bus ─► agent announces it by voice
  Gemini speaks the outcome (order no., new balance) ◄── 24 kHz PCM16 ── browser (gapless, flushed on barge-in)
  "undo" ─► undo_last_action ─► stock restored / reversing khata entry (within 15 min)
```
### Two agents, one system of record
```
 SHOP COUNTER                                   OWNER (anywhere)
 Counter agent: Gemini Live native audio        Owner agent: Google ADK on Vertex AI Agent Engine,
 (gemini-3.8-live, Cloud Run WebSocket)         registered in Gemini Enterprise
      │ 11 tools, propose → confirm                   │ 9 tools, preview → owner confirms
      ▼                                               ▼
  ┌──────────── VyaparVaani backend on Cloud Run (orders · stock · khata · approvals · audit) ────────────┐
  │  credit breach ─► Approval ─────────────────► "Approve Amit Shah's order" (Gemini Enterprise chat)   │
  │  counter speaks "Owner approved via Gemini Enterprise…" ◄── event bus ◄── /api/v1/enterprise/…      │
  └──────────────────────────────────────────────────────────────────────────────────────────────────────┘
```
The owner agent calls the token-protected `/api/v1/enterprise/*` API, and every write it makes is audited as
`GEMINI_ENTERPRISE_AGENT`. It mirrors the counter agent's safety contract: approvals and restocks are previewed first and
executed only after the owner explicitly confirms. Code: [`enterprise_agent/`](enterprise_agent/).

Everything the agent does is streamed to the UI: tool calls with latency, workflow steps, exceptions and every
**human checkpoint** (spoken confirmation, owner approval) on the *Agent activity* timeline, plus a live parchi (bill slip).

### Commercial viability (measured, see Analytics page → `/api/v1/bi/impact`)
The business case is **money protected**, not labour saved. The Analytics page computes it from the ledger:

| Money protected | How it is measured |
|---|---|
| Khata entries captured by voice (₹) | voice credit sales still standing + voice payments not reversed |
| Out-of-policy credit stopped for owner (₹) | order value the rule engine routed to approval (shopkeeper withdrawals excluded) |
| Credit blocked (₹) | the part of that the owner rejected |
| Missed-entry value avoided (₹) | captured value × manual missed-entry rate from the field study (`MANUAL_MISSED_ENTRY_PERCENT`, [docs/FIELD_STUDY_KIT.md](docs/FIELD_STUDY_KIT.md)) |

| Metric | How it is measured |
|---|---|
| Transactions completed, orders vs payments, undone | `SessionMetric` rows written by the agent |
| Straight-through automation % / owner-approval % | executed vs routed-to-owner transactions |
| Voice response latency (avg, p90) | end of user speech → first agent audio byte, every turn |
| Exceptions caught before writing | structured error codes (ambiguous name, duplicate, low stock, …) |
| Languages used | language reported by Gemini per transaction |
| AI cost per transaction | Live API `usage_metadata` tokens × list price (`gemini-3.8-live`) |
| Time & labour saved | measured voice time vs. configurable manual baseline (95 s) |

Measured in the live QA run (`tests/qa_manual_verification.py`, real Gemini Live, Nov 2026; one 10-turn session
covering an order with correction, an ambiguous-name clarification, an owner-approved credit order, and a payment
that was undone):

| | Result |
|---|---|
| Response latency (end of utterance → first agent audio, incl. tools) | avg **1.24 s**, p90 1.39 s; tools avg 75 ms. Spoken input adds the 500 ms end-of-speech window |
| Voice time per transaction (proposal → confirmed) | **10.3 s** vs 95 s manual baseline (assumption) |
| Gemini cost for the whole session | **₹7.44** (₹13.86 before the cost controls below) → ₹2.5 per executed transaction, ₹3.7 per transaction that stayed completed |
| Straight-through / owner-approved | 66.7% / 33.3% (by design: one scenario breaches the credit limit) |
| Re-run 29 Nov 2026 (same suite) | 10/10 pass · avg **1.09 s**, p90 1.38 s · ₹3.73 AI cost per transaction |
| Re-run 10 Dec 2026 (Cloud Run) | 10/10 pass · avg **1.49 s**, 20 steps, 10 human checkpoints · ₹3.09 AI cost per transaction |

The Live API re-bills the whole context (including earlier audio) on every turn, so AI cost per transaction is the
number that decides unit economics. At ₹2.5–3.7 it is of the same order as the ~₹3 of counter time a transaction costs
at ₹120/hour. The value is in speed at rush hour, zero missed khata entries and enforced credit limits, not labour
arbitrage alone. Pricing therefore has to be usage-tiered (base plan plus per-transaction bands), not a flat ₹299;
the Analytics page shows the break-even volume live from measured cost.

Cost controls built in: fresh Gemini context after every closed transaction (state lives server-side), sliding-window
context compression, lean tool results (internal UUIDs stripped), browser noise suppression and echo guard.

---

## 2. Key capabilities → where they live

| PS 02 capability | Implementation |
|---|---|
| Native real-time voice, sub-second turn-taking | `backend/app/services/voice_engine.py`: Gemini Live bidirectional audio, server VAD tuned for counters, latency per turn |
| Interruptions & spoken corrections | Live `interrupted` → browser playback flushed instantly; `update_pending_order` applies "nahi, 15 kilo" |
| Vernacular / code-switched speech | Gemini native audio + system prompt (mirror user's language) + custom vocabulary + Gujarati/Hindi/Tamil product & name aliases |
| Tool & API calling | `backend/app/agent/toolkit.py`: 11 tools over orders, inventory, khata ledger, BI |
| Multi-step orchestration | propose → read-back → confirm → (approval) → execute → announce; `WorkflowRun/WorkflowStep` persisted |
| Intelligent decisions | the model picks the tool; deterministic rule engine decides policy (`business_rules/rule_engine.py`) |
| Exception handling | `MULTIPLE_MATCHES` (flagged whether the model proposes or searches first), `CUSTOMER_NOT_FOUND`, `PRODUCT_NOT_FOUND`, `MISSING_INFORMATION`, `INSUFFICIENT_STOCK`, `POSSIBLE_DUPLICATE`, `report_unclear_input` for noisy / low-confidence speech |
| Human-in-the-loop | spoken confirmation for every write; owner Approval Center for credit / amount policy; decision pushed back and spoken |
| Transaction safety | nothing written before "yes"; idempotent confirm; duplicate guard; voice undo (stock + ledger reversal) |
| Workflow visibility | Agent activity timeline, live parchi, latency & cost badges, audit log, Analytics page |
| Gemini Enterprise | `enterprise_agent/vyaparvaani_owner/`: ADK `Agent` on Agent Engine, registered in Gemini Enterprise; briefing, approvals with an explainable credit assessment (announced at the counter), Gujarati/Hindi WhatsApp udhaar reminders, restock, voice audit trail. Owner confirmation enforced in code by a `before_tool_callback` (`safety.py`), not just the prompt |
| Acoustic & field resilience | browser AEC + noise suppression, echo guard, low start-of-speech sensitivity, session resumption on network drops, typed fallback, degraded mode (Gemini text / rule-based + browser STT + edge-tts) |

---

## 3. Quickstart

```bash
cp .env.example .env            # set GEMINI_API_KEY (Google AI Studio)

# backend
cd backend && pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# frontend (second terminal)
cd frontend && npm install && npm run dev     # http://localhost:5173  → Voice Counter → tap the mic
```
Use Chrome, allow the microphone; headphones give the cleanest barge-in (the echo guard covers speakers).

### Tests
```bash
cd backend
python -m pytest tests/ --ignore=tests/qa_manual_verification.py   # 37 unit/integration tests, Gemini mocked
python tests/qa_manual_verification.py                             # live E2E against a running server + real Gemini Live
python tests/qa_audio_e2e.py                                       # real PCM16 audio-to-audio + noise E2E against Gemini Live

# enterprise owner agent safety tests (from repo root)
python -m pytest enterprise_agent/tests/                             # 9 safety-callback tests
```

### Deploy to Google Cloud Run (single container)
```bash
gcloud run deploy vyaparvaani --source . --region asia-south1 --allow-unauthenticated \
  --timeout 3600 --session-affinity \
  --set-env-vars GEMINI_LIVE_MODEL=gemini-3.8-live \
  --set-secrets GEMINI_API_KEY=GEMINI_API_KEY:latest
```
Vertex AI instead of an API key: `GOOGLE_GENAI_USE_VERTEXAI=True GOOGLE_CLOUD_PROJECT=<project>`.
SQLite is for demos; set `DATABASE_URL` to Cloud SQL PostgreSQL (`postgresql+asyncpg://…`) for production.
The in-process event bus assumes one instance (`--max-instances 1` for the demo); swap it for Pub/Sub or Redis to scale out.

---

## 4. Project layout
```text
backend/app/
  agent/            toolkit.py (tools + safety + workflow tracking), prompts.py, fallback.py, events.py, errors.py
  services/         voice_engine.py (Gemini Live session), order/ledger/inventory/customer/approval/bi services
  business_rules/   deterministic credit / amount / discount policies
  api/v1/endpoints/ REST + /voice/live WebSocket
  models/           SQLAlchemy models (orders, khata ledger, approvals, workflow runs, tool calls, metrics)
frontend/src/features/voice/   VoiceCommandCenter.tsx, audio.ts (mic worklet + PCM player), ParchiCard, ActivityTimeline
enterprise_agent/vyaparvaani_owner/  ADK owner agent (agent.py, tools.py) for Agent Engine + Gemini Enterprise
enterprise_agent/smoke_test.py       live multi-turn test of the owner agent against a running backend
scripts/deploy_gcp.sh                Cloud Run + Agent Engine + Gemini Enterprise registration
Dockerfile          Cloud Run image (React build served by FastAPI)
```
