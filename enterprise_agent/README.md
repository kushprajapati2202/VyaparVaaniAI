# VyaparVaani Owner Agent (Google ADK → Agent Engine → Gemini Enterprise)

The shop owner's back-office agent. The counter voice agent (Gemini Live) runs the shop floor; this agent lets the
owner, from Gemini Enterprise, ask things like:

- "What needs my attention today?" → briefing: pending approvals, low stock with a reorder plan, top debtors
- "Approve Amit Shah's order, he pays at month end" → preview → owner says yes → approved, **announced at the counter**
- "Amit ka order - what do you recommend?" → rule-based credit assessment from the khata (APPROVE /
  ASK_PART_PAYMENT with the amount to collect now / REJECT), with the red and green flags behind it
- "રાહુલ નું કેટલું બાકી છે?" / "Rahul ne WhatsApp reminder mokli do" → reminder drafted in Gujarati with the
  exact amount, previewed, then a wa.me link the owner taps to send (audited, never sent automatically)
- "20 kg toor dal aaya hai" → restock (previewed, then confirmed)
- "What did the counter agent do this morning?" → step-by-step audit of every voice transaction

| Tool | Backend endpoint (`/api/v1/enterprise`) | Writes? |
|---|---|---|
| `get_shop_briefing` | `GET /briefing` | |
| `list_pending_approvals` | `GET /approvals` (each with a `credit_assessment`) | |
| `get_credit_profile` | `GET /customers/{name}/credit-profile?amount=` | |
| `send_payment_reminder` | `POST /customers/{name}/reminder` → WhatsApp link | yes, two-step |
| `decide_approval` | `POST /approvals/{order_number}/resolve` | yes, two-step |
| `list_top_debtors` / `get_customer_khata` | `GET /khata/debtors`, `GET /customers/{name}` | |
| `get_low_stock_reorder_plan` / `record_restock` | `GET /inventory/low-stock`, `POST /inventory/restock` | restock: two-step |
| `get_voice_agent_activity` / `get_automation_impact` | `GET /activity`, `GET /impact` | |

### Owner confirmation is enforced in code
The prompt asks for preview → confirm, but [`safety.py`](vyaparvaani_owner/safety.py) (an ADK `before_tool_callback`)
enforces it: a write runs only if the *same* decision was previewed in an *earlier* turn. The model cannot approve
in the turn it proposes, swap approve/reject or the order number after the owner agreed, or send a reminder text the
owner didn't see. Blocked calls return `OWNER_CONFIRMATION_REQUIRED` / `WAIT_FOR_OWNER_REPLY` and change nothing.
Offline proof: `python -m pytest tests` (9 tests). Live proof: `.venv/Scripts/python live_scenario_test.py` (real
Gemini, 5 turns: briefing → assessment → approve → Gujarati reminder; checks each write ran only after "yes").

Auth: bearer token `VYAPARVAANI_AGENT_TOKEN` (equals the backend's `ENTERPRISE_AGENT_TOKEN`, stored in Secret Manager).
Writes are audited with `actor_type=GEMINI_ENTERPRISE_AGENT`.

## Run locally
Keep this in its own venv: ADK pins `google-genai<3`, while the backend's Gemini Live engine needs 3.x.
```bash
cd enterprise_agent
python -m venv .venv && .venv/Scripts/pip install -r requirements.txt     # (.venv/bin on Linux/macOS)
cp vyaparvaani_owner/.env.example vyaparvaani_owner/.env                 # API URL + token + model access
.venv/Scripts/adk web                                                    # chat UI at http://localhost:8000 (use another backend port)
.venv/Scripts/python smoke_test.py                                       # scripted 4-turn owner conversation
```
Start the backend with `ENTERPRISE_AGENT_TOKEN=<same token>`.

## Deploy + register in Gemini Enterprise
`bash scripts/deploy_gcp.sh agent` then `bash scripts/deploy_gcp.sh register` (see the repo README).
Console alternative: Gemini Enterprise → your app → Agents → Add agent → *Custom agent via Agent Runtime* →
`projects/<project>/locations/us-central1/reasoningEngines/<id>`.
