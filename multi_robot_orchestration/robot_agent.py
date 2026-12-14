"""
Agente responsável por um único TurtleBot.

Cada RobotAgent controla exclusivamente um robô.

Neste experimento:
    - o robô é fisicamente colocado em P1;
    - recebe uma missão contendo somente P2;
    - aguarda o START do Orchestrator;
    - envia P2 ao Nav2;
    - acompanha a execução;
    - termina em COMPLETED ou FAILED.

O RobotAgent não conhece:
    - outros robôs;
    - distância entre robôs;
    - colisões;
    - escolha de missão;
    - planejamento global.

A coordenação entre TB1 e TB2 é responsabilidade do Orchestrator.
"""

from typing import Optional
import math
import time

import rclpy
from rclpy.action import ActionClient
from rclpy.node import Node

from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped
from irobot_create_msgs.action import NavigateToPosition
from nav_msgs.msg import Odometry

from multi_robot_orchestration.mission import Mission
from multi_robot_orchestration.state_machine import RobotState, RobotStateMachine


class RobotAgent:
    """
    Representa um TurtleBot controlado pelo Orchestrator.

    Para este experimento, cada missão possui somente um waypoint:
    o destino P2.
    """

    def __init__(
        self,
        node: Node,
        robot_id: str,
        namespace: str,
        logger=None,
    ):
        self.node = node
        self.robot_id = robot_id
        self.namespace = namespace.rstrip("/")
        self.logger = logger

        # ============================================================
        # MISSÃO
        # ============================================================

        self.mission: Optional[Mission] = None

        # ============================================================
        # ESTADO
        # ============================================================

        self.state_machine = RobotStateMachine(
            robot_id=self.robot_id,
            on_transition=self._on_state_transition,
        )

        # ============================================================
        # NAV2
        # ============================================================

        self.nav_action_name = (
            f"{self.namespace}/navigate_to_position"
        )

        self.nav_client = ActionClient(
            node,
            NavigateToPosition,
            self.nav_action_name,
        )

        self.goal_handle = None
        self.goal_future = None
        self.result_future = None

        # ============================================================
        # ODOMETRIA
        # ============================================================

        self.last_odom = None

        self.odom_subscriber = self.node.create_subscription(
            Odometry,
            f"{self.namespace}/odom",
            self._odom_callback,
            10
        )

        # ============================================================
        # TEMPOS
        # ============================================================

        self.assignment_time: Optional[float] = None
        self.start_time: Optional[float] = None
        self.completion_time: Optional[float] = None
        self.failure_time: Optional[float] = None

        # ============================================================
        # RESULTADO
        # ============================================================

        self.mission_result: Optional[str] = None
        self.failure_reason: Optional[str] = None

        # ============================================================
        # CONTROLE DA MISSÃO
        # ============================================================

        self.mission_active = False

    # =================================================================
    # PROPRIEDADES
    # =================================================================

    @property
    def state(self) -> RobotState:
        return self.state_machine.state

    @property
    def is_terminal(self) -> bool:
        return self.state in (
            RobotState.COMPLETED,
            RobotState.FAILED,
        )

    @property
    def is_running(self) -> bool:
        return self.state == RobotState.NAVIGATING

    # =================================================================
    # ESTADO
    # =================================================================

    def _on_state_transition(
        self,
        old_state: RobotState,
        new_state: RobotState,
    ):
        """
        Callback executado sempre que o estado do robô muda.
        """

        self.node.get_logger().info(
            f"[{self.robot_id}] "
            f"{old_state.name} -> {new_state.name}"
        )

        if self.logger:
            self.logger.log_state_transition(
                robot_id=self.robot_id,
                namespace=self.namespace,
                mission_id=(
                    self.mission.mission_id
                    if self.mission
                    else None
                ),
                old_state=old_state.name,
                new_state=new_state.name,
            )

    # =================================================================
    # MISSÃO
    # =================================================================

    def assign_mission(self, mission: Mission):
        """
        Atribui uma missão ao robô.

        A missão deve pertencer ao robot_id deste agente.

        Neste experimento, a missão deve possuir exatamente
        um waypoint: P2.
        """

        if mission.robot_id != self.robot_id:
            raise ValueError(
                f"Missão {mission.mission_id} pertence ao robô "
                f"{mission.robot_id}, mas foi atribuída ao "
                f"{self.robot_id}"
            )

        mission.validate()

        if self.state != RobotState.IDLE:
            raise RuntimeError(
                f"[{self.robot_id}] Não pode receber missão "
                f"no estado {self.state.name}"
            )

        if mission.total_waypoints != 1:
            raise ValueError(
                f"[{self.robot_id}] "
                f"Este experimento exige exatamente "
                f"1 waypoint (P2), mas a missão possui "
                f"{mission.total_waypoints}"
            )

        self.mission = mission

        self.assignment_time = time.monotonic()

        self.state_machine.transition(
            RobotState.ASSIGNED
        )

        self.node.get_logger().info(
            f"[{self.robot_id}] "
            f"Missão {mission.mission_id} atribuída "
            f"(destino=P2)"
        )

        if self.logger:
            self.logger.log_mission_assigned(
                robot_id=self.robot_id,
                namespace=self.namespace,
                mission_id=mission.mission_id,
            )

    # =================================================================
    # NAV2
    # =================================================================

    def is_nav2_ready(self) -> bool:
        """
        Verifica se o servidor NavigateToPosition está disponível.
        """

        return self.nav_client.server_is_ready()

    def wait_for_nav2(self, timeout_sec: float = 5.0) -> bool:
        """
        Aguarda o servidor Nav2 ficar disponível.
        """

        self.node.get_logger().info(
            f"[{self.robot_id}] "
            f"Aguardando Nav2: {self.nav_action_name}"
        )

        ready = self.nav_client.wait_for_server(
            timeout_sec=timeout_sec
        )

        if ready:
            self.node.get_logger().info(
                f"[{self.robot_id}] Nav2 READY"
            )
        else:
            self.node.get_logger().error(
                f"[{self.robot_id}] "
                f"Nav2 não ficou disponível"
            )

        return ready

    # =================================================================
    # PREPARAÇÃO
    # =================================================================

    def prepare(self) -> bool:
        """
        Prepara o robô para o experimento.

        O robô deve estar fisicamente em P1 antes desta etapa.

        P1 não é enviado ao Nav2.

        O Orchestrator chama prepare() para TB1 e TB2 e,
        somente quando ambos estiverem WAITING, chama start().
        """

        if self.mission is None:
            self.fail("Nenhuma missão atribuída")
            return False

        if self.state != RobotState.ASSIGNED:
            self.node.get_logger().error(
                f"[{self.robot_id}] "
                f"Estado inesperado: {self.state.name}"
            )
            return False

        if not self.is_nav2_ready():
            self.node.get_logger().error(
                f"[{self.robot_id}] Nav2 não está pronto"
            )

            self.fail("Nav2 não disponível")
            return False

        self.state_machine.transition(
            RobotState.WAITING
        )

        self.node.get_logger().info(
            f"[{self.robot_id}] "
            f"READY / WAITING - aguardando START"
        )

        return True

    # =================================================================
    # INÍCIO DA MISSÃO
    # =================================================================

    def start(self) -> bool:
        """
        Inicia a missão.

        O Orchestrator deve chamar start() para todos os robôs
        depois que ambos estiverem em WAITING.

        P1 não é enviado como goal.

        O único goal enviado ao Nav2 é P2.
        """

        if self.mission is None:
            self.fail("Nenhuma missão atribuída")
            return False

        if self.state != RobotState.WAITING:
            self.node.get_logger().error(
                f"[{self.robot_id}] "
                f"Não pode iniciar no estado "
                f"{self.state.name}"
            )
            return False

        self.state_machine.transition(
            RobotState.STARTING
        )

        self.start_time = time.monotonic()
        self.mission_active = True

        self.mission_result = None
        self.failure_reason = None

        self.node.get_logger().info(
            f"[{self.robot_id}] "
            f"START mission={self.mission.mission_id}"
        )

        if self.logger:
            self.logger.log_mission_start(
                robot_id=self.robot_id,
                namespace=self.namespace,
                mission_id=self.mission.mission_id,
            )

        # Existe somente um waypoint: P2.
        self._send_current_waypoint()

        return True

    # =================================================================
    # ENVIO DO P2
    # =================================================================

    def _send_current_waypoint(self):
        """
        Envia P2 para o Nav2.

        Neste experimento, cada missão possui exatamente
        um waypoint, que representa P2.
        """

        if not self.mission_active:
            return

        if self.mission is None:
            return

        waypoint = self.mission.waypoints[0]

        self.node.get_logger().info(
            f"[{self.robot_id}] "
            f"Enviando P2 para Nav2 "
            f"(x={waypoint.x:.2f}, "
            f"y={waypoint.y:.2f}, "
            f"yaw={waypoint.yaw:.2f})"
        )

        goal_msg = NavigateToPosition.Goal()

        goal_msg.goal_pose = self._create_pose(waypoint)

        goal_msg.achieve_goal_heading = True

        goal_msg.max_translation_speed = 0.26
        goal_msg.max_rotation_speed = 1.9

        self.goal_future = self.nav_client.send_goal_async(goal_msg)

        self.goal_future.add_done_callback(
            self._goal_response_callback
        )

    # =================================================================
    # CRIA POSE
    # =================================================================

    def _create_pose(self, waypoint) -> PoseStamped:
        """
        Converte o waypoint P2 em PoseStamped.
        """

        pose = PoseStamped()

        pose.header.frame_id = "map"

        pose.header.stamp = (
            self.node.get_clock().now().to_msg()
        )

        pose.pose.position.x = waypoint.x
        pose.pose.position.y = waypoint.y
        pose.pose.position.z = 0.0

        # yaw -> quaternion
        pose.pose.orientation.x = 0.0
        pose.pose.orientation.y = 0.0

        pose.pose.orientation.z = math.sin(
            waypoint.yaw / 2.0
        )

        pose.pose.orientation.w = math.cos(
            waypoint.yaw / 2.0
        )

        return pose

    # =================================================================
    # GOAL RESPONSE
    # =================================================================

    def _goal_response_callback(self, future):
        """
        Callback chamado quando Nav2 aceita ou rejeita P2.
        """

        if not self.mission_active:
            return

        try:
            goal_handle = future.result()

        except Exception as exc:
            self.fail(
                f"Erro ao enviar goal: {exc}"
            )
            return

        if not goal_handle.accepted:
            self.fail(
                "Nav2 rejeitou o goal P2"
            )
            return

        self.goal_handle = goal_handle

        self.node.get_logger().info(
            f"[{self.robot_id}] "
            f"Goal P2 aceito pelo Nav2"
        )

        if self.state == RobotState.STARTING:
            self.state_machine.transition(
                RobotState.NAVIGATING
            )

        self.result_future = (
            goal_handle.get_result_async()
        )

        self.result_future.add_done_callback(
            self._result_callback
        )

    # =================================================================
    # RESULTADO DO NAV2
    # =================================================================

    def _result_callback(self, future):
        """
        Processa o resultado do único goal P2.
        """

        if not self.mission_active:
            return

        try:
            result = future.result()

        except Exception as exc:
            self.fail(
                f"Erro ao obter resultado Nav2: {exc}"
            )
            return

        status = result.status

        self.node.get_logger().info(
            f"[{self.robot_id}] "
            f"Nav2 P2 result status={status}"
        )

        # ============================================================
        # SUCESSO
        # ============================================================

        if status == GoalStatus.STATUS_SUCCEEDED:
            self._waypoint_reached()

        # ============================================================
        # FALHA
        # ============================================================

        else:
            self.fail(
                f"Nav2 terminou P2 com status {status}"
            )

    # =================================================================
    # P2 ALCANÇADO
    # =================================================================

    def _waypoint_reached(self):
        """
        Processa o sucesso de P2.

        Como existe somente um waypoint, alcançar P2 significa
        finalizar imediatamente a missão.
        """

        self._complete_mission()

    # =================================================================
    # COMPLETAR MISSÃO
    # =================================================================

    def _complete_mission(self):
        """
        Finaliza a missão com sucesso.
        """

        if not self.mission_active:
            return

        self.mission_active = False

        self.completion_time = time.monotonic()
        self.mission_result = "SUCCESS"

        if self.state != RobotState.COMPLETED:
            self.state_machine.transition(
                RobotState.COMPLETED
            )

        self.node.get_logger().info(
            f"[{self.robot_id}] "
            f"MISSION COMPLETED - P2 alcançado"
        )

        if self.logger:
            self.logger.log_mission_completed(
                robot_id=self.robot_id,
                namespace=self.namespace,
                mission_id=(
                    self.mission.mission_id
                    if self.mission
                    else None
                ),
                total_waypoints=1,
            )

    # =================================================================
    # FALHA
    # =================================================================

    def fail(self, reason: str):
        """
        Marca o robô como FAILED.

        A falha afeta somente este RobotAgent.
        O Orchestrator decide como tratar a falha global.
        """

        if self.is_terminal:
            return

        self.mission_active = False

        self.failure_time = time.monotonic()
        self.mission_result = "FAILED"
        self.failure_reason = reason

        self.node.get_logger().error(
            f"[{self.robot_id}] "
            f"MISSION FAILED: {reason}"
        )

        self.state_machine.transition(
            RobotState.FAILED
        )

        if self.logger:
            self.logger.log_mission_failed(
                robot_id=self.robot_id,
                namespace=self.namespace,
                mission_id=(
                    self.mission.mission_id
                    if self.mission
                    else None
                ),
                reason=reason,
            )

    # =================================================================
    # CANCELAMENTO
    # =================================================================

    def cancel(self):
        """
        Cancela o goal P2 atual no Nav2.
        """

        if self.goal_handle is None:
            self.fail(
                "Cancelamento solicitado, "
                "mas não existe goal ativo"
            )
            return

        if not self.mission_active:
            return

        self.node.get_logger().warn(
            f"[{self.robot_id}] "
            f"Cancelando goal P2"
        )

        cancel_future = (
            self.goal_handle.cancel_goal_async()
        )

        cancel_future.add_done_callback(
            self._cancel_callback
        )

    def _cancel_callback(self, future):
        """
        Callback após solicitação de cancelamento.
        """

        try:
            response = future.result()

            if response.goals_canceling:
                self.fail(
                    "Goal P2 cancelado pelo orchestrator"
                )
            else:
                self.fail(
                    "Nav2 não confirmou cancelamento"
                )

        except Exception as exc:
            self.fail(
                f"Erro durante cancelamento: {exc}"
            )

    # =================================================================
    # ODOMETRIA
    # =================================================================

    def _odom_callback(self, msg: Odometry):
        """
        Guarda a última odometria recebida.
        """

        self.last_odom = msg

    # =================================================================
    # INFORMAÇÕES DE EXECUÇÃO
    # =================================================================

    def get_elapsed_time(self) -> Optional[float]:
        """
        Retorna o tempo de execução da missão em segundos.
        """

        if self.start_time is None:
            return None

        end_time = time.monotonic()

        if self.completion_time is not None:
            end_time = self.completion_time

        elif self.failure_time is not None:
            end_time = self.failure_time

        return end_time - self.start_time

    def get_current_velocity(self) -> Optional[float]:
        """
        Retorna a velocidade linear atual do robô.
        """

        if self.last_odom is None:
            return None

        twist = self.last_odom.twist.twist

        return math.sqrt(
            twist.linear.x ** 2
            + twist.linear.y ** 2
            + twist.linear.z ** 2
        )

    def get_current_position(self):
        """
        Retorna a posição atual baseada na odometria.

        Retorna:
            (x, y)
        """

        if self.last_odom is None:
            return None

        position = self.last_odom.pose.pose.position

        return position.x, position.y

    # =================================================================
    # STATUS
    # =================================================================

    def status(self) -> dict:
        """
        Retorna um snapshot do estado atual do robô.
        """

        return {
            "robot_id": self.robot_id,
            "namespace": self.namespace,
            "mission_id": (
                self.mission.mission_id
                if self.mission
                else None
            ),
            "state": self.state.name,
            "mission_result": self.mission_result,
            "failure_reason": self.failure_reason,
            "elapsed_time": self.get_elapsed_time(),
        }
