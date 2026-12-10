"""The Android JSON v1 contract; keep agreed wire values unchanged."""
import math
import uuid

PHASES = {"recebido", "concluido", "erro"}
APP_STATES = {"idle", "prepared", "collecting", "saving", "finished", "error"}
ERROR_CODES = {"INVALID_PARAMS", "INVALID_STATE", "BLE_DISCONNECTED",
               "COMMAND_ID_CONFLICT", "CSV_SAVE_FAILED", "INTERNAL_ERROR",
               "UNSUPPORTED_SCHEMA_VERSION"}
CSV_STATUSES = {"not_started", "saving", "saved", "failed"}


def uuid4(value):
    try:
        parsed = uuid.UUID(value)
        return parsed.version == 4 and str(parsed) == value
    except (ValueError, AttributeError, TypeError):
        return False


def integer(value):
    return type(value) is int and value >= 0


def validate_reply(reply):
    if type(reply) is not dict or type(reply.get("schema_version")) is not int or reply["schema_version"] != 1:
        raise ValueError("Invalid reply schema version")
    if not uuid4(reply.get("run_id")) or not uuid4(reply.get("command_id")):
        raise ValueError("Invalid reply IDs")
    phase = reply.get("phase")
    if phase not in PHASES or reply.get("app_state") not in APP_STATES:
        raise ValueError("Invalid reply phase or app state")
    if type(reply.get("ble_connected")) is not bool or not integer(reply.get("epoch_ms")) or not integer(reply.get("mono_ns")):
        raise ValueError("Invalid reply status or timestamps")
    if phase == "concluido" and type(reply.get("result")) is not dict:
        raise ValueError("Missing terminal result")
    if phase == "erro" and (type(reply.get("error")) is not dict or
                            reply["error"].get("code") not in ERROR_CODES or
                            not isinstance(reply["error"].get("message"), str)):
        raise ValueError("Invalid terminal error")
    if phase == "recebido" and ("result" in reply or "error" in reply):
        raise ValueError("Receipt cannot be terminal")
    return reply


def valid_reading(event, run_id, started_mono_ns):
    rssi = event.get("rssi_dbm")
    return (event.get("schema_version") == 1 and event.get("run_id") == run_id and
            event.get("evento") == "leitura" and event.get("status_ble") == "conectado" and
            isinstance(rssi, (int, float)) and not isinstance(rssi, bool) and math.isfinite(rssi) and
            isinstance(event.get("tx_phy"), str) and bool(event["tx_phy"]) and
            isinstance(event.get("rx_phy"), str) and bool(event["rx_phy"]) and
            integer(event.get("mono_ns")) and event["mono_ns"] >= started_mono_ns and
            integer(event.get("epoch_ms")) and integer(event.get("event_seq")))
