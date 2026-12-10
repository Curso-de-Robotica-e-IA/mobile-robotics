# JSERD coordinator M1: stopped robot

This package is separate from the CBSoft nRF Connect/ADB workflow described in the original README. The JSERD scanner is WirelessMetricsCollector. Commands and replies are JSON v1 in `std_msgs/msg/String.data` over `/tb1/ble/commands` and `/tb1/ble/replies`; measurements and events arrive on `/tb1/ble`. The Android app connects through rosbridge over the network. The coordinator is a ROS 2 node, not a USB/ADB controller.

## Modules

- `config.py`: validates experimental configuration; only mode, interval, and transfer payload go to `prepare.params`.
- `transport.py`: ROS 2 topic adapter with a receive queue. The engine can instead use `simulator.py` for contract tests.
- `contract.py`: validates replies and candidate BLE readings.
- `states.py`: guards and persists the M1 state transitions.
- `engine.py`: idempotent command sequence, timeouts, correlation, reconciliation, first reading, and stabilization.
- `storage.py`: atomic session/manifest replacements and fsynced append-only event records.
- `__main__.py`: operator terminal entry point.

The M1 route gate sets `ready_for_navigation=true` after a valid first reading and one second of continued collecting/connected status, followed by a terminal `get_state` confirmation of both. It **does not send a Nav2 goal**. The operator's stopped-robot collection then ends using `stop.params.reason=cancelled`. Its outcome is `cancelled`, not `route_complete`, because no route was attempted.

## Run

From the repository root, copy `config/jserd_m1.example.json` and set the phone pair, roles, mode, interval, versions, output path, and route metadata. The reference poses are copied from `scripts/collection/nav_3points.py` for later verification on the actual map; no pose is used for movement in M1. `payload_bytes` is required only in transfer mode. Its fit in the negotiated MTU must be checked on the real app. The safety thresholds in the example are M2 placeholders and are never used to authorize M1 motion.

For a local dry run on any machine with Python 3.10+:

```sh
python3 -m unittest discover -s tests -v
python3 -m coordinator config/jserd_m1.example.json --simulate
```

For the existing ROS 2 Humble environment, rebuild the image from the repository root after the rosbridge dependency change and mount this checkout as `/ros2_ws` (the existing `docker/run_docker.sh` hardcodes a different host path):

```sh
docker build -t tb4 -f docker/Dockerfile docker
docker run --rm -it --net=host -v "$PWD:/ros2_ws:rw" -w /ros2_ws tb4 bash
```

Inside the container, the entrypoint sources Humble. On the ROS 2 network, start rosbridge in a separate terminal or existing ROS container:

```sh
ros2 launch rosbridge_server rosbridge_websocket_launch.xml
```

With the real app configured for the same ROS domain/rosbridge server and BLE pair connected, run:

```sh
python3 -m coordinator config/jserd_m1.example.json
```

Type `CONFIRM` only after checking scanner and advertiser identity/roles, mount, corridor, robot's stationary pose, BLE connection, and local CSV destination. No goal or velocity command is issued by this package. For an interrupted session, use `--resume-session PATH_TO_SESSION`: existing active attempts become technical failures with unknown robot/app state. Verify robot stop and app state manually, then explicitly authorize a new run. There is no automatic replay of commands.

## Evidence and protocol choices

Files live under `<output_dir>/jserd/protocol_v1/session_<UUID>/`: `session.json`, and per-run `manifest.json`, `events.jsonl`, and empty-header `navigation.csv`. The latter is reserved for M2 telemetry. `record_seq` counts coordinator records; `event_seq` counts app publications. Both app acquisition timestamps and coordinator reception timestamps are stored, without comparing device monotonic clocks. Gaps and duplicates are reported in the operational copy. The manifest keeps CSV confirmation as `saved`, `failed`, or `unknown`; `csv_uri` points to the scanner, and `local_copy` stays null.

A missing `recebido` causes exactly one identical resend after three seconds, followed by another three-second wait. Terminal results are required; after receipt, prepare/start/get_state have ten seconds and stop thirty seconds. A terminal result received before its receipt is authoritative. A missing terminal triggers one `get_state` reconciliation, never automatic progress. A stopped cleanup `stop(technical_failure)` is attempted afterward; failure preserves uncertainty. M1 treats an unconfirmed or failed CSV as a technical failure or pending evidence. A successful stopped trial is an operational gate test and is not a scientific route result.

The Android remote contract is still assigned to Bia and has not been validated end to end. The simulator only checks the coordinator's assumptions. Physical robot safety, route coordinates, Nav2 availability, odometry stop thresholds, and the supervisor/E-Stop remain unverified.

## M2 interfaces

Keep the BLE gate and persisted attempt identity. Add a single `NavigateThroughPoses([MIDPOINT, FINAL_GOAL])` goal after the gate; START is only an initial pose. Integrate `/odom`, `/amcl_pose`, Nav2 feedback/result, target speed configuration, heartbeat supervisor, cancellation, and three-second immobility proof. Only classify `route_complete` after the full goal succeeds and fresh odometry confirms stop. Validate actual pose/map, network loss, safety supervisor, and app CSV retrieval physically before a campaign.
