"""
Máquina de estados individual de cada robô.

Cada RobotAgent possui sua própria instância de RobotStateMachine.

Fluxo normal:

    IDLE
      ↓
    ASSIGNED
      ↓
    WAITING
      ↓
    STARTING
      ↓
    NAVIGATING
      ↓
    COMPLETED

Em caso de falha:

    qualquer estado não-terminal
          ↓
        FAILED
"""


from enum import Enum, auto
from typing import Callable, Optional


class RobotState(Enum):
    """
    Estados possíveis de um robô durante uma missão.
    """
    IDLE = auto()
    ASSIGNED = auto()
    WAITING = auto()
    STARTING = auto()
    NAVIGATING = auto()
    COMPLETED = auto()
    FAILED = auto()

_VALID_TRANSITIONS = {

    RobotState.IDLE: {
        RobotState.ASSIGNED,
    },
    RobotState.ASSIGNED: {
        RobotState.WAITING,
    },
    RobotState.WAITING: {
        RobotState.STARTING,
    },
    RobotState.STARTING: {
        RobotState.NAVIGATING,
    },
    RobotState.NAVIGATING: {
        RobotState.COMPLETED,
    },

    # Estados terminais
    RobotState.COMPLETED: set(),
    RobotState.FAILED: set(),
}


class RobotStateMachine:
    """
    Máquina de estados de um único robô.

    A máquina não executa nenhuma ação de ROS 2.
    Ela apenas controla se uma mudança de estado é válida.

    A execução propriamente dita fica no RobotAgent.
    """

    def __init__(
        self,
        robot_id: str,
        on_transition: Optional[Callable] = None,
    ):
        self.robot_id = robot_id
        self._state = RobotState.IDLE
        self._on_transition = on_transition

    @property
    def state(self) -> RobotState:
        """
        Retorna o estado atual do robô.
        """
        return self._state

    @property
    def is_terminal(self) -> bool:
        """
        Indica se o robô chegou a um estado final.
        """
        return self._state in (
            RobotState.COMPLETED,
            RobotState.FAILED,
        )

    def transition(self, new_state: RobotState):
        """
        Tenta realizar uma transição de estado.

        Levanta uma exceção caso a transição não seja permitida.
        """

        if self._state in (
            RobotState.COMPLETED,
            RobotState.FAILED,
        ):
            raise RuntimeError(
                f"[{self.robot_id}] "
                f"Não é possível alterar o estado terminal "
                f"{self._state.name}"
            )

        if new_state == RobotState.FAILED:
            self._change_state(new_state)
            return

        allowed_states = _VALID_TRANSITIONS.get(
            self._state,
            set(),
        )

        if new_state not in allowed_states:
            raise ValueError(
                f"[{self.robot_id}] "
                f"Transição de estado inválida: "
                f"{self._state.name} -> {new_state.name}"
            )

        self._change_state(new_state)

    def _change_state(self, new_state: RobotState):
        """
        Realiza efetivamente a mudança de estado.
        """

        old_state = self._state

        self._state = new_state

        if self._on_transition is not None:
            self._on_transition(
                old_state,
                new_state,
            )

    def __str__(self) -> str:
        """
        Representação textual da máquina de estados.
        """

        return (
            f"RobotStateMachine("
            f"robot_id={self.robot_id}, "
            f"state={self._state.name}"
            f")"
        )