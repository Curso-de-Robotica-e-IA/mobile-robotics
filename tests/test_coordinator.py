import json
import tempfile
import unittest
import uuid
from pathlib import Path

from coordinator.config import load_config
from coordinator.engine import Coordinator
from coordinator.simulator import SimulatedApp
from coordinator.storage import Session


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = load_config("config/jserd_m1.example.json")
        self.config["output_dir"] = self.tmp.name
        self.session = Session(self.config)
        self.run = self.session.create_run()

    def execute(self, app):
        return Coordinator(self.run, app, receipt_timeout=.02, terminal_timeout=.02,
                           stop_timeout=.02, first_timeout=.04, stabilization=.01).execute(self.config)

    def events(self):
        return [json.loads(line) for line in (self.run.path / "events.jsonl").read_text().splitlines()]

    def test_stopped_flow_and_artifacts(self):
        result = self.execute(SimulatedApp())
        self.assertTrue(result["ready_for_navigation"])
        self.assertEqual(result["coordinator_state"], "AWAITING_OPERATOR")
        self.assertEqual(result["outcome"], "cancelled")
        self.assertEqual(result["ble"]["csv_status"], "saved")
        self.assertEqual(result["ble"]["csv_uri"], "content://scanner/ble.csv")
        self.assertIsNone(result["ble"]["local_copy"])
        self.assertEqual([x["action"] for x in result["commands"]], ["prepare", "start", "get_state", "stop"])
        self.assertTrue(all(uuid.UUID(x["command_id"]).version == 4 for x in result["commands"]))
        self.assertTrue((self.run.path / "navigation.csv").exists())
        self.assertEqual([e["record_seq"] for e in self.events()], list(range(1, len(self.events()) + 1)))
        self.assertTrue(any(e["event_type"] == "safety_event" and
                            e["details"].get("navigation_goal_sent") is False for e in self.events()))

    def test_unmatched_ids_do_not_advance(self):
        result = self.execute(SimulatedApp(wrong_ids=True))
        self.assertFalse(result["ready_for_navigation"])
        self.assertEqual(result["outcome"], "technical_failure")
        self.assertTrue(any(e["details"].get("validation") == "unmatched" for e in self.events()))

    def test_invalid_and_delayed_reading(self):
        for opts in ({"invalid_reading": True}, {"late_reading": True}):
            with self.subTest(opts=opts):
                tmp = tempfile.TemporaryDirectory()
                try:
                    c = dict(self.config, output_dir=tmp.name)
                    run = Session(c).create_run()
                    result = Coordinator(run, SimulatedApp(**opts), receipt_timeout=.02,
                                         terminal_timeout=.02, stop_timeout=.02,
                                         first_timeout=.04, stabilization=.01).execute(c)
                    self.assertEqual(result["trigger"], "first_reading_timeout")
                    self.assertFalse(result["ready_for_navigation"])
                finally:
                    tmp.cleanup()

    def test_duplicates_have_no_duplicate_effect(self):
        result = self.execute(SimulatedApp(duplicate=True))
        self.assertTrue(result["ready_for_navigation"])
        self.assertTrue(any(e["details"].get("duplicate") for e in self.events()))
        self.assertEqual(result["ble"]["last_event_seq"], 1)

    def test_missing_receipt_reuses_exact_command_once(self):
        app = SimulatedApp(suppress_first_receipt=True)
        result = self.execute(app)
        self.assertEqual(app.sent[0], app.sent[1])
        self.assertEqual(result["commands"][0]["resends"], 1)
        self.assertTrue(result["ready_for_navigation"])

    def test_missing_terminal_reconciles_without_advancing(self):
        app = SimulatedApp(no_terminal="start")
        result = self.execute(app)
        self.assertFalse(result["ready_for_navigation"])
        self.assertEqual(result["outcome"], "technical_failure")
        self.assertEqual([c["action"] for c in result["commands"]].count("get_state"), 1)
        self.assertNotIn("navigation_started_at_utc", [e["event_type"] for e in self.events()])

    def test_no_receipt_or_terminal_only_one_resend(self):
        app = SimulatedApp(no_receipt=True, no_terminal="prepare")
        result = self.execute(app)
        self.assertEqual(result["commands"][0]["resends"], 1)
        self.assertEqual(app.sent[0], app.sent[1])
        self.assertFalse(result["ready_for_navigation"])

    def test_csv_not_confirmed_or_failed(self):
        for status in ("saving", "failed"):
            with self.subTest(status=status):
                tmp = tempfile.TemporaryDirectory()
                try:
                    c = dict(self.config, output_dir=tmp.name)
                    run = Session(c).create_run()
                    result = Coordinator(run, SimulatedApp(csv_status=status),
                                         receipt_timeout=.02, terminal_timeout=.02,
                                         stop_timeout=.02, first_timeout=.04,
                                         stabilization=.01).execute(c)
                    self.assertNotEqual(result["ble"]["csv_status"], "saved")
                    self.assertIsNone(result["ble"]["csv_uri"])
                finally:
                    tmp.cleanup()

    def test_restart_requires_new_run_and_retains_evidence(self):
        self.run.manifest["coordinator_state"] = "WAITING_FIRST_READING"
        self.run.save_manifest()
        self.run.event("command_sent", "coordinator", {"action": "start"})
        recovered = Session(self.config, self.session.path)
        self.assertEqual(recovered.recover(), [self.run.manifest["run_id"]])
        old = json.loads((self.run.path / "manifest.json").read_text())
        self.assertEqual(old["outcome"], "technical_failure")
        self.assertEqual(old["ble"]["csv_status"], "unknown")
        self.assertEqual(old["coordinator_state"], "AWAITING_OPERATOR")
        with self.assertRaises(ValueError):
            recovered.create_run(retry_of_run_id=old["run_id"])
        from coordinator.storage import Run, utc_now
        prior = Run(recovered, old)
        decision = prior.event("operator_decision", "operator",
                               {"decision": "retry", "previous_run_id": old["run_id"]})
        acceptance = {"previous_run_id": old["run_id"], "decision": "retry",
                      "event_record_seq": decision["record_seq"], "accepted_at_utc": utc_now()}
        new = recovered.create_run(retry_of_run_id=old["run_id"], acceptance=acceptance)
        self.assertNotEqual(new.manifest["run_id"], old["run_id"])
        self.assertEqual(new.manifest["retry_of_run_id"], old["run_id"])

    def test_event_gaps_and_invalid_reply_version_are_recorded(self):
        app = SimulatedApp()
        coordinator = Coordinator(self.run, app, receipt_timeout=.02, terminal_timeout=.02,
                                  stop_timeout=.02, first_timeout=.04, stabilization=.01)
        coordinator._record_event({"schema_version": 1, "run_id": self.run.manifest["run_id"],
                                   "event_seq": 2, "evento": "heartbeat", "epoch_ms": 1, "mono_ns": 1})
        coordinator._record_event({"schema_version": 1, "run_id": self.run.manifest["run_id"],
                                   "event_seq": 4, "evento": "heartbeat", "epoch_ms": 2, "mono_ns": 2})
        coordinator._record_event({"schema_version": 1, "run_id": self.run.manifest["run_id"],
                                   "event_seq": 4, "evento": "heartbeat", "epoch_ms": 2, "mono_ns": 2})
        self.assertEqual(self.run.manifest["ble"]["missing_event_seq_ranges"], [[3, 3]])
        coordinator._incoming(("reply", {"schema_version": 2}))
        self.assertTrue(any(e["details"].get("validation") == "invalid" for e in self.events()))

    def test_partial_log_line_is_trimmed_on_recovery(self):
        with (self.run.path / "events.jsonl").open("ab") as handle:
            handle.write(b'{"record_seq": 999')
        restored = Session(self.config, self.session.path)
        restored.recover()
        lines = (self.run.path / "events.jsonl").read_text().splitlines()
        self.assertTrue(all(json.loads(line) for line in lines))
        self.assertNotIn(999, [json.loads(line)["record_seq"] for line in lines])

    def test_configuration_rejects_incompatible_mode(self):
        path = Path(self.tmp.name) / "bad.json"
        bad = dict(self.config)
        bad["condition"] = dict(bad["condition"], mode="rssi_phy", payload_bytes=100)
        path.write_text(json.dumps(bad))
        with self.assertRaises(ValueError):
            load_config(path)


if __name__ == "__main__":
    unittest.main()
