#!/usr/bin/env python3
"""A tablet and the app side by side: the open editor follows the tablet's sliders and photo, and the tablet hears the
app's, without anything being saved in between (needs a display + engine).

usage: test_live_app.py ENGINE_BINARY IMAGE
"""
import json
import os
import shutil
import sys
import tempfile
import threading
import tmpclean  # noqa: F401
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["XDG_CONFIG_HOME"] = tmp + "/xdg"
from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.makedirs(tmp + "/photos")
for n in ("a", "b"):
    shutil.copy(sys.argv[2], tmp + "/photos/%s.jpg" % n)
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)
port = eng.call("remote_start", port=0, pin="4242").result(30).json["port"]
URL = "http://127.0.0.1:%d" % port
token = None


def http(path, body=None):
    req = urllib.request.Request(URL + path, None if body is None else json.dumps(body).encode(),
                                 {"X-Token": token} if token else {})
    data = urllib.request.urlopen(req, timeout=30).read()
    return json.loads(data) if data[:1] == b"{" else data


def pump(ms, until=None):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end and not (until and until()):
        ctx.iteration(False)
    return bool(until and until())


class App(Adw.Application):
    def do_activate(self):
        global token
        try:
            token = http("/api/login", {"pin": "4242"})["token"]
            w = A.LibraryWindow(self, eng)
            w.present()
            assert pump(20000, lambda: w.store.get_n_items() == 2)
            first, second = w.store.get_item(0), w.store.get_item(1)
            since = http("/api/live?since=0&db=-1")
            w.open_editor(first)
            ed = w.editor
            assert pump(20000, lambda: not ed._loading)
            heard = http("/api/live?since=%d&db=%d" % (since["serial"], since["db_version"]))
            assert heard["open"] and heard["imgid"] == first.imgid, heard

            scale, label, s = ed._scales["exposure.exposure"]
            http("/api/live", {"imgid": first.imgid, "values": {"exposure.exposure": 1.5}})
            assert pump(1000, lambda: scale.get_value() == 1.5), "the app's slider follows the tablet: %r" % scale.get_value()
            assert not ed._commit_id, "the tablet does the saving, not the app"

            since = http("/api/live?since=%d&db=-1" % heard["serial"])
            scale.set_value(-0.75)
            pump(200)
            heard = http("/api/live?since=%d&db=%d" % (since["serial"], since["db_version"]))
            assert heard["values"].get("exposure.exposure") == -0.75, heard

            http("/api/live", {"imgid": second.imgid, "values": {}, "open": True})
            assert pump(5000, lambda: w.editor.photo.imgid == second.imgid), "the app steps with the tablet"
            # the tablet shows no picture: what is picked or changed there comes up here, from the grid too
            w.close_editor()
            assert pump(5000, lambda: w.editor is None)
            http("/api/live", {"imgid": first.imgid, "values": {}, "open": True})
            assert pump(5000, lambda: w.editor is not None and w.editor.photo.imgid == first.imgid), "a photo picked on the tablet opens"
            assert http("/api/live?since=0&db=-1")["imgid"] == first.imgid, "a reloaded page comes back to it"
            w.close_editor()
            w.search_entry.set_text(os.path.basename(second.path))
            assert pump(10000, lambda: w.store.get_n_items() == 1), "filtered to the other photo"
            http("/api/live", {"imgid": first.imgid, "values": {}, "open": True})
            assert pump(10000, lambda: w.editor is not None and w.editor.photo.imgid == first.imgid), "a filtered-away photo still comes up"
            assert pump(5000, lambda: w.store.get_n_items() == 2) and not w.search_entry.get_text(), ("with the filter cleared", w.search_entry.get_text(), w.filter, w.store.get_n_items())
            print("live app ok")
            w.close_editor()
            pump(1000)
            eng.close()
            shutil.rmtree(tmp, ignore_errors=True)
            os._exit(0)
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)


App().run([])
