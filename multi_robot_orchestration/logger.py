"""
Logger simples do experimento multi-robô.

Registra apenas os eventos essenciais da execução:
    - atribuição de missão;
    - transições de estado;
    - início da missão;
    - conclusão;
    - falha;
    - início/fim do experimento.

Os dados são armazenados em CSV.
"""

import csv
import os
import time
from threading import Lock
from typing import Optional


class ExperimentLogger:

    FIELDNAMES = [
        "timestamp",
        "monotonic_time",
        "experiment_id",
        "robot_id",
        "namespace",
        "mission_id",
        "state",
        "event",
        "details",
    ]

    def __init__(
        self,
        filepath: str,
        experiment_id: str,
    ):
        self.filepath = filepath
        self.experiment_id = experiment_id
        self._lock = Lock()

        directory = os.path.dirname(
            os.path.abspath(filepath)
        )

        os.makedirs(
            directory,
            exist_ok=True,
        )

        with open(
            self.filepath,
            "w",
            newline="",
            encoding="utf-8",
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=self.FIELDNAMES,
            )

            writer.writeheader()

    # ================================================================
    # MÉTODO BASE
    # ================================================================

    def log(
        self,
        event: str,
        robot_id: Optional[str] = None,
        namespace: Optional[str] = None,
        mission_id: Optional[str] = None,
        state: Optional[str] = None,
        details: Optional[str] = None,
    ):
        """
        Registra um evento.
        """

        row = {
            "timestamp": time.time(),
            "monotonic_time": time.monotonic(),
            "experiment_id": self.experiment_id,
            "robot_id": robot_id,
            "namespace": namespace,
            "mission_id": mission_id,
            "state": state,
            "event": event,
            "details": details,
        }

        with self._lock:

            with open(
                self.filepath,
                "a",
                newline="",
                encoding="utf-8",
            ) as file:

                writer = csv.DictWriter(
                    file,
                    fieldnames=self.FIELDNAMES,
                )

                writer.writerow(row)
                file.flush()

    # ================================================================
    # EVENTO GLOBAL
    # ================================================================

    def experiment_event(
        self,
        event: str,
        details: Optional[str] = None,
    ):
        self.log(
            event=event,
            details=details,
        )

    # ================================================================
    # TRANSIÇÃO DE ESTADO
    # ================================================================

    def log_state_transition(
        self,
        robot_id: str,
        namespace: str,
        mission_id: Optional[str],
        old_state: str,
        new_state: str,
    ):
        self.log(
            event="STATE_TRANSITION",
            robot_id=robot_id,
            namespace=namespace,
            mission_id=mission_id,
            state=new_state,
            details=f"{old_state} -> {new_state}",
        )

    # ================================================================
    # MISSÃO ATRIBUÍDA
    # ================================================================

    def log_mission_assigned(
        self,
        robot_id: str,
        namespace: str,
        mission_id: str,
    ):
        self.log(
            event="MISSION_ASSIGNED",
            robot_id=robot_id,
            namespace=namespace,
            mission_id=mission_id,
            state="ASSIGNED",
        )

    # ================================================================
    # MISSÃO INICIADA
    # ================================================================

    def log_mission_start(
        self,
        robot_id: str,
        namespace: str,
        mission_id: str,
    ):
        self.log(
            event="MISSION_START",
            robot_id=robot_id,
            namespace=namespace,
            mission_id=mission_id,
            state="STARTING",
        )

    # ================================================================
    # MISSÃO COMPLETADA
    # ================================================================

    def log_mission_completed(
        self,
        robot_id: str,
        namespace: str,
        mission_id: str,
    ):
        self.log(
            event="MISSION_COMPLETED",
            robot_id=robot_id,
            namespace=namespace,
            mission_id=mission_id,
            state="COMPLETED",
            details="P2 reached",
        )

    # ================================================================
    # MISSÃO FALHOU
    # ================================================================

    def log_mission_failed(
        self,
        robot_id: str,
        namespace: str,
        mission_id: Optional[str],
        reason: str,
    ):
        self.log(
            event="MISSION_FAILED",
            robot_id=robot_id,
            namespace=namespace,
            mission_id=mission_id,
            state="FAILED",
            details=reason,
        )