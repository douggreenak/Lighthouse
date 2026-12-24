#!/usr/bin/env python3
"""Export settings saved under a name come back as they were. No engine needed."""
import os
import sys
import tempfile
import tmpclean  # noqa: F401

os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw  # noqa: E402

Adw.init()
from lighthouse_gtk.export import ExportDialog  # noqa: E402

d = ExportDialog(None, [])
d.apply({"format": "png", "size": 1920, "private": True, "more": {"watermark": "me", "sharpen_for": "screen"}})
d.save_as("Web")
d.apply({})
assert d.settings()["format"] == "jpeg" and not d.settings()["private"]
e = ExportDialog(None, [])
e.saved_row.set_selected(1)
now = e.settings()
assert (now["format"], now["size"], now["private"]) == ("png", 1920, True), now
assert now["more"]["watermark"] == "me" and now["more"]["sharpen_for"] == "screen", now
e._forget()
assert e._saved == []
print("export saved ok")
