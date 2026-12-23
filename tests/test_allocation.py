import unittest

from parkmind import (
    DuplicateVehicleError,
    ParkingAgent,
    ParkingLot,
    ParkingSlot,
    SlotStatus,
    ValidationError,
    Vehicle,
    create_default_lot,
)


def small_lot(slots, rows=5, cols=7, entry=(4, 0), obstacles=()):
    return ParkingLot(rows=rows, cols=cols, entry=entry, slots=slots,
                      obstacles=obstacles)


def state_snapshot(agent):
    return {
        slot.slot_id: (slot.status, slot.assigned_vehicle_id)
        for slot in agent.lot.sorted_slots()
    }


class DefaultLotTests(unittest.TestCase):
    def test_sample_state_is_12_occupied_8_available(self):
        lot = create_default_lot(sample_state=True)
        self.assertEqual(len(lot.slots), 20)
        counts = lot.counts_by_status()
        self.assertEqual(counts["occupied"], 12)
        self.assertEqual(counts["available"], 8)

    def test_empty_state_all_available(self):
        lot = create_default_lot(sample_state=False)
        self.assertEqual(lot.counts_by_status()["available"], 20)

    def test_slot_type_mix(self):
        lot = create_default_lot(sample_state=False)
        types = [slot.slot_type.value for slot in lot.sorted_slots()]
        for expected in ("motorcycle", "car", "suv", "emergency", "accessible"):
            self.assertIn(expected, types)


