"""ParkMind AI desktop software: animated smart-parking simulation.

The window is a top-down view of a real parking lot.  Cars drive in through
the entry gate, follow the route the utility agent planned for them
(BFS / A*), turn into their assigned bay and park.  When a car leaves it
reverses out of its bay, drives back down the aisles and exits through the
gate.  An "auto traffic" mode keeps cars coming and going on its own, so
the lot behaves like a living piece of software rather than a static grid.

All parking *decisions* still live in :mod:`parkmind.agent`; this module
only collects input, animates vehicles and displays results, so the core
logic stays fully testable without a display.  Standard library only.
"""

from __future__ import annotations

import csv
import math
import random
import time
import tkinter as tk
from collections import deque
from dataclasses import dataclass, field
from tkinter import filedialog, messagebox, ttk
from typing import Deque, Dict, List, Optional, Tuple

from .agent import ParkingAgent
from .models import (Candidate, ParkMindError, SlotStatus, SlotType,
                     Vehicle, VehicleType)
from .pathfinding import (ALGORITHM_LABELS, ALGORITHMS, PathResult)
from .pathfinding import find_path

# --------------------------------------------------------------------------
# Layout / palette
# --------------------------------------------------------------------------
CELL_W = 84
CELL_H = 60
MARGIN_X = 20
MARGIN_Y = 40          # room for the lot sign above the bays
CANVAS_W = MARGIN_X * 2 + 10 * CELL_W
CANVAS_H = MARGIN_Y + 8 * CELL_H + 14

BG = "#0f172a"         # app background (slate-900)
PANEL = "#1e293b"      # card background (slate-800)
PANEL_EDGE = "#334155"
TEXT = "#f1f5f9"
MUTED = "#94a3b8"
ACCENT = "#38bdf8"
GREEN = "#22c55e"
RED = "#ef4444"
AMBER = "#f59e0b"
ASPHALT = "#232f42"
AISLE = "#2b3a52"
BAY_LINE = "#e2e8f0"

STATUS_FILL = {
    SlotStatus.AVAILABLE: "#14532d",
    SlotStatus.OCCUPIED: "#3f2d2d",
    SlotStatus.RESERVED: "#713f12",
    SlotStatus.ASSIGNED: "#1e3a5f",
    SlotStatus.DISABLED: "#374151",
}
STATUS_EDGE = {
    SlotStatus.AVAILABLE: GREEN,
    SlotStatus.OCCUPIED: RED,
    SlotStatus.RESERVED: AMBER,
    SlotStatus.ASSIGNED: ACCENT,
    SlotStatus.DISABLED: "#6b7280",
}
CAR_COLORS = [
    "#e11d48", "#2563eb", "#f59e0b", "#10b981", "#8b5cf6", "#ec4899",
    "#f97316", "#06b6d4", "#eab308", "#64748b", "#dc2626", "#0ea5e9",
    "#84cc16", "#d946ef", "#f8fafc", "#334155",
]
SLOT_TYPE_LABEL = {
    SlotType.MOTORCYCLE: "MOTO",
    SlotType.CAR: "CAR",
    SlotType.SUV: "SUV",
    SlotType.EMERGENCY: "EMERG",
    SlotType.ACCESSIBLE: "ACCESS",
}
# Which vehicle a sample / random car in a bay of this type looks like.
SLOT_TO_VEHICLE = {
    SlotType.MOTORCYCLE: VehicleType.MOTORCYCLE,
    SlotType.CAR: VehicleType.CAR,
    SlotType.SUV: VehicleType.SUV,
    SlotType.EMERGENCY: VehicleType.EMERGENCY,
    SlotType.ACCESSIBLE: VehicleType.CAR,
}


# One colour per routing algorithm, used for the multiple-path overlay.
PATH_COLORS = {
    "bfs": "#38bdf8",   # sky blue
    "astar": "#22c55e",  # green
}
CANDIDATE_COLORS = ["#facc15", "#fb923c", "#e879f9"]  # 1st / 2nd / 3rd


def color_for(vehicle_id: str) -> str:
    """Stable paint colour for a vehicle (same car, same colour)."""
    return CAR_COLORS[sum(ord(c) for c in vehicle_id) % len(CAR_COLORS)]


def cell_center(row: int, col: int,
                cell_h: float = CELL_H) -> Tuple[float, float]:
    return (MARGIN_X + col * CELL_W + CELL_W / 2,
            MARGIN_Y + row * cell_h + cell_h / 2)


def angle_lerp(current: float, target: float, step: float) -> float:
    """Turn ``current`` toward ``target`` (degrees) by at most ``step``."""
    diff = (target - current + 180.0) % 360.0 - 180.0
    if abs(diff) <= step:
        return target
    return current + math.copysign(step, diff)


