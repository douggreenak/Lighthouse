#!/usr/bin/env python3
"""The library header has an update button: it checks for updates on a click and says so once a newer release is known (needs a display + engine).

usage: test_update_button.py ENGINE_BINARY IMAGE
"""
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from lighthouse_gtk import app as A  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402

binary, image = sys.argv[1:3]
tmp = tempfile.mkdtemp()
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
for n in range(3):
    shutil.copy(image, tmp + "/p%d.jpg" % n)
import json, platform
open(tmp + '/latest.json', 'w').write(json.dumps({'tag_name': 'v99.0.0', 'body': 'x', 'assets': [{'name': 'Lighthouse-99.0.0-%s.AppImage' % ('aarch64' if platform.machine() in ('aarch64','arm64') else 'x86_64'), 'size': 5, 'browser_download_url': 'file:///nowhere'}]}))
eng = Engine(tmp + "/cfg", binary)
eng.call("import_images", folder=tmp).result(120)


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    ctx = GLib.MainContext.default()
    while GLib.get_monotonic_time() < end:
        ctx.iteration(False)


class App(Adw.Application):
    def do_activate(self):
        try:
            self._run()
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)

    def _run(self):
        w = A.LibraryWindow(self, eng)
        w.set_default_size(1500, 850)          # narrower windows keep it in the menu until there is an update
        w.present()
        pump(3000)
        btn = w.update_btn
        assert btn.get_visible() and "suggested-action" not in btn.get_css_classes()
        os.environ["LIGHTHOUSE_UPDATE_URL"] = "file://" + tmp + "/latest.json"
        btn.emit("clicked")                         # a check you start yourself
        pump(3000)
        assert "suggested-action" in btn.get_css_classes() and "99.0.0" in btn.get_label(), btn.get_label()
        dlg = w.get_visible_dialog() if hasattr(w, "get_visible_dialog") else None
        print("update button ok", flush=True)
        os._exit(0)
        print("prefetch ok")
        self.quit()


App().run([])
