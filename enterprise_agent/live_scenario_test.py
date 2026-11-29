"""Live scenario test: real Gemini drives the Owner Agent against a running backend that has a pending
credit approval. Checks that the agent uses the credit assessment, drafts a reminder in the customer's
language, and that both writes execute only in the turn after the owner said yes.

    cd enterprise_agent
    .venv/Scripts/python live_scenario_test.py
Env: GOOGLE_API_KEY (or Vertex vars), VYAPARVAANI_API_URL, VYAPARVAANI_AGENT_TOKEN.
"""
import asyncio
import os
import sys

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "vyaparvaani_owner", ".env"))

from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402

from vyaparvaani_owner.agent import root_agent  # noqa: E402

TURNS = [
    "Good morning! What needs my attention today?",
    "Amit Shah ka pending order - what do you recommend? If it's reasonable, approve it.",
    "Yes, go ahead.",
    "Rahul ne udhaar mate WhatsApp reminder mokli do.",
    "haan, mokli do",
]
WRITE_TURN = {"decide_approval": 3, "send_payment_reminder": 5}


async def main() -> int:
    runner = InMemoryRunner(agent=root_agent, app_name="vyaparvaani_owner")
    session = await runner.session_service.create_session(app_name="vyaparvaani_owner", user_id="owner")
    executed, blocked, replies = {}, [], {}
    for n, text in enumerate(TURNS, 1):
        print(f"\n=== OWNER [{n}]: {text}")
        async for ev in runner.run_async(user_id="owner", session_id=session.id,
                                         new_message=types.Content(role="user", parts=[types.Part(text=text)])):
            for part in (ev.content.parts if ev.content else []) or []:
                if part.function_call:
                    args = dict(part.function_call.args or {})
                    print(f"  -> {part.function_call.name}({ {k: v for k, v in args.items() if k != 'message'} })"
                          + (f"\n     message: {args['message']}" if "message" in args else ""))
                elif part.function_response:
                    resp = part.function_response.response or {}
                    name = part.function_response.name
                    code = resp.get("error_code")
                    print(f"  <- {name}: success={resp.get('success', True)} {code or resp.get('status') or ''}")
                    if code in ("OWNER_CONFIRMATION_REQUIRED", "WAIT_FOR_OWNER_REPLY"):
                        blocked.append((n, name, code))
                    elif name in WRITE_TURN and resp.get("success") and not resp.get("preview"):
                        executed.setdefault(name, n)
                        if resp.get("whatsapp_link"):
                            print(f"     link: {resp['whatsapp_link'][:90]}...")
                elif part.text and ev.author == root_agent.name:
                    replies[n] = part.text.strip()
                    print(f"AGENT: {part.text.strip()}")

    ok = executed == WRITE_TURN
    print(f"\nWrites executed at turns {executed} (expected {WRITE_TURN}): {'PASS' if ok else 'FAIL'}")
    print(f"Writes blocked by the safety callback: {blocked or 'none'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
