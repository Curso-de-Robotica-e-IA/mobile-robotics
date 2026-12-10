"""Validate experimental configuration before any command is published."""
import json
import math
from pathlib import Path


def load_config(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    required = ("phase", "condition", "planned_rounds", "route", "safety", "versions", "output_dir")
    for key in required:
        if key not in raw:
            raise ValueError(f"Missing configuration field: {key}")
    if raw["phase"] not in ("pilot", "campaign"):
        raise ValueError("phase must be pilot or campaign")
    if type(raw["planned_rounds"]) is not int or raw["planned_rounds"] < 1:
        raise ValueError("planned_rounds must be positive")
    c = raw["condition"]
    for key in ("platform", "pair_id", "scanner_id", "advertiser_id", "mode", "interval_ms"):
        if key not in c or c[key] in (None, ""):
            raise ValueError(f"Missing condition field: {key}")
    if c["platform"] != "robot" or c["mode"] not in ("rssi_phy", "transfer"):
        raise ValueError("Unsupported platform or BLE mode")
    if type(c["interval_ms"]) is not int or c["interval_ms"] <= 0:
        raise ValueError("interval_ms must be positive")
    if c["mode"] == "transfer":
        if type(c.get("payload_bytes")) is not int or c["payload_bytes"] < 5:
            raise ValueError("transfer requires payload_bytes >= 5; verify negotiated MTU with the app")
    elif c.get("payload_bytes") is not None:
        raise ValueError("rssi_phy must not specify payload_bytes")
    route = raw["route"]
    for key in ("map_file", "route_version", "speed_target_mps", "START", "MIDPOINT", "FINAL_GOAL"):
        if key not in route:
            raise ValueError(f"Missing route field: {key}")
    if not (isinstance(route["speed_target_mps"], (int, float)) and
            math.isfinite(route["speed_target_mps"]) and route["speed_target_mps"] > 0):
        raise ValueError("Invalid target speed")
    for name in ("START", "MIDPOINT", "FINAL_GOAL"):
        pose = route[name]
        if set(pose) != {"x", "y", "z_orient", "w_orient"} or any(
            not isinstance(v, (int, float)) or not math.isfinite(v) for v in pose.values()
        ):
            raise ValueError(f"Invalid {name} pose")
    safety = raw["safety"]
    for key in ("stop_linear_mps", "stop_angular_rps", "stop_window_s",
                "stop_min_samples", "max_odom_age_s", "stop_timeout_s", "heartbeat_timeout_s"):
        value = safety.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"Invalid safety parameter: {key}")
    if type(safety["stop_min_samples"]) is not int:
        raise ValueError("stop_min_samples must be an integer")
    for key in ("app_version", "nav_config_id"):
        if not isinstance(raw["versions"].get(key), str) or not raw["versions"][key]:
            raise ValueError(f"Missing version: {key}")
    if not isinstance(raw["output_dir"], str) or not raw["output_dir"]:
        raise ValueError("output_dir must be a path")
    return raw


def app_params(config):
    c = config["condition"]
    params = {"mode": c["mode"], "interval_ms": c["interval_ms"]}
    if c["mode"] == "transfer":
        params["payload_bytes"] = c["payload_bytes"]
    return params
