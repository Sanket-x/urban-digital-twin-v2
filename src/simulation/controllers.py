"""Online controllers that act on a running SUMO simulation.

* :class:`MaxPressureController` - adaptive signal control after Varaiya (2013),
  "Max pressure control of a network of signalized intersections",
  Transportation Research Part C 36, doi:10.1016/j.trc.2013.08.014. At every
  signal the green phase with the largest *pressure* (vehicles on its incoming
  lanes minus vehicles on the lanes they feed) is served. Practical safeguards:
  a minimum green, decisions only every ``period`` seconds after it, a switching
  threshold (hysteresis), a yellow transition and a maximum green of 90 s. The
  three tuning values are chosen on the TRAINING seeds (experiment E4).
* :class:`EmergencyVehicle` - inserts one ambulance and, optionally, pre-empts
  the signals on its route: when it is within ``PREEMPT_DISTANCE`` metres, every
  movement from its approach road turns green (so vehicles queued ahead of it can
  clear, whatever their direction) after a yellow for the other movements. A
  signal is held for at most ``PREEMPT_MAX_HOLD`` seconds.
"""
from __future__ import annotations

MAX_GREEN = 90.0
PREEMPT_DISTANCE = 150.0
PREEMPT_MAX_HOLD = 45.0
PREEMPTION_VERSION = 2       # 1 = only the ambulance's own link (could deadlock behind turning traffic)
EMERGENCY_ID = "ambulance.0"


def _green(ch: str) -> bool:
    return ch in "Gg"


def yellow_between(cur: str, nxt: str) -> str:
    """Transition state: movements losing their green show yellow, others keep their state."""
    return "".join(("y" if not _green(b) else a) if _green(a) else "r" for a, b in zip(cur, nxt))


class MaxPressureController:
    def __init__(self, ts, tls_ids, min_green: float, yellow: float, max_green: float = MAX_GREEN,
                 period: float = 1.0, threshold: float = 0.0):
        self.ts = ts
        self.min_green, self.yellow, self.max_green = float(min_green), float(yellow), float(max_green)
        self.period, self.threshold = max(float(period), 1.0), float(threshold)
        self.tls: dict[str, dict] = {}
        for tl in tls_ids:
            logic = ts.trafficlight.getAllProgramLogics(tl)[0]
            greens = []
            for ph in logic.phases:
                st = ph.state
                if "y" in st.lower() or not any(_green(c) for c in st) or st in greens:
                    continue
                greens.append(st)
            links = ts.trafficlight.getControlledLinks(tl)
            pairs = []
            for i, lk in enumerate(links):
                if lk:
                    pairs.append((i, lk[0][0], lk[0][1]))
            if len(greens) < 2:
                continue                      # nothing to choose
            self.tls[tl] = {"greens": greens, "pairs": pairs, "cur": 0, "elapsed": 0.0, "yellow_left": 0.0,
                            "next": None, "switches": 0, "next_decision": self.min_green}
            ts.trafficlight.setRedYellowGreenState(tl, greens[0])
        self.suspended: set[str] = set()

    def pressure(self, tl: str, state: str) -> float:
        n = self.ts.lane.getLastStepVehicleNumber
        p = 0.0
        seen = set()
        for i, lin, lout in self.tls[tl]["pairs"]:
            if _green(state[i]) and (lin, lout) not in seen:
                seen.add((lin, lout))
                p += n(lin) - n(lout)
        return p

    def suspend(self, tl: str) -> None:
        self.suspended.add(tl)

    def resume(self, tl: str) -> None:
        if tl in self.suspended and tl in self.tls:
            self.suspended.discard(tl)
            st = self.tls[tl]
            st.update(elapsed=0.0, yellow_left=0.0, next=None, next_decision=self.min_green)
            self.ts.trafficlight.setRedYellowGreenState(tl, st["greens"][st["cur"]])

    def step(self, dt: float) -> None:
        for tl, st in self.tls.items():
            if tl in self.suspended:
                continue
            if st["yellow_left"] > 0:
                st["yellow_left"] -= dt
                if st["yellow_left"] <= 0:
                    st["cur"], st["next"], st["elapsed"] = st["next"], None, 0.0
                    st["next_decision"] = self.min_green
                    self.ts.trafficlight.setRedYellowGreenState(tl, st["greens"][st["cur"]])
                continue
            st["elapsed"] += dt
            if st["elapsed"] < st["next_decision"]:
                continue
            st["next_decision"] = st["elapsed"] + self.period
            greens = st["greens"]
            scores = [self.pressure(tl, g) for g in greens]
            best = max(range(len(greens)), key=lambda k: scores[k])
            force = st["elapsed"] >= self.max_green
            if force and best == st["cur"]:
                best = max((k for k in range(len(greens)) if k != st["cur"]), key=lambda k: scores[k])
            if best != st["cur"] and (force or scores[best] > scores[st["cur"]] + self.threshold):
                st["next"], st["yellow_left"] = best, self.yellow
                st["switches"] += 1
                self.ts.trafficlight.setRedYellowGreenState(tl, yellow_between(greens[st["cur"]], greens[best]))

    def summary(self) -> dict:
        return {"max_pressure_signals": len(self.tls),
                "max_pressure_switches": int(sum(s["switches"] for s in self.tls.values()))}


