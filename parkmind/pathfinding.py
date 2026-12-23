"""The report's routing algorithms: BFS and A* on a 4-direction grid.

ParkMind's report (Section 7) uses exactly three AI algorithms:
greedy utility allocation chooses *which* slot (see
:mod:`parkmind.agent`), and Breadth-First Search plus A* find *how to
reach it*.  No other routing algorithm is used.

Both return the path, its length in moves, how many nodes were
expanded, and the exploration order (for the GUI search animation).
On the same unweighted grid they must return paths of equal length;
A* normally expands fewer nodes because the Manhattan heuristic
guides it toward the goal.  The GUI draws both paths together so the
user can compare them.
"""

from __future__ import annotations

import heapq
import itertools
from collections import deque
from dataclasses import dataclass
from typing import Iterable, Optional, Tuple

from .models import Position, ValidationError

# Fixed neighbour order keeps results deterministic and reproducible.
_NEIGHBOURS = ((-1, 0), (1, 0), (0, -1), (0, 1))  # up, down, left, right


@dataclass(frozen=True)
class PathResult:
    found: bool
    path: Tuple[Position, ...]  # start..goal inclusive; empty if not found
    nodes_expanded: int
    algorithm: str
    visited: Tuple[Position, ...] = ()  # exploration order (for animation)

    @property
    def length(self) -> Optional[int]:
        """Path length in moves, or None when no path exists."""
        if not self.found:
            return None
        return len(self.path) - 1


ALGORITHMS = ("bfs", "astar")  # only the report's routing algorithms
ALGORITHM_LABELS = {
    "bfs": "BFS",
    "astar": "A*",
}
# Algorithms that guarantee a shortest path on this unweighted grid.
OPTIMAL_ALGORITHMS = frozenset({"bfs", "astar"})


def normalize_algorithm(value: str) -> str:
    """Return the canonical algorithm name for common spellings."""
    text = str(value).strip().lower().replace(" ", "_").replace("-", "_")
    aliases = {
        "bfs": "bfs", "breadth_first": "bfs", "breadthfirst": "bfs",
        "breadth_first_search": "bfs",
        "astar": "astar", "a*": "astar", "a_star": "astar",
    }
    if text in aliases:
        return aliases[text]
    raise ValidationError(
        f"Algorithm {value!r} is not in the report. "
        "Choose 'bfs' or 'astar' (A*)."
    )


def _validate_grid(rows: int, cols: int, start: Position, goal: Position) -> None:
    if rows <= 0 or cols <= 0:
        raise ValidationError("Grid rows and columns must be positive.")
    for name, pos in (("Start", start), ("Goal", goal)):
        if not (0 <= pos[0] < rows and 0 <= pos[1] < cols):
            raise ValidationError(
                f"{name} position {pos} is outside the {rows}x{cols} grid."
            )


def _neighbours(pos: Position, rows: int, cols: int, blocked: set) -> Iterable[Position]:
    row, col = pos
    for d_row, d_col in _NEIGHBOURS:
        nxt = (row + d_row, col + d_col)
        if 0 <= nxt[0] < rows and 0 <= nxt[1] < cols and nxt not in blocked:
            yield nxt


def _reconstruct(parent: dict, goal: Position) -> Tuple[Position, ...]:
    path = [goal]
    while path[-1] in parent:
        path.append(parent[path[-1]])
    path.reverse()
    return tuple(path)


def bfs(
    rows: int,
    cols: int,
    start: Position,
    goal: Position,
    obstacles: Iterable[Position] = (),
) -> PathResult:
    """Shortest path on an unweighted grid, exploring level by level."""
    _validate_grid(rows, cols, start, goal)
    blocked = set(obstacles)
    blocked.discard(start)
    if goal in blocked:
        return PathResult(False, (), 0, "bfs")
    if start == goal:
        return PathResult(True, (start,), 1, "bfs")

    queue = deque([start])
    visited = {start}
    parent: dict = {}
    expanded = 0
    explored = []
    while queue:
        current = queue.popleft()
        expanded += 1
        explored.append(current)
        if current == goal:
            return PathResult(True, _reconstruct(parent, goal), expanded,
                              "bfs", tuple(explored))
        for nxt in _neighbours(current, rows, cols, blocked):
            if nxt not in visited:
                visited.add(nxt)
                parent[nxt] = current
                queue.append(nxt)
    return PathResult(False, (), expanded, "bfs", tuple(explored))


def _manhattan(a: Position, b: Position) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def astar(
    rows: int,
    cols: int,
    start: Position,
    goal: Position,
    obstacles: Iterable[Position] = (),
) -> PathResult:
    """A* search with f(n) = g(n) + h(n), h = Manhattan distance.

    On a 4-direction grid with unit move cost the Manhattan heuristic never
    overestimates, so the returned path is optimal.
    """
    _validate_grid(rows, cols, start, goal)
    blocked = set(obstacles)
    blocked.discard(start)
    if goal in blocked:
        return PathResult(False, (), 0, "astar")
    if start == goal:
        return PathResult(True, (start,), 1, "astar")

    counter = itertools.count()
    start_h = _manhattan(start, goal)
    # Heap entries: (f, h, insertion order, position).  Preferring smaller h
    # on f-ties expands fewer nodes and keeps results deterministic.
    open_heap = [(start_h, start_h, next(counter), start)]
    g_score = {start: 0}
    parent: dict = {}
    closed = set()
    expanded = 0
    explored = []

    while open_heap:
        _f, _h, _order, current = heapq.heappop(open_heap)
        if current in closed:
            continue
        closed.add(current)
        expanded += 1
        explored.append(current)
        if current == goal:
            return PathResult(True, _reconstruct(parent, goal), expanded,
                              "astar", tuple(explored))
        for nxt in _neighbours(current, rows, cols, blocked):
            tentative_g = g_score[current] + 1
            if tentative_g < g_score.get(nxt, float("inf")):
                g_score[nxt] = tentative_g
                parent[nxt] = current
                h = _manhattan(nxt, goal)
                heapq.heappush(
                    open_heap, (tentative_g + h, h, next(counter), nxt)
                )
    return PathResult(False, (), expanded, "astar", tuple(explored))


_DISPATCH = {
    "bfs": bfs,
    "astar": astar,
}


def find_path(
    rows: int,
    cols: int,
    start: Position,
    goal: Position,
    obstacles: Iterable[Position] = (),
    algorithm: str = "astar",
) -> PathResult:
    algo = normalize_algorithm(algorithm)
    return _DISPATCH[algo](rows, cols, start, goal, obstacles)


def find_all_paths(
    rows: int,
    cols: int,
    start: Position,
    goal: Position,
    obstacles: Iterable[Position] = (),
    algorithms: Iterable[str] = ALGORITHMS,
) -> dict:
    """Run BFS and A* on the same route, for side-by-side display."""
    blocked = tuple(obstacles)
    return {
        normalize_algorithm(algo): find_path(
            rows, cols, start, goal, blocked, algo)
        for algo in algorithms
    }
