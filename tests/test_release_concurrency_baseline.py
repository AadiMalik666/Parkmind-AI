import threading
import unittest

from parkmind import (
    DuplicateVehicleError,
    InvalidReleaseError,
    ParkingAgent,
    ParkingLot,
    ParkingSlot,
    SlotStatus,
    UnknownSlotError,
    UnknownVehicleError,
    Vehicle,
)


class ReleaseTests(unittest.TestCase):
    def test_release_assigned_slot_then_reallocate(self):
        agent = ParkingAgent()
        first = agent.allocate(Vehicle("V101", "car"))
        released = agent.release_by_vehicle("V101")
        self.assertEqual(released.slot_id, first.slot_id)
        self.assertEqual(released.previous_status, SlotStatus.ASSIGNED)
        slot = agent.lot.get_slot(first.slot_id)
        self.assertEqual(slot.status, SlotStatus.AVAILABLE)
        self.assertIsNone(slot.assigned_vehicle_id)
        # The same vehicle may request again after releasing.
        again = agent.allocate(Vehicle("V101", "car"))
        self.assertTrue(again.success)

    def test_release_occupied_sample_slot_by_slot_id(self):
        agent = ParkingAgent()  # sample state has occupied slots
        occupied = [
            s for s in agent.lot.sorted_slots()
            if s.status == SlotStatus.OCCUPIED
        ]
        self.assertTrue(occupied)
        result = agent.release_slot(occupied[0].slot_id)
        self.assertEqual(result.previous_status, SlotStatus.OCCUPIED)
        self.assertEqual(
            agent.lot.get_slot(occupied[0].slot_id).status,
            SlotStatus.AVAILABLE,
        )

    def test_mark_occupied_then_release(self):
        agent = ParkingAgent()
        allocated = agent.allocate(Vehicle("V101", "car"))
        slot = agent.mark_occupied("V101")
        self.assertEqual(slot.status, SlotStatus.OCCUPIED)
        released = agent.release_by_vehicle("V101")
        self.assertEqual(released.slot_id, allocated.slot_id)
        self.assertEqual(released.previous_status, SlotStatus.OCCUPIED)

    def test_double_release_errors_cleanly(self):
        agent = ParkingAgent()
        allocated = agent.allocate(Vehicle("V101", "car"))
        agent.release_slot(allocated.slot_id)
        with self.assertRaises(InvalidReleaseError):
            agent.release_slot(allocated.slot_id)
        with self.assertRaises(UnknownVehicleError):
            agent.release_by_vehicle("V101")

    def test_release_unknown_vehicle_and_slot(self):
        agent = ParkingAgent()
        with self.assertRaises(UnknownVehicleError):
            agent.release_by_vehicle("NOPE")
        with self.assertRaises(UnknownSlotError):
            agent.release_slot("Z99")

    def test_release_available_slot_is_an_error(self):
        agent = ParkingAgent()
        available = [
            s for s in agent.lot.sorted_slots()
            if s.status == SlotStatus.AVAILABLE
        ][0]
        with self.assertRaises(InvalidReleaseError):
            agent.release_slot(available.slot_id)


class ConcurrencyTests(unittest.TestCase):
    def test_concurrent_requests_for_last_slot_never_double_allocate(self):
        lot = ParkingLot(
            rows=3, cols=5, entry=(2, 0),
            slots=[ParkingSlot("C1", "car", (2, 2))],
        )
        agent = ParkingAgent(lot)
        thread_count = 24
        barrier = threading.Barrier(thread_count)
        results = []
        errors = []

        def request(index):
            barrier.wait(timeout=10)
            try:
                results.append(
                    agent.allocate(Vehicle(f"V{index:03d}", "car"))
                )
            except Exception as exc:  # pragma: no cover - failure path
                errors.append(exc)

        threads = [
            threading.Thread(target=request, args=(i,))
            for i in range(thread_count)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(errors, [])
        successes = [r for r in results if r.success]
        failures = [r for r in results if not r.success]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(failures), thread_count - 1)
        slot = agent.lot.get_slot("C1")
        self.assertEqual(slot.status, SlotStatus.ASSIGNED)
        self.assertEqual(slot.assigned_vehicle_id, successes[0].vehicle_id)

    def test_concurrent_duplicate_vehicle_only_allocates_once(self):
        agent = ParkingAgent()
        thread_count = 12
        barrier = threading.Barrier(thread_count)
        successes = []
        duplicates = []

        def request():
            barrier.wait(timeout=10)
            try:
                successes.append(agent.allocate(Vehicle("V101", "car")))
            except DuplicateVehicleError:
                duplicates.append(True)

        threads = [threading.Thread(target=request) for _ in range(thread_count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(len(successes), 1)
        self.assertEqual(len(duplicates), thread_count - 1)
        held = [
            s for s in agent.lot.sorted_slots()
            if s.assigned_vehicle_id == "V101"
        ]
        self.assertEqual(len(held), 1)


class BaselineTests(unittest.TestCase):
    def test_baseline_comparison_on_sample_lot(self):
        agent = ParkingAgent()
        before = {
            s.slot_id: (s.status, s.assigned_vehicle_id)
            for s in agent.lot.sorted_slots()
        }
        comparison = agent.compare_with_baseline(Vehicle("V101", "car"))
        # First compatible in ID order is A03; utility agent picks closer C02.
        self.assertEqual(comparison.baseline_slot_id, "A03")
        self.assertEqual(comparison.agent_slot_id, "C02")
        self.assertGreaterEqual(
            comparison.agent_utility, comparison.baseline_utility
        )
        self.assertLessEqual(
            comparison.agent_distance, comparison.baseline_distance
        )
        # Comparison must not allocate anything.
        after = {
            s.slot_id: (s.status, s.assigned_vehicle_id)
            for s in agent.lot.sorted_slots()
        }
        self.assertEqual(before, after)

    def test_baseline_when_no_slot_qualifies(self):
        lot = ParkingLot(
            rows=3, cols=5, entry=(2, 0),
            slots=[ParkingSlot("S1", "suv", (2, 2))],
        )
        agent = ParkingAgent(lot)
        comparison = agent.compare_with_baseline(Vehicle("V1", "car"))
        self.assertIsNone(comparison.agent_slot_id)
        self.assertIsNone(comparison.baseline_slot_id)
        self.assertIsNone(agent.first_compatible_candidate(Vehicle("V1", "car")))


if __name__ == "__main__":
    unittest.main()
