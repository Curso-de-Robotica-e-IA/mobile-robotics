"""Contract simulator for M1 tests and local dry runs; not an Android integration."""
import heapq
import time
import uuid


class SimulatedApp:
    def __init__(self, *, no_receipt=False, no_terminal=None, wrong_ids=False,
                 invalid_reading=False, late_reading=False, duplicate=False,
                 csv_status="saved", suppress_first_receipt=False):
        self.no_receipt, self.no_terminal, self.wrong_ids = no_receipt, no_terminal, wrong_ids
        self.invalid_reading, self.late_reading = invalid_reading, late_reading
        self.duplicate, self.csv_status = duplicate, csv_status
        self.suppress_first_receipt = suppress_first_receipt
        self.sent, self.queue, self.cache = [], [], {}
        self.state, self.ble = "idle", True
        self.event_seq = 0
        self.started = None
        self.reading_count = 0

    def _enqueue(self, kind, payload, delay=0):
        heapq.heappush(self.queue, (time.monotonic() + delay, len(self.sent) * 10000 + len(self.queue),
                                    kind, payload))

    def _reply(self, cmd, phase, result=None, error=None):
        payload = {"schema_version": 1, "run_id": cmd["run_id"], "command_id": cmd["command_id"],
                   "phase": phase, "app_state": self.state, "ble_connected": self.ble,
                   "epoch_ms": int(time.time() * 1000), "mono_ns": time.monotonic_ns()}
        if result is not None:
            payload["result"] = result
        if error is not None:
            payload["error"] = error
        return payload

    def send(self, cmd):
        self.sent.append(cmd.copy())
        cached = self.cache.get(cmd["command_id"])
        if cached:
            for phase, payload in cached:
                if self.wrong_ids and cmd["action"] == "prepare":
                    payload = {**payload, "command_id": str(uuid.uuid4())}
                self._enqueue("reply", payload)
            return
        replies = []
        if not self.no_receipt and not (self.suppress_first_receipt and len(self.sent) == 1):
            replies.append(("recebido", self._reply(cmd, "recebido")))
        action = cmd["action"]
        result = {}
        if action == "prepare":
            self.state = "prepared"
            result = {"effective_params": cmd["params"]}
        elif action == "start":
            self.state = "collecting"
            self.started = time.monotonic_ns()
            result = {"collection_started_epoch_ms": int(time.time() * 1000),
                      "collection_started_mono_ns": self.started}
        elif action == "stop":
            self.state = "finished"
            if self.csv_status == "failed":
                terminal = self._reply(cmd, "erro", error={"code": "CSV_SAVE_FAILED", "message": "Save failed"})
            else:
                result = {"end_reason": cmd["params"]["reason"]}
                if self.csv_status == "saved":
                    result.update(csv_uri="content://scanner/ble.csv", reading_count=self.reading_count)
        elif action == "get_state":
            result = {"csv_status": self.csv_status if self.state == "finished" else "not_started"}
            if self.state == "finished":
                result["end_reason"] = "cancelled"
                if self.csv_status == "saved":
                    result.update(csv_uri="content://scanner/ble.csv", reading_count=self.reading_count)
        else:
            raise ValueError(action)
        if not (action == "stop" and self.csv_status == "failed"):
            terminal = self._reply(cmd, "concluido", result=result)
        if self.no_terminal != action:
            replies.append(("concluido", terminal))
        self.cache[cmd["command_id"]] = replies
        for phase, payload in ([] if self.suppress_first_receipt and len(self.sent) == 1 else replies):
            if self.wrong_ids and action == "prepare":
                payload = {**payload, "command_id": str(uuid.uuid4())}
            self._enqueue("reply", payload, .001 if phase != "recebido" else 0)
            if self.duplicate:
                self._enqueue("reply", payload, .002)
        if action == "start" and self.no_terminal != "start":
            self.event_seq += 1
            event = {"schema_version": 1, "run_id": cmd["run_id"], "event_seq": self.event_seq,
                     "evento": "leitura", "status_ble": "conectado", "epoch_ms": int(time.time() * 1000),
                     "mono_ns": self.started + 1, "rssi_dbm": -55, "tx_phy": "2M", "rx_phy": "2M"}
            if self.invalid_reading:
                event["rssi_dbm"] = None
            self._enqueue("event", event, .01 if not self.late_reading else .5)
            if self.duplicate:
                self._enqueue("event", event, .012)

    def receive(self, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.queue and self.queue[0][0] <= time.monotonic():
                _, _, kind, payload = heapq.heappop(self.queue)
                if kind == "event":
                    self.reading_count += 1
                return kind, payload
            due = self.queue[0][0] if self.queue else end
            time.sleep(min(.01, max(0, min(end, due) - time.monotonic())))
        return None

    def close(self):
        pass
