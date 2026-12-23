# ParkMind AI — 3-Minute Demo & Viva Cheat Sheet

Only the report's algorithms are used: **greedy utility allocation** picks the
slot, **BFS** and **A\*** find the route. Nothing else.

## The separate pages (localhost)
- Dashboard: http://localhost:8000/ — animated lot, arrivals/departures
- Vehicles: http://localhost:8000/vehicles.html — vehicle number per slot
- Paths: http://localhost:8000/paths.html — BFS vs A* multiple paths
- Admin: http://localhost:8000/admin.html — add/remove/reserve/disable slots
- Cameras: http://localhost:8000/cameras.html — ANPR scanner, CCTV, sensors

## If localhost does not open (fallbacks, in order)
1. Keep the black terminal window open, then open the address printed in
   that window (usually http://localhost:8000; if an older ParkMind window
   was still open, the new copy automatically uses 8001/8002... and opens
   that address — don't use the old tab). If an old page shows or buttons
   do nothing, press Ctrl+F5 (force refresh) and make sure you unzipped
   the newest zip, not the old folder.
2. **No Python at all:** in the `parkmind-ai` folder, just double-click
   **`index.html`**. The five pages, buttons and animations run straight
   from the files — no server and no Python needed — and the top links
   move between Dashboard, Vehicles, Paths, Admin and Cameras. (If a
   change made on one page does not show on another in your browser, use
   the localhost version above, which always shares live state.)
3. In the `parkmind-ai` folder, run `py run_localhost.py` in Command Prompt.
4. Desktop version: `py main.py` (or `python main.py`).
5. No GUI at all: `py demo.py` prints the full allocation story in text.

## Demo script (say this while clicking)
1. **Start state:** "The lot starts in the report's sample state — 20 slots,
   12 cars parked, 8 free. Slot types: motorcycle, car, SUV, emergency, accessible."
2. **Car arrives:** add a car. "The agent filters out occupied, reserved,
   disabled, incompatible and unreachable slots, scores the rest with
   U(s) = 100 − 2·d(s) − P(s), and greedily assigns the highest utility."
   A normal car gets **C02, U = 88, distance 6** — while a naive first-fit
   baseline would pick A03 (U = 76, distance 12). Half the driving distance.
3. **Paths page:** show BFS (blue) + A* (green) to the same slot, then
   **Animate search**. "Both find the same optimal route length; A* expands
   far fewer nodes because its Manhattan heuristic guides it to the goal."
4. **Top 3 slots:** "These are the three best slots by greedy utility, with routes."
5. **Vehicles page:** "Live registry — which vehicle number is on which slot,
   searchable, exportable to CSV."
6. **Admin page (PIN 1234):** add/remove/reserve/disable slots; the lot grows
   new rows (E01–E05…) when full. **Cameras page:** ANPR scanner, CCTV feeds,
   slot sensors, security log.
7. **Car leaves:** select a parked car, release it, watch it exit and the
   slot turn free.

## Verified numbers (re-run 2026-12-12, demo.py + full test suite)
- **56 unit tests pass** (`python -m unittest discover -s tests`).
- Car V101 → C02: U=88, route 6 moves. BFS expands 18 nodes, A* only 8.
- Emergency E201 → C05 (emergency slot preferred; car/SUV only as a
  10-point-penalty fallback): route 12, BFS 41 nodes vs A* 14.
- Motorcycle M301 → A01: U=84, route 8, BFS 25 vs A* 9.
- Accessible-authorized car V102 → B03: U=80, route 10, BFS 34 vs A* 12.
- Demo run: 4/4 allocations succeeded, utilization 75%, average route 9.0 moves.
- BFS and A* path lengths are equal for every slot (tested) — both optimal
  on this unit-cost grid; A* just searches less.

## Likely viva questions, one-line answers
- **What type of agent?** Utility-based agent with a model-based state of the lot.
- **Why greedy utility?** Each request is optimized immediately by score;
  simple, explainable, and beats first-fit (C02/U=88 vs A03/U=76). It does not
  guarantee the best outcome across future arrivals — that's a stated limitation.
- **Why is A* optimal here?** Manhattan distance never overestimates on a
  4-direction unit-cost grid (admissible heuristic), so f(n)=g(n)+h(n) is safe.
- **Why keep BFS then?** Baseline/comparison: same optimal length, more nodes
  expanded — it proves A*'s efficiency gain.
- **Accessible/reserved slots?** Never allocated without the matching
  authorization flag; emergency vehicles prefer emergency slots, fallback is penalized.
- **Two cars, one last slot?** Check-and-claim is atomic under a lock; tested.
- **Limitations / next steps?** In-memory state (next: SQLite), simulated
  sensors/cameras (later: IoT), single operator (later: logins/roles),
  reservations are a state only (later: workflow + expiry).
