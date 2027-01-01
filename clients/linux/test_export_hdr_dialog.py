"""The export dialog offers HDR for JPEG XL and AVIF only, and saved settings keep it (needs a display)."""
import os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Adw", "1")
from gi.repository import Adw
from lighthouse_gtk import export as E
Adw.init()
d = E.ExportDialog(None, [1])
names = [f[1] for f in E.FORMATS]
d.format_row.set_selected(names.index("jpeg")); assert not d.hdr_row.get_visible()
d.format_row.set_selected(names.index("avif")); assert d.hdr_row.get_visible() and d.quality_row.get_visible()
d.hdr_row.set_active(True)
s = d.settings(); assert s["more"]["hdr"] is True, s
assert E.export_arguments([1], "/tmp/x", "avif", 90, 0, False, s["more"])["hdr"] is True
d.format_row.set_selected(names.index("png")); assert "hdr" not in d.settings()["more"]
d.apply(s); assert d.hdr_row.get_active() and d.hdr_row.get_visible()
print("dialog ok")
