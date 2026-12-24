"""Saved map places: a name for a position, to give other photos the same one without finding it on the map again."""
import json
import os


class Places:
    """The places in a JSON file, sorted by name."""

    def __init__(self, store):
        self.store = store

    def items(self):
        """[(name, latitude, longitude)]"""
        try:
            with open(self.store, encoding="utf-8") as f:
                rows = json.load(f)
            return sorted(((p["name"], float(p["latitude"]), float(p["longitude"])) for p in rows),
                          key=lambda p: p[0].lower())
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def save(self, name, latitude, longitude):
        """Add a place, or move the one with this name."""
        name = name.strip()
        if name:
            self._write([p for p in self.items() if p[0] != name] + [(name, latitude, longitude)])

    def remove(self, name):
        self._write([p for p in self.items() if p[0] != name])

    def _write(self, places):
        try:
            os.makedirs(os.path.dirname(self.store), exist_ok=True)
            with open(self.store, "w", encoding="utf-8") as f:
                json.dump([{"name": n, "latitude": a, "longitude": o} for n, a, o in places], f, indent=2)
        except OSError:
            pass                    # places that cannot be saved only cost the shortcut
