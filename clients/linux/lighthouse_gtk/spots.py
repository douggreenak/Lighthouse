"""Spot removal: circles the engine's retouch module fills from another part of the picture (heal or clone).

Free of GTK so it can be tested without a display. Coordinates are fractions of the image; a radius is a fraction of its
shorter side (the same units as the engine's `spots`, see doc/ENGINE_API.md).
"""
import math
from dataclasses import dataclass, field

from . import local_overlay as geo

MAX_SPOTS = 100
ALGOS = (("heal", "Heal"), ("clone", "Clone"))
DEFAULT_RADIUS = 0.03


@dataclass
class Spot:
    target: list
    source: list
    radius: float = DEFAULT_RADIUS
    algo: str = "heal"

    def as_dict(self):
        return {"target": list(self.target), "source": list(self.source), "radius": self.radius, "feather": 0.02,
                "algo": self.algo}


def auto_source(target, radius, rect):
    """Where to copy from when a spot is placed: beside it, on the side with more room."""
    w, h = max(rect[2], 1.0), max(rect[3], 1.0)
    dx = 2.5 * radius * min(w, h) / w
    sx = target[0] + dx if target[0] + dx <= 1.0 else target[0] - dx
    return [min(max(sx, 0.0), 1.0), target[1]]


@dataclass
class SpotSet:
    spots: list = field(default_factory=list)
    algo: str = "heal"                   # what a new spot does
    radius: float = DEFAULT_RADIUS       # how big a new spot is
    active: bool = False                 # retouch is switched on in the image's history

    def add(self, px, py, rect):
        """Place a spot under (px, py), a point in the widget. Returns it, or None when it would fall outside the picture."""
        if rect[2] <= 0 or rect[3] <= 0 or len(self.spots) >= MAX_SPOTS:
            return None
        fx, fy = (px - rect[0]) / rect[2], (py - rect[1]) / rect[3]
        if not (0 <= fx <= 1 and 0 <= fy <= 1):
            return None
        s = Spot([fx, fy], auto_source([fx, fy], self.radius, rect), self.radius, self.algo)
        self.spots.append(s)
        return s

    def hit_source(self, px, py, rect, reach=geo.HIT):
        """The index of the spot whose source handle is within `reach` pixels of (px, py), or None."""
        for i in range(len(self.spots) - 1, -1, -1):
            sx, sy = self.spots[i].source
            hx, hy = rect[0] + sx * rect[2], rect[1] + sy * rect[3]
            if math.hypot(hx - px, hy - py) <= reach:
                return i
        return None

    def move_source(self, i, px, py, rect):
        if rect[2] <= 0 or rect[3] <= 0:
            return
        self.spots[i].source = [min(max((px - rect[0]) / rect[2], 0.0), 1.0),
                                min(max((py - rect[1]) / rect[3], 0.0), 1.0)]

    def entries(self):
        """The stack entry for the engine: the spots, or retouch switched off once they are all gone."""
        if self.spots:
            return [{"operation": "retouch", "spots": [s.as_dict() for s in self.spots]}]
        return [{"operation": "retouch", "enabled": False}] if self.active else []

    def commit(self, sent):
        if any(e["operation"] == "retouch" for e in sent):
            self.active = bool(self.spots)


def from_history(history):
    """The spots saved in a get_history result: the last retouch step that carries spots."""
    out = SpotSet()
    for item in history:
        if item.get("operation") != "retouch" or item.get("multi_priority", 0) != 0:
            continue
        out.active = bool(item.get("enabled"))
        out.spots = []
        if item.get("enabled"):
            for s in item.get("spots", []):
                if s.get("algo") in ("heal", "clone") and "source" in s:
                    out.spots.append(Spot(list(s["target"]), list(s["source"]), float(s.get("radius", DEFAULT_RADIUS)),
                                          s["algo"]))
    return out
