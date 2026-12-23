"""Multiple-paths feature: report algorithms only (BFS + A*)."""

import unittest

from parkmind.agent import ParkingAgent
from parkmind.models import Vehicle
from parkmind.pathfinding import (
    ALGORITHMS,
    OPTIMAL_ALGORITHMS,
    find_all_paths,
    normalize_algorithm,
)


class MultiplePathsTests(unittest.TestCase):
    def setUp(self):
        self.agent = ParkingAgent()
        self.agent.reset(sample_state=True)

    def test_only_report_algorithms_find_a_path_to_a_slot(self):
        results = self.agent.compare_algorithms("A05")
        self.assertEqual(set(results), set(ALGORITHMS))
        for algo, result in results.items():
            self.assertTrue(result.found, algo)
            self.assertEqual(result.path[0], self.agent.lot.entry)
            self.assertEqual(result.path[-1],
                             self.agent.lot.slots["A05"].position)
            self.assertEqual(len(result.visited), result.nodes_expanded)

    def test_optimal_algorithms_agree_on_shortest_length(self):
        results = self.agent.compare_algorithms("B05")
        optimal_lengths = {results[a].length for a in OPTIMAL_ALGORITHMS}
        self.assertEqual(len(optimal_lengths), 1)
        optimal_lengths.pop()
        self.assertEqual(results["bfs"].length, results["astar"].length)

    def test_astar_expands_fewer_nodes_than_bfs(self):
        results = self.agent.compare_algorithms("A05")
        self.assertLess(results["astar"].nodes_expanded,
                        results["bfs"].nodes_expanded)

    def test_find_all_paths_on_open_grid(self):
        results = find_all_paths(5, 5, (4, 0), (0, 4), obstacles={(2, 2)})
        self.assertEqual(set(results), set(ALGORITHMS))
        self.assertTrue(all(r.found for r in results.values()))

    def test_candidate_paths_are_top_slots_by_utility(self):
        candidates = self.agent.candidate_paths(Vehicle("V1", "car"),
                                                "astar", limit=3)
        self.assertEqual(len(candidates), 3)
        utilities = [c.utility for c in candidates]
        self.assertEqual(utilities, sorted(utilities, reverse=True))
        for candidate in candidates:
            self.assertTrue(candidate.path)
            self.assertEqual(
                candidate.path[-1],
                self.agent.lot.slots[candidate.slot_id].position)
        # Nothing was allocated by asking for candidate paths.
        self.assertEqual(
            self.agent.lot.counts_by_status()["assigned"], 0)

    def test_allocate_with_each_algorithm(self):
        self.agent.reset(sample_state=False)
        for algo in ALGORITHMS:
            result = self.agent.allocate(Vehicle(f"V-{algo}", "car"), algo)
            self.assertTrue(result.success, algo)
            self.assertEqual(result.algorithm, algo)

    def test_algorithm_aliases(self):
        self.assertEqual(normalize_algorithm("A*"), "astar")
        self.assertEqual(normalize_algorithm("Breadth-First"), "bfs")
        # Algorithms that are not in the report are rejected.
        from parkmind.models import ValidationError
        for name in ("unknown-algorithm", "best-first-search"):
            with self.assertRaises(ValidationError):
                normalize_algorithm(name)


if __name__ == "__main__":
    unittest.main()
