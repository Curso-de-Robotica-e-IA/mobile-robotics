"""Terminal entry point for one stopped-robot attempt."""
import argparse
import json
import sys

from .config import load_config
from .engine import Coordinator
from .simulator import SimulatedApp
from .storage import Session, Run, utc_now
from .transport import RosBleTransport


def main():
    parser = argparse.ArgumentParser(description="JSERD M1 stopped-robot coordinator")
    parser.add_argument("config", help="Validated JSON session configuration")
    parser.add_argument("--simulate", action="store_true", help="Use a local contract simulator")
    parser.add_argument("--resume-session", help="Existing session directory; never resumes an active run")
    args = parser.parse_args()
    config = load_config(args.config)
    if args.resume_session:
        session = Session(config, args.resume_session)
        if session.data["configuration"] != config:
            raise SystemExit("Configuration differs from the persisted session.")
        affected = session.recover()
        if affected:
            print("Interrupted attempt(s) marked technical_failure; robot and app state are unknown:", *affected)
            print("Verify robot stop and scanner state manually before any new attempt.")
        previous = session.data["runs"][-1] if session.data["runs"] else None
        if previous and previous["outcome"] != "technical_failure" and previous["planned_round"] >= config["planned_rounds"]:
            raise SystemExit("Planned rounds already reached.")
        decision = "retry" if previous and previous["outcome"] == "technical_failure" else "continue"
    else:
        session = Session(config)
        previous, decision = None, None
    print("Session:", session.path)
    print("Robot must remain stationary. Confirm scanner/advertiser identity and roles, BLE connection,")
    print("mount, corridor clearance, initial position, and local CSV destination.")
    if input("Type CONFIRM to start a new attempt: ").strip() != "CONFIRM":
        print("No attempt started.")
        return
    acceptance = None
    if previous:
        if input(f"Type {decision.upper()} to authorize a new run: ").strip() != decision.upper():
            print("No new attempt started.")
            return
        prior = Run(session, json.loads((session.path / "runs" / previous["run_id"] / "manifest.json").read_text()))
        accepted = prior.event("operator_decision", "operator",
                               {"decision": decision, "previous_run_id": previous["run_id"],
                                "checks": "confirmed manually"})
        acceptance = {"previous_run_id": previous["run_id"], "decision": decision,
                      "accepted_at_utc": utc_now(), "event_record_seq": accepted["record_seq"]}
    planned_round = (previous["planned_round"] if decision == "retry" else previous["planned_round"] + 1) if previous else 1
    store = session.create_run(planned_round=planned_round,
                               retry_of_run_id=previous["run_id"] if decision == "retry" else None,
                               acceptance=acceptance)
    store.event("operator_decision", "operator", {"decision": decision or "start",
                "previous_run_id": previous["run_id"] if previous else None,
                "checks": "confirmed manually"})
    transport = SimulatedApp() if args.simulate else RosBleTransport()
    try:
        result = Coordinator(store, transport).execute(config, on_ready=lambda m: print(
            "BLE gate ready; robot remains stationary. No Nav2 goal sent."))
        print(json.dumps({"run_id": result["run_id"], "state": result["coordinator_state"],
                          "outcome": result["outcome"], "trigger": result["trigger"],
                          "ready_for_navigation": result["ready_for_navigation"],
                          "csv_status": result["ble"]["csv_status"],
                          "csv_uri_on_scanner": result["ble"]["csv_uri"],
                          "manifest": str(store.path / "manifest.json")}, indent=2))
    finally:
        transport.close()


if __name__ == "__main__":
    main()
