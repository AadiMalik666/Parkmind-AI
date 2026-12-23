"""The simulated parking environment (grid, slots, entry, obstacles)."""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Set

from .models import (
    ParkingSlot,
    Position,
    SlotStatus,
    SlotType,
    UnknownSlotError,
    ValidationError,
)


class ParkingLot:
    """A rectangular grid holding parking slots.

    Route planning treats structural obstacles and *other* slots as blocked
    cells: a vehicle drives along the aisles and only enters its own slot.
    The target slot itself is always enterable.
    """

    def __init__(
        self,
        rows: int,
        cols: int,
        entry: Position,
        slots: Iterable[ParkingSlot],
        obstacles: Iterable[Position] = (),
    ) -> None:
        if rows <= 0 or cols <= 0:
            raise ValidationError("Parking lot rows and columns must be positive.")
        self.rows = rows
        self.cols = cols
        self.entry = (int(entry[0]), int(entry[1]))
        if not self._in_bounds(self.entry):
            raise ValidationError(f"Entry point {self.entry} is outside the grid.")
        self.obstacles: Set[Position] = {(int(r), int(c)) for r, c in obstacles}
        for pos in self.obstacles:
            if not self._in_bounds(pos):
                raise ValidationError(f"Obstacle {pos} is outside the grid.")
        if self.entry in self.obstacles:
            raise ValidationError("The entry point cannot also be an obstacle.")

        self.slots: Dict[str, ParkingSlot] = {}
        seen_positions: Dict[Position, str] = {}
        for slot in slots:
            if slot.slot_id in self.slots:
                raise ValidationError(f"Duplicate slot ID {slot.slot_id!r}.")
            if not self._in_bounds(slot.position):
                raise ValidationError(
                    f"Slot {slot.slot_id} position {slot.position} is outside the grid."
                )
            if slot.position in self.obstacles:
                raise ValidationError(
                    f"Slot {slot.slot_id} sits on an obstacle at {slot.position}."
                )
            if slot.position == self.entry:
                raise ValidationError(
                    f"Slot {slot.slot_id} sits on the entry point."
                )
            if slot.position in seen_positions:
                raise ValidationError(
                    f"Slots {seen_positions[slot.position]} and {slot.slot_id} "
                    f"share position {slot.position}."
                )
            seen_positions[slot.position] = slot.slot_id
            self.slots[slot.slot_id] = slot
        if not self.slots:
            raise ValidationError("A parking lot needs at least one slot.")

    def _in_bounds(self, pos: Position) -> bool:
        return 0 <= pos[0] < self.rows and 0 <= pos[1] < self.cols

    def get_slot(self, slot_id: str) -> ParkingSlot:
        key = str(slot_id).strip()
        try:
            return self.slots[key]
        except KeyError as exc:
            raise UnknownSlotError(
                f"Slot {slot_id!r} does not exist. Check the slot ID and try again."
            ) from exc

    def slot_at(self, position: Position) -> Optional[ParkingSlot]:
        for slot in self.slots.values():
            if slot.position == position:
                return slot
        return None

    def sorted_slots(self) -> List[ParkingSlot]:
        return [self.slots[key] for key in sorted(self.slots)]

    def route_obstacles(self, target_slot_id: str) -> Set[Position]:
        """Cells a route to ``target_slot_id`` may not pass through."""
        blocked = set(self.obstacles)
        for slot in self.slots.values():
            if slot.slot_id != target_slot_id:
                blocked.add(slot.position)
        return blocked

    # ------------------------------------------------------------------
    # Admin: add / remove slots (the lot can grow new bay rows)
    # ------------------------------------------------------------------
    def vacant_bay_positions(self) -> List[Position]:
        """Bay cells (even rows, odd columns) that currently hold no slot.

        Removing a slot frees its bay for reuse; a freshly expanded row
        contributes five new bays.
        """
        used = {slot.position for slot in self.slots.values()}
        return [
            (row, col)
            for row in range(0, self.rows, 2)
            for col in (1, 3, 5, 7, 9)
            if col < self.cols and (row, col) not in used
            and (row, col) not in self.obstacles and (row, col) != self.entry
        ]

    def _expand_one_bay_row(self) -> None:
        """Grow the grid by one bay row plus its aisle; gate moves down."""
        bay_row = self.rows
        self.rows += 2
        for col in (2, 4, 6, 8):
            if col < self.cols:
                self.obstacles.add((bay_row, col))
        self.entry = (self.rows - 1, 0)

    def add_slot(self, slot_id: str, slot_type: SlotType | str,
                 status: SlotStatus | str = SlotStatus.AVAILABLE,
                 ) -> ParkingSlot:
        """Admin action: create a slot in the next vacant bay.

        If every bay is taken the lot first grows a new row of five bays
        (E01-E05, then F01-F05, ...), so capacity is not fixed at 20.
        """
        key = str(slot_id).strip()
        if not key:
            raise ValidationError("Slot ID must not be empty.")
        if key in self.slots:
            raise ValidationError(
                f"Slot {key!r} already exists. Choose a different slot ID.")
        new_status = SlotStatus.parse(status)
        if new_status in (SlotStatus.ASSIGNED, SlotStatus.OCCUPIED):
            raise ValidationError(
                "A new slot starts available, reserved, or disabled; "
                "it becomes occupied only when a vehicle parks in it.")
        vacant = self.vacant_bay_positions()
        if not vacant:
            self._expand_one_bay_row()
            vacant = self.vacant_bay_positions()
        slot = ParkingSlot(key, SlotType.parse(slot_type), vacant[0],
                           new_status)
        self.slots[key] = slot
        return slot

    def remove_slot(self, slot_id: str, force: bool = False) -> ParkingSlot:
        """Admin action: delete a slot, freeing its bay for reuse.

        An occupied/assigned slot is refused unless ``force`` is set
        (admin override), in which case its vehicle is evicted.
        """
        slot = self.get_slot(slot_id)
        if slot.status in (SlotStatus.ASSIGNED, SlotStatus.OCCUPIED) \
                and not force:
            raise ValidationError(
                f"Slot {slot.slot_id} is {slot.status.value} by "
                f"{slot.assigned_vehicle_id}. Send the vehicle out first, "
                "or use the admin force-remove.")
        if len(self.slots) == 1:
            raise ValidationError("The lot must keep at least one slot.")
        del self.slots[slot.slot_id]
        return slot

    def counts_by_status(self) -> Dict[str, int]:
        counts = {status.value: 0 for status in SlotStatus}
        for slot in self.slots.values():
            counts[slot.status.value] += 1
        return counts

    def utilization(self) -> float:
        """(occupied + assigned) / usable slots, where usable = not disabled."""
        usable = [s for s in self.slots.values() if s.status != SlotStatus.DISABLED]
        if not usable:
            return 0.0
        in_use = sum(
            1
            for s in usable
            if s.status in (SlotStatus.OCCUPIED, SlotStatus.ASSIGNED)
        )
        return in_use / len(usable)


