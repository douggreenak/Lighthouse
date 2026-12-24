#!/usr/bin/env python3
"""The tablet companion window: the switch starts and stops the engine's web server, the address and PIN are shown, a new PIN
replaces the old one, the choice is remembered and the server comes back when the window opens again (needs a display + engine).

usage: test_companion_ui.py ENGINE_BINARY IMAGE
"""
import json
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.environ["XDG_CONFIG_HOME"] = tmp + "/xdg"
from lighthouse_gtk import app as A, companion, companion_state  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

os.makedirs(tmp + "/photos")
shutil.copy(sys.argv[2], tmp + "/photos/a.jpg")
eng = Engine(tmp + "/cfg", sys.argv[1])
eng.call("import_images", folder=tmp + "/photos").result(120)


def pump(ms, until=None):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end and not (until and until()):
        ctx.iteration(False)


def reachable(port):
    try:
        return urllib.request.urlopen("http://127.0.0.1:%d/" % port, timeout=3).status == 200
    except (urllib.error.URLError, OSError):
        return False


def find(widget, cls):
    out = []
    child = widget.get_first_child()
    while child:
        if isinstance(child, cls):
            out.append(child)
        out += find(child, cls)
        child = child.get_next_sibling()
    return out


class App(Adw.Application):
    def do_activate(self):
        try:
            self._run()
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)

    def _run(self):
        # the defaults: off, a six digit PIN, a steady port
        st = companion_state.load()
        assert not st["on"] and len(st["pin"]) == 6 and st["pin"].isdigit() and st["port"] == 8765, st
        w = A.LibraryWindow(self, eng)
        w.present()
        pump(3000)
        assert not eng.call("remote_status").result(10).json["running"], "off until the user asks"
        companion.show(w)
        dlg = w.get_visible_dialog()
        pump(1500)
        switch = find(dlg, Adw.SwitchRow)[0]
        assert not switch.get_active()
        switch.set_active(True)
        pump(6000, lambda: eng.call("remote_status").result(10).json["running"])
        res = eng.call("remote_status").result(10).json
        assert res["running"] and res["pin"] == companion_state.load()["pin"], res
        assert companion_state.load()["on"], "the choice is remembered"
        port = res["port"]
        assert reachable(port), "the page answers"
        rows = {r.get_title(): r for r in find(dlg, Adw.ActionRow)}
        pump(2000, lambda: "http://" in (rows["Open this address in Safari"].get_subtitle() or ""))
        assert "http://" in rows["Open this address in Safari"].get_subtitle(), rows["Open this address in Safari"].get_subtitle()
        assert rows["PIN"].get_subtitle() == res["pin"]
        # a new PIN replaces the old one and the old one no longer signs in
        old = res["pin"]
        [b for b in find(dlg, __import__("gi.repository.Gtk", fromlist=["Button"]).Button) if b.get_label() == "New PIN"][0].emit("clicked")
        pump(8000, lambda: eng.call("remote_status").result(10).json.get("pin") not in (None, old) and eng.call("remote_status").result(10).json["running"])
        res2 = eng.call("remote_status").result(10).json
        assert res2["running"] and res2["pin"] != old, res2
        req = urllib.request.Request("http://127.0.0.1:%d/api/login" % res2["port"], data=json.dumps({"pin": old}).encode(), method="POST")
        try:
            urllib.request.urlopen(req, timeout=5)
            raise AssertionError("the old PIN still works")
        except urllib.error.HTTPError as e:
            assert e.code == 401
        # the window opens again (the engine restarts): the server comes back by itself
        eng.call("remote_stop").result(10)
        companion.autostart(w)
        pump(6000, lambda: eng.call("remote_status").result(10).json["running"])
        assert eng.call("remote_status").result(10).json["running"], "comes back when left on"
        # flipped faster than the engine answers: it settles where the user left it, and the server is left alone after that
        calls = []
        call = eng.call
        eng.call = lambda tool, **a: (calls.append(tool), call(tool, **a))[1]
        for on in (False, True, False, True):
            switch.set_active(on)
        pump(2500)
        assert switch.get_active() and call("remote_status").result(10).json["running"]
        assert 3 <= len([c for c in calls if c != "remote_status"]) <= 4, calls       # one for each time it moved
        eng.call = call
        # off
        switch.set_active(False)
        pump(4000, lambda: not eng.call("remote_status").result(10).json["running"])
        assert not eng.call("remote_status").result(10).json["running"]
        assert not companion_state.load()["on"]
        assert not reachable(res2["port"]), "the port is closed"
        print("companion ui ok")
        sys.stdout.flush()
        os._exit(0)


App(application_id="org.lighthouse.test.companion").run([])
