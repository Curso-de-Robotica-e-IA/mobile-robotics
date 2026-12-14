from dataclasses import dataclass, field
from typing import List


@dataclass
class Waypoint:
    x: float
    y: float
    yaw: float = 0.0


@dataclass
class Mission:
    mission_id: str
    robot_id: str
    waypoints: List[Waypoint] = field(default_factory=list)

    @property
    def total_waypoints(self) -> int:
        return len(self.waypoints)

    def validate(self):
        if not self.mission_id:
            raise ValueError("Mission ID cannot be empty")

        if not self.robot_id:
            raise ValueError("Robot ID cannot be empty")

        if not self.waypoints:
            raise ValueError(
                f"Mission {self.mission_id} has no waypoints"
            )