# --------------------------------------------------------------------------
# Default 20-slot lot from the report
# --------------------------------------------------------------------------
# Grid: 8 rows x 10 columns.  Slot rows (0, 2, 4, 6) hold five slots each at
# odd columns, separated by divider obstacles at even columns 2, 4, 6, 8.
# Column 0 is an open driving corridor connecting every aisle row (1, 3, 5,
# 7); the entry is at the bottom-left, at the foot of that corridor.
_SLOT_LAYOUT = [
    # row 0
    ("A01", SlotType.MOTORCYCLE, (0, 1)),
    ("A02", SlotType.MOTORCYCLE, (0, 3)),
    ("A03", SlotType.CAR, (0, 5)),
    ("A04", SlotType.CAR, (0, 7)),
    ("A05", SlotType.ACCESSIBLE, (0, 9)),
    # row 2
    ("B01", SlotType.CAR, (2, 1)),
    ("B02", SlotType.CAR, (2, 3)),
    ("B03", SlotType.CAR, (2, 5)),
    ("B04", SlotType.SUV, (2, 7)),
    ("B05", SlotType.SUV, (2, 9)),
    # row 4
    ("C01", SlotType.CAR, (4, 1)),
    ("C02", SlotType.CAR, (4, 3)),
    ("C03", SlotType.SUV, (4, 5)),
    ("C04", SlotType.SUV, (4, 7)),
    ("C05", SlotType.EMERGENCY, (4, 9)),
    # row 6
    ("D01", SlotType.MOTORCYCLE, (6, 1)),
    ("D02", SlotType.CAR, (6, 3)),
    ("D03", SlotType.CAR, (6, 5)),
    ("D04", SlotType.SUV, (6, 7)),
    ("D05", SlotType.EMERGENCY, (6, 9)),
]

# Report sample state: 12 occupied, 8 available.
_SAMPLE_AVAILABLE = {"A01", "A03", "A05", "B03", "B05", "C02", "C05", "D04"}


def create_default_lot(sample_state: bool = True) -> ParkingLot:
    """Build the 20-slot lot.

    With ``sample_state=True`` (the report's example) 12 slots start
    occupied and 8 available.  With ``False`` every slot starts available.
    """
    obstacles = {
        (row, col) for row in (0, 2, 4, 6) for col in (2, 4, 6, 8)
    }
    slots = []
    for slot_id, slot_type, position in _SLOT_LAYOUT:
        if sample_state and slot_id not in _SAMPLE_AVAILABLE:
            slots.append(
                ParkingSlot(
                    slot_id,
                    slot_type,
                    position,
                    SlotStatus.OCCUPIED,
                    assigned_vehicle_id=f"SAMPLE-{slot_id}",
                )
            )
        else:
            slots.append(ParkingSlot(slot_id, slot_type, position))
    return ParkingLot(rows=8, cols=10, entry=(7, 0), slots=slots, obstacles=obstacles)
