"""Headless smoke demo of the ParkMind core (no GUI window).

    python demo.py
"""

from parkmind import ParkingAgent, Vehicle


def main() -> None:
    agent = ParkingAgent()  # report sample state: 12 occupied, 8 available
    print("ParkMind AI headless demo")
    print("Initial counts:", agent.lot.counts_by_status())

    requests = [
        Vehicle("V101", "car", priority=3),
        Vehicle("E201", "emergency", priority=1),
        Vehicle("M301", "motorcycle", priority=3),
        Vehicle("V102", "car", priority=2, accessible_authorized=True),
    ]
    for vehicle in requests:
        comparison = agent.compare_with_baseline(vehicle, algorithm="astar")
        print("\nBaseline:", comparison.explanation)
        result = agent.allocate(vehicle, algorithm="astar")
        print("Allocate:", result.explanation)
        if result.slot_id:
            routes = agent.compare_algorithms(result.slot_id)
            print(
                f"  BFS length {routes['bfs'].length} "
                f"({routes['bfs'].nodes_expanded} nodes) | "
                f"A* length {routes['astar'].length} "
                f"({routes['astar'].nodes_expanded} nodes)"
            )

    print("\nRelease:", agent.release_by_vehicle("V101").explanation)
    metrics = agent.metrics()
    print(
        f"\nMetrics: {metrics.successes}/{metrics.attempts} allocations "
        f"succeeded, utilization {metrics.utilization:.0%}, "
        f"average route {metrics.average_route_distance:.1f} moves."
    )
    print("Final counts:", agent.lot.counts_by_status())


if __name__ == "__main__":
    main()
