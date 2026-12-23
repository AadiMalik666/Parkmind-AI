"""Utility-based, model-based parking allocation agent.

Decision cycle for every request:
  1. Perceive the current lot state (the agent's internal model).
  2. Filter out slots that are occupied, assigned, disabled, reserved for
     someone else, incompatible with the vehicle type, accessible slots the
     vehicle is not authorized for, or unreachable from the entry.
  3. Score the survivors with  U(s) = 100 - 2*d(s) - P(s),  where d(s) is
     the BFS/A* route distance and P(s) is 10 when an emergency vehicle
     falls back to a car/SUV slot, otherwise 0.  Emergency vehicles take an
     emergency slot first when one qualifies; car/SUV/accessible slots are
     only a fallback (and carry the penalty in their score).
  4. Pick the highest utility (ties: shorter distance, then slot ID),
     claim it atomically under a lock, and explain the decision.

A request with no qualifying slot fails cleanly and changes no slot or
allocation state (it is still recorded in the history/metrics).
"""

from __future__ import annotations

import threading
from typing import Dict, List, Optional, Sequence

from .models import (
    AllocationResult,
    BaselineComparison,
    Candidate,
    DuplicateVehicleError,
    HistoryEntry,
    InvalidReleaseError,
    Metrics,
    ParkingSlot,
    ReleaseResult,
    SlotStatus,
    SlotType,
    UnknownVehicleError,
    ValidationError,
    Vehicle,
    VehicleType,
)
from .parking_lot import ParkingLot, create_default_lot
from .pathfinding import (ALGORITHM_LABELS, ALGORITHMS, PathResult,
                          find_all_paths, find_path,
                          normalize_algorithm)

EMERGENCY_FALLBACK_PENALTY = 10


def compatibility_penalty(vehicle: Vehicle, slot: ParkingSlot) -> Optional[int]:
    """Penalty if ``vehicle`` may use ``slot``, else None (incompatible).

    Rules (from the report):
      motorcycle -> motorcycle, car -> car, suv -> suv,
      emergency -> emergency, with fallback to car/SUV at a penalty of 10,
      accessible slots only for accessible-authorized car/SUV vehicles
      (an authorized emergency vehicle may also fall back to one, penalized).
    """
    v_type = vehicle.vehicle_type
    s_type = slot.slot_type
    if s_type == SlotType.ACCESSIBLE:
        if not vehicle.accessible_authorized:
            return None
        if v_type in (VehicleType.CAR, VehicleType.SUV):
            return 0
        if v_type == VehicleType.EMERGENCY:
            return EMERGENCY_FALLBACK_PENALTY
        return None
    if v_type.value == s_type.value:
        return 0
    if v_type == VehicleType.EMERGENCY and s_type in (SlotType.CAR, SlotType.SUV):
        return EMERGENCY_FALLBACK_PENALTY
    return None


def status_allows(vehicle: Vehicle, slot: ParkingSlot) -> bool:
    """Whether the slot's state permits allocation to this vehicle."""
    if slot.status == SlotStatus.AVAILABLE:
        return True
    if slot.status == SlotStatus.RESERVED:
        return vehicle.reservation_authorized
    return False  # occupied, assigned, disabled: never allocated