def rotate(points: List[Tuple[float, float]], cx: float, cy: float,
           angle_deg: float) -> List[float]:
    """Rotate local (x, y) points around (cx, cy); flat list for Tk."""
    rad = math.radians(angle_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    flat: List[float] = []
    for x, y in points:
        flat.extend([cx + x * cos_a - y * sin_a,
                     cy + x * sin_a + y * cos_a])
    return flat


@dataclass
class MovingVehicle:
    """One car currently driving (or queued to drive) through the lot."""

    vehicle_id: str
    vehicle_type: VehicleType
    color: str
    slot_id: str
    direction: str                       # "in" (arriving) or "out" (leaving)
    waypoints: List[Tuple[float, float]]
    route_cells: Tuple[Tuple[int, int], ...] = ()
    x: float = 0.0
    y: float = 0.0
    angle: float = -90.0                 # 0 = east, -90 = north
    target_index: int = 1
    started: bool = False

    def __post_init__(self) -> None:
        if self.waypoints:
            self.x, self.y = self.waypoints[0]


@dataclass
class ParkedVehicle:
    vehicle_id: str
    vehicle_type: VehicleType
    color: str
    parked_at: float = field(default_factory=time.time)


# --------------------------------------------------------------------------
# The application
# --------------------------------------------------------------------------
class ParkMindApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.agent = ParkingAgent()
        self.agent.reset(sample_state=True)
        self.selected_slot_id: Optional[str] = None
        self.parked: Dict[str, ParkedVehicle] = {}
        self.moving: Deque[MovingVehicle] = deque()
        self._tick_job: Optional[str] = None
        self._auto_job: Optional[str] = None
        self._clock_job: Optional[str] = None
        self._auto_on = False
        self._vehicle_counter = 101
        self._activity: List[str] = []
        self.admin_unlocked = True   # demo: full admin access (PIN 1234)
        self.scanner_events: List[str] = []
        self.last_scan: Dict[str, str] = {}
        self._frame = 0
        self.algorithm_paths: Dict[str, PathResult] = {}
        self.candidate_paths: List[Candidate] = []
        self.path_target_slot: Optional[str] = None
        self.explored_algorithm = "astar"
        self.explored_upto = 0
        self._explore_job: Optional[str] = None
        self._sync_parked_from_lot()

        root.title("ParkMind AI — Smart Parking Management Software")
        root.configure(bg=BG)
        root.geometry("1340x880")
        root.minsize(1200, 780)

        self._build_layout()
        self.refresh()
        self._log("Sample lot loaded: 12 cars parked, 8 slots free. "
                  "Press “🚗 Car Arrives” or turn on Auto Traffic.")
        self._tick_clock()

    # ------------------------------------------------------------------
    # Construction helpers
    # ------------------------------------------------------------------
    def _card(self, parent, **kw) -> tk.Frame:
        frame = tk.Frame(parent, bg=PANEL, highlightthickness=1,
                         highlightbackground=PANEL_EDGE, **kw)
        return frame

    def _section(self, parent, title: str) -> tk.Frame:
        frame = self._card(parent)
        frame.pack(fill="x", pady=(0, 6))
        tk.Label(frame, text=title, bg=PANEL, fg=ACCENT,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12,
                                                     pady=(7, 2))
        body = tk.Frame(frame, bg=PANEL)
        body.pack(fill="x", padx=12, pady=(0, 9))
        return body

    def _button(self, parent, text, command, bg="#334155", fg=TEXT,
                bold=False, **kw) -> tk.Button:
        btn = tk.Button(
            parent, text=text, command=command, bg=bg, fg=fg,
            activebackground=bg, activeforeground=fg, relief="flat",
            cursor="hand2", padx=10, pady=4,
            font=("Segoe UI", 10, "bold" if bold else "normal"), **kw)
        return btn

    def _build_layout(self) -> None:
        # Header ------------------------------------------------------
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=16, pady=(8, 4))
        tk.Label(header, text="🅿  ParkMind AI", bg=BG, fg=TEXT,
                 font=("Segoe UI", 20, "bold")).pack(side="left")
        tk.Label(header, text="  Intelligent Smart Parking Management  •  "
                              "greedy utility allocation + BFS/A* routing (report)",
                 bg=BG, fg=MUTED, font=("Segoe UI", 11)).pack(
                     side="left", pady=(8, 0))
        self.clock_var = tk.StringVar()
        tk.Label(header, textvariable=self.clock_var, bg=BG, fg=MUTED,
                 font=("Segoe UI", 11)).pack(side="right", pady=(8, 0))
        self.live_var = tk.StringVar(value="●  LIVE")
        tk.Label(header, textvariable=self.live_var, bg=BG, fg=GREEN,
                 font=("Segoe UI", 11, "bold")).pack(side="right",
                                                      padx=(0, 14),
                                                      pady=(8, 0))

        # KPI strip ----------------------------------------------------
        kpis = tk.Frame(self.root, bg=BG)
        kpis.pack(fill="x", padx=16, pady=(0, 8))
        self.kpi_vars: Dict[str, tk.StringVar] = {}
        for key, label, colour in (
            ("available", "FREE SLOTS", GREEN),
            ("occupied", "CARS PARKED", RED),
            ("assigned", "DRIVING IN", ACCENT),
            ("reserved", "RESERVED", AMBER),
            ("utilization", "UTILIZATION", TEXT),
            ("success", "ALLOCATIONS OK", TEXT),
        ):
            card = self._card(kpis)
            card.pack(side="left", expand=True, fill="x", padx=(0, 8))
            var = tk.StringVar(value="–")
            self.kpi_vars[key] = var
            tk.Label(card, textvariable=var, bg=PANEL, fg=colour,
                     font=("Segoe UI", 17, "bold")).pack(pady=(4, 0))
            tk.Label(card, text=label, bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 8, "bold")).pack(pady=(0, 5))

        main = tk.Frame(self.root, bg=BG)
        main.pack(fill="both", expand=True, padx=16, pady=(0, 14))

        # Left: the lot ------------------------------------------------
        left = tk.Frame(main, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        lot_card = self._card(left)
        lot_card.pack(fill="x")
        self.canvas = tk.Canvas(lot_card, width=CANVAS_W, height=CANVAS_H,
                                bg=ASPHALT, highlightthickness=0)
        self.canvas.pack(padx=6, pady=6)
        self.canvas.bind("<Button-1>", self._on_map_click)

        legend = tk.Frame(left, bg=BG)
        legend.pack(fill="x", pady=(8, 0))
        for colour, text in ((GREEN, "Free"), (RED, "Occupied"),
                             (ACCENT, "Car driving in"), (AMBER, "Reserved"),
                             ("#6b7280", "Disabled")):
            tk.Label(legend, text="■", bg=BG, fg=colour,
                     font=("Segoe UI", 12)).pack(side="left")
            tk.Label(legend, text=text + "   ", bg=BG, fg=MUTED,
                     font=("Segoe UI", 9)).pack(side="left", pady=(2, 0))
        tk.Label(legend, text="Click a slot to select it • click a parked "
                              "car, then “Car Leaves” to send it out",
                 bg=BG, fg=MUTED, font=("Segoe UI", 9, "italic")).pack(
                     side="right", pady=(2, 0))

        log_card = self._card(left)
        log_card.pack(fill="both", expand=True, pady=(10, 0))
        tk.Label(log_card, text="LIVE ACTIVITY", bg=PANEL, fg=ACCENT,
                 font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12,
                                                     pady=(8, 2))
        self.log_text = tk.Text(log_card, height=4, wrap="word", bg=PANEL,
                                fg=TEXT, relief="flat", font=("Segoe UI", 9),
                                state="disabled")
        self.log_text.pack(fill="both", expand=True, padx=12, pady=(0, 10))

        # Right: controls ----------------------------------------------
        right = tk.Frame(main, bg=BG, width=392)
        right.pack(side="left", fill="y", padx=(14, 0))
        right.pack_propagate(False)
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("ParkMind.TNotebook", background=BG, borderwidth=0)
        style.configure("ParkMind.TNotebook.Tab", background=PANEL,
                        foreground=MUTED, padding=(10, 6),
                        font=("Segoe UI", 9, "bold"))
        style.map("ParkMind.TNotebook.Tab",
                  background=[("selected", "#1d4ed8")],
                  foreground=[("selected", "#ffffff")])
        style.configure("ParkMind.Treeview", background=PANEL,
                        fieldbackground=PANEL, foreground=TEXT,
                        rowheight=21, font=("Segoe UI", 9))
        style.configure("ParkMind.Treeview.Heading", background="#0f172a",
                        foreground=ACCENT, font=("Segoe UI", 9, "bold"))
        notebook = ttk.Notebook(right, style="ParkMind.TNotebook")
        notebook.pack(fill="both", expand=True)
        self.notebook = notebook
        controls = tk.Frame(notebook, bg=BG)
        paths_tab = tk.Frame(notebook, bg=BG)
        vehicles_tab = tk.Frame(notebook, bg=BG)
        admin_tab = tk.Frame(notebook, bg=BG)
        cameras_tab = tk.Frame(notebook, bg=BG)
        notebook.add(controls, text="Controls")
        notebook.add(paths_tab, text="Paths")
        notebook.add(vehicles_tab, text="Vehicles")
        notebook.add(admin_tab, text="Admin")
        notebook.add(cameras_tab, text="Cameras")

        form = self._section(controls, "🚗  VEHICLE ARRIVAL")
        tk.Label(form, text="Vehicle ID / plate", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w")
        self.vehicle_id_var = tk.StringVar(value="V101")
        tk.Entry(form, textvariable=self.vehicle_id_var, width=16,
                 bg="#0f172a", fg=TEXT, insertbackground=TEXT,
                 relief="flat", font=("Segoe UI", 11)).grid(
                     row=0, column=1, sticky="ew", padx=(8, 0), pady=2)
        tk.Label(form, text="Vehicle type", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w")
        self.vehicle_type_var = tk.StringVar(value=VehicleType.CAR.value)
        ttk.Combobox(form, textvariable=self.vehicle_type_var,
                     values=[t.value for t in VehicleType],
                     state="readonly", width=15).grid(
                         row=1, column=1, sticky="ew", padx=(8, 0), pady=2)
        tk.Label(form, text="Priority (1 = highest)", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).grid(row=2, column=0, sticky="w")
        self.priority_var = tk.StringVar(value="3")
        tk.Spinbox(form, from_=1, to=5, textvariable=self.priority_var,
                   width=15).grid(row=2, column=1, sticky="ew",
                                  padx=(8, 0), pady=2)
        form.columnconfigure(1, weight=1)
        checks = tk.Frame(form, bg=PANEL)
        checks.grid(row=3, column=0, columnspan=2, sticky="w")
        self.accessible_var = tk.BooleanVar(value=False)
        tk.Checkbutton(checks, text="Accessible", bg=PANEL,
                       fg=TEXT, selectcolor=BG, activebackground=PANEL, bd=0, highlightthickness=0,
                       activeforeground=TEXT,
                       variable=self.accessible_var).pack(side="left")
        self.reservation_var = tk.BooleanVar(value=False)
        tk.Checkbutton(checks, text="Reservation", bg=PANEL,
                       fg=TEXT, selectcolor=BG, activebackground=PANEL, bd=0, highlightthickness=0,
                       activeforeground=TEXT,
                       variable=self.reservation_var).pack(side="left", padx=(10, 0))
        self.algorithm_var = tk.StringVar(value="astar")
        algo_row = tk.Frame(form, bg=PANEL)
        algo_row.grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))
        tk.Label(algo_row, text="Routing:", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left")
        for text, value in (("A*", "astar"), ("BFS", "bfs")):
            tk.Radiobutton(algo_row, text=text, bg=PANEL, fg=TEXT,
                           selectcolor=BG, activebackground=PANEL, bd=0, highlightthickness=0,
                           activeforeground=TEXT,
                           variable=self.algorithm_var,
                           value=value).pack(side="left", padx=4)

        self._button(form, "🚗  CAR ARRIVES  —  allocate & drive in",
                     self._arrive_from_form, bg="#15803d", bold=True).grid(
                         row=5, column=0, columnspan=2, sticky="ew",
                         pady=(8, 4))
        self._button(form, "🎲  Random car arrives",
                     self._random_arrive).grid(
                         row=6, column=0, columnspan=2, sticky="ew", pady=2)

        depart = self._section(controls, "🚙  VEHICLE DEPARTURE")
        self.selected_var = tk.StringVar(value="No slot selected — "
                                               "click one on the lot.")
        tk.Label(depart, textvariable=self.selected_var, bg=PANEL, fg=TEXT,
                 font=("Segoe UI", 9), wraplength=310, justify="left",
                 anchor="w").pack(fill="x", pady=(0, 8))
        self._button(depart, "🚙  CAR LEAVES  —  drive out of selected slot",
                     self._depart_selected, bg="#b45309",
                     bold=True).pack(fill="x", pady=2)
        self._button(depart, "🎲  Random parked car leaves",
                     self._random_depart).pack(fill="x", pady=2)
        tk.Label(depart, text="Slot admin (reserve / disable / add / "
                              "remove) is in the Admin tab →",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 8, "italic")).pack(
                     anchor="w", pady=(6, 0))

        sim = self._section(controls, "▶  SIMULATION")
        self.auto_button = self._button(
            sim, "▶  START AUTO TRAFFIC  (cars come & go)",
            self._toggle_auto, bg="#1d4ed8", bold=True)
        self.auto_button.pack(fill="x", pady=2)
        speed_row = tk.Frame(sim, bg=PANEL)
        speed_row.pack(fill="x", pady=(8, 0))
        tk.Label(speed_row, text="Car speed", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left")
        self.speed_var = tk.DoubleVar(value=1.0)
        tk.Scale(speed_row, from_=0.4, to=2.6, resolution=0.1,
                 orient="horizontal", variable=self.speed_var, bg=PANEL,
                 fg=TEXT, troughcolor=BG, highlightthickness=0,
                 length=180, showvalue=False).pack(side="right")
        reset_row = tk.Frame(sim, bg=PANEL)
        reset_row.pack(fill="x", pady=(8, 0))
        self._button(reset_row, "Reset: sample lot",
                     lambda: self._reset(True)).pack(
                         side="left", expand=True, fill="x", padx=2)
        self._button(reset_row, "Reset: empty lot",
                     lambda: self._reset(False)).pack(
                         side="left", expand=True, fill="x", padx=2)
        self._button(sim, "Compare agent vs first-fit baseline",
                     self._compare_baseline).pack(fill="x", pady=(8, 0))
        tk.Label(sim, text="📊 AGENT ANALYTICS", bg=PANEL, fg=ACCENT,
                 font=("Segoe UI", 9, "bold")).pack(anchor="w",
                                                    pady=(6, 1))
        self.analytics_var = tk.StringVar()
        tk.Label(sim, textvariable=self.analytics_var, bg=PANEL,
                 fg=TEXT, justify="left", anchor="w",
                 font=("Consolas", 8)).pack(fill="x")

        self.status_var = tk.StringVar()  # mirrored into Live Activity
        self._build_paths_tab(paths_tab)
        self._build_vehicles_tab(vehicles_tab)
        self._build_admin_tab(admin_tab)
        self._build_cameras_tab(cameras_tab)

    # ------------------------------------------------------------------
    # Paths tab: multiple algorithm paths shown to the user together
    # ------------------------------------------------------------------
    def _build_paths_tab(self, tab) -> None:
        compare = self._section(tab, "🧭  MULTIPLE PATHS — BFS vs A* (REPORT)")
        tk.Label(compare, text="Only the report's algorithms are used: "
                               "greedy utility allocation picks the slot, "
                               "BFS (blue) and A* (green) draw their "
                               "routes to it at the same time.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                 wraplength=340, justify="left", anchor="w").pack(
                     fill="x", pady=(0, 6))
        target_row = tk.Frame(compare, bg=PANEL)
        target_row.pack(fill="x")
        tk.Label(target_row, text="Target slot:", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left")
        self.path_target_var = tk.StringVar(value="C02")
        self.path_target_combo = ttk.Combobox(
            target_row, textvariable=self.path_target_var, width=10,
            state="readonly",
            values=[s.slot_id for s in self.agent.lot.sorted_slots()])
        self.path_target_combo.pack(side="left", padx=6)
        self._button(target_row, "Show all paths",
                     self._show_all_paths, bg="#1d4ed8",
                     bold=True).pack(side="left", expand=True, fill="x")

        # Colour legend + visibility toggles, one per algorithm.
        self.path_visibility: Dict[str, tk.BooleanVar] = {}
        legend = tk.Frame(compare, bg=PANEL)
        legend.pack(fill="x", pady=(8, 2))
        for index, algo in enumerate(ALGORITHMS):
            var = tk.BooleanVar(value=True)
            self.path_visibility[algo] = var
            cell = tk.Frame(legend, bg=PANEL)
            cell.grid(row=index // 3, column=index % 3, sticky="w",
                      padx=(0, 8), pady=1)
            tk.Label(cell, text="━", bg=PANEL, fg=PATH_COLORS[algo],
                     font=("Segoe UI", 12, "bold")).pack(side="left")
            tk.Checkbutton(cell, text=ALGORITHM_LABELS[algo], bg=PANEL,
                           fg=TEXT, selectcolor=BG, bd=0,
                           highlightthickness=0, activebackground=PANEL,
                           activeforeground=TEXT, variable=var,
                           font=("Segoe UI", 8),
                           command=self._draw).pack(side="left")

        columns = ("algo", "length", "nodes", "optimal")
        self.paths_tree = ttk.Treeview(
            compare, columns=columns, show="headings", height=5,
            style="ParkMind.Treeview", selectmode="browse")
        for col, title, width in (("algo", "Algorithm", 128),
                                  ("length", "Path", 58),
                                  ("nodes", "Nodes", 58),
                                  ("optimal", "Optimal?", 72)):
            self.paths_tree.heading(col, text=title)
            self.paths_tree.column(col, width=width, anchor="center")
        for algo in ALGORITHMS:
            self.paths_tree.tag_configure(algo, foreground=PATH_COLORS[algo])
        self.paths_tree.pack(fill="x", pady=(6, 4))
        self.paths_summary_var = tk.StringVar(
            value="Paths also appear automatically when a car arrives.")
        tk.Label(compare, textvariable=self.paths_summary_var, bg=PANEL,
                 fg=TEXT, font=("Segoe UI", 9), wraplength=340,
                 justify="left", anchor="w").pack(fill="x")

        explore = self._section(tab, "🔍  WATCH THE SEARCH EXPLORE")
        tk.Label(explore, text="Watch which cells each algorithm "
                               "explores — BFS spreads, A* goes direct.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                 wraplength=340, justify="left", anchor="w").pack(
                     fill="x", pady=(0, 6))
        explore_row = tk.Frame(explore, bg=PANEL)
        explore_row.pack(fill="x")
        self.explore_algo_var = tk.StringVar(value="astar")
        ttk.Combobox(explore_row, textvariable=self.explore_algo_var,
                     values=list(ALGORITHMS), state="readonly",
                     width=12).pack(side="left")
        self._button(explore_row, "▶ Animate search",
                     self._animate_exploration, bg="#15803d",
                     bold=True).pack(side="left", expand=True, fill="x",
                                     padx=(6, 0))

        options = self._section(tab, "🏆  TOP 3 SLOTS BY GREEDY UTILITY")
        tk.Label(options, text="Routes to the 3 best slots by utility "
                               "for the Controls vehicle.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                 wraplength=340, justify="left", anchor="w").pack(
                     fill="x", pady=(0, 6))
        self._button(options, "Show paths to top 3 slots",
                     self._show_candidate_paths, bg="#b45309",
                     bold=True).pack(fill="x", pady=2)
        self.candidates_var = tk.StringVar(value="No candidate paths yet.")
        tk.Label(options, textvariable=self.candidates_var, bg=PANEL,
                 fg=TEXT, font=("Consolas", 9), justify="left",
                 anchor="w").pack(fill="x", pady=(6, 0))
        self._button(tab, "✕  Clear all path overlays",
                     self._clear_paths).pack(fill="x")

    def _set_algorithm_paths(self, slot_id: str) -> None:
        """Compute + display every algorithm's path to ``slot_id``."""
        self.path_target_slot = slot_id
        if hasattr(self, "path_target_var"):
            self.path_target_var.set(slot_id)
        self.algorithm_paths = self.agent.compare_algorithms(slot_id)
        self.explored_upto = 0
        self._refresh_paths_table()

    def _refresh_paths_table(self) -> None:
        if not hasattr(self, "paths_tree"):
            return
        tree = self.paths_tree
        tree.delete(*tree.get_children())
        if not self.algorithm_paths:
            return
        shortest = min((r.length for r in self.algorithm_paths.values()
                        if r.length is not None), default=None)
        for algo in ALGORITHMS:
            result = self.algorithm_paths.get(algo)
            if result is None:
                continue
            tree.insert("", "end", iid=algo, tags=(algo,), values=(
                ALGORITHM_LABELS[algo],
                f"{result.length} moves" if result.found else "no path",
                result.nodes_expanded,
                "✓ yes" if result.length == shortest else "—",
            ))
        best = min(self.algorithm_paths.values(),
                   key=lambda r: (r.length or 999, r.nodes_expanded))
        self.paths_summary_var.set(
            f"Gate → {self.path_target_slot}: shortest route is "
            f"{shortest} moves. {ALGORITHM_LABELS[best.algorithm]} found "
            f"it expanding only {best.nodes_expanded} nodes — that is "
            "why the agent prefers A*.")

    def _show_all_paths(self) -> None:
        slot_id = self.path_target_var.get().strip()
        if slot_id not in self.agent.lot.slots:
            self._set_status(f"Slot {slot_id!r} does not exist.",
                             error=True)
            return
        self.selected_slot_id = slot_id
        self._set_algorithm_paths(slot_id)
        self._set_status(
            f"🧭 Showing BFS + A* paths "
            f"to slot {slot_id} — one colour per algorithm (legend in "
            "the Paths tab).")
        self.refresh()

    def _show_candidate_paths(self) -> None:
        try:
            vehicle = self._read_vehicle()
            candidates = self.agent.candidate_paths(
                vehicle, self.algorithm_var.get(), limit=3)
        except ParkMindError as exc:
            self._show_error(exc)
            return
        self.candidate_paths = candidates
        if not candidates:
            self.candidates_var.set(
                f"No qualifying slot for {vehicle.vehicle_id} "
                f"({vehicle.vehicle_type.value}).")
            self._set_status("No candidate paths — every slot is "
                             "occupied/incompatible.", error=True)
        else:
            lines = []
            for rank, cand in enumerate(candidates, start=1):
                lines.append(
                    f"{rank}. {cand.slot_id}  utility {cand.utility:.0f}"
                    f"  ·  {cand.distance} moves")
            self.candidates_var.set("\n".join(lines))
            self._set_algorithm_paths(candidates[0].slot_id)
            self._set_status(
                f"🏆 Top {len(candidates)} slot paths for "
                f"{vehicle.vehicle_id} drawn on the lot; best is "
                f"{candidates[0].slot_id} (utility "
                f"{candidates[0].utility:.0f}).")
        self.refresh()

    def _animate_exploration(self) -> None:
        slot_id = self.path_target_var.get().strip()
        if slot_id not in self.agent.lot.slots:
            self._set_status("Pick a target slot first.", error=True)
            return
        if not self.algorithm_paths or self.path_target_slot != slot_id:
            self._set_algorithm_paths(slot_id)
        self.explored_algorithm = self.explore_algo_var.get()
        self.explored_upto = 0
        if self._explore_job:
            self.root.after_cancel(self._explore_job)
        self._explore_step()
        self.refresh()

    def _explore_step(self) -> None:
        self._explore_job = None
        result = self.algorithm_paths.get(self.explored_algorithm)
        if result is None:
            return
        self.explored_upto += 2
        self._draw()
        if self.explored_upto < len(result.visited):
            self._explore_job = self.root.after(55, self._explore_step)
        else:
            self._set_status(
                f"🔍 {ALGORITHM_LABELS[self.explored_algorithm]} explored "
                f"{result.nodes_expanded} cells to reach "
                f"{self.path_target_slot} ({result.length} moves).")

    def _clear_paths(self) -> None:
        self.algorithm_paths = {}
        self.candidate_paths = []
        self.explored_upto = 0
        if self._explore_job:
            self.root.after_cancel(self._explore_job)
            self._explore_job = None
        if hasattr(self, "candidates_var"):
            self.candidates_var.set("No candidate paths yet.")
        self._refresh_paths_table()
        self._set_status("Path overlays cleared.")
        self.refresh()

    def _draw_path_line(self, cells, colour, offset, width=3, dash=None):
        points: List[float] = []
        for row, col in cells:
            cx, cy = cell_center(row, col, self.cell_h)
            points.extend([cx + offset, cy + offset * 0.6])
        if len(points) >= 4:
            self.canvas.create_line(
                *points, fill=colour, width=width, dash=dash,
                capstyle="round", joinstyle="round")

    # ------------------------------------------------------------------
    # Vehicles tab: which vehicle number is parked on which slot
    # ------------------------------------------------------------------
    def _build_vehicles_tab(self, tab) -> None:
        body = self._section(tab, "🚘  VEHICLE REGISTRY — ALL SLOTS")
        tk.Label(body, text="Every slot with the vehicle number parked in "
                            "it. Click a row to highlight that slot.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                 wraplength=340, justify="left", anchor="w").pack(
                     fill="x", pady=(0, 6))
        search_row = tk.Frame(body, bg=PANEL)
        search_row.pack(fill="x", pady=(0, 6))
        tk.Label(search_row, text="🔎 Search plate / slot:", bg=PANEL,
                 fg=MUTED, font=("Segoe UI", 9)).pack(side="left")
        self.registry_search_var = tk.StringVar()
        self.registry_search_var.trace_add(
            "write", lambda *_: self._refresh_registry())
        tk.Entry(search_row, textvariable=self.registry_search_var,
                 width=16, bg="#0f172a", fg=TEXT, insertbackground=TEXT,
                 relief="flat", font=("Segoe UI", 10)).pack(
                     side="left", padx=(6, 0))
        columns = ("slot", "vehicle", "type", "status", "since")
        self.registry_tree = ttk.Treeview(
            body, columns=columns, show="headings", height=16,
            style="ParkMind.Treeview", selectmode="browse")
        for col, title, width in (("slot", "Slot", 42),
                                  ("vehicle", "Vehicle No.", 96),
                                  ("type", "Type", 80),
                                  ("status", "Status", 76),
                                  ("since", "Parked", 52)):
            self.registry_tree.heading(col, text=title)
            self.registry_tree.column(col, width=width, anchor="center")
        self.registry_tree.tag_configure("occupied", foreground="#fca5a5")
        self.registry_tree.tag_configure("available", foreground="#86efac")
        self.registry_tree.tag_configure("assigned", foreground="#7dd3fc")
        self.registry_tree.tag_configure("other", foreground=AMBER)
        tree_row = tk.Frame(body, bg=PANEL)
        tree_row.pack(fill="x")
        self.registry_tree.pack(in_=tree_row, side="left", fill="x",
                                expand=True)
        scrollbar = ttk.Scrollbar(tree_row, orient="vertical",
                                  command=self.registry_tree.yview)
        self.registry_tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.registry_tree.bind("<<TreeviewSelect>>",
                                self._on_registry_select)
        self.registry_summary_var = tk.StringVar()
        tk.Label(body, textvariable=self.registry_summary_var, bg=PANEL,
                 fg=TEXT, font=("Segoe UI", 9, "bold")).pack(
                     anchor="w", pady=(8, 4))
        self._button(body, "⬇  Export registry to CSV (admin report)",
                     self._export_registry_csv).pack(fill="x", pady=2)
        self._button(body, "🚙  Send selected vehicle out",
                     self._depart_selected, bg="#b45309").pack(
                         fill="x", pady=2)

    def _refresh_registry(self) -> None:
        if not hasattr(self, "registry_tree"):
            return
        query = self.registry_search_var.get().strip().lower()
        tree = self.registry_tree
        selected = tree.selection()
        tree.delete(*tree.get_children())
        parked_count = 0
        for row in self.agent.slot_registry():
            slot_id = row["slot_id"] or ""
            vehicle_id = row["vehicle_id"] or "—"
            parked = self.parked.get(slot_id)
            vehicle_type = (parked.vehicle_type.value if parked
                            else row["slot_type"] or "")
            if row["status"] == "occupied":
                parked_count += 1
                since = (time.strftime("%H:%M", time.localtime(
                    parked.parked_at)) if parked else "—")
            elif row["status"] == "assigned":
                since = "driving in"
            else:
                since = "—"
            if query and query not in slot_id.lower() \
                    and query not in vehicle_id.lower():
                continue
            tag = row["status"] if row["status"] in (
                "occupied", "available", "assigned") else "other"
            tree.insert("", "end", iid=slot_id, tags=(tag,), values=(
                slot_id, vehicle_id, vehicle_type,
                (row["status"] or "").upper(), since))
        total = len(self.agent.lot.slots)
        self.registry_summary_var.set(
            f"{parked_count} vehicle(s) parked · {total} slots total · "
            f"{self.agent.lot.counts_by_status()['available']} free")
        if selected and tree.exists(selected[0]):
            tree.selection_set(selected[0])

    def _on_registry_select(self, _event=None) -> None:
        selection = self.registry_tree.selection()
        if selection:
            self.selected_slot_id = selection[0]
            slot = self.agent.lot.slots.get(selection[0])
            if slot and slot.assigned_vehicle_id:
                self.vehicle_id_var.set(slot.assigned_vehicle_id)
            self.refresh()

    def _export_registry_csv(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Export vehicle registry", defaultextension=".csv",
            initialfile="parkmind_registry.csv",
            filetypes=[("CSV file", "*.csv")])
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(["slot_id", "vehicle_number", "vehicle_type",
                                 "slot_type", "status", "parked_since"])
                for row in self.agent.slot_registry():
                    parked = self.parked.get(row["slot_id"] or "")
                    writer.writerow([
                        row["slot_id"], row["vehicle_id"] or "",
                        parked.vehicle_type.value if parked else "",
                        row["slot_type"], row["status"],
                        time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(
                            parked.parked_at)) if parked else "",
                    ])
        except OSError as exc:
            self._show_error(exc)
            return
        self._set_status(f"Registry exported to {path}")

    # ------------------------------------------------------------------
    # Admin tab: complete access to all slots
    # ------------------------------------------------------------------
    def _build_admin_tab(self, tab) -> None:
        access = self._section(tab, "🔐  ADMIN ACCESS")
        self.admin_status_var = tk.StringVar()
        tk.Label(access, textvariable=self.admin_status_var, bg=PANEL,
                 fg=GREEN, font=("Segoe UI", 10, "bold")).pack(anchor="w")
        tk.Label(access, text="Admin can manage every slot: add/remove "
                              "slots, reserve, disable, force-remove a "
                              "parked car, clear the lot and export "
                              "reports. Demo PIN: 1234.",
                 bg=PANEL, fg=MUTED, font=("Segoe UI", 9),
                 wraplength=340, justify="left", anchor="w").pack(
                     fill="x", pady=(4, 8))
        pin_row = tk.Frame(access, bg=PANEL)
        pin_row.pack(fill="x")
        tk.Label(pin_row, text="Admin PIN:", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).pack(side="left")
        self.admin_pin_var = tk.StringVar()
        tk.Entry(pin_row, textvariable=self.admin_pin_var, width=10,
                 show="•", bg="#0f172a", fg=TEXT, insertbackground=TEXT,
                 relief="flat").pack(side="left", padx=6)
        self._button(pin_row, "Unlock", self._admin_unlock).pack(
            side="left", padx=2)
        self._button(pin_row, "Lock", self._admin_lock).pack(
            side="left", padx=2)

        add = self._section(tab, "➕  ADD A SLOT")
        tk.Label(add, text="New slot ID", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).grid(row=0, column=0, sticky="w")
        self.new_slot_id_var = tk.StringVar(value="E01")
        tk.Entry(add, textvariable=self.new_slot_id_var, width=14,
                 bg="#0f172a", fg=TEXT, insertbackground=TEXT,
                 relief="flat", font=("Segoe UI", 11)).grid(
                     row=0, column=1, sticky="ew", padx=(8, 0), pady=2)
        tk.Label(add, text="Slot type", bg=PANEL, fg=MUTED,
                 font=("Segoe UI", 9)).grid(row=1, column=0, sticky="w")
        self.new_slot_type_var = tk.StringVar(value=SlotType.CAR.value)
        ttk.Combobox(add, textvariable=self.new_slot_type_var,
                     values=[t.value for t in SlotType], state="readonly",
                     width=13).grid(row=1, column=1, sticky="ew",
                                    padx=(8, 0), pady=2)
        add.columnconfigure(1, weight=1)
        self.admin_add_button = self._button(
            add, "➕  ADD SLOT  (lot grows a new bay row if full)",
            self._admin_add_slot, bg="#15803d", bold=True)
        self.admin_add_button.grid(row=2, column=0, columnspan=2,
                                   sticky="ew", pady=(8, 2))

        manage = self._section(tab, "🛠  MANAGE SELECTED SLOT")
        self.admin_selected_var = tk.StringVar(
            value="Click any slot on the lot (or in Vehicles) first.")
        tk.Label(manage, textvariable=self.admin_selected_var, bg=PANEL,
                 fg=TEXT, font=("Segoe UI", 9), wraplength=340,
                 justify="left", anchor="w").pack(fill="x", pady=(0, 8))
        self.admin_buttons: List[tk.Button] = []
        for text, command, colour in (
            ("🗑  REMOVE selected slot", self._admin_remove_slot, "#b91c1c"),
            ("⚠  FORCE-remove slot (evict parked car)",
             lambda: self._admin_remove_slot(force=True), "#7f1d1d"),
        ):
            btn = self._button(manage, text, command, bg=colour, bold=True)
            btn.pack(fill="x", pady=2)
            self.admin_buttons.append(btn)
        status_row = tk.Frame(manage, bg=PANEL)
        status_row.pack(fill="x", pady=(6, 0))
        for text, status in (("Reserve", SlotStatus.RESERVED),
                             ("Disable", SlotStatus.DISABLED),
                             ("Make free", SlotStatus.AVAILABLE)):
            btn = self._button(
                status_row, text,
                lambda s=status: self._set_selected_status(s))
            btn.pack(side="left", expand=True, fill="x", padx=2)
            self.admin_buttons.append(btn)

        danger = self._section(tab, "⚙  WHOLE-LOT ADMIN")
        for text, command in (
            ("🧹  Clear all parked cars", self._admin_clear_all),
            ("🎲  Fill lot with random cars", self._admin_fill_random),
        ):
            btn = self._button(danger, text, command)
            btn.pack(fill="x", pady=2)
            self.admin_buttons.append(btn)
        self._refresh_admin_state()

    def _refresh_admin_state(self) -> None:
        if not hasattr(self, "admin_status_var"):
            return
        self.admin_status_var.set(
            "● ADMIN MODE: FULL ACCESS" if self.admin_unlocked
            else "○ Admin locked — enter PIN 1234 to unlock")
        state = "normal" if self.admin_unlocked else "disabled"
        if hasattr(self, "admin_add_button"):
            self.admin_add_button.configure(state=state)
        for btn in getattr(self, "admin_buttons", []):
            btn.configure(state=state)
        if hasattr(self, "admin_selected_var"):
            if self.selected_slot_id:
                slot = self.agent.lot.slots.get(self.selected_slot_id)
                if slot:
                    holder = slot.assigned_vehicle_id or "no vehicle"
                    self.admin_selected_var.set(
                        f"Selected: slot {slot.slot_id} "
                        f"({slot.slot_type.value}, {slot.status.value}) "
                        f"— {holder}")
            else:
                self.admin_selected_var.set(
                    "Click any slot on the lot (or in Vehicles) first.")
        if hasattr(self, "new_slot_id_var"):
            self.new_slot_id_var.set(self.agent.next_slot_id())

    def _admin_unlock(self) -> None:
        if self.admin_pin_var.get().strip() == "1234":
            self.admin_unlocked = True
            self.admin_pin_var.set("")
            self._set_status("🔐 Admin unlocked: full access to all slots.")
        else:
            self._set_status("Wrong admin PIN (demo PIN is 1234).",
                             error=True)
        self.refresh()

    def _admin_lock(self) -> None:
        self.admin_unlocked = False
        self._set_status("Admin locked. Slot management is disabled.")
        self.refresh()

    def _require_admin(self) -> bool:
        if not self.admin_unlocked:
            self._set_status("Admin is locked — unlock with PIN 1234 in "
                             "the Admin tab first.", error=True)
            return False
        if self.moving:
            self._set_status("A car is driving right now — wait until it "
                             "parks/leaves, then change the slots.",
                             error=True)
            return False
        return True

    def _admin_add_slot(self) -> None:
        if not self._require_admin():
            return
        try:
            slot = self.agent.add_slot(
                self.new_slot_id_var.get(), self.new_slot_type_var.get())
        except ParkMindError as exc:
            self._show_error(exc)
            return
        self.selected_slot_id = slot.slot_id
        self._set_status(
            f"➕ Admin added slot {slot.slot_id} ({slot.slot_type.value}). "
            f"The lot now has {len(self.agent.lot.slots)} slots — "
            "see it on the map and in the Vehicles registry.")
        self.refresh()

    def _admin_remove_slot(self, force: bool = False) -> None:
        if not self._require_admin():
            return
        if not self.selected_slot_id:
            self._set_status("Select a slot to remove first.", error=True)
            return
        slot = self.agent.lot.slots.get(self.selected_slot_id)
        if slot and slot.assigned_vehicle_id and force:
            if not messagebox.askyesno(
                    "ParkMind AI — Admin",
                    f"Force-remove slot {slot.slot_id} and evict vehicle "
                    f"{slot.assigned_vehicle_id}?"):
                return
        try:
            removed = self.agent.remove_slot(self.selected_slot_id,
                                             force=force)
        except ParkMindError as exc:
            self._show_error(exc)
            return
        self.parked.pop(removed.slot_id, None)
        self.selected_slot_id = None
        self._set_status(
            f"🗑 Admin removed slot {removed.slot_id}. "
            f"The lot now has {len(self.agent.lot.slots)} slots.")
        self.refresh()

    def _admin_clear_all(self) -> None:
        if not self._require_admin():
            return
        cleared = self.agent.clear_all_vehicles()
        self.parked.clear()
        self._set_status(f"🧹 Admin cleared the lot: {cleared} car(s) "
                         "removed, every slot is free.")
        self.refresh()

    def _admin_fill_random(self) -> None:
        if not self.admin_unlocked:
            self._set_status("Admin is locked — unlock with PIN 1234.",
                             error=True)
            return
        added = 0
        for _ in range(6):
            vehicle = self._random_vehicle()
            if vehicle is None:
                break
            if self._arrive(vehicle):
                added += 1
        if added:
            self._set_status(f"🎲 {added} random car(s) driving in…")

    # ------------------------------------------------------------------
    # Cameras tab: ANPR plate scanner + CCTV feeds + slot sensors
    # ------------------------------------------------------------------
    def _build_cameras_tab(self, tab) -> None:
        scanner = self._section(tab, "📷  ANPR PLATE SCANNER — GATE")
        self.scan_plate_var = tk.StringVar(value="— — —")
        tk.Label(scanner, textvariable=self.scan_plate_var, bg="#0f172a",
                 fg="#facc15", font=("Consolas", 20, "bold"),
                 padx=14, pady=6).pack(fill="x")
        self.scan_detail_var = tk.StringVar(
            value="Scanner ready. It reads every plate at the gate, "
                  "opens the barrier and logs entry/exit.")
        tk.Label(scanner, textvariable=self.scan_detail_var, bg=PANEL,
                 fg=MUTED, font=("Segoe UI", 9), wraplength=340,
                 justify="left", anchor="w").pack(fill="x", pady=(6, 0))

        cctv = self._section(tab, "🎥  CCTV CAMERAS (LIVE)")
        self.camera_canvases: Dict[str, tk.Canvas] = {}
        grid = tk.Frame(cctv, bg=PANEL)
        grid.pack(fill="x")
        for index, (key, title) in enumerate((
                ("gate", "CAM 1 · Gate"), ("overview", "CAM 2 · Overview"),
                ("north", "CAM 3 · Rows A-B"), ("south", "CAM 4 · Rows C-D"))):
            cell = tk.Frame(grid, bg=PANEL)
            cell.grid(row=index // 2, column=index % 2, padx=3, pady=3,
                      sticky="ew")
            tk.Label(cell, text=title, bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 8, "bold")).pack(anchor="w")
            canvas = tk.Canvas(cell, width=168, height=96, bg="#0b1220",
                               highlightthickness=1,
                               highlightbackground=PANEL_EDGE)
            canvas.pack()
            self.camera_canvases[key] = canvas
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        sensors = self._section(tab, "📡  SLOT SENSORS")
        self.sensor_frame = tk.Frame(sensors, bg=PANEL)
        self.sensor_frame.pack(fill="x")
        self.sensor_labels: Dict[str, tk.Label] = {}

        log = self._section(tab, "🧾  SCANNER / SECURITY LOG")
        self.scanner_log_text = tk.Text(
            log, height=5, wrap="word", bg=PANEL, fg=TEXT, relief="flat",
            font=("Segoe UI", 8), state="disabled")
        self.scanner_log_text.pack(fill="x")

    def _scan_plate(self, vehicle_id: str, direction: str,
                    slot_id: str) -> None:
        confidence = random.randint(94, 99)
        action = "ENTRY" if direction == "in" else "EXIT"
        self.last_scan = {"plate": vehicle_id, "action": action,
                          "slot": slot_id}
        if hasattr(self, "scan_plate_var"):
            self.scan_plate_var.set(vehicle_id)
            self.scan_detail_var.set(
                f"📷 ANPR {action}: plate {vehicle_id} read with "
                f"{confidence}% confidence → slot {slot_id} · "
                "barrier OPEN · " + time.strftime("%H:%M:%S"))
        event = (f"[{time.strftime('%H:%M:%S')}] 📷 {action} {vehicle_id} "
                 f"({confidence}%) slot {slot_id}")
        self.scanner_events.append(event)
        self.scanner_events = self.scanner_events[-40:]
        if hasattr(self, "scanner_log_text"):
            self.scanner_log_text.configure(state="normal")
            self.scanner_log_text.delete("1.0", "end")
            self.scanner_log_text.insert(
                "end", "\n".join(reversed(self.scanner_events)))
            self.scanner_log_text.configure(state="disabled")

    def _refresh_sensors(self) -> None:
        if not hasattr(self, "sensor_frame"):
            return
        slots = self.agent.lot.sorted_slots()
        if set(self.sensor_labels) != {s.slot_id for s in slots}:
            for label in self.sensor_labels.values():
                label.destroy()
            self.sensor_labels = {}
            for index, slot in enumerate(slots):
                label = tk.Label(self.sensor_frame, text=slot.slot_id,
                                 font=("Segoe UI", 7, "bold"), width=5,
                                 padx=2, pady=2)
                label.grid(row=index // 5, column=index % 5,
                           padx=2, pady=2, sticky="ew")
                self.sensor_labels[slot.slot_id] = label
            for col in range(5):
                self.sensor_frame.columnconfigure(col, weight=1)
        for slot in slots:
            label = self.sensor_labels[slot.slot_id]
            if slot.status == SlotStatus.OCCUPIED:
                label.configure(bg="#7f1d1d", fg="#fecaca")
            elif slot.status == SlotStatus.ASSIGNED:
                label.configure(bg="#1e3a5f", fg="#bae6fd")
            elif slot.status == SlotStatus.AVAILABLE:
                label.configure(bg="#14532d", fg="#bbf7d0")
            else:
                label.configure(bg="#713f12", fg="#fde68a")

    def _draw_cameras(self) -> None:
        if not hasattr(self, "camera_canvases"):
            return
        lot = self.agent.lot
        stamp = time.strftime("%H:%M:%S")
        for key, canvas in self.camera_canvases.items():
            canvas.delete("all")
            canvas.create_rectangle(0, 0, 168, 104, fill="#0b1220",
                                    outline="")
            canvas.create_oval(6, 6, 14, 14, fill=RED, outline="")
            canvas.create_text(18, 10, anchor="w", text="REC", fill=RED,
                               font=("Segoe UI", 7, "bold"))
            canvas.create_text(162, 10, anchor="e", text=stamp,
                               fill="#94a3b8", font=("Consolas", 7))
            if key == "gate":
                canvas.create_rectangle(14, 34, 154, 92, fill="#1e293b",
                                        outline="#334155")
                plate = self.last_scan.get("plate", "— — —")
                canvas.create_text(84, 48, text="ANPR GATE", fill=MUTED,
                                   font=("Segoe UI", 8, "bold"))
                canvas.create_text(84, 68, text=plate, fill="#facc15",
                                   font=("Consolas", 15, "bold"))
                barrier = "BARRIER OPEN" if self.moving else "BARRIER CLOSED"
                canvas.create_text(
                    84, 86, text=barrier,
                    fill=GREEN if self.moving else AMBER,
                    font=("Segoe UI", 8, "bold"))
                if self.moving:
                    car = self.moving[0]
                    canvas.create_text(
                        84, 26, text=f"{car.vehicle_id} driving "
                                     f"{'in' if car.direction == 'in' else 'out'}…",
                        fill=TEXT, font=("Segoe UI", 8))
            else:
                rows = range(lot.rows) if key == "overview" else (
                    range(0, min(4, lot.rows)) if key == "north"
                    else range(4, lot.rows))
                rows = list(rows)
                if not rows:
                    continue
                cell_w = 156 / lot.cols
                cell_h = 76 / max(len(rows), 1)
                for r_index, row in enumerate(rows):
                    for col in range(lot.cols):
                        x0 = 6 + col * cell_w
                        y0 = 20 + r_index * cell_h
                        slot = lot.slot_at((row, col))
                        if slot is None:
                            fill = "#16233a"
                        elif slot.status == SlotStatus.OCCUPIED:
                            parked = self.parked.get(slot.slot_id)
                            fill = parked.color if parked else RED
                        elif slot.status == SlotStatus.ASSIGNED:
                            fill = ACCENT
                        elif slot.status == SlotStatus.AVAILABLE:
                            fill = "#14532d"
                        else:
                            fill = AMBER
                        canvas.create_rectangle(
                            x0 + 1, y0 + 1, x0 + cell_w - 1,
                            y0 + cell_h - 1, fill=fill, outline="")
                if self.moving and key == "overview":
                    car = self.moving[0]
                    mx = 6 + (car.x - MARGIN_X) / (lot.cols * CELL_W) * 156
                    my = 20 + (car.y - MARGIN_Y) / (
                        lot.rows * self.cell_h) * 76
                    canvas.create_oval(mx - 4, my - 4, mx + 4, my + 4,
                                       fill="#facc15", outline="#ffffff")

    # ------------------------------------------------------------------
    # State helpers
    # ------------------------------------------------------------------
    def _sync_parked_from_lot(self) -> None:
        self.parked = {}
        for slot in self.agent.lot.sorted_slots():
            if slot.status == SlotStatus.OCCUPIED and slot.assigned_vehicle_id:
                minutes_ago = 15 + (sum(ord(c) for c in
                                        slot.assigned_vehicle_id) % 165)
                self.parked[slot.slot_id] = ParkedVehicle(
                    vehicle_id=slot.assigned_vehicle_id,
                    vehicle_type=SLOT_TO_VEHICLE[slot.slot_type],
                    color=color_for(slot.assigned_vehicle_id),
                    parked_at=time.time() - minutes_ago * 60,
                )

    def _log(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self._activity.append(f"[{stamp}] {message}")
        self._activity = self._activity[-80:]
        if hasattr(self, "log_text"):
            self.log_text.configure(state="normal")
            self.log_text.delete("1.0", "end")
            self.log_text.insert("end", "\n".join(self._activity))
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

    def _set_status(self, message: str, error: bool = False) -> None:
        self.status_var.set(message)
        self._log(("⚠ " if error else "") + message)

    def _show_error(self, exc: Exception) -> None:
        self._set_status(str(exc), error=True)
        messagebox.showerror("ParkMind AI", str(exc))
        self.refresh()

    def _tick_clock(self) -> None:
        self.clock_var.set(time.strftime("%a %d %b  •  %H:%M:%S"))
        self._clock_job = self.root.after(1000, self._tick_clock)

    @property
    def cell_h(self) -> float:
        """Bay height shrinks as admin-added rows grow the lot."""
        available = CANVAS_H - MARGIN_Y - 14
        return max(34.0, min(float(CELL_H), available / self.agent.lot.rows))

    # ------------------------------------------------------------------
    # Drawing the lot
    # ------------------------------------------------------------------
    def refresh(self) -> None:
        counts = self.agent.lot.counts_by_status()
        metrics = self.agent.metrics()
        self.kpi_vars["available"].set(str(counts["available"]))
        self.kpi_vars["occupied"].set(str(counts["occupied"]))
        self.kpi_vars["assigned"].set(str(counts["assigned"]))
        self.kpi_vars["reserved"].set(str(counts["reserved"]))
        self.kpi_vars["utilization"].set(f"{metrics.utilization:.0%}")
        self.kpi_vars["success"].set(
            f"{metrics.successes}/{metrics.attempts}")
        self.analytics_var.set(
            f"Attempts {metrics.attempts} · success {metrics.successes}"
            f" ({metrics.success_rate:.0%}) · avg route "
            f"{metrics.average_route_distance:.1f} moves\n"
            f"BFS nodes {metrics.bfs_nodes_expanded}"
            f" ({metrics.bfs_runs} runs) · A* nodes "
            f"{metrics.astar_nodes_expanded} ({metrics.astar_runs} runs)"
        )
        if self.selected_slot_id:
            slot = self.agent.lot.slots.get(self.selected_slot_id)
            if slot:
                holder = (f" · {slot.assigned_vehicle_id}"
                          if slot.assigned_vehicle_id else "")
                self.selected_var.set(
                    f"Slot {slot.slot_id} — {slot.slot_type.value} bay, "
                    f"{slot.status.value.upper()}{holder}")
        if hasattr(self, "path_target_combo"):
            self.path_target_combo.configure(
                values=[s.slot_id for s in self.agent.lot.sorted_slots()])
        self._refresh_registry()
        self._refresh_admin_state()
        self._refresh_sensors()
        self._draw()
        self._draw_cameras()

    def _draw(self) -> None:
        canvas = self.canvas
        lot = self.agent.lot
        canvas.delete("all")

        # Sign + asphalt
        canvas.create_text(MARGIN_X, 14, anchor="w",
                           text=f"PARKMIND  PARKING  —  {len(lot.slots)} SLOTS",
                           fill=TEXT, font=("Segoe UI", 13, "bold"))
        canvas.create_text(CANVAS_W - MARGIN_X, 14, anchor="e",
                           text="ENTRY / EXIT  ▼  bottom-left gate",
                           fill=MUTED, font=("Segoe UI", 9))
        canvas.create_rectangle(MARGIN_X - 6, MARGIN_Y - 6,
                                CANVAS_W - MARGIN_X + 6,
                                MARGIN_Y + lot.rows * self.cell_h + 6,
                                fill=ASPHALT, outline=PANEL_EDGE, width=2)

        # Aisles (driving lanes) with dashed centre lines + direction arrows
        for row in range(lot.rows):
            y0 = MARGIN_Y + row * self.cell_h
            if row % 2 == 1:                       # aisle rows 1,3,5,7
                canvas.create_rectangle(
                    MARGIN_X, y0, MARGIN_X + lot.cols * CELL_W, y0 + self.cell_h,
                    fill=AISLE, outline="")
                mid_y = y0 + self.cell_h / 2
                for x in range(MARGIN_X + 14,
                               MARGIN_X + lot.cols * CELL_W - 10, 34):
                    canvas.create_line(x, mid_y, x + 18, mid_y,
                                       fill="#facc15", width=2)
                for col in (3, 6, 9):
                    cx, cy = cell_center(row, col, self.cell_h)
                    canvas.create_polygon(
                        cx + 14, cy, cx - 8, cy - 9, cx - 8, cy + 9,
                        fill="#64748b", outline="")
        # Left driving corridor
        canvas.create_rectangle(MARGIN_X, MARGIN_Y,
                                MARGIN_X + CELL_W,
                                MARGIN_Y + lot.rows * self.cell_h,
                                fill=AISLE, outline="")
        for row in range(lot.rows):
            cx, cy = cell_center(row, 0, self.cell_h)
            canvas.create_polygon(cx, cy - 14, cx - 9, cy + 8, cx + 9, cy + 8,
                                  fill="#64748b", outline="")

        # Divider pillars between bays
        for row, col in lot.obstacles:
            x0 = MARGIN_X + col * CELL_W + 26
            y0 = MARGIN_Y + row * self.cell_h + 6
            canvas.create_rectangle(x0, y0, x0 + CELL_W - 52, y0 + self.cell_h - 20,
                                    fill="#14532d", outline="#166534")
            canvas.create_oval(x0 + 6, y0 + 8, x0 + CELL_W - 58,
                               y0 + self.cell_h - 28, fill="#22c55e", outline="")

        # Parking bays
        for slot in lot.sorted_slots():
            row, col = slot.position
            x0 = MARGIN_X + col * CELL_W + 5
            y0 = MARGIN_Y + row * self.cell_h + 4
            x1 = MARGIN_X + (col + 1) * CELL_W - 5
            y1 = MARGIN_Y + (row + 1) * self.cell_h - 4
            selected = slot.slot_id == self.selected_slot_id
            canvas.create_rectangle(
                x0, y0, x1, y1, fill=STATUS_FILL[slot.status],
                outline="#ffffff" if selected else STATUS_EDGE[slot.status],
                width=3 if selected else 2)
            # Bay markings: white side lines, open at the aisle side.
            canvas.create_line(x0 + 3, y0 + 3, x0 + 3, y1 - 3,
                               fill=BAY_LINE, width=2)
            canvas.create_line(x1 - 3, y0 + 3, x1 - 3, y1 - 3,
                               fill=BAY_LINE, width=2)
            canvas.create_line(x0 + 3, y0 + 3, x1 - 3, y0 + 3,
                               fill=BAY_LINE, width=2)
            parked = self.parked.get(slot.slot_id)
            if parked and slot.status == SlotStatus.OCCUPIED:
                cx, cy = cell_center(row, col, self.cell_h)
                self._draw_car(cx, cy + 6, -90, parked.vehicle_type,
                               parked.color)
                canvas.create_text(cx, y1 - 8,
                                   text=parked.vehicle_id[:12],
                                   fill="#ffffff",
                                   font=("Segoe UI", 7, "bold"))
            elif slot.status == SlotStatus.AVAILABLE:
                cx, cy = cell_center(row, col, self.cell_h)
                canvas.create_text(cx, cy + 8, text="P", fill=GREEN,
                                   font=("Segoe UI", 20, "bold"))
                canvas.create_text(cx, y1 - 9, text="FREE", fill=GREEN,
                                   font=("Segoe UI", 7, "bold"))
            elif slot.status == SlotStatus.ASSIGNED:
                cx, cy = cell_center(row, col, self.cell_h)
                canvas.create_text(cx, cy + 6, text="▼", fill=ACCENT,
                                   font=("Segoe UI", 16, "bold"))
                canvas.create_text(cx, y1 - 9,
                                   text=(slot.assigned_vehicle_id or "")[:10],
                                   fill=ACCENT, font=("Segoe UI", 7, "bold"))
            else:
                cx, cy = cell_center(row, col, self.cell_h)
                canvas.create_text(cx, cy + 8,
                                   text=slot.status.value.upper(),
                                   fill=STATUS_EDGE[slot.status],
                                   font=("Segoe UI", 9, "bold"))
            canvas.create_rectangle(x0 + 2, y0 + 1, x1 - 2, y0 + 14,
                                    fill="#0f172a", outline="")
            canvas.create_text((x0 + x1) / 2, y0 + 7,
                               text=f"{slot.slot_id} · "
                                    f"{SLOT_TYPE_LABEL[slot.slot_type]}",
                               fill=TEXT, font=("Segoe UI", 8, "bold"))

        # Entry / exit gate with barrier arm
        gx, gy = cell_center(*lot.entry, self.cell_h)
        canvas.create_rectangle(gx - 36, gy - 28, gx + 36, gy + 28,
                                fill="#052e16", outline=GREEN, width=2)
        gate_open = bool(self.moving)
        arm_angle = -55 if gate_open else 0
        arm_end = (gx - 30 + 58 * math.cos(math.radians(arm_angle)),
                   gy + 2 + 58 * math.sin(math.radians(arm_angle)))
        canvas.create_line(gx - 30, gy + 2, arm_end[0], arm_end[1],
                           fill="#f8fafc", width=6, capstyle="round")
        canvas.create_line(gx - 30, gy + 2, arm_end[0], arm_end[1],
                           fill=RED, width=6, dash=(10, 10), capstyle="round")
        canvas.create_oval(gx - 36, gy - 4, gx - 24, gy + 8,
                           fill="#f8fafc", outline=RED, width=2)
        canvas.create_text(gx + 8, gy - 18, text="ENTRY", fill=GREEN,
                           font=("Segoe UI", 9, "bold"))
        canvas.create_text(gx + 8, gy + 20, text="EXIT", fill=AMBER,
                           font=("Segoe UI", 8, "bold"))

        # Explored cells (search animation) under the paths.
        explored = self.algorithm_paths.get(self.explored_algorithm)
        if explored is not None and self.explored_upto > 0:
            for row, col in explored.visited[:self.explored_upto]:
                x0 = MARGIN_X + col * CELL_W + 8
                y0 = MARGIN_Y + row * self.cell_h + 6
                canvas.create_rectangle(
                    x0, y0, x0 + CELL_W - 16, y0 + self.cell_h - 12,
                    fill=PATH_COLORS[self.explored_algorithm],
                    stipple="gray50", outline="")
        # Top-3 candidate slot paths (dashed, ranked).
        for rank, cand in enumerate(self.candidate_paths):
            self._draw_path_line(cand.path, CANDIDATE_COLORS[rank % 3],
                                 offset=(rank - 1) * 7, width=3,
                                 dash=(8, 5))
            if cand.path:
                lx, ly = cell_center(*cand.path[-1], self.cell_h)
                canvas.create_rectangle(lx - 34, ly - 30, lx + 34, ly - 14,
                                        fill="#0f172a", outline="")
                canvas.create_text(
                    lx, ly - 22,
                    text=f"#{rank + 1} {cand.slot_id} U={cand.utility:.0f}",
                    fill=CANDIDATE_COLORS[rank % 3],
                    font=("Segoe UI", 8, "bold"))
        # BFS and A* paths to the target slot, offset so both
        # coloured lines stay visible even where routes overlap.
        offsets = {"bfs": -7, "astar": 7}
        for algo in ALGORITHMS:
            result = self.algorithm_paths.get(algo)
            if result is None or not result.found:
                continue
            visible = getattr(self, "path_visibility", {}).get(algo)
            if visible is not None and not visible.get():
                continue
            self._draw_path_line(result.path, PATH_COLORS[algo],
                                 offset=offsets[algo], width=3)

        # Route of the car currently driving (dotted guide line)
        if self.moving:
            active = self.moving[0]
            pts: List[float] = []
            for px, py in active.waypoints:
                pts.extend([px, py])
            if len(pts) >= 4:
                canvas.create_line(*pts, fill="#fb923c", width=3,
                                   dash=(2, 7), capstyle="round")
            # Queued cars wait at the gate / in their bay; draw the active
            # car last so it is always on top.
            self._draw_car(active.x, active.y, active.angle,
                           active.vehicle_type, active.color,
                           active.vehicle_id)

    def _draw_car(self, cx: float, cy: float, angle: float,
                  vehicle_type: VehicleType, color: str,
                  vehicle_id: str = "", small_label: bool = False) -> None:
        canvas = self.canvas
        if vehicle_type == VehicleType.MOTORCYCLE:
            length, width = 30, 13
        elif vehicle_type == VehicleType.SUV:
            length, width = 44, 29
        else:
            length, width = 42, 26
        scale = min(1.0, self.cell_h / 60.0)
        length, width = length * scale, width * scale
        hl, hw = length / 2, width / 2
        body_color = "#f8fafc" if vehicle_type == VehicleType.EMERGENCY \
            else color

        # Shadow
        canvas.create_polygon(
            rotate([(-hl + 3, -hw + 4), (hl + 3, -hw + 4),
                    (hl + 3, hw + 4), (-hl + 3, hw + 4)], cx, cy, angle),
            fill="#0b1220", outline="")
        # Wheels
        for wx, wy in ((-hl + 9, -hw), (hl - 11, -hw),
                       (-hl + 9, hw), (hl - 11, hw)):
            canvas.create_polygon(
                rotate([(wx - 6, wy - 3), (wx + 6, wy - 3),
                        (wx + 6, wy + 3), (wx - 6, wy + 3)], cx, cy, angle),
                fill="#111827", outline="")
        # Body (tapered nose)
        canvas.create_polygon(
            rotate([(-hl, -hw + 4), (hl - 10, -hw), (hl, -hw + 7),
                    (hl, hw - 7), (hl - 10, hw), (-hl, hw - 4)],
                   cx, cy, angle),
            fill=body_color, outline="#0f172a", width=2, smooth=True)
        # Cabin / windshield
        canvas.create_polygon(
            rotate([(-hl + 12, -hw + 5), (hl - 18, -hw + 5),
                    (hl - 12, hw - 5), (-hl + 12, hw - 5)], cx, cy, angle),
            fill="#bae6fd", outline="#0f172a", width=1, smooth=True)
        canvas.create_polygon(
            rotate([(-hl + 16, -hw + 6), (2, -hw + 6),
                    (2, hw - 6), (-hl + 16, hw - 6)], cx, cy, angle),
            fill="#1e3a5f", outline="")
        # Headlights
        for hy in (-hw + 6, hw - 6):
            hx, hy2 = rotate([(hl - 3, hy)], cx, cy, angle)
            canvas.create_oval(hx - 3, hy2 - 3, hx + 3, hy2 + 3,
                               fill="#fef08a", outline="")
        if vehicle_type == VehicleType.EMERGENCY:
            # Red cross + flashing light bar
            cross_x, cross_y = rotate([(-13, 0)], cx, cy, angle)
            for pts in ([(-3, -9), (3, -9), (3, 9), (-3, 9)],
                        [(-9, -3), (9, -3), (9, 3), (-9, 3)]):
                canvas.create_polygon(rotate(pts, cross_x, cross_y, angle),
                                      fill=RED, outline="")
            flash = int(time.time() * 3) % 2 == 0
            for offset, colour in ((-8, RED if flash else "#7f1d1d"),
                                   (8, "#2563eb" if flash else "#1e3a8a")):
                lx, ly = rotate([(6, offset)], cx, cy, angle)
                canvas.create_oval(lx - 5, ly - 5, lx + 5, ly + 5,
                                   fill=colour, outline="#ffffff")
        if vehicle_id:
            canvas.create_text(
                cx, cy + (24 if small_label else 26),
                text=vehicle_id[:12], fill="#ffffff",
                font=("Segoe UI", 7, "bold"),
                # dark halo via a shadow copy underneath
            )

    # ------------------------------------------------------------------
    # Animation engine: one car drives at a time, others queue
    # ------------------------------------------------------------------
    def _queue_movement(self, moving: MovingVehicle) -> None:
        self.moving.append(moving)
        if self._tick_job is None:
            self._tick_job = self.root.after(16, self._animate)

    def _animate(self) -> None:
        self._tick_job = None
        if not self.moving:
            self.refresh()
            return
        car = self.moving[0]
        car.started = True
        speed = 200.0 * self.speed_var.get()      # pixels per second
        step = speed * 0.016
        if car.target_index < len(car.waypoints):
            tx, ty = car.waypoints[car.target_index]
            dx, dy = tx - car.x, ty - car.y
            dist = math.hypot(dx, dy)
            # A departing car reverses out of its bay (first leg) while
            # still facing into the bay, like a real driver.
            reversing = car.direction == "out" and car.target_index == 1
            if dist > 1 and not reversing:
                target_angle = math.degrees(math.atan2(dy, dx))
                car.angle = angle_lerp(car.angle, target_angle, 7.0)
            if dist <= step:
                car.x, car.y = tx, ty
                car.target_index += 1
            else:
                car.x += dx / dist * step
                car.y += dy / dist * step
            self._draw()
            self._frame += 1
            if self._frame % 6 == 0:
                self._draw_cameras()
            self._tick_job = self.root.after(16, self._animate)
            return
        # Journey finished.
        self.moving.popleft()
        if car.direction == "in":
            try:
                slot = self.agent.mark_occupied(car.vehicle_id)
                self.parked[slot.slot_id] = ParkedVehicle(
                    car.vehicle_id, car.vehicle_type, car.color)
                self._log(f"✅ {car.vehicle_id} parked in {slot.slot_id}.")
            except ParkMindError:
                pass  # lot was reset mid-drive; nothing to park
        else:
            self._log(f"👋 {car.vehicle_id} left the lot — "
                      f"slot {car.slot_id} is free.")
        self.refresh()
        if self.moving:
            self._tick_job = self.root.after(16, self._animate)

    def _waypoints(self, cells: Tuple[Tuple[int, int], ...],
                   extra_start: Optional[Tuple[float, float]] = None,
                   extra_end: Optional[Tuple[float, float]] = None,
                   ) -> List[Tuple[float, float]]:
        points = [cell_center(r, c, self.cell_h) for r, c in cells]
        # Parked cars sit slightly low in the bay; match that position.
        if points:
            points[-1] = (points[-1][0], points[-1][1] + 6)
        if extra_start:
            points.insert(0, extra_start)
        if extra_end:
            points.append(extra_end)
        # Drop duplicate consecutive points.
        cleaned: List[Tuple[float, float]] = []
        for point in points:
            if not cleaned or math.hypot(point[0] - cleaned[-1][0],
                                         point[1] - cleaned[-1][1]) > 2:
                cleaned.append(point)
        return cleaned

    # ------------------------------------------------------------------
    # Arrival / departure actions
    # ------------------------------------------------------------------
    def _read_vehicle(self) -> Vehicle:
        raw = self.priority_var.get().strip()
        try:
            priority = int(raw)
        except ValueError as exc:
            raise ParkMindError(
                "Priority must be a whole number from 1 (highest) to 5 "
                f"(lowest). You entered {raw!r}.") from exc
        return Vehicle(
            vehicle_id=self.vehicle_id_var.get(),
            vehicle_type=self.vehicle_type_var.get(),
            priority=priority,
            accessible_authorized=self.accessible_var.get(),
            reservation_authorized=self.reservation_var.get(),
        )

    def _arrive(self, vehicle: Vehicle) -> bool:
        """Allocate with the agent, then animate the car driving in."""
        try:
            self.candidate_paths = self.agent.candidate_paths(
                vehicle, self.algorithm_var.get(), limit=3)
        except ParkMindError:
            self.candidate_paths = []
        try:
            result = self.agent.allocate(vehicle, self.algorithm_var.get())
        except ParkMindError as exc:
            self._show_error(exc)
            return False
        if not result.success or not result.slot_id:
            self._set_status(result.explanation, error=True)
            self.refresh()
            return False
        gate_x, gate_y = cell_center(*self.agent.lot.entry, self.cell_h)
        waypoints = self._waypoints(
            result.path, extra_start=(gate_x, gate_y + 50))
        self.selected_slot_id = result.slot_id
        self._queue_movement(MovingVehicle(
            vehicle_id=vehicle.vehicle_id,
            vehicle_type=VehicleType.parse(vehicle.vehicle_type),
            color=color_for(vehicle.vehicle_id),
            slot_id=result.slot_id, direction="in",
            waypoints=waypoints, route_cells=result.path, angle=-90))
        self._scan_plate(vehicle.vehicle_id, "in", result.slot_id)
        self._set_algorithm_paths(result.slot_id)
        comparison = self.agent.compare_algorithms(result.slot_id)
        self._set_status(
            f"🚗 {vehicle.vehicle_id} → slot {result.slot_id} "
            f"(utility {result.utility:.0f}, {result.distance} moves, "
            f"{result.algorithm.upper()}; BFS {comparison['bfs'].length} "
            f"moves/{comparison['bfs'].nodes_expanded} nodes vs A* "
            f"{comparison['astar'].length} moves/"
            f"{comparison['astar'].nodes_expanded} nodes). Driving in…")
        self.refresh()
        return True

    def _arrive_from_form(self) -> None:
        try:
            vehicle = self._read_vehicle()
        except ParkMindError as exc:
            self._show_error(exc)
            return
        if self._arrive(vehicle):
            self._vehicle_counter += 1
            self.vehicle_id_var.set(f"V{self._vehicle_counter}")

    def _random_vehicle(self) -> Optional[Vehicle]:
        """A random vehicle that at least one free slot can accept."""
        free_types = [slot.slot_type for slot in self.agent.lot.sorted_slots()
                      if slot.status == SlotStatus.AVAILABLE]
        if not free_types:
            return None
        slot_type = random.choice(free_types)
        self._vehicle_counter += 1
        plate = (f"{random.choice(['LEA', 'ICT', 'RWP', 'KHI', 'LHR'])}-"
                 f"{random.randint(100, 999)}")
        return Vehicle(
            vehicle_id=plate,
            vehicle_type=SLOT_TO_VEHICLE[slot_type],
            priority=random.randint(1, 5),
            accessible_authorized=slot_type == SlotType.ACCESSIBLE,
        )

    def _random_arrive(self) -> None:
        vehicle = self._random_vehicle()
        if vehicle is None:
            self._set_status("Lot is full — no free slot for a new car.",
                             error=True)
            self.refresh()
            return
        self._arrive(vehicle)

    def _depart_slot(self, slot_id: str) -> bool:
        slot = self.agent.lot.slots.get(slot_id)
        if slot is None:
            return False
        if slot.status == SlotStatus.ASSIGNED:
            self._set_status(
                f"{slot.assigned_vehicle_id} is still driving into "
                f"{slot_id} — wait until it parks, then send it out.",
                error=True)
            return False
        if slot.status != SlotStatus.OCCUPIED:
            self._set_status(
                f"Slot {slot_id} is {slot.status.value} — there is no "
                "parked car to send out.", error=True)
            self.refresh()
            return False
        if any(car.slot_id == slot_id and car.direction == "out"
               for car in self.moving):
            self._set_status(f"The car in {slot_id} is already leaving.",
                             error=True)
            return False
        parked = self.parked.get(slot_id)
        vehicle_id = slot.assigned_vehicle_id or slot_id
        vehicle_type = parked.vehicle_type if parked else \
            SLOT_TO_VEHICLE[slot.slot_type]
        colour = parked.color if parked else color_for(vehicle_id)
        # Route back to the gate (same aisles, reverse direction).
        route = find_path(self.agent.lot.rows, self.agent.lot.cols,
                          self.agent.lot.entry, slot.position,
                          self.agent.lot.route_obstacles(slot_id),
                          self.algorithm_var.get())
        cells = tuple(reversed(route.path)) if route.found else \
            (slot.position, self.agent.lot.entry)
        gate_x, gate_y = cell_center(*self.agent.lot.entry, self.cell_h)
        start = cell_center(*slot.position, self.cell_h)
        waypoints = self._waypoints(cells, extra_end=(gate_x, gate_y + 50))
        waypoints[0] = (start[0], start[1] + 6)
        try:
            self.agent.release_slot(slot_id)
        except ParkMindError as exc:
            self._show_error(exc)
            return False
        self.parked.pop(slot_id, None)
        self.selected_slot_id = slot_id
        self._queue_movement(MovingVehicle(
            vehicle_id=vehicle_id, vehicle_type=vehicle_type, color=colour,
            slot_id=slot_id, direction="out", waypoints=waypoints,
            route_cells=cells, angle=-90))
        self._scan_plate(vehicle_id, "out", slot_id)
        self.candidate_paths = []
        self._set_algorithm_paths(slot_id)
        self._set_status(f"🚙 {vehicle_id} is leaving slot {slot_id}…")
        self.refresh()
        return True

    def _depart_selected(self) -> None:
        if not self.selected_slot_id:
            self._set_status("Click a parked car / slot first, then press "
                             "“Car Leaves”.", error=True)
            return
        self._depart_slot(self.selected_slot_id)

    def _random_depart(self) -> None:
        occupied = [s.slot_id for s in self.agent.lot.sorted_slots()
                    if s.status == SlotStatus.OCCUPIED]
        if not occupied:
            self._set_status("No parked cars to send out.", error=True)
            self.refresh()
            return
        self._depart_slot(random.choice(occupied))

    # ------------------------------------------------------------------
    # Auto traffic: cars keep coming and going by themselves
    # ------------------------------------------------------------------
    def _toggle_auto(self) -> None:
        self._auto_on = not self._auto_on
        if self._auto_on:
            self.auto_button.configure(
                text="⏸  STOP AUTO TRAFFIC", bg="#b91c1c")
            self.live_var.set("●  AUTO TRAFFIC")
            self._set_status("Auto traffic ON — cars will arrive and leave "
                             "on their own. Watch the gate!")
            self._auto_job = self.root.after(600, self._auto_step)
        else:
            self.auto_button.configure(
                text="▶  START AUTO TRAFFIC  (cars come & go)",
                bg="#1d4ed8")
            self.live_var.set("●  LIVE")
            if self._auto_job:
                self.root.after_cancel(self._auto_job)
                self._auto_job = None
            self._set_status("Auto traffic stopped.")
        self.refresh()

    def _auto_step(self) -> None:
        self._auto_job = None
        if not self._auto_on:
            return
        counts = self.agent.lot.counts_by_status()
        occupied = counts["occupied"]
        free = counts["available"]
        # Keep the lot lively but never jammed: mostly arrivals while
        # there is room, mostly departures when nearly full.
        if free == 0 or (occupied >= 15 and random.random() < 0.75):
            self._random_depart()
        elif occupied == 0 or random.random() < 0.62:
            self._random_arrive()
        else:
            self._random_depart()
        delay = int(2600 / max(self.speed_var.get(), 0.4))
        self._auto_job = self.root.after(delay, self._auto_step)

    # ------------------------------------------------------------------
    # Other actions
    # ------------------------------------------------------------------
    def _compare_baseline(self) -> None:
        try:
            vehicle = self._read_vehicle()
            comparison = self.agent.compare_with_baseline(
                vehicle, self.algorithm_var.get(), record_history=True)
        except ParkMindError as exc:
            self._show_error(exc)
            return
        self._set_status("Baseline check (nothing allocated): "
                         + comparison.explanation)
        self.refresh()

    def _set_selected_status(self, status: SlotStatus) -> None:
        if not self.selected_slot_id:
            self._set_status("Click a slot on the lot first.", error=True)
            return
        try:
            slot = self.agent.set_slot_status(self.selected_slot_id, status)
        except ParkMindError as exc:
            self._show_error(exc)
            return
        self._set_status(f"Slot {slot.slot_id} set to {slot.status.value}.")
        self.refresh()

    def _reset(self, sample_state: bool) -> None:
        if self._tick_job:
            self.root.after_cancel(self._tick_job)
            self._tick_job = None
        self.moving.clear()
        self.algorithm_paths = {}
        self.candidate_paths = []
        self.explored_upto = 0
        if self._explore_job:
            self.root.after_cancel(self._explore_job)
            self._explore_job = None
        self.scanner_events.clear()
        self.last_scan = {}
        if hasattr(self, "scan_plate_var"):
            self.scan_plate_var.set("— — —")
        self.agent.reset(sample_state=sample_state)
        self._sync_parked_from_lot()
        self.selected_slot_id = None
        self.selected_var.set("No slot selected — click one on the lot.")
        self._set_status(
            "Lot reset: 12 cars parked, 8 slots free."
            if sample_state else
            "Lot reset: empty — all 20 slots free. Send some cars in!")
        self.refresh()

    def _on_map_click(self, event: tk.Event) -> None:
        col = (event.x - MARGIN_X) // CELL_W
        row = (event.y - MARGIN_Y) // self.cell_h
        slot = self.agent.lot.slot_at((int(row), int(col)))
        if slot is not None:
            self.selected_slot_id = slot.slot_id
            if slot.assigned_vehicle_id:
                self.vehicle_id_var.set(slot.assigned_vehicle_id)
            self.refresh()


def run() -> None:
    root = tk.Tk()
    ParkMindApp(root)
    root.mainloop()


if __name__ == "__main__":
    run()
