"""Headless tests for the animated GUI's pure helper functions.

These import the GUI module (which needs Tkinter installed, as on a normal
Windows Python) but never open a window.
"""

import math
import unittest

from parkmind.gui import (
    CANVAS_H,
    CANVAS_W,
    MovingVehicle,
    angle_lerp,
    cell_center,
    color_for,
    rotate,
)
from parkmind.models import VehicleType


class GuiHelperTests(unittest.TestCase):
    def test_cell_centers_stay_inside_canvas(self):
        for row in range(8):
            for col in range(10):
                x, y = cell_center(row, col)
                self.assertTrue(0 < x < CANVAS_W)
                self.assertTrue(0 < y < CANVAS_H)

    def test_color_is_stable_per_vehicle(self):
        self.assertEqual(color_for("V101"), color_for("V101"))
        self.assertTrue(color_for("LEA-123").startswith("#"))

    def test_angle_lerp_turns_the_short_way(self):
        # From 170 degrees to -170 the short way is +20 (through 180).
        self.assertEqual(angle_lerp(170, -170, 5), 175)
        self.assertEqual(angle_lerp(0, 90, 10), 10)
        self.assertEqual(angle_lerp(0, 5, 10), 5)  # snaps when close

    def test_rotate_quarter_turn(self):
        flat = rotate([(10, 0)], 100, 100, 90)
        self.assertAlmostEqual(flat[0], 100)
        self.assertAlmostEqual(flat[1], 110)

    def test_moving_vehicle_starts_at_first_waypoint(self):
        car = MovingVehicle(
            vehicle_id="V101", vehicle_type=VehicleType.CAR,
            color="#2563eb", slot_id="B03", direction="in",
            waypoints=[(10.0, 20.0), (30.0, 20.0)])
        self.assertEqual((car.x, car.y), (10.0, 20.0))
        self.assertEqual(car.target_index, 1)
        self.assertTrue(math.isfinite(car.angle))


if __name__ == "__main__":
    unittest.main()
