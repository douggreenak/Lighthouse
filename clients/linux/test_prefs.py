"""Remembered settings: round trip, defaults, damaged file, unwritable folder."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import prefs  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    os.environ["XDG_CONFIG_HOME"] = tmp
    assert prefs.get("window") is None and prefs.get("window", 5) == 5
    prefs.put("window", {"w": 900, "h": 600})
    prefs.put("export", {"format": "png"})
    assert prefs.get("window") == {"w": 900, "h": 600} and prefs.get("export")["format"] == "png"
    with open(prefs.path(), "w") as f:
        f.write("{not json")
    assert prefs.load() == {}
    prefs.put("a", 1)
    assert prefs.get("a") == 1
    os.environ["XDG_CONFIG_HOME"] = "/proc/nope"
    prefs.put("a", 2)          # must not raise
print("prefs ok")
