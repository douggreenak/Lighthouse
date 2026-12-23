#!/usr/bin/env python3
"""The QR button switches the companion on and shows a code and link; the link signs a browser in.

usage: test_companion_qr.py ENGINE_BINARY IMAGE
"""
import json
import os
import shutil
import sys
import tempfile
import tmpclean  # noqa: F401
import urllib.request

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = tmp + "/xdg"
from lighthouse_gtk import companion  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary = sys.argv[1]
engine = Engine(tmp + "/cfg", binary)
failed = []


def walk(w):
    yield w
    c = w.get_first_child()
    while c:
        yield from walk(c)
        c = c.get_next_sibling()


def pump(ms):
    loop = GLib.MainLoop()
    GLib.timeout_add(ms, loop.quit)
    loop.run()


def check(win):
    btn = companion.qr_button(win)
    btn.emit("clicked")
    pump(3000)
    dlg = win.get_visible_dialog()
    st = engine.call("remote_status").result(30).json
    assert st["running"] and st["qr"], st
    rows = [w for w in walk(dlg) if isinstance(w, Adw.ActionRow) and w.get_title() == "Link"]
    assert rows and rows[0].get_subtitle() == st["link"], (rows, st)
    req = urllib.request.Request("http://127.0.0.1:%d/api/login" % st["port"], data=json.dumps({"pin": st["link"].split("#pin=")[1]}).encode(),
                                 headers={"Content-Type": "application/json"})
    assert json.load(urllib.request.urlopen(req, timeout=10))["token"]
    shot = os.environ.get("SHOT")
    if shot:
        paint = Gtk.WidgetPaintable.new(win)
        snap = Gtk.Snapshot()
        paint.snapshot(snap, win.get_width(), win.get_height())
        win.get_renderer().render_texture(snap.to_node(), None).save_to_png(shot)


class App(Adw.Application):
    def do_activate(self):
        win = Adw.ApplicationWindow(application=self, default_width=900, default_height=900)
        win.engine = engine
        win.toast = print
        win.set_content(Gtk.Box())
        win.present()
        try:
            pump(500)
            check(win)
            print("companion qr button ok")
        except BaseException as e:      # noqa: BLE001 - quit instead of hanging
            failed.append(e)
            raise
        finally:
            self.quit()


App(application_id="org.lighthouse.QrTest").run([])
engine.close()
shutil.rmtree(tmp)
sys.exit(1 if failed else 0)
