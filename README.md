# ParkMind AI — Intelligent Smart Parking Management Agent

ParkMind AI is a Python desktop simulation of a utility-based intelligent
agent that allocates parking slots. Instead of assigning the first free
space, the agent perceives the parking environment, filters out unsuitable
slots, scores the remaining ones, assigns the best slot, computes a route
to it, and explains its decision.

This is the first-stage AI Lab prototype from the project design: a
simulated parking lot (20 slots by default, expandable by the admin) with an animated Tkinter dashboard, vehicle registry, admin panel, ANPR plate scanner and CCTV/sensor views. Sensors, cameras,
payments, and real-world deployment are later stages and are **not**
included here.

- **Language:** Python 3.10 or newer
- **Dependencies:** none — standard library only (Tkinter for the GUI)
- **Platforms:** Windows, macOS, Linux

## Run on localhost in your laptop browser (easiest)

1. Unzip the project and open the `parkmind-ai` folder.
2. Double-click **`RUN_ON_LOCALHOST.bat`**.
3. Your browser opens **http://localhost:8000** (the Dashboard page).
   Everything has its own separate page, linked in the top navigation
   and sharing the same live state:
   - **Dashboard** (`index.html`) — animated lot, car arrival/departure,
     auto traffic, KPIs, ANPR scanner, live activity.
   - **Vehicles** (`vehicles.html`) — registry: vehicle number on every
     slot, search, CSV export.
   - **Paths** (`paths.html`) — BFS vs A* multiple paths, comparison
     table, search animation, top 3 slots by greedy utility.
   - **Admin** (`admin.html`) — full access: add/remove/reserve/disable
     slots, clear/reset the lot.
   - **Cameras** (`cameras.html`) — ANPR scanner, 4 CCTV feeds, slot
     sensors, scanner/security log.
4. Keep the black terminal window open while using it; press **Ctrl+C**
   there to stop the localhost server.

No installs needed (Python standard library server + the five HTML pages).
If double-clicking does not work, open Command Prompt in the folder and
run `py run_localhost.py`, then open http://localhost:8000 yourself.
**No Python on the machine at all?** Just double-click **`index.html`** in
the folder — the five pages, buttons and animations run straight from the
files with no server, and the top links move between pages. (Cross-page
live-state sharing is guaranteed on localhost; from files it depends on
the browser.)
If port 8000 is already in use (for example an older ParkMind terminal
is still open, which would keep serving the old page), the server
automatically uses the next free port (8001, 8002, ...) and opens that
address instead — use the address printed in the terminal window.

## How to run the desktop version on Windows

1. Unzip `parkmind-ai-simulation.zip`.
2. Open the unzipped `parkmind-ai` folder.
3. Click in the folder's address bar in File Explorer, type `cmd`, and
   press Enter (this opens Command Prompt in that folder). Or open
   Command Prompt / PowerShell yourself and `cd` into the folder.
