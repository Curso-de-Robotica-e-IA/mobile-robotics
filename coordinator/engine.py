"""One stopped-robot M1 attempt. No method in this module sends a navigation goal."""
import json
import time
import uuid

from .config import app_params
from .contract import validate_reply, valid_reading, integer, CSV_STATUSES
from .states import transition


class AttemptFailure(Exception):
    pass


class Coordinator:
    def __init__(self, store, transport, receipt_timeout=3, terminal_timeout=10,
                 stop_timeout=30, first_timeout=5, stabilization=1):
        self.store, self.transport = store, transport
        self.receipt_timeout, self.terminal_timeout = receipt_timeout, terminal_timeout
        self.stop_timeout, self.first_timeout, self.stabilization = stop_timeout, first_timeout, stabilization
        self.latest_state = None
        self.latest_ble = None
        self.first_reading = None
        self.pending_readings = []
        self.failed_reason = None

    def _record_event(self, payload):
        s = self.store
        if type(payload) is not dict:
            s.event("ble_event", "app", {"validation": "malformed"}, {"raw": payload})
            return
        seq = payload.get("event_seq")
        duplicate = integer(seq) and seq in s.seen_event_seq
        validation = "valid" if payload.get("schema_version") == 1 and payload.get("run_id") == s.manifest["run_id"] and integer(seq) else "invalid"
        details = {"validation": validation, "duplicate": duplicate}
        if validation == "valid" and not duplicate:
            s.seen_event_seq.add(seq)
            if s.last_event_seq is not None and seq > s.last_event_seq + 1:
                gap = [s.last_event_seq + 1, seq - 1]
                s.manifest["ble"]["missing_event_seq_ranges"].append(gap)
                details["missing_event_seq_range"] = gap
            if s.last_event_seq is None or seq > s.last_event_seq:
                s.last_event_seq = seq
                s.manifest["ble"]["last_event_seq"] = seq
            if payload.get("status_ble") == "desconectado" or payload.get("end_reason") == "ble_disconnected":
                self.latest_ble = False
            if payload.get("evento") == "coleta_encerrada":
                self.latest_state = "finished"
                self._csv(payload, event=True)
            s.save_manifest()
        s.event("ble_event", "app", details, payload)
        if validation == "valid" and not duplicate and payload.get("evento") == "leitura":
            started = s.manifest["timing"]["collection_started_app_mono_ns"]
            if started is None:
                self.pending_readings.append(payload)
            elif valid_reading(payload, s.manifest["run_id"], started):
                self._accept_reading(payload)

    def _accept_reading(self, payload):
        if self.first_reading is None:
            self.first_reading = payload
            self.store.manifest["timing"]["first_reading_app_mono_ns"] = payload["mono_ns"]
            self.store.save_manifest()

    def _csv(self, result, event=False):
        b = self.store.manifest["ble"]
        status = result.get("csv_status")
        if event and status not in CSV_STATUSES:
            return
        if status in CSV_STATUSES and status != "saved":
            b["csv_status"] = status
        if status == "saved" or (not event and "csv_uri" in result):
            uri = result.get("csv_uri")
            count = result.get("reading_count", result.get("leituras"))
            if isinstance(uri, str) and uri and integer(count) and (not event or status == "saved"):
                b["csv_status"], b["csv_uri"], b["reading_count"] = "saved", uri, count
        if result.get("end_reason") in ("route_complete", "ble_disconnected", "cancelled", "technical_failure"):
            self.store.manifest["app_end_reason"] = result["end_reason"]
        self.store.save_manifest()

    def _incoming(self, packet, pending=None):
        kind, payload = packet
        if kind == "event":
            self._record_event(payload)
            return None
        if kind == "malformed":
            self.store.event("ble_event", "transport", {"validation": "malformed"}, payload)
            return None
        try:
            validate_reply(payload)
        except ValueError as exc:
            self.store.event("command_reply", "app", {"validation": "invalid", "reason": str(exc)}, payload)
            return None
        matching = (pending is not None and payload["run_id"] == self.store.manifest["run_id"] and
                    payload["command_id"] == pending["command_id"])
        self.store.event("command_reply", "app",
                         {"validation": "valid" if matching else "unmatched", "phase": payload["phase"]},
                         payload, payload["command_id"])
        if not matching:
            return None
        self.latest_state, self.latest_ble = payload["app_state"], payload["ble_connected"]
        record = pending
        if payload["phase"] == "recebido":
            record["received_at_utc"] = self.store_event_time()
        else:
            if record.get("terminal") is None:
                record["terminal"] = payload
                record["terminal_at_utc"] = self.store_event_time()
            else:
                self.store.event("command_reply", "coordinator", {"duplicate_terminal": True},
                                 payload, payload["command_id"])
        record["phase"] = payload["phase"]
        self.store.save_manifest()
        return payload

    @staticmethod
    def store_event_time():
        from .storage import utc_now
        return utc_now()

    def _wait(self, pending, seconds, terminal=False):
        end = time.monotonic() + seconds
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                return None
            packet = self.transport.receive(remaining)
            if packet is None:
                return None
            reply = self._incoming(packet, pending)
            if reply and reply["phase"] in ("concluido", "erro"):
                return reply
            if reply and reply["phase"] == "recebido" and not terminal:
                return reply

    def command(self, action, params, reconcile=True):
        s = self.store
        cmd = {"schema_version": 1, "run_id": s.manifest["run_id"],
               "command_id": str(uuid.uuid4()), "action": action, "params": params}
        record = {"action": action, "command_id": cmd["command_id"], "params": params,
                  "sent_at_utc": self.store_event_time(), "received_at_utc": None,
                  "terminal_at_utc": None, "terminal": None, "phase": None, "resends": 0}
        s.manifest["commands"].append(record)
        s.save_manifest()
        s.event("command_sent", "coordinator", {"action": action, "resend": False}, cmd, cmd["command_id"])
        self.transport.send(cmd)
        first = self._wait(record, self.receipt_timeout)
        if first and first["phase"] in ("concluido", "erro"):
            return first
        if first is None:
            record["resends"] = 1
            s.save_manifest()
            s.event("command_sent", "coordinator", {"action": action, "resend": True}, cmd, cmd["command_id"])
            self.transport.send(cmd)
            first = self._wait(record, self.receipt_timeout)
            if first and first["phase"] in ("concluido", "erro"):
                return first
        if first and first["phase"] == "recebido":
            result = self._wait(record, self.stop_timeout if action == "stop" else self.terminal_timeout,
                                terminal=True)
            if result:
                return result
        self.failed_reason = f"{action}_terminal_unknown"
        s.event("safety_event", "coordinator", {"reason": self.failed_reason, "advancement_suspended": True})
        if reconcile and action != "get_state":
            state = self.command("get_state", {}, reconcile=False)
            if state and state["phase"] == "concluido":
                self._csv(state["result"])
        return None

    def _observe(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            packet = self.transport.receive(end - time.monotonic())
            if packet:
                self._incoming(packet)
                if self.latest_state in ("saving", "finished", "error") or self.latest_ble is False:
                    raise AttemptFailure("collection_or_ble_inactive")
        return

    def execute(self, config, on_ready=None):
        s = self.store
        if s.manifest["coordinator_state"] != "IDLE":
            raise RuntimeError("Attempt already started")
        transition(s, "PREPARING", "operator_confirmed_stopped_robot")
        outcome, trigger = "cancelled", "m1_stopped_collection"
        try:
            expected = app_params(config)
            prepared = self.command("prepare", expected)
            if not prepared or prepared["phase"] != "concluido" or prepared["app_state"] != "prepared" or not prepared["ble_connected"]:
                raise AttemptFailure(self.failed_reason or "prepare_failed")
            effective = prepared["result"].get("effective_params")
            if effective != expected:
                raise AttemptFailure("effective_params_mismatch")
            s.manifest["ble"]["effective_params"] = effective
            s.save_manifest()
            started = self.command("start", {})
            if not started or started["phase"] != "concluido" or started["app_state"] != "collecting" or not started["ble_connected"]:
                raise AttemptFailure(self.failed_reason or "start_failed")
            result = started["result"]
            if not integer(result.get("collection_started_epoch_ms")) or not integer(result.get("collection_started_mono_ns")):
                raise AttemptFailure("start_timestamp_missing")
            s.manifest["timing"]["collection_started_app_epoch_ms"] = result["collection_started_epoch_ms"]
            s.manifest["timing"]["collection_started_app_mono_ns"] = result["collection_started_mono_ns"]
            s.save_manifest()
            for candidate in self.pending_readings:
                if valid_reading(candidate, s.manifest["run_id"], result["collection_started_mono_ns"]):
                    self._accept_reading(candidate)
            self.pending_readings.clear()
            transition(s, "WAITING_FIRST_READING", "start_confirmed")
            deadline = time.monotonic() + self.first_timeout
            while self.first_reading is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AttemptFailure("first_reading_timeout")
                packet = self.transport.receive(remaining)
                if packet is None:
                    raise AttemptFailure("first_reading_timeout")
                self._incoming(packet)
                if self.latest_state in ("saving", "finished", "error") or self.latest_ble is False:
                    raise AttemptFailure("collection_or_ble_inactive")
            transition(s, "STABILIZING", "valid_first_reading")
            self._observe(self.stabilization)
            state = self.command("get_state", {})
            if (not state or state["phase"] != "concluido" or
                    state["app_state"] != "collecting" or not state["ble_connected"]):
                raise AttemptFailure("collection_or_ble_unconfirmed")
            s.manifest["ready_for_navigation"] = True
            s.event("safety_event", "coordinator", {"reason": "m1_navigation_gate_ready",
                                                    "navigation_goal_sent": False})
            s.save_manifest()
            if on_ready:
                on_ready(s.manifest)
        except (AttemptFailure, KeyboardInterrupt) as exc:
            outcome, trigger = "technical_failure", str(exc) or "operator_interrupt"
        transition(s, "FINALIZING", trigger)
        s.manifest["trigger"] = trigger
        # An M1 controlled stop has no completed route. 'cancelled' is the app's agreed stop reason.
        stop_reason = "cancelled" if outcome == "cancelled" else "technical_failure"
        stopped = self.command("stop", {"reason": stop_reason})
        if stopped and stopped["phase"] == "concluido":
            self._csv(stopped["result"])
            if stopped["result"].get("end_reason") not in ("cancelled", "technical_failure",
                                                            "ble_disconnected", "route_complete"):
                outcome, trigger = "technical_failure", "stop_result_incomplete"
        elif stopped and stopped["phase"] == "erro" and stopped["error"]["code"] == "CSV_SAVE_FAILED":
            s.manifest["ble"]["csv_status"] = "failed"
        else:
            if s.manifest["ble"]["csv_status"] != "saved":
                s.manifest["ble"]["csv_status"] = "unknown"
            outcome, trigger = "technical_failure", "stop_unconfirmed"
        if s.manifest["ble"]["csv_status"] == "failed":
            outcome, trigger = "technical_failure", "csv_save_failed"
        if s.manifest["ble"]["csv_status"] not in ("saved", "failed"):
            s.manifest["ble"]["csv_status"] = "unknown"
            outcome, trigger = "technical_failure", "csv_unconfirmed"
        s.manifest["outcome"] = outcome
        s.manifest["trigger"] = trigger
        s.manifest["timing"]["closed_at_utc"] = self.store_event_time()
        s.save_manifest()
        transition(s, "AWAITING_OPERATOR", "m1_attempt_closed")
        return s.manifest
