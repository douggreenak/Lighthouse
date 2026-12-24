#!/usr/bin/env python3
"""The editor's tools take the place of the edit sliders, one at a time, and the sidebar steps aside in a small window."""
import os
import sys
import tempfile
import time
import tmpclean  # noqa: F401

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402
from lighthouse_gtk import app as lh  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

ENGINE = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("LIGHTHOUSE_ENGINE", "lighthouse-engine")
PHOTOS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../doc/sample-photos")
if not (Gtk.init_check()):
    print("no display; skipped")
    sys.exit(0)
eng = Engine(tempfile.mkdtemp(), ENGINE)
eng.call("import_images", folder=os.path.abspath(PHOTOS)).result(300)


def pump(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        GLib.MainContext.default().iteration(False)
        time.sleep(0.002)


def check(a):
    w = lh.LibraryWindow(a, eng)
    w.set_default_size(1100, 700)
    w.present()
    pump(3)
    assert not w.split.get_collapsed()               # the library keeps its sidebar at this size
    w.open_editor(w.store.get_item(0))
    pump(3)
    ed = w.editor
    assert w.split.get_collapsed() and w.split.get_show_content()
    assert w.get_width() <= 1100, w.get_width()
    shown = ed.side.get_visible_child_name
    for title, b in ed.tool_btns.items():
        b.set_active(True)
        assert shown() == title
        assert [t for t, x in ed.tool_btns.items() if x.get_active()] == [title]
        assert ed.spot_panel.placing == (title == "Spot removal")
        assert ed.hist_area.get_mapped()
    ed.mask_btn.set_active(True)
    assert ed.masking and shown() == "mask" and not any(x.get_active() for x in ed.tool_btns.values())
    for kind in ("gradient", "ellipse", "gradient"):     # a new mask's sliders come into view under the others
        ed.local_panel._add(kind)
        pump(1)
        ok, box = ed.local_panel._cards[id(ed.local_panel.selected)].compute_bounds(ed.side)
        assert ok and -2 <= box.get_y() < ed.side.get_height() / 2, (kind, box.get_y(), ed.side.get_height())
    ed.crop_btn.set_active(True)
    assert ed.cropping and not ed.masking and shown() == "edit"
    pump(1)
    assert ed.crop_view._image_rect()[0] >= 14       # room to take hold of the handles
    ed.tool_btns["Tone curve"].set_active(True)
    assert not ed.cropping and shown() == "Tone curve"
    assert ed.close_tool() and shown() == "edit" and not ed.close_tool()
    w.close_editor()
    assert not w.split.get_collapsed()


def main():
    failed = []

    def activate(a):
        try:
            check(a)
        except BaseException as e:
            import traceback
            traceback.print_exc()
            failed.append(e)
        sys.stdout.flush()
        os._exit(1 if failed else print("tool panels test ok", flush=True) or 0)
    a = Adw.Application(application_id="org.lighthouse.ToolPanelsTest")
    a.connect("activate", activate)
    a.run([])


main()
