
"""
Orquestrador simples para o experimento com dois TurtleBots.

Experimento:

    TB1: P1_TB1 -> P2_TB1
    TB2: P1_TB2 -> P2_TB2

Os robôs são fisicamente posicionados em P1 antes do experimento.

O Orchestrator:

    1. carrega as missões;
    2. cria os RobotAgents;
    3. atribui as missões;
    4. espera ambos estarem prontos;
    5. inicia TB1 e TB2;
    6. aguarda ambos terminarem;
    7. apresenta o resultado.

Não existe:
    - planejamento global;
    - escolha dinâmica de missão;
    - colisão;
    - comunicação entre robôs;
    - cálculo de distância entre robôs.
"""

import argparse
import os
import time
import yaml

import rclpy
from rclpy.node import Node

from multi_robot_orchestration.mission import Mission, Waypoint
from multi_robot_orchestration.robot_agent import RobotAgent
from multi_robot_orchestration.state_machine import RobotState
from multi_robot_orchestration.logger import ExperimentLogger


class MultiRobotOrchestrator(Node):

    def __init__(self, config_file: str):

        super().__init__(
            "multi_robot_orchestrator"
        )

        # ============================================================
        # CONFIG
        # ============================================================
        with open(
            config_file,
            "r",
            encoding="utf-8",
        ) as file:
            self.config = yaml.safe_load(file)

        self.experiment_id = self.config.get(
            "experiment_id",
            time.strftime(
                "experiment_%Y%m%d_%H%M%S"
            ),
        )

        # ============================================================
        # LOGGER
        # ============================================================
        log_file = self.config.get(
            "log_file",
            f"logs/{self.experiment_id}.csv",
        )

        self.logger = ExperimentLogger(
            filepath=log_file,
            experiment_id=self.experiment_id,
        )

        # ============================================================
        # ROBÔS
        # ============================================================
        self.robots = {}

        for robot_id, robot_config in self.config[
            "robots"
        ].items():

            namespace = robot_config.get(
                "namespace",
                f"/{robot_id}",
            )

            self.robots[robot_id] = RobotAgent(
                node=self,
                robot_id=robot_id,
                namespace=namespace,
                logger=self.logger,
            )

        # ============================================================
        # MISSÕES
        # ============================================================
        self.missions = {}

        for mission_id, mission_config in self.config[
            "missions"
        ].items():

            robot_id = mission_config["robot"]

            waypoint_config = mission_config[
                "waypoints"
            ][0]

            mission = Mission(
                mission_id=mission_id,
                robot_id=robot_id,
                waypoints=[
                    Waypoint(
                        x=float(
                            waypoint_config["x"]
                        ),
                        y=float(
                            waypoint_config["y"]
                        ),
                        yaw=float(
                            waypoint_config.get(
                                "yaw",
                                0.0,
                            )
                        ),
                    )
                ],
            )

            mission.validate()

            self.missions[mission_id] = mission

    # ================================================================
    # EXECUÇÃO
    # ================================================================
    def run(self):

        self.get_logger().info(
            "========================================"
        )
        self.get_logger().info(
            f"EXPERIMENT: {self.experiment_id}"
        )
        self.get_logger().info(
            "TB1: P1_TB1 -> P2_TB1"
        )
        self.get_logger().info(
            "TB2: P1_TB2 -> P2_TB2"
        )
        self.get_logger().info(
            "========================================"
        )

        # ============================================================
        # 1. ATRIBUI MISSÕES
        # ============================================================

        for mission in self.missions.values():
            robot = self.robots[
                mission.robot_id
            ]
            robot.assign_mission(
                mission
            )

        # ============================================================
        # 2. PREPARA ROBÔS
        # ============================================================
        for robot in self.robots.values():
            self.get_logger().info(
                f"[{robot.robot_id}] "
                f"Aguardando Nav2..."
            )

            if not robot.wait_for_nav2(
                timeout_sec=5.0
            ):
                self.get_logger().error(
                    f"[{robot.robot_id}] "
                    f"Nav2 não disponível"
                )
                return False

            if not robot.prepare():
                self.get_logger().error(
                    f"[{robot.robot_id}] "
                    f"Falha na preparação"
                )
                return False

        # ============================================================
        # 3. BARREIRA
        # ============================================================
        self.get_logger().info(
            "Todos os robôs estão WAITING."
        )
        self.get_logger().info(
            "Iniciando TB1 e TB2..."
        )
        self.logger.experiment_event(
            "EXPERIMENT_START",
            "TB1 + TB2",
        )

        # ============================================================
        # 4. START SIMULTÂNEO
        # ============================================================
        start_time = time.monotonic()
        for robot in self.robots.values():
            robot.start()

        # ============================================================
        # 5. MONITORAMENTO
        # ============================================================
        while rclpy.ok():
            rclpy.spin_once(
                self,
                timeout_sec=0.1,
            )
            if all(
                robot.is_terminal
                for robot in self.robots.values()
            ):
                break
        experiment_time = (
            time.monotonic() - start_time
        )

        # ============================================================
        # 6. RESULTADO
        # ============================================================
        success = all(
            robot.state == RobotState.COMPLETED
            for robot in self.robots.values()
        )
        self.logger.experiment_event(
            "EXPERIMENT_END",
            (
                "SUCCESS"
                if success
                else "FAILED"
            ),
        )

        # ============================================================
        # 7. RESUMO
        # ============================================================
        self.get_logger().info(
            ""
        )
        self.get_logger().info(
            "========================================"
        )
        self.get_logger().info(
            "EXPERIMENT RESULT"
        )
        self.get_logger().info(
            "========================================"
        )

        for robot_id, robot in self.robots.items():
            self.get_logger().info(
                f"{robot_id}: "
                f"{robot.state.name}"
            )
            if robot.failure_reason:
                self.get_logger().error(
                    f"  Error: "
                    f"{robot.failure_reason}"
                )

        self.get_logger().info(
            f"Total experiment time: "
            f"{experiment_time:.2f} s"
        )
        self.get_logger().info(
            "========================================"
        )
        return success


def main(args=None):
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "config",
        nargs="?",
        default="config/orchestration/missions.yaml",
    )

    parsed = parser.parse_args()
    rclpy.init()
    orchestrator = None

    try:
        orchestrator = MultiRobotOrchestrator(
            parsed.config
        )
        orchestrator.run()

    except KeyboardInterrupt:
        print(
            "\nExperiment interrupted."
        )

    except Exception as exc:
        print(
            f"Error: {exc}"
        )

    finally:
        if orchestrator is not None:
            orchestrator.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()