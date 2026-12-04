"""Survey zoom: panning one photo moves the others to the same relative place (needs a display)."""
import os
import sys
from types import SimpleNamespace

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lighthouse_gtk.survey import SurveyPage  # noqa: E402


class FakeEngine:
    def call(self, *a, **k):
        from concurrent.futures import Future
        f = Future()
        f.set_result(SimpleNamespace(image_bytes=None))
        return f


def main():
    Adw.init()
    photos = [SimpleNamespace(path="/x/%d.jpg" % i, imgid=i, rating=0, rejected=False) for i in range(3)]
    win = Gtk.Window(default_width=1200, default_height=600)
    page = SurveyPage(SimpleNamespace(engine=FakeEngine(), nav=None), photos)
    win.set_child(page)
    win.present()
    ctx = GLib.MainContext.default()
    for _ in range(200):
        ctx.iteration(False)
    page._set_zoom(2)
    for _ in range(200):
        ctx.iteration(False)
    widths = [c[1].get_size_request()[0] for c in page.cells]
    assert min(widths) > 0 and max(widths) - min(widths) < 6, widths
    import time
    t = time.time()
    while time.time() - t < 1.0:
        ctx.iteration(False)
    a = page.cells[0][3].get_hadjustment()
    a.set_value((a.get_upper() - a.get_page_size()) / 2)
    for _ in range(50):
        ctx.iteration(False)
    fr = []
    for c in page.cells:
        h = c[3].get_hadjustment()
        fr.append(h.get_value() / (h.get_upper() - h.get_page_size()))
    assert max(fr) - min(fr) < 0.02 and abs(fr[0] - 0.5) < 0.02, fr
    page._set_zoom(0)
    assert page.cells[0][1].get_size_request() == (-1, -1)
    print("survey zoom ok")


if __name__ == "__main__":
    sys.exit(main())