4. Start the dashboard:

   ```bat
   python main.py
   ```

   If `python` is not recognised, try the Python launcher instead:

   ```bat
   py main.py
   ```

   If neither works, install Python from
   [python.org](https://www.python.org/downloads/) and tick
   **"Add python.exe to PATH"** during setup. The standard Windows
   installer includes Tkinter, which the dashboard needs.

## How to run the tests

From inside the `parkmind-ai` folder:

```bat
python -m unittest discover -s tests -v
```

All tests run headlessly (no GUI window opens). They cover the acceptance
criteria: highest-utility allocation with an explanation, clean failure
when no slot qualifies, occupied/disabled/unauthorized-reserved slots
never being allocated, accessible-slot authorization, the emergency
fallback penalty, duplicate/invalid vehicle rejection, BFS/A* path-length
equality and obstacle avoidance, release and double-release, concurrent
requests for the last slot, and the baseline comparison.

There is also a headless demo of the core logic (useful if Tkinter is
unavailable):

```bat
python demo.py
```

## Using the software

The window opens on the report's sample state: **12 cars parked,
8 slots free**, shown as a top-down parking lot with marked bays, driving
aisles, direction arrows and an entry/exit gate with a barrier arm.

- **🚗 Car Arrives** — enter a vehicle ID/plate, type (motorcycle / car /
  suv / emergency), priority and authorizations, choose A* or BFS, and
  press the green button. The agent picks the best slot and the car
  *drives in through the gate*, follows its dotted route down the aisles,
  turns into the bay and parks (the slot turns from blue *assigned* to
  red *occupied* by itself).
- **🎲 Random car arrives** — a random vehicle with a generated plate
  drives in and parks.
- **🚙 Car Leaves** — click any parked car/slot to select it, then press
  the orange button: the car reverses out of its bay, drives back to the
  gate and exits, freeing the slot. **Random parked car leaves** does the
  same for a random car.
- **▶ Start Auto Traffic** — the lot runs itself: cars keep arriving and
  leaving on their own (arrivals slow down as the lot fills). Use the
  **Car speed** slider to speed up or slow down the driving.
- **Slot colours** — green = free (with a big "P"), red = occupied,
  blue = a car is driving into it, amber = reserved, grey = disabled.
  Every bay is labelled with its slot ID and type (A01 · MOTO, B04 · SUV,
  A05 · ACCESS, C05 · EMERG …) and parked cars show their plate.
- **KPI cards + analytics** — free slots, cars parked, cars driving in,
  reserved, utilization and successful allocations update live, along
  with BFS vs A* nodes expanded.
- **Live activity log** — every arrival, parking, departure and agent
  decision (with utility score and route length) is logged with a time.
- **Vehicles tab (vehicle registry)** — a live table of **every slot and
  the vehicle number parked in it** (slot, vehicle no., type, status,
  parked-since time), with plate/slot search, click-to-highlight, and
  **Export registry to CSV** for an admin report.
- **Admin tab (full access, demo PIN 1234)** — admin controls every slot:
  **Add slot** (choose ID + type; if the lot is full it grows a new bay
  row E01-E05, F01-F05, …), **Remove selected slot**, **Force-remove**
  (evict a parked car), Reserve / Disable / Make free, clear all parked
  cars, or fill the lot with random cars. Lock/unlock with the PIN.
- **Cameras tab** — an **ANPR plate scanner** at the gate reads every
  entering/leaving plate (with confidence %, slot and barrier state),
  four live **CCTV feeds** (gate, overview, rows A-B, rows C-D), a
  **slot-sensor grid** (green free / red occupied / blue driving in),
  and a scanner/security event log.
- **Paths tab (multiple paths, report algorithms only)** — only the
  algorithms from the report are used: **greedy utility allocation**
  picks the slot, and **BFS** (blue) + **A*** (green) draw their routes
  to a target slot on the lot at the same time, with a comparison table
  (path length, nodes expanded, optimal?) and show/hide toggles.
  **Animate search** replays which cells BFS or A* explores. **Top 3
  slots by greedy utility** draws the routes to the three best slots.
  Paths also appear automatically whenever a car arrives or leaves.
- **Compare agent vs first-fit baseline** — shows which slot the naive
  first-fit policy would pick versus the utility agent, without allocating.
- **Reset** — restore the sample lot (12 parked) or an empty lot
  (all 20 free).

Invalid input (empty vehicle ID, bad priority, duplicate vehicle, sending
out a car that is still driving in, …) produces a clear message saying
what to correct.

## The simulated lot

The lot is an 8×10 grid. Four slot rows hold five slots each (20 total),
separated by divider obstacles; aisle rows and the left-hand column are
driving lanes, with the entry at the bottom-left. A route may drive along
aisles but cannot pass through obstacles or other slots — only into its
own target slot.

| Slot type  | Count | Slot IDs            |
|------------|-------|---------------------|
| Motorcycle | 3     | A01, A02, D01       |
| Car        | 9     | A03, A04, B01–B03, C01, C02, D02, D03 |
| SUV        | 5     | B04, B05, C03, C04, D04 |
| Emergency  | 2     | C05, D05            |
| Accessible | 1     | A05                 |

In the sample state the available slots are A01, A03, A05, B03, B05, C02,
C05, and D04; the other 12 start occupied.

## How allocation works

For each request the agent runs a perceive → filter → score → act cycle:

1. **Filter.** A slot is removed from consideration if it is occupied,
   assigned, or disabled; reserved while the vehicle is not
   reservation-authorized; incompatible with the vehicle type (see below);
   an accessible slot while the vehicle is not accessible-authorized; or
   unreachable from the entry.
2. **Score.** Each surviving slot gets a utility score

   ```
   U(s) = 100 - 2 * d(s) - P(s)
   ```

   where `d(s)` is the route distance in grid moves and `P(s)` is a
   penalty of 10 when an emergency vehicle falls back to a car/SUV slot,
   otherwise 0. The score can go negative on long routes; only the
   ranking matters.
3. **Select.** The highest utility wins; ties break by shorter distance,
   then by slot ID. One exception: an emergency vehicle takes a qualifying
   emergency slot first — car/SUV slots are only a fallback when no
   emergency slot qualifies, and their score carries the 10-point penalty.
4. **Act atomically.** Checking and claiming happen under a single lock,
   so two simultaneous requests can never receive the same slot, and a
   vehicle can never hold two slots (duplicate requests are rejected).
5. **Explain.** Every allocation returns a reason, e.g. *"Vehicle V101
   assigned to C02 because it is compatible, available, reachable, and
   has the highest utility score U = 100 - 2\*6 - 0 = 88."* If no slot
   qualifies, the request fails cleanly and no slot state changes.

### Compatibility rules

| Vehicle    | May use                                              |
|------------|------------------------------------------------------|
| Motorcycle | Motorcycle slots                                     |
| Car        | Car slots; accessible slots if accessible-authorized |
| SUV        | SUV slots; accessible slots if accessible-authorized |
| Emergency  | Emergency slots first; otherwise car/SUV slots (penalty 10), or an accessible slot if accessible-authorized (penalty 10) |

Accessible slots are never given to a vehicle without the
accessible-authorized flag, and reserved slots are never given to a
vehicle without the reservation-authorized flag.

### Priority

Priority (1 = highest … 5 = lowest) orders a *batch* of waiting requests:
emergency vehicles are served first, then by priority, then by arrival
order (`ParkingAgent.process_requests`). A single allocation from the
dashboard is decided immediately.

### Release

Releasing moves a slot from assigned/occupied back to available, by
vehicle ID or by slot ID. Releasing an unknown vehicle/slot, or releasing
the same slot twice, produces a clean error and changes nothing.

## BFS and A* routing

Allocation answers *which* slot; search answers *how to reach it*.

- **BFS** explores the unweighted grid level by level using a queue, a
  visited set, and parent links. It always finds a shortest path.
- **A\*** expands the node with the lowest `f(n) = g(n) + h(n)`, where
  `g(n)` is the cost so far and `h(n)` is the Manhattan distance to the
  goal. On a 4-direction grid with unit move cost, Manhattan distance
  never overestimates, so A* also returns an optimal path — usually while
  expanding far fewer nodes.

Both return the path, its length in moves, and the number of nodes
expanded. On the same grid their path lengths are always equal (this is
tested for every slot in the default lot). Example from the sample state,
routing to C02: BFS length 6 with 18 nodes expanded; A* length 6 with
8 nodes expanded.

## Baseline comparison and metrics

The baseline policy is *first-compatible-slot allocation*: scan slots in
ID order and take the first eligible, reachable one. `compare_with_baseline`
reports both choices without allocating, so the agent's contribution is
measurable on identical lot states. On the sample lot, a car gets C02
(utility 88, distance 6) from the agent versus A03 (utility 76,
distance 12) from the baseline.

Tracked metrics: allocation attempts, successes/failures and success
rate, utilization — (occupied + assigned) / usable slots, where usable
means not disabled — average route distance, and total BFS/A* nodes
expanded across allocations.

## Project structure

```
parkmind-ai/
├── main.py                  # GUI entry point: python main.py
├── demo.py                  # Headless demo:  python demo.py
├── README.md
├── parkmind/
│   ├── __init__.py          # Public API re-exports
│   ├── models.py            # Vehicle, ParkingSlot, results, errors
│   ├── parking_lot.py       # Grid environment + default 20-slot lot
│   ├── pathfinding.py       # BFS and A* (Manhattan heuristic)
│   ├── agent.py             # Utility agent, release, baseline, metrics
│   └── gui.py               # Tkinter dashboard (no decision logic)
└── tests/
    ├── test_allocation.py
    ├── test_pathfinding.py
    └── test_release_concurrency_baseline.py
```

The core (`models`, `parking_lot`, `pathfinding`, `agent`) has no GUI
imports, so it is fully testable headlessly and reusable from a future
web/mobile front end.

## Known limitations and next steps

This is a simulation prototype, matching the report's first stage:

- **No persistence.** State lives in memory and resets when the app
  closes. Next step: SQLite storage (then PostgreSQL for multi-user use),
  with uniqueness constraints mirroring the in-memory invariants.
- **Simulated sensing.** Slot states are set by the software, not by
  sensors or cameras. IoT integration (e.g. ESP32 + ultrasonic/IR
  sensors) is a later stage.
- **Single operator.** There is no login or role enforcement
  (driver/attendant/administrator); authorization is modelled only by the
  accessible/reservation flags on each request.
- **Reservations are a slot state only.** There is no reservation
  workflow, expiry, or per-vehicle reservation ownership yet.
- **Greedy allocation.** Each request is optimized on its own; the agent
  does not guarantee the best outcome across all future arrivals.
- **Unit-cost grid.** Every move costs 1, so BFS/A* are optimal. If
  (A* already supports costs via `g(n)`).
- **No ML/camera/payment features** — deliberately out of scope for this
  stage, along with web/mobile apps and demand prediction.

Suggested next steps, in order: persist state with SQLite; add a
reservation workflow with expiry; add user accounts and role checks;
build the web dashboard; then pilot real sensors on one or two spaces.

## Team
Created by Abdul Ahad Razaq