class AllocationTests(unittest.TestCase):
    def test_car_gets_highest_utility_slot_with_reason(self):
        agent = ParkingAgent()  # sample state
        result = agent.allocate(Vehicle("V101", "car"), algorithm="astar")
        self.assertTrue(result.success)
        # Available car slots: A03 (distance 12), B03 (10), C02 (6).
        self.assertEqual(result.slot_id, "C02")
        self.assertEqual(result.distance, 6)
        self.assertEqual(result.utility, 100 - 2 * 6)
        self.assertIn("C02", result.explanation)
        self.assertIn("highest utility", result.explanation)
        slot = agent.lot.get_slot("C02")
        self.assertEqual(slot.status, SlotStatus.ASSIGNED)
        self.assertEqual(slot.assigned_vehicle_id, "V101")

    def test_bfs_allocation_matches_astar_choice(self):
        bfs_agent = ParkingAgent()
        astar_agent = ParkingAgent()
        bfs_result = bfs_agent.allocate(Vehicle("V101", "car"), algorithm="bfs")
        astar_result = astar_agent.allocate(Vehicle("V101", "car"), algorithm="astar")
        self.assertEqual(bfs_result.slot_id, astar_result.slot_id)
        self.assertEqual(bfs_result.distance, astar_result.distance)

    def test_no_qualifying_slot_fails_without_state_change(self):
        lot = small_lot([
            ParkingSlot("S1", "suv", (0, 1)),
            ParkingSlot("S2", "motorcycle", (0, 3)),
        ])
        agent = ParkingAgent(lot)
        before = state_snapshot(agent)
        result = agent.allocate(Vehicle("V1", "car"))
        self.assertFalse(result.success)
        self.assertIsNone(result.slot_id)
        self.assertEqual(state_snapshot(agent), before)
        self.assertIn("No qualifying slot", result.explanation)

    def test_occupied_disabled_and_unauthorized_reserved_never_allocated(self):
        lot = small_lot([
            ParkingSlot("A1", "car", (3, 1), SlotStatus.OCCUPIED, "OTHER"),
            ParkingSlot("A2", "car", (3, 3), SlotStatus.DISABLED),
            ParkingSlot("A3", "car", (3, 5), SlotStatus.RESERVED),
            ParkingSlot("A4", "car", (0, 1), SlotStatus.AVAILABLE),
        ])
        agent = ParkingAgent(lot)
        result = agent.allocate(Vehicle("V1", "car"))  # not reservation-authorized
        self.assertTrue(result.success)
        self.assertEqual(result.slot_id, "A4")

    def test_only_forbidden_slots_means_failure(self):
        lot = small_lot([
            ParkingSlot("A1", "car", (3, 1), SlotStatus.OCCUPIED, "OTHER"),
            ParkingSlot("A2", "car", (3, 3), SlotStatus.DISABLED),
            ParkingSlot("A3", "car", (3, 5), SlotStatus.RESERVED),
            ParkingSlot("A4", "car", (0, 1), SlotStatus.ASSIGNED, "OTHER2"),
        ])
        agent = ParkingAgent(lot)
        before = state_snapshot(agent)
        result = agent.allocate(Vehicle("V1", "car"))
        self.assertFalse(result.success)
        self.assertEqual(state_snapshot(agent), before)

    def test_reserved_slot_requires_authorization(self):
        def build():
            return ParkingAgent(small_lot([
                ParkingSlot("R1", "car", (3, 1), SlotStatus.RESERVED),
            ]))

        denied = build().allocate(Vehicle("V1", "car"))
        self.assertFalse(denied.success)

        allowed = build().allocate(
            Vehicle("V1", "car", reservation_authorized=True)
        )
        self.assertTrue(allowed.success)
        self.assertEqual(allowed.slot_id, "R1")
        self.assertIn("reservation authorization", allowed.explanation)

    def test_accessible_slot_requires_authorization(self):
        def build():
            return ParkingAgent(small_lot([
                ParkingSlot("X1", "accessible", (3, 1)),
            ]))

        self.assertFalse(build().allocate(Vehicle("V1", "car")).success)
        self.assertFalse(build().allocate(Vehicle("V1", "suv")).success)
        allowed = build().allocate(
            Vehicle("V1", "car", accessible_authorized=True)
        )
        self.assertTrue(allowed.success)
        self.assertEqual(allowed.slot_id, "X1")

    def test_vehicle_type_compatibility_is_exact(self):
        agent = ParkingAgent(small_lot([
            ParkingSlot("C1", "car", (3, 1)),
            ParkingSlot("S1", "suv", (3, 3)),
            ParkingSlot("M1", "motorcycle", (3, 5)),
        ]))
        self.assertEqual(agent.allocate(Vehicle("SUV1", "suv")).slot_id, "S1")
        self.assertEqual(
            agent.allocate(Vehicle("MOTO1", "motorcycle")).slot_id, "M1"
        )
        self.assertEqual(agent.allocate(Vehicle("CAR1", "car")).slot_id, "C1")

    def test_emergency_prefers_emergency_slot(self):
        agent = ParkingAgent()  # sample state: C05 emergency is available
        result = agent.allocate(Vehicle("E1", "emergency", priority=1))
        self.assertTrue(result.success)
        self.assertEqual(result.slot_id, "C05")

    def test_emergency_fallback_penalty_applied(self):
        # No emergency slot: fallback to the car slot costs 10 utility points.
        lot = small_lot([ParkingSlot("C1", "car", (4, 2))], entry=(4, 0))
        agent = ParkingAgent(lot)
        result = agent.allocate(Vehicle("E1", "emergency", priority=1))
        self.assertTrue(result.success)
        self.assertEqual(result.distance, 2)
        self.assertEqual(result.utility, 100 - 2 * 2 - 10)
        self.assertIn("fallback penalty", result.explanation)

    def test_emergency_slot_beats_equally_distant_fallback(self):
        lot = small_lot([
            ParkingSlot("C1", "car", (4, 2)),
            ParkingSlot("E1", "emergency", (2, 0)),
        ], entry=(4, 0))
        agent = ParkingAgent(lot)
        result = agent.allocate(Vehicle("AMB1", "emergency", priority=1))
        self.assertEqual(result.slot_id, "E1")
        self.assertEqual(result.utility, 100 - 2 * 2)

    def test_unreachable_slot_is_filtered_out(self):
        # N1 is walled in by obstacles; F1 is reachable but farther.
        lot = small_lot(
            [
                ParkingSlot("N1", "car", (0, 0)),
                ParkingSlot("F1", "car", (0, 6)),
            ],
            obstacles={(0, 1), (1, 0)},
        )
        agent = ParkingAgent(lot)
        result = agent.allocate(Vehicle("V1", "car"))
        self.assertTrue(result.success)
        self.assertEqual(result.slot_id, "F1")

    def test_tie_break_by_slot_id(self):
        # Both slots are 2 moves from the entry; lowest slot ID wins.
        lot = small_lot(
            [
                ParkingSlot("B1", "car", (4, 2)),
                ParkingSlot("A1", "car", (2, 0)),
            ],
            entry=(4, 0),
        )
        agent = ParkingAgent(lot)
        result = agent.allocate(Vehicle("V1", "car"))
        self.assertEqual(result.slot_id, "A1")

    def test_duplicate_vehicle_rejected(self):
        agent = ParkingAgent()
        agent.allocate(Vehicle("V101", "car"))
        with self.assertRaises(DuplicateVehicleError):
            agent.allocate(Vehicle("V101", "car"))

    def test_invalid_vehicles_rejected(self):
        with self.assertRaises(ValidationError):
            Vehicle("", "car")
        with self.assertRaises(ValidationError):
            Vehicle("   ", "car")
        with self.assertRaises(ValidationError):
            Vehicle("V1", "truck")
        with self.assertRaises(ValidationError):
            Vehicle("V1", "car", priority=0)
        with self.assertRaises(ValidationError):
            Vehicle("V1", "car", priority=6)
        with self.assertRaises(ValidationError):
            Vehicle("V1", "car", priority="high")
        with self.assertRaises(ValidationError):
            Vehicle("V1", "car", priority=True)

    def test_batch_serves_emergency_and_priority_first(self):
        # One car slot and one emergency-fallback situation: the emergency
        # vehicle must be processed before the low-priority car.
        lot = small_lot([ParkingSlot("C1", "car", (4, 2))], entry=(4, 0))
        agent = ParkingAgent(lot)
        results = agent.process_requests([
            Vehicle("CAR1", "car", priority=5),
            Vehicle("AMB1", "emergency", priority=1),
        ])
        self.assertEqual(results[0].vehicle_id, "AMB1")
        self.assertTrue(results[0].success)
        self.assertFalse(results[1].success)

    def test_metrics_and_history_recorded(self):
        agent = ParkingAgent()
        agent.allocate(Vehicle("V101", "car"), algorithm="astar")
        agent.allocate(Vehicle("V102", "car"), algorithm="bfs")
        metrics = agent.metrics()
        self.assertEqual(metrics.attempts, 2)
        self.assertEqual(metrics.successes, 2)
        self.assertEqual(metrics.failures, 0)
        self.assertEqual(metrics.success_rate, 1.0)
        self.assertGreater(metrics.average_route_distance, 0)
        self.assertEqual(metrics.astar_runs, 1)
        self.assertEqual(metrics.bfs_runs, 1)
        self.assertGreater(metrics.astar_nodes_expanded, 0)
        self.assertGreater(metrics.bfs_nodes_expanded, 0)
        history = agent.history()
        self.assertEqual(len(history), 2)
        self.assertTrue(all(entry.success for entry in history))


if __name__ == "__main__":
    unittest.main()