class EmergencyVehicle:
    """One ambulance trip with optional signal pre-emption."""

    def __init__(self, ts, emergency, router, preemption_hooks=None):
        self.ts, self.em, self.router = ts, emergency, router
        self.added = False
        self.done = False
        self.route: list[str] = []
        self.preempted: dict[str, dict] = {}       # tl -> {"program", "phase", "stage", "until"}
        self.hooks = preemption_hooks              # (suspend, resume) for the max-pressure controller
        self.events: list[dict] = []
        self.preemptions = 0
        self.done_tls: set[str] = set()            # signals already served (or timed out)
        self._approach: dict[str, list[str]] = {}  # tl -> incoming edge of every link index

    def step(self, t: float) -> None:
        ts = self.ts
        if not self.added and t >= self.em.depart:
            path = self.router.shortest_path(self.em.origin, self.em.destination, use_free_flow=True)
            if path is None:
                self.events.append({"t": t, "event": "ambulance_no_route"})
                self.added = self.done = True
                return
            self.route = path
            ts.route.add("ambulance_route", path)
            ts.vehicle.add(EMERGENCY_ID, "ambulance_route", typeID="ambulance", departLane="best",
                           departSpeed="max")
            self.added = True
            self.events.append({"t": t, "event": "ambulance_depart", "edges": [path[0], path[-1]]})
            return
        if not self.added or self.done:
            return
        if EMERGENCY_ID not in ts.vehicle.getIDList():
            if t > self.em.depart + 5:
                self.done = True
                for tl in list(self.preempted):
                    self._release(tl)
                self.events.append({"t": t, "event": "ambulance_arrived"})
            return
        if not self.em.preemption:
            return
        upcoming = {}
        for tl, idx, dist, _state in ts.vehicle.getNextTLS(EMERGENCY_ID):
            if dist <= PREEMPT_DISTANCE and tl not in upcoming and tl not in self.done_tls:
                upcoming[tl] = idx
        for tl, idx in upcoming.items():
            st = self.preempted.get(tl)
            if st is not None and t - st["since"] > PREEMPT_MAX_HOLD:
                self._release(tl)
                self.done_tls.add(tl)
                self.events.append({"t": t, "event": "preemption_timeout", "tls": tl})
                continue
            self._hold_green(tl, idx, t)
        for tl in [k for k in self.preempted if k not in upcoming]:
            self._release(tl)
            self.done_tls.add(tl)

    def _approach_edges(self, tl: str) -> list[str]:
        if tl not in self._approach:
            links = self.ts.trafficlight.getControlledLinks(tl)
            self._approach[tl] = [self.ts.lane.getEdgeID(lk[0][0]) if lk else "" for lk in links]
        return self._approach[tl]

    def _hold_green(self, tl: str, idx: int, t: float) -> None:
        ts = self.ts
        cur = ts.trafficlight.getRedYellowGreenState(tl)
        app = self._approach_edges(tl)
        mine = {i for i, e in enumerate(app) if e and e == app[idx]} | {idx}
        target = "".join("G" if i in mine else "r" for i in range(len(cur)))
        st = self.preempted.get(tl)
        if st is None:
            if self.hooks:
                self.hooks[0](tl)
            st = {"program": ts.trafficlight.getProgram(tl), "stage": "yellow", "until": t + 3.0, "since": t}
            self.preempted[tl] = st
            self.preemptions += 1
            if all(_green(cur[i]) for i in mine) and all(not _green(c) for i, c in enumerate(cur) if i not in mine):
                st["stage"] = "green"
                ts.trafficlight.setRedYellowGreenState(tl, target)
            else:
                ts.trafficlight.setRedYellowGreenState(tl, "".join(
                    ("y" if _green(c) else "r") if i not in mine else (c if _green(c) else "r")
                    for i, c in enumerate(cur)))
            self.events.append({"t": t, "event": "signal_preempted", "tls": tl})
        elif st["stage"] == "yellow" and t >= st["until"]:
            st["stage"] = "green"
            ts.trafficlight.setRedYellowGreenState(tl, target)
        elif st["stage"] == "green":
            ts.trafficlight.setRedYellowGreenState(tl, target)

    def _release(self, tl: str) -> None:
        st = self.preempted.pop(tl)
        if self.hooks:
            self.hooks[1](tl)
        else:
            self.ts.trafficlight.setProgram(tl, st["program"])
