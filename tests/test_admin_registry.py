"""Admin slot management + vehicle registry tests."""

import unittest

from parkmind.agent import ParkingAgent
from parkmind.models import SlotStatus, ValidationError, Vehicle


class AdminSlotTests(unittest.TestCase):
    def setUp(self):
        self.agent = ParkingAgent()
        self.agent.reset(sample_state=True)

    def test_registry_shows_vehicle_on_each_slot(self):
        registry = {row["slot_id"]: row for row in self.agent.slot_registry()}
        self.assertEqual(len(registry), 20)
        self.assertEqual(registry["B01"]["vehicle_id"], "SAMPLE-B01")
        self.assertEqual(registry["B01"]["status"], "occupied")
        self.assertIsNone(registry["A03"]["vehicle_id"])
        result = self.agent.allocate(Vehicle("LEA-859", "car"))
        registry = {row["slot_id"]: row for row in self.agent.slot_registry()}
        self.assertEqual(registry[result.slot_id]["vehicle_id"], "LEA-859")

    def test_add_slot_grows_lot_with_new_bay_row(self):
        self.assertEqual(self.agent.next_slot_id(), "E01")
        slot = self.agent.add_slot("E01", "car")
        self.assertEqual(len(self.agent.lot.slots), 21)
        self.assertEqual(slot.position, (8, 1))
        self.assertEqual(self.agent.lot.entry, (9, 0))
        # The new slot is reachable and allocatable once it is the best fit.
        self.agent.clear_all_vehicles()
        for other in list(self.agent.lot.slots.values()):
            if other.slot_id != "E01" and other.slot_type.value == "car":
                self.agent.set_slot_status(other.slot_id, SlotStatus.DISABLED)
        result = self.agent.allocate(Vehicle("NEW-1", "car"))
        self.assertTrue(result.success)
        self.assertEqual(result.slot_id, "E01")

    def test_add_duplicate_or_occupied_slot_rejected(self):
        with self.assertRaises(ValidationError):
            self.agent.add_slot("A01", "car")
        with self.assertRaises(ValidationError):
            self.agent.add_slot("E01", "car", SlotStatus.OCCUPIED)

    def test_remove_free_slot_and_reuse_its_bay(self):
        removed = self.agent.remove_slot("A03")
        self.assertEqual(len(self.agent.lot.slots), 19)
        slot = self.agent.add_slot("Z99", "suv")
        self.assertEqual(slot.position, removed.position)

    def test_remove_occupied_needs_force(self):
        with self.assertRaises(ValidationError):
            self.agent.remove_slot("B01")  # SAMPLE-B01 parked there
        removed = self.agent.remove_slot("B01", force=True)
        self.assertEqual(removed.assigned_vehicle_id, "SAMPLE-B01")
        self.assertNotIn("B01", self.agent.lot.slots)

    def test_clear_all_vehicles(self):
        cleared = self.agent.clear_all_vehicles()
        self.assertEqual(cleared, 12)
        counts = self.agent.lot.counts_by_status()
        self.assertEqual(counts["occupied"], 0)
        self.assertEqual(counts["available"], 20)


if __name__ == "__main__":
    unittest.main()