class ParkingAgent:
    """Allocates slots in a :class:`ParkingLot` and keeps history/metrics."""

    def __init__(self, lot: Optional[ParkingLot] = None) -> None:
        self._lock = threading.RLock()
        self.lot = lot if lot is not None else create_default_lot(sample_state=True)
        self._history: List[HistoryEntry] = []
        self._sequence = 0
        self._attempts = 0
        self._successes = 0
        self._failures = 0
        self._total_route_distance = 0
        self._nodes_expanded: Dict[str, int] = {a: 0 for a in ALGORITHMS}
        self._algorithm_runs: Dict[str, int] = {a: 0 for a in ALGORITHMS}

    # ------------------------------------------------------------------
    # Internal helpers (callers hold the lock)
    # ------------------------------------------------------------------
    def _record(
        self,
        action: str,
        success: bool,
        vehicle_id: Optional[str],
        slot_id: Optional[str],
        algorithm: Optional[str],
        utility: Optional[float],
        distance: Optional[int],
        explanation: str,
    ) -> None:
        self._sequence += 1
        self._history.append(
            HistoryEntry(
                sequence=self._sequence,
                action=action,
                success=success,
                vehicle_id=vehicle_id,
                slot_id=slot_id,
                algorithm=algorithm,
                utility=utility,
                distance=distance,
                explanation=explanation,
            )
        )

    def _held_slot_for(self, vehicle_id: str) -> Optional[ParkingSlot]:
        for slot in self.lot.slots.values():
            if (
                slot.assigned_vehicle_id == vehicle_id
                and slot.status in (SlotStatus.ASSIGNED, SlotStatus.OCCUPIED)
            ):
                return slot
        return None

    def _evaluate_candidates(
        self, vehicle: Vehicle, algorithm: str
    ) -> List[Candidate]:
        candidates: List[Candidate] = []
        for slot in self.lot.sorted_slots():
            if not status_allows(vehicle, slot):
                continue
            penalty = compatibility_penalty(vehicle, slot)
            if penalty is None:
                continue
            route = find_path(
                self.lot.rows,
                self.lot.cols,
                self.lot.entry,
                slot.position,
                self.lot.route_obstacles(slot.slot_id),
                algorithm,
            )
            if not route.found or route.length is None:
                continue  # unreachable slots are filtered out
            utility = 100 - 2 * route.length - penalty
            candidates.append(
                Candidate(
                    slot_id=slot.slot_id,
                    slot_type=slot.slot_type,
                    status=slot.status,
                    distance=route.length,
                    penalty=penalty,
                    utility=float(utility),
                    path=route.path,
                    nodes_expanded=route.nodes_expanded,
                    algorithm=algorithm,
                )
            )
        return candidates

    @staticmethod
    def _rank(
        candidates: List[Candidate], vehicle: Optional[Vehicle] = None
    ) -> List[Candidate]:
        """Best candidate first.

        Emergency vehicles take a qualifying emergency slot before any
        penalized car/SUV fallback.  Within a tier: highest utility first,
        ties by shorter distance, then slot ID.
        """

        def tier(candidate: Candidate) -> int:
            if (
                vehicle is not None
                and vehicle.vehicle_type == VehicleType.EMERGENCY
                and candidate.slot_type == SlotType.EMERGENCY
            ):
                return 0
            return 1

        return sorted(
            candidates,
            key=lambda c: (tier(c), -c.utility, c.distance, c.slot_id),
        )

    # ------------------------------------------------------------------
    # Allocation
    # ------------------------------------------------------------------
    def allocate(
        self, vehicle: Vehicle, algorithm: str = "astar"
    ) -> AllocationResult:
        """Allocate the best slot to ``vehicle`` atomically.

        Raises ValidationError for invalid vehicle data and
        DuplicateVehicleError if the vehicle already holds a slot.
        Returns a failed AllocationResult (changing no slot state) when no
        slot qualifies.
        """
        algo = normalize_algorithm(algorithm)
        vehicle.validate()
        # The whole check-and-claim sequence runs under one lock, so two
        # simultaneous requests can never claim the same slot.
        with self._lock:
            self._attempts += 1
            held = self._held_slot_for(vehicle.vehicle_id)
            if held is not None:
                self._failures += 1
                message = (
                    f"Vehicle {vehicle.vehicle_id} already holds slot "
                    f"{held.slot_id}. Release it before requesting another slot."
                )
                self._record(
                    "allocation", False, vehicle.vehicle_id, held.slot_id,
                    algo, None, None, message,
                )
                raise DuplicateVehicleError(message)

            ranked = self._rank(self._evaluate_candidates(vehicle, algo), vehicle)
            if not ranked:
                self._failures += 1
                explanation = (
                    f"No qualifying slot for vehicle {vehicle.vehicle_id} "
                    f"({vehicle.vehicle_type.value}): every slot is occupied, "
                    "assigned, disabled, reserved without authorization, "
                    "incompatible with this vehicle type, an accessible slot "
                    "without authorization, or unreachable. No state was changed."
                )
                self._record(
                    "allocation", False, vehicle.vehicle_id, None,
                    algo, None, None, explanation,
                )
                return AllocationResult(
                    success=False,
                    vehicle_id=vehicle.vehicle_id,
                    slot_id=None,
                    utility=None,
                    distance=None,
                    path=(),
                    algorithm=algo,
                    nodes_expanded=0,
                    explanation=explanation,
                )

            best = ranked[0]
            slot = self.lot.get_slot(best.slot_id)
            slot.status = SlotStatus.ASSIGNED
            slot.assigned_vehicle_id = vehicle.vehicle_id

            self._successes += 1
            self._total_route_distance += best.distance
            self._nodes_expanded[algo] += best.nodes_expanded
            self._algorithm_runs[algo] += 1

            notes = []
            if (
                vehicle.vehicle_type == VehicleType.EMERGENCY
                and best.slot_type == SlotType.EMERGENCY
            ):
                notes.append(
                    "emergency slot preferred over a car/SUV fallback"
                )
            if best.penalty:
                notes.append(
                    f"includes the {best.penalty}-point emergency fallback penalty"
                )
            if best.status == SlotStatus.RESERVED:
                notes.append("reserved slot used with reservation authorization")
            if best.slot_type == SlotType.ACCESSIBLE:
                notes.append("accessible slot used with accessible authorization")
            note_text = f" ({'; '.join(notes)})" if notes else ""
            algo_label = ALGORITHM_LABELS[algo]
            utility_claim = (
                "has the highest utility score among emergency slots, "
                if (
                    vehicle.vehicle_type == VehicleType.EMERGENCY
                    and best.slot_type == SlotType.EMERGENCY
                )
                else "has the highest utility score "
            )
            explanation = (
                f"Vehicle {vehicle.vehicle_id} assigned to {best.slot_id} "
                f"because it is compatible, {best.status.value}, reachable, "
                f"and {utility_claim}"
                f"U = 100 - 2*{best.distance} - {best.penalty} = "
                f"{best.utility:.0f}{note_text}. Route: {best.distance} moves "
                f"via {algo_label} ({best.nodes_expanded} nodes expanded)."
            )
            self._record(
                "allocation", True, vehicle.vehicle_id, best.slot_id,
                algo, best.utility, best.distance, explanation,
            )
            return AllocationResult(
                success=True,
                vehicle_id=vehicle.vehicle_id,
                slot_id=best.slot_id,
                utility=best.utility,
                distance=best.distance,
                path=best.path,
                algorithm=algo,
                nodes_expanded=best.nodes_expanded,
                explanation=explanation,
            )

    def process_requests(
        self, vehicles: Sequence[Vehicle], algorithm: str = "astar"
    ) -> List[AllocationResult]:
        """Allocate a batch of waiting requests in priority order.

        Emergency vehicles first, then priority 1 (highest) to 5, then the
        order requests arrived.  Results are returned in processing order.
        A duplicate/invalid request becomes a failed result instead of
        aborting the whole batch.
        """
        ordered = sorted(
            enumerate(vehicles),
            key=lambda pair: (
                0 if pair[1].vehicle_type == VehicleType.EMERGENCY else 1,
                pair[1].priority,
                pair[0],
            ),
        )
        results: List[AllocationResult] = []
        for _index, vehicle in ordered:
            try:
                results.append(self.allocate(vehicle, algorithm))
            except (DuplicateVehicleError, ValidationError) as exc:
                results.append(
                    AllocationResult(
                        success=False,
                        vehicle_id=getattr(vehicle, "vehicle_id", "?"),
                        slot_id=None,
                        utility=None,
                        distance=None,
                        path=(),
                        algorithm=normalize_algorithm(algorithm),
                        nodes_expanded=0,
                        explanation=str(exc),
                    )
                )
        return results

    # ------------------------------------------------------------------
    # Release / occupancy
    # ------------------------------------------------------------------
    def release_by_vehicle(self, vehicle_id: str) -> ReleaseResult:
        vehicle_key = str(vehicle_id).strip()
        if not vehicle_key:
            raise ValidationError("Vehicle ID must not be empty. Enter a vehicle ID.")
        with self._lock:
            slot = self._held_slot_for(vehicle_key)
            if slot is None:
                message = (
                    f"Vehicle {vehicle_key} does not hold a slot, so there is "
                    "nothing to release. Check the vehicle ID."
                )
                self._record(
                    "release", False, vehicle_key, None, None, None, None, message
                )
                raise UnknownVehicleError(message)
            return self._release_slot_locked(slot)

    def release_slot(self, slot_id: str) -> ReleaseResult:
        with self._lock:
            slot = self.lot.get_slot(slot_id)  # raises UnknownSlotError
            if slot.status not in (SlotStatus.ASSIGNED, SlotStatus.OCCUPIED):
                message = (
                    f"Slot {slot.slot_id} is {slot.status.value}, not assigned "
                    "or occupied, so it cannot be released (double release?)."
                )
                self._record(
                    "release", False, slot.assigned_vehicle_id, slot.slot_id,
                    None, None, None, message,
                )
                raise InvalidReleaseError(message)
            return self._release_slot_locked(slot)

    def _release_slot_locked(self, slot: ParkingSlot) -> ReleaseResult:
        previous = slot.status
        vehicle_id = slot.assigned_vehicle_id
        slot.status = SlotStatus.AVAILABLE
        slot.assigned_vehicle_id = None
        explanation = (
            f"Slot {slot.slot_id} released"
            + (f" by vehicle {vehicle_id}" if vehicle_id else "")
            + f" ({previous.value} -> available)."
        )
        self._record(
            "release", True, vehicle_id, slot.slot_id, None, None, None, explanation
        )
        return ReleaseResult(vehicle_id, slot.slot_id, previous, explanation)

    def mark_occupied(self, vehicle_id: str) -> ParkingSlot:
        """Move a vehicle's slot from assigned to occupied (vehicle arrived)."""
        vehicle_key = str(vehicle_id).strip()
        with self._lock:
            slot = self._held_slot_for(vehicle_key)
            if slot is None:
                raise UnknownVehicleError(
                    f"Vehicle {vehicle_key} does not hold a slot. "
                    "Allocate a slot first."
                )
            if slot.status == SlotStatus.OCCUPIED:
                raise InvalidReleaseError(
                    f"Slot {slot.slot_id} is already occupied by {vehicle_key}."
                )
            slot.status = SlotStatus.OCCUPIED
            self._record(
                "occupied", True, vehicle_key, slot.slot_id, None, None, None,
                f"Vehicle {vehicle_key} arrived; slot {slot.slot_id} is now occupied.",
            )
            return slot

    def set_slot_status(self, slot_id: str, status: SlotStatus | str) -> ParkingSlot:
        """Admin action: reserve / disable / re-enable an unheld slot."""
        new_status = SlotStatus.parse(status)
        with self._lock:
            slot = self.lot.get_slot(slot_id)
            if slot.status in (SlotStatus.ASSIGNED, SlotStatus.OCCUPIED):
                raise InvalidReleaseError(
                    f"Slot {slot.slot_id} is {slot.status.value} by "
                    f"{slot.assigned_vehicle_id}; release it before changing "
                    "its status."
                )
            if new_status in (SlotStatus.ASSIGNED, SlotStatus.OCCUPIED):
                raise ValidationError(
                    "Slots become assigned/occupied only through allocation. "
                    "Choose available, reserved, or disabled."
                )
            slot.status = new_status
            slot.assigned_vehicle_id = None
            self._record(
                "status", True, None, slot.slot_id, None, None, None,
                f"Slot {slot.slot_id} set to {new_status.value}.",
            )
            return slot

    # ------------------------------------------------------------------
    # Admin: full slot management + vehicle registry
    # ------------------------------------------------------------------
    def add_slot(self, slot_id: str, slot_type: SlotType | str,
                 status: SlotStatus | str = SlotStatus.AVAILABLE,
                 ) -> ParkingSlot:
        """Admin: add a slot (growing the lot with a new bay row if full)."""
        with self._lock:
            slot = self.lot.add_slot(slot_id, slot_type, status)
            self._record(
                "admin", True, None, slot.slot_id, None, None, None,
                f"Admin added slot {slot.slot_id} ({slot.slot_type.value}, "
                f"{slot.status.value}) at row {slot.position[0]}, "
                f"column {slot.position[1]}. Lot now has "
                f"{len(self.lot.slots)} slots.",
            )
            return slot

    def remove_slot(self, slot_id: str,
                    force: bool = False) -> ParkingSlot:
        """Admin: remove a slot; ``force`` evicts a parked vehicle."""
        with self._lock:
            removed = self.lot.remove_slot(slot_id, force=force)
            evicted = removed.assigned_vehicle_id
            self._record(
                "admin", True, evicted, removed.slot_id, None, None, None,
                f"Admin removed slot {removed.slot_id}"
                + (f"; vehicle {evicted} was evicted." if evicted else ".")
                + f" Lot now has {len(self.lot.slots)} slots.",
            )
            return removed

    def next_slot_id(self) -> str:
        """Suggest the next free slot ID (E01 after the default A-D rows)."""
        row_letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        for index in range(26):
            for number in range(1, 6):
                candidate = f"{row_letters[index]}{number:02d}"
                if candidate not in self.lot.slots:
                    # Only suggest IDs at/after the first expansion row,
                    # unless a default slot was removed and can be reused.
                    if index >= 4 or self.lot.vacant_bay_positions():
                        return candidate
        return f"S{len(self.lot.slots) + 1}"

    def slot_registry(self) -> List[Dict[str, Optional[str]]]:
        """Every slot with the vehicle number parked/assigned in it.

        This is the admin's complete view: which vehicle is on which slot.
        """
        with self._lock:
            return [
                {
                    "slot_id": slot.slot_id,
                    "slot_type": slot.slot_type.value,
                    "status": slot.status.value,
                    "vehicle_id": slot.assigned_vehicle_id,
                }
                for slot in self.lot.sorted_slots()
            ]

    def clear_all_vehicles(self) -> int:
        """Admin: empty every held slot at once. Returns vehicles cleared."""
        with self._lock:
            cleared = 0
            for slot in self.lot.slots.values():
                if slot.status in (SlotStatus.ASSIGNED, SlotStatus.OCCUPIED):
                    slot.status = SlotStatus.AVAILABLE
                    slot.assigned_vehicle_id = None
                    cleared += 1
            self._record(
                "admin", True, None, None, None, None, None,
                f"Admin cleared the lot: {cleared} vehicle(s) removed, "
                "all held slots are now available.",
            )
            return cleared

    # ------------------------------------------------------------------
    # Baseline + algorithm comparison (no allocation state changes)
    # ------------------------------------------------------------------
    def first_compatible_candidate(
        self, vehicle: Vehicle, algorithm: str = "astar"
    ) -> Optional[Candidate]:
        """Baseline policy: first eligible slot in slot-ID order."""
        algo = normalize_algorithm(algorithm)
        vehicle.validate()
        with self._lock:
            candidates = self._evaluate_candidates(vehicle, algo)
            if not candidates:
                return None
            return sorted(candidates, key=lambda c: c.slot_id)[0]

    def compare_with_baseline(
        self,
        vehicle: Vehicle,
        algorithm: str = "astar",
        record_history: bool = False,
    ) -> BaselineComparison:
        """Compare the utility choice with the first-compatible baseline."""
        algo = normalize_algorithm(algorithm)
        vehicle.validate()
        with self._lock:
            candidates = self._evaluate_candidates(vehicle, algo)
            if not candidates:
                explanation = (
                    f"No qualifying slot for vehicle {vehicle.vehicle_id}; "
                    "both the utility agent and the first-compatible baseline "
                    "would fail."
                )
                comparison = BaselineComparison(
                    vehicle.vehicle_id, algo, None, None, None, None, None, None,
                    explanation,
                )
            else:
                agent_choice = self._rank(candidates, vehicle)[0]
                baseline = sorted(candidates, key=lambda c: c.slot_id)[0]
                if agent_choice.slot_id == baseline.slot_id:
                    explanation = (
                        f"Utility agent and first-compatible baseline both pick "
                        f"{agent_choice.slot_id} (utility "
                        f"{agent_choice.utility:.0f}, distance "
                        f"{agent_choice.distance})."
                    )
                else:
                    explanation = (
                        f"Utility agent picks {agent_choice.slot_id} "
                        f"(utility {agent_choice.utility:.0f}, distance "
                        f"{agent_choice.distance}); first-compatible baseline "
                        f"picks {baseline.slot_id} (utility "
                        f"{baseline.utility:.0f}, distance {baseline.distance})."
                    )
                comparison = BaselineComparison(
                    vehicle_id=vehicle.vehicle_id,
                    algorithm=algo,
                    agent_slot_id=agent_choice.slot_id,
                    agent_utility=agent_choice.utility,
                    agent_distance=agent_choice.distance,
                    baseline_slot_id=baseline.slot_id,
                    baseline_utility=baseline.utility,
                    baseline_distance=baseline.distance,
                    explanation=explanation,
                )
            if record_history:
                self._record(
                    "baseline", comparison.agent_slot_id is not None,
                    vehicle.vehicle_id, comparison.agent_slot_id, algo,
                    comparison.agent_utility, comparison.agent_distance,
                    comparison.explanation,
                )
            return comparison

    def path_to_slot(self, slot_id: str,
                     algorithm: str = "astar") -> PathResult:
        """One algorithm's route from the gate to ``slot_id``."""
        with self._lock:
            slot = self.lot.get_slot(slot_id)
            return find_path(
                self.lot.rows, self.lot.cols, self.lot.entry,
                slot.position, self.lot.route_obstacles(slot.slot_id),
                algorithm,
            )

    def compare_algorithms(self, slot_id: str) -> Dict[str, PathResult]:
        """Run the report's routing algorithms (BFS + A*) to one slot.

        Both are optimal, so their path lengths match; A* normally
        expands fewer nodes.  The GUI draws both paths in different
        colours so the user can compare them.
        """
        with self._lock:
            slot = self.lot.get_slot(slot_id)
            return find_all_paths(
                self.lot.rows, self.lot.cols, self.lot.entry,
                slot.position, self.lot.route_obstacles(slot.slot_id),
            )

    def candidate_paths(self, vehicle: Vehicle, algorithm: str = "astar",
                        limit: int = 3) -> List[Candidate]:
        """Top-``limit`` slot options for a vehicle, best utility first.

        Each candidate carries its route, so the GUI can draw the
        alternative paths to the best few slots at the same time.
        Nothing is allocated.
        """
        algo = normalize_algorithm(algorithm)
        vehicle.validate()
        with self._lock:
            ranked = self._rank(self._evaluate_candidates(vehicle, algo),
                                vehicle)
            return ranked[:max(0, limit)]

    # ------------------------------------------------------------------
    # State, history, metrics, reset
    # ------------------------------------------------------------------
    def history(self) -> List[HistoryEntry]:
        with self._lock:
            return list(self._history)

    def metrics(self) -> Metrics:
        with self._lock:
            return Metrics(
                attempts=self._attempts,
                successes=self._successes,
                failures=self._failures,
                success_rate=(
                    self._successes / self._attempts if self._attempts else 0.0
                ),
                utilization=self.lot.utilization(),
                average_route_distance=(
                    self._total_route_distance / self._successes
                    if self._successes
                    else 0.0
                ),
                bfs_nodes_expanded=self._nodes_expanded["bfs"],
                astar_nodes_expanded=self._nodes_expanded["astar"],
                bfs_runs=self._algorithm_runs["bfs"],
                astar_runs=self._algorithm_runs["astar"],
                counts_by_status=self.lot.counts_by_status(),
            )

    def reset(self, sample_state: bool = True) -> None:
        """Restore the default lot and clear history/metrics."""
        with self._lock:
            self.lot = create_default_lot(sample_state=sample_state)
            self._history = []
            self._sequence = 0
            self._attempts = 0
            self._successes = 0
            self._failures = 0
            self._total_route_distance = 0
            self._nodes_expanded = {a: 0 for a in ALGORITHMS}
            self._algorithm_runs = {a: 0 for a in ALGORITHMS}
            label = (
                "sample state (12 occupied, 8 available)"
                if sample_state
                else "empty state (all 20 slots available)"
            )
            self._record(
                "reset", True, None, None, None, None, None,
                f"Parking lot reset to {label}.",
            )
