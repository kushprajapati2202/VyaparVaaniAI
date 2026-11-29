"""Offline tests: the owner-confirmation contract is enforced in code, whatever the model does.

    cd enterprise_agent && .venv/Scripts/python -m pytest tests -q
"""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vyaparvaani_owner"))
from safety import STATE_KEY, enforce_owner_confirmation  # noqa: E402  (no ADK import needed)


class Ctx:
    def __init__(self):
        self.state = {}
        self.invocation_id = "turn-1"


def tool(name):
    return SimpleNamespace(name=name)


APPROVE = {"order_number": "ORD-1", "approve": True, "note": "ok"}


def call(ctx, name, args, confirmed):
    return enforce_owner_confirmation(tool(name), {**args, "owner_confirmed": confirmed}, ctx)


def test_read_only_tools_pass_through():
    ctx = Ctx()
    assert enforce_owner_confirmation(tool("get_shop_briefing"), {}, ctx) is None
    assert ctx.state == {}


def test_preview_then_confirm_in_next_turn_executes_once():
    ctx = Ctx()
    assert call(ctx, "decide_approval", APPROVE, False) is None       # preview runs
    ctx.invocation_id = "turn-2"                                        # owner replied "yes"
    assert call(ctx, "decide_approval", APPROVE, True) is None         # write runs
    assert ctx.state[STATE_KEY] is None
    again = call(ctx, "decide_approval", APPROVE, True)                 # a second write needs a new preview
    assert again["error_code"] == "OWNER_CONFIRMATION_REQUIRED"


def test_confirm_without_preview_is_blocked():
    r = call(Ctx(), "decide_approval", APPROVE, True)
    assert r["error_code"] == "OWNER_CONFIRMATION_REQUIRED" and r["nothing_changed"]


def test_self_confirm_in_same_turn_is_blocked():
    ctx = Ctx()
    call(ctx, "decide_approval", APPROVE, False)
    r = call(ctx, "decide_approval", APPROVE, True)
    assert r["error_code"] == "WAIT_FOR_OWNER_REPLY"


def test_changed_decision_after_preview_is_blocked():
    ctx = Ctx()
    call(ctx, "decide_approval", APPROVE, False)
    ctx.invocation_id = "turn-2"
    flipped = call(ctx, "decide_approval", {**APPROVE, "approve": False}, True)
    other_order = call(ctx, "decide_approval", {**APPROVE, "order_number": "ORD-2"}, True)
    assert flipped["error_code"] == other_order["error_code"] == "OWNER_CONFIRMATION_REQUIRED"


def test_order_number_case_and_note_do_not_matter():
    ctx = Ctx()
    call(ctx, "decide_approval", APPROVE, False)
    ctx.invocation_id = "turn-2"
    assert call(ctx, "decide_approval", {**APPROVE, "order_number": " ord-1 ", "note": "changed"}, True) is None


def test_restock_quantity_must_match_preview():
    ctx = Ctx()
    call(ctx, "record_restock", {"product_name": "Rice", "quantity": 25}, False)
    ctx.invocation_id = "turn-2"
    assert call(ctx, "record_restock", {"product_name": "Rice", "quantity": 250}, True)["error_code"] == \
        "OWNER_CONFIRMATION_REQUIRED"
    assert call(ctx, "record_restock", {"product_name": "rice", "quantity": 25.0}, True) is None


def test_reminder_must_send_the_exact_previewed_text():
    ctx = Ctx()
    msg = {"customer_name": "Amit", "message": "Amitbhai, ₹7,500 baaki chhe."}
    call(ctx, "send_payment_reminder", msg, False)
    ctx.invocation_id = "turn-2"
    edited = call(ctx, "send_payment_reminder", {**msg, "message": "Pay ₹75,000 now"}, True)
    assert edited["error_code"] == "OWNER_CONFIRMATION_REQUIRED"
    assert call(ctx, "send_payment_reminder", {**msg, "message": "Amitbhai,  ₹7,500 baaki chhe. "}, True) is None


def test_bad_arguments_are_blocked_not_crashing():
    r = call(Ctx(), "record_restock", {"product_name": "Rice", "quantity": "lots"}, False)
    assert r["error_code"] == "INVALID_ARGUMENTS"
