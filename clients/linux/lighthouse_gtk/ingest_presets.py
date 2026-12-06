"""Named ingest presets: where a shoot is copied, how it is renamed, which keywords and develop preset it gets.

A preset keeps everything the import-with-options dialog holds except the source, which is a different card each
time. Free of GTK so it can be tested without a display.
"""
import json
import os

FIELDS = ("destination", "rename", "backup", "style", "keywords")


class IngestPresets:
    """The presets, in the order they were saved, kept in a JSON file; the last one used is remembered."""

    def __init__(self, store):
        self.store = store

    def _read(self):
        try:
            with open(self.store, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {"presets": [], "last": ""}
        presets = data.get("presets") if isinstance(data, dict) else None
        out = [p for p in presets or [] if isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"]]
        last = data.get("last") if isinstance(data, dict) and isinstance(data.get("last"), str) else ""
        return {"presets": out, "last": last}

    def _write(self, data):
        try:
            os.makedirs(os.path.dirname(self.store), exist_ok=True)
            with open(self.store, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except OSError:
            pass                    # presets that cannot be saved only cost the shortcut

    def names(self):
        return [p["name"] for p in self._read()["presets"]]

    def get(self, name):
        """The preset called `name` as a dict of FIELDS (missing ones empty), or None."""
        for p in self._read()["presets"]:
            if p["name"] == name:
                return {k: str(p.get(k, "")) for k in FIELDS}
        return None

    def save(self, name, **values):
        """Add a preset, or replace the one with this name."""
        name = name.strip()
        if not name:
            return
        data = self._read()
        entry = {"name": name, **{k: str(values.get(k, "")) for k in FIELDS}}
        data["presets"] = [p for p in data["presets"] if p["name"] != name] + [entry]
        data["last"] = name
        self._write(data)

    def remove(self, name):
        data = self._read()
        data["presets"] = [p for p in data["presets"] if p["name"] != name]
        if data["last"] == name:
            data["last"] = ""
        self._write(data)

    def last(self):
        """The name of the preset used most recently, if it still exists."""
        data = self._read()
        return data["last"] if data["last"] in [p["name"] for p in data["presets"]] else ""

    def remember(self, name):
        data = self._read()
        data["last"] = name
        self._write(data)
