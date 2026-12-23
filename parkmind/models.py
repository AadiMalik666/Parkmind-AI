"""Domain models for ParkMind AI.

This module contains no GUI or file-system code, so every rule defined here
can be tested headlessly.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional, Tuple

Position = Tuple[int, int]


class ParkMindError(Exception):
    """Base class for errors that should be shown cleanly to a user."""


class ValidationError(ParkMindError, ValueError):
    """Raised when user-supplied data does not satisfy a domain rule."""


class DuplicateVehicleError(ParkMindError, ValueError):
    """Raised when a vehicle that already holds a slot requests another."""


class UnknownVehicleError(ParkMindError, LookupError):
    """Raised when releasing/marking a vehicle with no active allocation."""


class UnknownSlotError(ParkMindError, LookupError):
    """Raised when an operation names a slot that does not exist."""


class InvalidReleaseError(ParkMindError, ValueError):
    """Raised for a double release or releasing a slot that is not held."""


class VehicleType(str, Enum):
    MOTORCYCLE = "motorcycle"
    CAR = "car"
    SUV = "suv"
    EMERGENCY = "emergency"

    @classmethod
    def parse(cls, value: "VehicleType | str") -> "VehicleType":
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value).strip().lower())
        except ValueError as exc:
            allowed = ", ".join(item.value for item in cls)
            raise ValidationError(
                f"Vehicle type {value!r} is not valid. Choose one of: {allowed}."
            ) from exc


class SlotType(str, Enum):
    MOTORCYCLE = "motorcycle"
    CAR = "car"
    SUV = "suv"
    EMERGENCY = "emergency"
    ACCESSIBLE = "accessible"

    @classmethod
    def parse(cls, value: "SlotType | str") -> "SlotType":
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value).strip().lower())
        except ValueError as exc:
            allowed = ", ".join(item.value for item in cls)
            raise ValidationError(
                f"Slot type {value!r} is not valid. Choose one of: {allowed}."
            ) from exc


class SlotStatus(str, Enum):
    AVAILABLE = "available"
    OCCUPIED = "occupied"
    RESERVED = "reserved"
    ASSIGNED = "assigned"
    DISABLED = "disabled"

    @classmethod
    def parse(cls, value: "SlotStatus | str") -> "SlotStatus":
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value).strip().lower())
        except ValueError as exc:
            allowed = ", ".join(item.value for item in cls)
            raise ValidationError(
                f"Slot status {value!r} is not valid. Choose one of: {allowed}."
            ) from exc


@dataclass
class Vehicle:
    """A vehicle requesting a parking slot.

    ``priority`` runs from 1 (highest) to 5 (lowest).  It is used when a
    batch of waiting requests is processed; emergency vehicles are always
    served before other vehicle types in a batch.
    """

    vehicle_id: str
    vehicle_type: VehicleType | str
    priority: int = 3
    accessible_authorized: bool = False
    reservation_authorized: bool = False

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        """Validate (and normalize) the vehicle in place.

        Allocation calls this again, so mutating a vehicle after creation
        cannot smuggle invalid data past the agent.
        """
        if not isinstance(self.vehicle_id, str) or not self.vehicle_id.strip():
            raise ValidationError("Vehicle ID must not be empty. Enter a vehicle ID.")
        self.vehicle_id = self.vehicle_id.strip()
        self.vehicle_type = VehicleType.parse(self.vehicle_type)
        # bool is a subclass of int; True/False are not priorities.
        if isinstance(self.priority, bool) or not isinstance(self.priority, int):
            raise ValidationError(
                "Priority must be a whole number from 1 (highest) to 5 (lowest)."
            )
        if not 1 <= self.priority <= 5:
            raise ValidationError(
                "Priority must be between 1 (highest) and 5 (lowest). "
                f"You entered {self.priority}."
            )
        self.accessible_authorized = bool(self.accessible_authorized)
        self.reservation_authorized = bool(self.reservation_authorized)


@dataclass
class ParkingSlot:
    """One parking slot on the simulated grid."""

    slot_id: str
    slot_type: SlotType | str
    position: Position
    status: SlotStatus | str = SlotStatus.AVAILABLE
    assigned_vehicle_id: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.slot_id, str) or not self.slot_id.strip():
            raise ValidationError("Slot ID must not be empty.")
        self.slot_id = self.slot_id.strip()
        self.slot_type = SlotType.parse(self.slot_type)
        self.status = SlotStatus.parse(self.status)
        if (
            not isinstance(self.position, (tuple, list))
            or len(self.position) != 2
            or any(isinstance(v, bool) or not isinstance(v, int) for v in self.position)
        ):
            raise ValidationError(
                f"Slot {self.slot_id} position must be a (row, column) pair of integers."
            )
        self.position = (int(self.position[0]), int(self.position[1]))
        if self.assigned_vehicle_id is not None:
            if not str(self.assigned_vehicle_id).strip():
                raise ValidationError(
                    f"Slot {self.slot_id} has an empty assigned vehicle ID."
                )
            self.assigned_vehicle_id = str(self.assigned_vehicle_id).strip()


@dataclass(frozen=True)
class Candidate:
    """An eligible slot, scored by the agent (internal + comparison use)."""

    slot_id: str
    slot_type: SlotType
    status: SlotStatus
    distance: int
    penalty: int
    utility: float
    path: Tuple[Position, ...]
    nodes_expanded: int
    algorithm: str


@dataclass(frozen=True)
class AllocationResult:
    """Outcome of one allocation request (success or clean failure)."""

    success: bool
    vehicle_id: str
    slot_id: Optional[str]
    utility: Optional[float]
    distance: Optional[int]
    path: Tuple[Position, ...]
    algorithm: str
    nodes_expanded: int
    explanation: str

    @property
    def path_length(self) -> Optional[int]:
        return self.distance


@dataclass(frozen=True)
class ReleaseResult:
    vehicle_id: Optional[str]
    slot_id: str
    previous_status: SlotStatus
    explanation: str


@dataclass(frozen=True)
class HistoryEntry:
    """One entry in the decision/allocation history log."""

    sequence: int
    action: str  # "allocation", "release", "baseline", "reset", ...
    success: bool
    vehicle_id: Optional[str]
    slot_id: Optional[str]
    algorithm: Optional[str]
    utility: Optional[float]
    distance: Optional[int]
    explanation: str


@dataclass
class Metrics:
    """Snapshot of agent analytics."""

    attempts: int = 0
    successes: int = 0
    failures: int = 0
    success_rate: float = 0.0
    utilization: float = 0.0
    average_route_distance: float = 0.0
    bfs_nodes_expanded: int = 0
    astar_nodes_expanded: int = 0
    bfs_runs: int = 0
    astar_runs: int = 0
    counts_by_status: dict = field(default_factory=dict)


@dataclass(frozen=True)
class BaselineComparison:
    """Utility agent choice vs. first-compatible-slot baseline (no mutation)."""

    vehicle_id: str
    algorithm: str
    agent_slot_id: Optional[str]
    agent_utility: Optional[float]
    agent_distance: Optional[int]
    baseline_slot_id: Optional[str]
    baseline_utility: Optional[float]
    baseline_distance: Optional[int]
    explanation: str
