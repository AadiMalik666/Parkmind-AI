import unittest

from parkmind import ParkingAgent, astar, bfs, create_default_lot, find_path
from parkmind.models import ValidationError


class PathfindingTests(unittest.TestCase):
    def assert_valid_path(self, result, start, goal, obstacles):
        self.assertTrue(result.found)
        self.assertEqual(result.path[0], start)
        self.assertEqual(result.path[-1], goal)
        self.assertEqual(result.length, len(result.path) - 1)
        for cell in result.path:
            self.assertNotIn(cell, obstacles)
        for a, b in zip(result.path, result.path[1:]):
            self.assertEqual(abs(a[0] - b[0]) + abs(a[1] - b[1]), 1)

    def test_bfs_and_astar_equal_length_on_open_grid(self):
        for algo in ("bfs", "astar"):
            result = find_path(6, 6, (5, 0), (0, 5), algorithm=algo)
            self.assert_valid_path(result, (5, 0), (0, 5), set())
            self.assertEqual(result.length, 10)

    def test_obstacle_avoidance(self):
        obstacles = {(1, 1), (1, 2), (1, 3), (2, 3), (3, 3)}
        results = {
            algo: find_path(5, 5, (0, 0), (4, 4), obstacles, algo)
            for algo in ("bfs", "astar")
        }
        for result in results.values():
            self.assert_valid_path(result, (0, 0), (4, 4), obstacles)
        self.assertEqual(results["bfs"].length, results["astar"].length)

    def test_unreachable_goal(self):
        obstacles = {(0, 1), (1, 0)}  # goal (0, 0) is walled off
        for algo in ("bfs", "astar"):
            result = find_path(3, 3, (2, 2), (0, 0), obstacles, algo)
            self.assertFalse(result.found)
            self.assertEqual(result.path, ())
            self.assertIsNone(result.length)

    def test_goal_on_obstacle_is_unreachable(self):
        for func in (bfs, astar):
            result = func(3, 3, (2, 0), (0, 0), obstacles={(0, 0)})
            self.assertFalse(result.found)

    def test_start_equals_goal(self):
        for algo in ("bfs", "astar"):
            result = find_path(3, 3, (1, 1), (1, 1), algorithm=algo)
            self.assertTrue(result.found)
            self.assertEqual(result.path, ((1, 1),))
            self.assertEqual(result.length, 0)

    def test_invalid_algorithm_rejected(self):
        with self.assertRaises(ValidationError):
            find_path(3, 3, (0, 0), (2, 2), algorithm="unknown-algo")

    def test_astar_expands_no_more_nodes_than_bfs_on_open_grid(self):
        bfs_result = bfs(10, 10, (9, 0), (0, 9))
        astar_result = astar(10, 10, (9, 0), (0, 9))
        self.assertEqual(bfs_result.length, astar_result.length)
        self.assertLessEqual(astar_result.nodes_expanded, bfs_result.nodes_expanded)

    def test_equal_lengths_to_every_default_slot(self):
        agent = ParkingAgent(create_default_lot(sample_state=True))
        for slot in agent.lot.sorted_slots():
            routes = agent.compare_algorithms(slot.slot_id)
            self.assertTrue(routes["bfs"].found, slot.slot_id)
            self.assertTrue(routes["astar"].found, slot.slot_id)
            self.assertEqual(
                routes["bfs"].length, routes["astar"].length, slot.slot_id
            )


if __name__ == "__main__":
    unittest.main()
