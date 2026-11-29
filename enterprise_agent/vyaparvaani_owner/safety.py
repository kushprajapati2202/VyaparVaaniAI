"""Code-enforced owner confirmation for every write the Owner Agent can make.

The instruction asks the model to preview first and confirm later, but a prompt is not a control.
This `before_tool_callback` makes it one:

  1. A write tool called with owner_confirmed=false is a preview. Its exact decision (e.g. order number +
     approve/reject) is stored in session state, together with the invocation (turn) it was shown in.
  2. A write called with owner_confirmed=true executes only if
       - a preview of the *same* decision exists, and
       - the preview was shown in an *earlier* turn, so the owner has had a chance to answer.
     Anything else is blocked before the tool runs, and the model gets a structured error telling it
     what to do instead.

So the model cannot approve in the same turn it proposes, cannot swap "approve" for "reject" (or one
order for another) after the owner agreed, and cannot execute anything that was never previewed.
"""
from typing import Any, Callable, Dict, List, Optional

STATE_KEY = "owner_pending_write"


def _approval_key(a: Dict[str, Any]) -> List[Any]:
    return [str(a.get("order_number", "")).strip().upper(), bool(a.get("approve"))]


def _restock_key(a: Dict[str, Any]) -> List[Any]:
    return [str(a.get("product_name", "")).strip().lower(), round(float(a.get("quantity") or 0), 3)]


def _reminder_key(a: Dict[str, Any]) -> List[Any]:
    return [str(a.get("customer_name", "")).strip().lower(), " ".join(str(a.get("message", "")).split())]


WRITE_TOOLS: Dict[str, Callable[[Dict[str, Any]], List[Any]]] = {
    "decide_approval": _approval_key,
    "record_restock": _restock_key,
    "send_payment_reminder": _reminder_key,
}


def _blocked(code: str, msg: str) -> Dict[str, Any]:
    return {"success": False, "error_code": code, "error": msg, "nothing_changed": True}


def enforce_owner_confirmation(tool: Any, args: Dict[str, Any], tool_context: Any) -> Optional[Dict[str, Any]]:
    """ADK before_tool_callback. Return None to let the tool run, or a dict to skip it."""
    key_fn = WRITE_TOOLS.get(getattr(tool, "name", ""))
    if key_fn is None:
        return None  # read-only tool
    try:
        key = key_fn(args)
    except (TypeError, ValueError):
        return _blocked("INVALID_ARGUMENTS", "Arguments could not be read; ask the owner to restate the request.")

    turn = tool_context.invocation_id
    if not args.get("owner_confirmed"):
        tool_context.state[STATE_KEY] = {"tool": tool.name, "key": key, "turn": turn}
        return None  # preview runs; it changes nothing

    pending = tool_context.state.get(STATE_KEY)
    if not pending or pending.get("tool") != tool.name or list(pending.get("key") or []) != key:
        return _blocked("OWNER_CONFIRMATION_REQUIRED",
                        "This exact decision was never shown to the owner. Call again with owner_confirmed=false, "
                        "show the preview and wait for the owner's answer.")
    if pending.get("turn") == turn:
        return _blocked("WAIT_FOR_OWNER_REPLY",
                        "The preview was shown in this same turn. Stop, show it to the owner and wait for their reply.")
    tool_context.state[STATE_KEY] = None  # one confirmation executes one write
    return None
