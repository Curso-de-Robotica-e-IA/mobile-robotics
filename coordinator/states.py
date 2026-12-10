"""Explicit M1 state guards; future navigation has no implementation here."""
TRANSITIONS = {
    "IDLE": {"PREPARING"},
    "PREPARING": {"WAITING_FIRST_READING", "FINALIZING"},
    "WAITING_FIRST_READING": {"STABILIZING", "FINALIZING"},
    "STABILIZING": {"FINALIZING"},
    "FINALIZING": {"AWAITING_OPERATOR", "FINISHED", "ERROR"},
    "AWAITING_OPERATOR": {"PREPARING", "FINISHED"},
    "ERROR": {"AWAITING_OPERATOR"},
    "FINISHED": set(),
}


def transition(store, new, reason):
    old = store.manifest["coordinator_state"]
    if new not in TRANSITIONS[old]:
        raise ValueError(f"Invalid M1 transition: {old} -> {new}")
    store.event("state_transition", "coordinator", {"from": old, "to": new, "reason": reason})
    store.manifest["coordinator_state"] = new
    store.save_manifest()
