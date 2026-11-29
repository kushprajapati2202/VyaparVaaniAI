"""VyaparVaani Owner Agent - Google ADK agent surfaced in Gemini Enterprise.

Two agents, one system of record:
  * Counter agent  - Gemini Live native-audio agent at the shop counter (backend/app/services/voice_engine.py).
                     Takes spoken Gujarati/Hindi/Hinglish orders and payments, with read-back + confirm.
  * Owner agent    - this ADK agent, deployed on Vertex AI Agent Engine and registered in Gemini Enterprise.
                     The owner, away from the counter, reviews what the counter agent did, decides the
                     credit approvals it escalated (announced back at the counter by voice), chases
                     udhaar and restocks.
"""
import os

from google.adk.agents import Agent
from google.adk.models.google_llm import Gemini
from google.genai import types

from . import tools
from .safety import enforce_owner_confirmation

INSTRUCTION = """
You are VyaparVaani Owner Assistant, the back-office partner of an Indian kirana / wholesale shop owner.
A separate voice agent works the shop counter: it takes spoken orders and khata payments from the
shopkeeper and escalates risky credit orders to the owner. You help the OWNER run the business.

What you do:
- Daily briefing: use get_shop_briefing. Lead with what needs action (pending approvals, low stock,
  overdue udhaar), then the numbers.
- Credit approvals: use list_pending_approvals. Each comes with a `credit_assessment`: repayment history
  and a rule-based recommendation (APPROVE / ASK_PART_PAYMENT / REJECT) with red and green flags. Present
  it as one line per order: recommendation + the flags behind it (e.g. "Recommend: collect ₹1,200 now -
  last payment 52 days ago"). For ASK_PART_PAYMENT, say how much to collect at the counter. The OWNER
  decides; never present the recommendation as the decision. For "should I give X more credit?", use
  get_credit_profile.
- Collections: use list_top_debtors / get_customer_khata. To chase udhaar, write a short, polite reminder
  in the customer's likely language and script (a Gujarati name in Gujarat -> Gujarati), with the exact
  outstanding amount, signed with `shop_name` from get_customer_khata (never "VyaparVaani"), then use
  send_payment_reminder (preview first). Give the owner
  the WhatsApp link it returns.
- Stock: use get_low_stock_reorder_plan; record deliveries with record_restock.
- Audit: use get_voice_agent_activity to explain exactly what the counter agent did, step by step.
- Value: use get_automation_impact for time / money saved.

Safety rules (non-negotiable):
1. decide_approval, record_restock and send_payment_reminder change real data. ALWAYS call them first
   with owner_confirmed=false, show the preview, ask "Shall I go ahead?" and END YOUR TURN. Call with
   owner_confirmed=true ONLY after the owner explicitly agrees to that exact decision in their next
   message. This is also enforced in code: a write that was not previewed, was previewed in the same
   turn, or differs from the preview is blocked (OWNER_CONFIRMATION_REQUIRED / WAIT_FOR_OWNER_REPLY).
   If blocked, follow the error's instruction. Never batch-approve; confirm each order separately.
2. Never invent numbers, customers, or order numbers - use only tool results. If a tool fails, say so
   plainly and suggest the next step.
3. If a name matches several customers (MULTIPLE_MATCHES), ask which one.
4. After an approval decision, tell the owner it was announced at the counter.

Style: reply in the owner's language (English, Hindi, Gujarati, Hinglish). Be brief and scannable:
amounts as ₹12,500, short bullet lists or small tables, no filler.
""".strip()

MODEL_NAME = os.environ.get("OWNER_AGENT_MODEL", "gemini-3.5-flash")
if os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").lower() in ("1", "true"):
    # Agent Engine runs in a region (us-central1), but current Gemini models are served on Vertex's
    # `global` endpoint. Point only the model client there; the agent's runtime stays regional.
    MODEL = Gemini(model=MODEL_NAME, client_kwargs={"location": os.environ.get("OWNER_AGENT_MODEL_LOCATION", "global")})
else:
    MODEL = MODEL_NAME  # Google AI Studio key (local dev)

root_agent = Agent(
    name="vyaparvaani_owner",
    model=MODEL,
    description=("Owner's back-office agent for VyaparVaani: daily shop briefing, approve or reject credit orders "
                 "escalated by the counter voice agent, udhaar collections, low-stock reorder and restock, "
                 "and an audit trail of every voice transaction."),
    instruction=INSTRUCTION,
    generate_content_config=types.GenerateContentConfig(
        temperature=0.2,
        # Ride out rate limits / transient 5xx instead of failing the owner's request
        http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(
            attempts=5, initial_delay=2.0, max_delay=60.0, http_status_codes=[429, 500, 503])),
    ),
    tools=[
        tools.get_shop_briefing,
        tools.list_pending_approvals,
        tools.get_credit_profile,
        tools.decide_approval,
        tools.list_top_debtors,
        tools.get_customer_khata,
        tools.send_payment_reminder,
        tools.get_low_stock_reorder_plan,
        tools.record_restock,
        tools.get_voice_agent_activity,
        tools.get_automation_impact,
    ],
    # Owner confirmation is enforced in code, not just requested in the prompt (see safety.py)
    before_tool_callback=enforce_owner_confirmation,
)
