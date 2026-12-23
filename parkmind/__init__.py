"""ParkMind AI: intelligent smart parking management agent (simulation)."""

from .agent import ParkingAgent, compatibility_penalty, status_allows
from .models import (
    AllocationResult,
    BaselineComparison,
    DuplicateVehicleError,
    HistoryEntry,
    InvalidReleaseError,
    Metrics,
    ParkingSlot,
    ParkMindError,
    ReleaseResult,
    SlotStatus,
    SlotType,
    UnknownSlotError,
    UnknownVehicleError,
    ValidationError,
    Vehicle,
    VehicleType,
)
from .parking_lot import ParkingLot, create_default_lot
from .pathfinding import PathResult, astar, bfs, find_path, normalize_algorithm

__all__ = [
    "AllocationResult",
    "BaselineComparison",
    "DuplicateVehicleError",
    "HistoryEntry",
    "InvalidReleaseError",
    "Metrics",
    "ParkingAgent",
    "ParkingLot",
    "ParkingSlot",
    "ParkMindError",
    "PathResult",
    "ReleaseResult",
    "SlotStatus",
    "SlotType",
    "UnknownSlotError",
    "UnknownVehicleError",
    "ValidationError",
    "Vehicle",
    "VehicleType",
    "astar",
    "bfs",
    "compatibility_penalty",
    "create_default_lot",
    "find_path",
    "normalize_algorithm",
    "status_allows",
]

__version__ = "1.0.0"
