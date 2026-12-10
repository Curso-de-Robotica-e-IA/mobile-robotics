"""Durable per-session index, per-run manifest, and append-only operational events."""
import csv
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def atomic_json(path, data):
    path = Path(path)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def commit_version():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], stderr=subprocess.DEVNULL,
                                       text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


class Session:
    def __init__(self, config, path=None):
        self.config = config
        if path:
            self.path = Path(path)
            self.data = json.loads((self.path / "session.json").read_text())
        else:
            sid = str(uuid.uuid4())
            self.path = Path(config["output_dir"]) / "jserd" / "protocol_v1" / ("session_" + sid)
            self.path.mkdir(parents=True, exist_ok=False)
            self.data = {"manifest_schema_version": 1, "protocol_version": "jserd-v1",
                         "session_id": sid, "created_at_utc": utc_now(), "configuration": config,
                         "versions": {"coordinator_commit": commit_version(), **config["versions"]},
                         "runs": [], "session_end_reason": None}
            self.save()

    def save(self):
        atomic_json(self.path / "session.json", self.data)

    def create_run(self, planned_round=1, retry_of_run_id=None, acceptance=None):
        if any(r["state"] not in ("FINISHED", "AWAITING_OPERATOR", "ERROR") for r in self.data["runs"]):
            raise RuntimeError("An active attempt must not be resumed")
        if self.data["runs"]:
            previous = self.data["runs"][-1]
            if not isinstance(acceptance, dict) or acceptance.get("previous_run_id") != previous["run_id"] or acceptance.get("decision") not in ("continue", "retry"):
                raise ValueError("A recorded operator decision is required for another run")
            if acceptance["decision"] == "retry" and (retry_of_run_id != previous["run_id"] or planned_round != previous["planned_round"]):
                raise ValueError("Retry must use a new run ID for the same planned round")
            if acceptance["decision"] == "continue" and (retry_of_run_id is not None or planned_round != previous["planned_round"] + 1):
                raise ValueError("Continue must advance to the next planned round")
            log = self.path / "runs" / previous["run_id"] / "events.jsonl"
            if not any(json.loads(line).get("record_seq") == acceptance.get("event_record_seq") and
                       json.loads(line).get("event_type") == "operator_decision" and
                       json.loads(line).get("details", {}).get("decision") == acceptance["decision"]
                       for line in log.read_text().splitlines()):
                raise ValueError("Operator acceptance must be recorded in the previous run")
        elif acceptance is not None or retry_of_run_id is not None or planned_round != 1:
            raise ValueError("Invalid initial attempt")
        rid = str(uuid.uuid4())
        c, route = self.config["condition"], self.config["route"]
        condition = {**c, "map_file": route["map_file"], "route_version": route["route_version"],
                     "speed_target_mps": route["speed_target_mps"]}
        manifest = {
            "manifest_schema_version": 1, "protocol_version": "jserd-v1", "ble_contract_version": 1,
            "session_id": self.data["session_id"], "run_id": rid, "planned_round": planned_round,
            "attempt_index": len(self.data["runs"]) + 1, "retry_of_run_id": retry_of_run_id,
            "previous_run_acceptance": acceptance, "condition": condition,
            "versions": self.data["versions"], "coordinator_state": "IDLE", "outcome": None,
            "trigger": None, "app_end_reason": None, "nav_result": None,
            "safety": {"immobile_confirmed": None, "method": None, "supervisor_triggered": None},
            "ble": {"csv_status": "not_started", "csv_uri": None, "local_copy": None,
                    "local_copy_sha256": None, "reading_count": None, "last_event_seq": None,
                    "missing_event_seq_ranges": []},
            "timing": {"created_at_utc": utc_now(), "collection_started_app_epoch_ms": None,
                       "collection_started_app_mono_ns": None, "first_reading_app_mono_ns": None,
                       "navigation_started_at_utc": None, "navigation_ended_at_utc": None,
                       "closed_at_utc": None, "clock_offset_ms": None,
                       "clock_offset_uncertainty_ms": None},
            "commands": [], "quality_status": "pending_review",
            "files": {"events": "events.jsonl", "navigation": "navigation.csv", "rosbag": None},
            "ready_for_navigation": False,
        }
        folder = self.path / "runs" / rid
        folder.mkdir(parents=True, exist_ok=False)
        store = Run(self, manifest)
        store.save_manifest()
        with (folder / "navigation.csv").open("w", newline="") as handle:
            csv.writer(handle).writerow(["received_at_utc", "ros_stamp", "source", "x", "y",
                                         "linear_x", "linear_y", "angular_z", "status"])
            handle.flush()
            os.fsync(handle.fileno())
        self.data["runs"].append({"run_id": rid, "planned_round": planned_round,
                                  "attempt_index": manifest["attempt_index"],
                                  "retry_of_run_id": retry_of_run_id, "state": "IDLE", "outcome": None})
        self.save()
        return store

    def recover(self):
        """Never resume active commands; preserve evidence and require a new operator decision."""
        affected = []
        known = {entry["run_id"] for entry in self.data["runs"]}
        for manifest_path in (self.path / "runs").glob("*/manifest.json"):
            if manifest_path.parent.name not in known:
                m = json.loads(manifest_path.read_text())
                self.data["runs"].append({"run_id": m["run_id"], "planned_round": m["planned_round"],
                                          "attempt_index": m["attempt_index"],
                                          "retry_of_run_id": m["retry_of_run_id"],
                                          "state": m["coordinator_state"], "outcome": m["outcome"]})
                self.save()
        for entry in self.data["runs"]:
            store = Run(self, json.loads((self.path / "runs" / entry["run_id"] / "manifest.json").read_text()))
            store.check_log()
            if store.manifest["coordinator_state"] in ("IDLE", "PREPARING", "WAITING_FIRST_READING",
                                                        "STABILIZING", "NAVIGATING", "HALTING",
                                                        "FINALIZING"):
                store.event("safety_event", "coordinator",
                            {"reason": "coordinator_restart", "robot_stop": "unknown",
                             "app_state": "unknown", "operator_action_required": True})
                store.manifest["outcome"] = "technical_failure"
                store.manifest["trigger"] = "coordinator_restart"
                store.manifest["coordinator_state"] = "AWAITING_OPERATOR"
                store.manifest["ble"]["csv_status"] = "unknown" if store.manifest["ble"]["csv_status"] != "saved" else "saved"
                store.manifest["timing"]["closed_at_utc"] = utc_now()
                store.save_manifest()
                affected.append(entry["run_id"])
        return affected


