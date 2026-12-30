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
        return {"target": list(self.target), "source": list(self.source), "radius": self.radius, "feather": min(0.02, 0.4 * self.radius),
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
    selected: int = None                 # the one that size, kind and Delete act on

    def add(self, px, py, rect):
        """Place a spot under (px, py), a point in the widget. Returns it, or None when it would fall outside the picture."""
        if rect[2] <= 0 or rect[3] <= 0 or len(self.spots) >= MAX_SPOTS:
            return None
        fx, fy = (px - rect[0]) / rect[2], (py - rect[1]) / rect[3]
        if not (0 <= fx <= 1 and 0 <= fy <= 1):
            return None
        s = Spot([fx, fy], auto_source([fx, fy], self.radius, rect), self.radius, self.algo)
        self.spots.append(s)
        self.selected = len(self.spots) - 1
        return s

    def add_found(self, found):
        """Add what find_dust returned, leaving out those already under a spot. Returns how many were added."""
        added = 0
        for f in found:
            x, y = f["target"]
            if len(self.spots) >= MAX_SPOTS or any(math.hypot(s.target[0] - x, s.target[1] - y) < s.radius for s in self.spots):
                continue
            self.spots.append(Spot(list(f["target"]), list(f["source"]), f["radius"], "heal"))
            added += 1
        if added:
            self.selected = None
        return added

    def hit(self, px, py, rect):
        """(index, "target" or "source") of the circle to take hold of at (px, py), or None. The nearest center wins: circles overlap."""
        best, found = None, None
        for i in range(len(self.spots) - 1, -1, -1):
            s = self.spots[i]
            for part, (cx, cy), reach in (("source", s.source, geo.HIT),
                                          ("target", s.target, max(s.radius * min(rect[2], rect[3]), geo.HIT))):
                d = math.hypot(rect[0] + cx * rect[2] - px, rect[1] + cy * rect[3] - py)
                if d <= reach and (best is None or d < best):
                    best, found = d, (i, part)
        return found

    def drag(self, i, part, start, dx, dy, rect):
        """Move spot `i` by (dx, dy) pixels from `start`, its copy at the press: where it copies from, or the whole of it."""
        if rect[2] <= 0 or rect[3] <= 0:
            return

        def by(p):
            return [min(max(p[0] + dx / rect[2], 0.0), 1.0), min(max(p[1] + dy / rect[3], 0.0), 1.0)]
        self.spots[i].source = by(start.source)
        if part == "target":
            self.spots[i].target = by(start.target)

    def nudge(self, dx, dy, resize=False, fine=False):
        """Move the selected spot by an arrow key, or with `resize` make it larger (right, up) or smaller."""
        s = self.current()
        if s is None:
            return False
        if resize:
            s.radius = self.radius = min(max(s.radius * (1 + (0.03 if fine else 0.1) * (dx - dy)), 0.005), 0.2)
        else:
            step = 0.002 if fine else 0.01
            s.target = [min(max(s.target[0] + dx * step, 0.0), 1.0), min(max(s.target[1] + dy * step, 0.0), 1.0)]
        return True

    def current(self):
        """The selected spot, or None."""
        return self.spots[self.selected] if self.selected is not None and self.selected < len(self.spots) else None

    def change(self, **values):
        """Set the radius or kind for new spots and for the selected one. True when a spot changed."""
        s = self.current()
        for k, v in values.items():
            setattr(self, k, v)
        if s is None or all(getattr(s, k) == v for k, v in values.items()):
            return False
        for k, v in values.items():
            setattr(s, k, v)
        return True

    def remove_selected(self):
        if self.current() is None:
            return False
        del self.spots[self.selected]
        self.selected = None
        return True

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
