"""
EchoActivity — the only activity in Phase 1.

Returns {"echo": <input>} and increments side_effect_counter to prove
exactly-once execution in later phases.
"""
from typing import Any

from sqlalchemy import update

from perpetua.common.models import SideEffectCounter



def run_echo_activity_inline(session, activity_input: dict[str, Any]) -> dict[str, Any]:
    """
    INLINE_TRANSACTIONAL execution logic.
    Performs the persistence update to SideEffectCounter inside the caller's transaction.
    """
    session.execute(
        update(SideEffectCounter)
        .where(SideEffectCounter.id == 1)
        .values(count=SideEffectCounter.count + 1)
    )
    return {"echo": activity_input}


def run_charge_activity(activity_input: dict[str, Any]) -> dict[str, Any]:
    """
    Phase 4: stands in for a side effect that must not be double-executed
    (e.g. an external charge). Pure computation — no DB I/O here. The
    worker records the result in the side_effects table, keyed by
    idempotency key, in its own transaction (see worker/main.py).
    """
    return {"charged": True, "amount": activity_input.get("amount")}

def run_check_inventory(session, activity_input: dict[str, Any]) -> dict[str, Any]:
    item_id = activity_input.get("item_id")
    # Fake logic
    if item_id == "instock_item":
        return {"in_stock": True, "price": 100}
    return {"in_stock": False}

def run_charge_card(session, activity_input: dict[str, Any]) -> dict[str, Any]:
    return {"charged": True, "amount": activity_input.get("amount")}

def run_check_fraud(session, activity_input: dict[str, Any]) -> dict[str, Any]:
    return {"passed": True}

def run_ship_item(session, activity_input: dict[str, Any]) -> dict[str, Any]:
    return {"shipped": True, "provider": activity_input.get("provider")}
