#!/usr/bin/env python3
"""The filmstrip runs from the oldest picture to the newest while editing, and the grid gets its own order back after.

usage: test_filmstrip_order.py ENGINE_BINARY IMAGE
"""
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import filters  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402


def p(imgid, taken, path):
    return SimpleNamespace(imgid=imgid, taken=taken, path=path)


got = [x.imgid for x in sorted([p(1, 0, "/a.jpg"), p(2, 500, "/b10.jpg"), p(3, 100, "/z.jpg"), p(4, 500, "/B02.jpg")],
                               key=filters.strip_key)]
assert got == [3, 4, 2, 1], got

# the engine says when each photo was taken: imported in the opposite order of their dates
tmp = tempfile.mkdtemp()
import cv2  # noqa: E402
import numpy as np  # noqa: E402


def dated(name, when):
    """A small JPEG with an EXIF DateTimeOriginal."""
    ok, jpg = cv2.imencode(".jpg", np.full((64, 96, 3), 90, np.uint8))
    stamp = when.encode() + b"\0"
    # TIFF: IFD0 has one entry pointing at the Exif IFD, which has DateTimeOriginal
    tiff = (b"II*\0\x08\0\0\0" + b"\x01\0" + b"\x69\x87\x04\0\x01\0\0\0\x1a\0\0\0" + b"\0\0\0\0"
            + b"\x01\0" + b"\x03\x90\x02\0\x14\0\0\0\x2c\0\0\0" + b"\0\0\0\0" + stamp)
    app1 = b"Exif\0\0" + tiff
    data = jpg.tobytes()
    with open(os.path.join(tmp, name), "wb") as f:
        f.write(data[:2] + b"\xff\xe1" + (len(app1) + 2).to_bytes(2, "big") + app1 + data[2:])


dated("1_newest.jpg", "2024:05:03 10:00:00")
dated("2_oldest.jpg", "2019:01:01 08:30:00")
dated("3_middle.jpg", "2022:07:15 12:00:00")
eng = Engine(tempfile.mkdtemp(), sys.argv[1])
eng.call("import_images", folder=tmp).result(60)
rows = eng.call("list_images").result(30).json
names = [os.path.basename(r["path"]) for r in sorted(rows, key=lambda r: r["taken"])]
assert names == ["2_oldest.jpg", "3_middle.jpg", "1_newest.jpg"], rows

# in the app: the grid keeps its order (by name here), the filmstrip runs oldest first, stepping follows it
import gi  # noqa: E402
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib  # noqa: E402
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp()
from lighthouse_gtk import app as A  # noqa: E402
failed = []


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end:
        GLib.MainContext.default().iteration(False)


class App(Adw.Application):
    def do_activate(self):
        try:
            w = A.LibraryWindow(self, eng)
            w.present()
            pump(2500)
            w._set_filter(sort="name")
            pump(1500)

            def shown():
                return [os.path.basename(w.store.get_item(i).path) for i in range(w.store.get_n_items())]
            grid = ["1_newest.jpg", "2_oldest.jpg", "3_middle.jpg"]
            strip = ["2_oldest.jpg", "3_middle.jpg", "1_newest.jpg"]
            assert shown() == grid, shown()
            w.selection.select_item(0, True)
            w.open_editor(w.store.get_item(0))
            pump(2000)
            assert shown() == strip, shown()
            assert [os.path.basename(p.path) for p in w.picked_photos()] == ["1_newest.jpg"], "the open photo is marked"
            w.open_neighbor(w.editor.photo, -1)
            pump(1500)
            assert os.path.basename(w.editor.photo.path) == "3_middle.jpg", w.editor.photo.path
            w.reload()                               # a reload while editing keeps the filmstrip's order
            pump(1500)
            assert shown() == strip, shown()
            w.close_editor()
            pump(800)
            assert shown() == grid, shown()
            print("filmstrip order ok")

            # the Edited quick filter: its row and count, and reset takes a photo out of it
            def edited_row():
                row = w.roll_list.get_first_child()
                while row is not None and getattr(row, "view", None) != "edited":
                    row = row.get_next_sibling()
                return row
            w.refresh()
            pump(2500)
            assert edited_row().count_label.get_text() == "0"
            w.open_editor(w.store.get_item(0))
            pump(2000)
            w.editor._scales["exposure.exposure"][0].set_value(1.0)
            pump(2500)
            w.close_editor()
            pump(1500)
            assert edited_row().count_label.get_text() == "1", edited_row().count_label.get_text()
            w.roll_list.select_row(edited_row())
            pump(2000)
            assert shown() == ["1_newest.jpg"], shown()
            w.open_editor(w.store.get_item(0))
            pump(2000)
            w.editor.reset_photo()
            pump(3000)
            assert edited_row().count_label.get_text() == "0", "reset photo is no longer counted"
            w.close_editor()
            pump(2000)
            assert shown() == [], shown()
            print("edited filter ok")
        except BaseException as e:      # noqa: BLE001 - quit instead of hanging
            failed.append(e)
            raise
        finally:
            self.quit()


App(application_id="org.lighthouse.StripTest").run([])
eng.close()
shutil.rmtree(tmp)
sys.exit(1 if failed else 0)