class Run:
    def __init__(self, session, manifest):
        self.session, self.manifest = session, manifest
        self.path = session.path / "runs" / manifest["run_id"]
        self.seq = self._last_seq()
        self.seen_event_seq = set()
        self.last_event_seq = manifest["ble"]["last_event_seq"]

    def _last_seq(self):
        path = self.path / "events.jsonl"
        if not path.exists():
            return 0
        last = 0
        with path.open(encoding="utf-8") as handle:
            for line in handle:
                try:
                    last = max(last, json.loads(line)["record_seq"])
                except (ValueError, KeyError):
                    continue
        return last

    def check_log(self):
        path = self.path / "events.jsonl"
        if path.exists():
            with path.open("rb+") as handle:
                contents = handle.read()
                if contents and not contents.endswith(b"\n"):
                    handle.seek(contents.rfind(b"\n") + 1)
                    handle.truncate()
                    handle.flush()
                    os.fsync(handle.fileno())
            self.seq = self._last_seq()

    def save_manifest(self):
        atomic_json(self.path / "manifest.json", self.manifest)
        for entry in self.session.data["runs"]:
            if entry["run_id"] == self.manifest["run_id"]:
                entry["state"] = self.manifest["coordinator_state"]
                entry["outcome"] = self.manifest["outcome"]
        self.session.save()

    def event(self, event_type, source, details, payload=None, command_id=None):
        self.seq += 1
        row = {"record_seq": self.seq, "session_id": self.manifest["session_id"],
               "run_id": self.manifest["run_id"], "event_type": event_type, "source": source,
               "received_at_utc": utc_now(), "received_mono_ns": time.monotonic_ns(),
               "details": details}
        if command_id:
            row["command_id"] = command_id
        if isinstance(payload, dict):
            for original, field in (("event_seq", "app_event_seq"), ("epoch_ms", "app_epoch_ms"),
                                    ("mono_ns", "app_mono_ns")):
                if original in payload:
                    row[field] = payload[original]
            row["payload"] = payload
        with (self.path / "events.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return row
