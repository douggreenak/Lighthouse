#!/usr/bin/env python3
"""Take the pictures of the documentation from the running Linux app, with the sample photos.

usage: shots.py ENGINE_BINARY OUT_DIR light|dark [GROUP...]     (groups: library welcome editor tools crop masks subject spots pairs; default: all)

Needs a display of at least 1240x800 without a window manager (Xvfb), ImageMagick, and for the subject pictures the
mask model in the darktable data folder. Pictures of the app go to OUT_DIR/linux/NAME.light.webp (or .dark), and the
comparisons of photos, which look the same everywhere, to OUT_DIR/NAME.webp. An orange frame marks the control a picture is about.
"""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(REPO, "clients", "linux"))
os.environ["LIGHTHOUSE_NO_UPDATE_CHECK"] = "1"
import gi  # noqa: E402

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

BINARY, OUT = sys.argv[1], os.path.abspath(sys.argv[2])
THEME = sys.argv[3]
GROUPS = sys.argv[4:]
SIZE = (1240, 800)
MARK = "#f2a93b"
TMP = tempfile.mkdtemp(prefix="docshots")
PHOTOS = TMP + "/photos"
os.environ["XDG_CONFIG_HOME"] = TMP + "/config"      # the app as on its first day: no saved window size or settings
os.makedirs(TMP + "/config")

from lighthouse_gtk import app as A, develop, local, prefs  # noqa: E402
from lighthouse_gtk.engine import Engine  # noqa: E402


def pump(ms, until=None):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end and not (until and until()):
        GLib.MainContext.default().iteration(False)


def walk(w):
    c = w.get_first_child()
    while c:
        yield c
        yield from walk(c)
        c = c.get_next_sibling()


def labeled(root, text, kind=Gtk.Button):
    for w in walk(root):
        if isinstance(w, kind) and (w.get_label() or "") == text:
            return w
        if isinstance(w, Gtk.Label) and w.get_text() == text and isinstance(w.get_parent(), kind):
            return w.get_parent()
    raise LookupError(text)


class Shots:
    def __init__(self, app, eng):
        self.eng, self.app = eng, app
        icons = TMP + "/icons/hicolor/scalable/apps"
        os.makedirs(icons)
        shutil.copy(REPO + "/packaging/icons/lighthouse.svg", icons + "/io.github.douggreenak.Lighthouse.svg")
        Gtk.IconTheme.get_for_display(self.display()).add_search_path(TMP + "/icons")
        prefs.put("window", {"w": SIZE[0], "h": SIZE[1], "max": False})
        prefs.put("export", {"folder": "/home/you/Pictures/For the web"})      # not this computer's own folder
        self.w = A.LibraryWindow(app, eng)
        self.w.set_default_size(*SIZE)
        self.w.present()
        pump(20000, lambda: self.w.store.get_n_items() >= 12)
        pump(6000)
        self.ids = {self.file(i): i for i in range(self.w.store.get_n_items())}

    @staticmethod
    def display():
        return Gdk.Display.get_default()

    def item(self, i):
        return self.w.store.get_item(i)

    def photo(self, name):
        return next(self.item(i) for i in range(self.w.store.get_n_items()) if self.file(i).startswith(name))

    def file(self, i):
        return os.path.basename(self.item(i).path)

    def open(self, name):
        if self.w.editor:
            self.w.close_editor()
            pump(600)
        self.w.open_editor(self.photo(name))
        pump(15000, lambda: not self.w.editor._loading)
        pump(2500)
        return self.w.editor

    def box(self, widget, pad=6):
        ok, b = widget.compute_bounds(self.w)
        return (b.get_x() - pad, b.get_y() - pad, b.get_x() + b.get_width() + pad, b.get_y() + b.get_height() + pad)

    def snap(self, name, crop=None, mark=(), pad=10):
        """`crop`: a widget, a box or None for the window. `mark`: widgets or boxes to frame."""
        raw = "%s/%s.png" % (TMP, name)
        subprocess.run(["import", "-window", "root", raw], check=True)
        args = ["convert", raw, "+repage"]
        for m in mark:
            x0, y0, x1, y1 = m if isinstance(m, tuple) else self.box(m, 4)
            args += ["-fill", "none", "-stroke", MARK, "-strokewidth", "3", "-draw", "roundrectangle %d,%d %d,%d 9,9" % (x0, y0, x1, y1)]
        if crop is not None:
            x0, y0, x1, y1 = crop if isinstance(crop, tuple) else self.box(crop, pad)
            x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, SIZE[0]), min(y1, SIZE[1])
            args += ["-crop", "%dx%d+%d+%d" % (x1 - x0, y1 - y0, x0, y0), "+repage"]
        subprocess.run(args + ["-quality", "82", "%s/linux/%s.%s.webp" % (OUT, name, THEME)], check=True)
        print("shot", name, flush=True)

    def show_slider(self, panel, text):
        """Scroll the panel until the slider called `text` is in the lower half."""
        pump(2500)
        label = next(w for w in reversed(list(walk(panel))) if isinstance(w, Gtk.Label) and w.get_text() == text)
        view = label.get_ancestor(Gtk.ScrolledWindow)
        ok, b = label.compute_bounds(view.get_child().get_child() if isinstance(view.get_child(), Gtk.Viewport) else view.get_child())
        view.get_vadjustment().set_value(b.get_y() - view.get_height() * 0.6)
        pump(1200)

    def dialog(self, dlg, name, wait=1500, mark=()):
        dlg.present(self.w)
        pump(wait)
        self.snap(name, crop=dlg.get_child(), mark=mark, pad=0)
        dlg.force_close()
        pump(500)

    # -- before and after, straight from the engine ----------------------------------------------------------------
    def render(self, name, stack, size=1000):
        r = self.eng.call("preview", imgid=self.photo(name).imgid, size=size, stack=stack).result(120)
        assert not r.is_error, (name, r.text)
        path = "%s/r%d.png" % (TMP, len(os.listdir(TMP)))
        with open(path, "wb") as f:
            f.write(r.image_bytes)
        return path

    def row(self, out, pictures, crop=None):
        """`pictures`: (caption, file) shown side by side."""
        args = ["convert"]
        for caption, path in pictures:
            args += ["(", path] + (["-gravity", "center", "-crop", crop, "+repage"] if crop else []) + [
                "-resize", "%dx" % (1240 // len(pictures)), "-gravity", "southwest", "-font", "DejaVu-Sans-Bold", "-pointsize", "17",
                "-undercolor", "#000000a0", "-fill", "white", "-annotate", "+10+10", " %s " % caption, "-bordercolor", "#808080", "-border", "2x0", ")"]
        subprocess.run(args + ["+append", "+repage", "-quality", "82", "%s/%s.webp" % (OUT, out)], check=True)
        print("shot", out, flush=True)


def g(op, prio=0, **params):
    e = {"operation": op, "params": params}
    if prio:
        e.update(multi_priority=prio, create=True)
    return e


def masked(prio, shapes, ev, **mask):
    return dict(g("exposure", prio, exposure=ev), mask=dict({"shapes": shapes}, **mask))


# ---- the pictures ----------------------------------------------------------------------------------------------

def library(s):
    from lighthouse_gtk.export import ExportDialog
    from lighthouse_gtk.info import InfoDialog
    from lighthouse_gtk.ingest import IngestDialog
    from lighthouse_gtk.merge_dialog import MergeDialog
    from lighthouse_gtk.pick_photos import PickPhotos
    w = s.w
    for name, *actions in (("Autumn", ("rating", 5)), ("Coneflowers", ("rating", 4), ("label", "purple")), ("Lake", ("rating", 5), ("label", "green")),
                           ("Peak", ("rating", 3), ("flag", None)), ("Glacier", ("reject", None))):
        for action in actions:
            w.cull([s.photo(name)], action)
    pump(3000)
    s.snap("library_grid")
    w.filter_btn.popup()
    pump(1200)
    s.snap("library_filter", crop=(500, 0, SIZE[0], 560))
    w.filter_btn.popdown()
    pump(500)
    for b in walk(w):
        if isinstance(b, Gtk.MenuButton) and b.get_icon_name() == "open-menu-symbolic":
            b.popup()
            pump(1200)
            s.snap("import_menu", crop=(0, 0, 1000, 420), mark=[b])
            b.popdown()
            pump(500)
            break
    photo = labeled(w, "Photo", Gtk.MenuButton)
    photo.popup()
    pump(1200)
    s.snap("photo_menu", crop=(0, 0, 1040, 660), mark=[photo])
    photo.popdown()
    pump(500)
    dlg = IngestDialog(w)
    s.dialog(dlg, "import_options")
    s.dialog(PickPhotos(s.eng, PHOTOS + "/new", lambda _p: None), "import_choose", 4000)
    picked = [s.photo("Lake"), s.photo("Peak")]
    s.dialog(ExportDialog(w, picked), "export")
    s.dialog(MergeDialog("hdr", 3), "merge_hdr")
    s.dialog(MergeDialog("panorama", 4), "merge_pano")
    info = s.eng.call("get_info", imgids=[picked[0].imgid]).result(30)
    s.dialog(InfoDialog(w, [picked[0].imgid], info.json if not info.is_error else {}), "info")
    from lighthouse_gtk.survey import SurveyPage  # noqa: F401
    for name in ("Autumn", "Bamboo", "Waterfall"):
        w.selection.select_item(s.ids[next(k for k in s.ids if k.startswith(name))], False)
    pump(500)
    w.survey()
    pump(5000)
    s.snap("side_by_side")
    w.nav.pop()
    pump(1000)


def welcome(s):
    from lighthouse_gtk.welcome import WelcomeWindow
    from lighthouse_gtk.projects import Recents
    win = WelcomeWindow(s.app, Recents(TMP + "/recents.json"), lambda _p: None)
    win.present()
    pump(2000)
    s.snap("welcome", crop=(0, 0, 720, 640))
    win.destroy()


def editor(s):
    ed = s.open("Lake")
    s.snap("editor")
    strip = s.box(ed.crop_btn.get_parent(), 5)
    s.snap("editor_tools", crop=(SIZE[0] - 640, 0, SIZE[0], strip[3] + 130), mark=[strip])
    ed._scales["exposure.exposure"][0].set_value(0.6)
    pump(2500)
    s.snap("slider_reset", crop=ed.side, pad=0)
    ed.preset_btn.popup()
    pump(3000)
    s.snap("presets", crop=(SIZE[0] - 760, 0, SIZE[0], 700), mark=[ed.preset_btn])
    ed.preset_btn.popdown()
    pump(400)
    for key, v in (("exposure.exposure", 0.3), ("hazeremoval.strength", 20), ("vignette.brightness", -30)):
        ed._scales[key][0].set_value(v)
        pump(3500)
    ed.history_btn.popup()
    pump(2500)
    s.snap("history", crop=(0, 0, 760, 520), mark=[ed.history_btn])
    ed.history_btn.popdown()
    pump(400)
    ed._scales["shadhi.shadows"][0].set_value(60)
    pump(2500)
    ed.compare_btn.set_active(True)
    pump(4000)
    s.snap("compare", mark=[ed.compare_btn])
    ed.compare_btn.set_active(False)
    ed._scales["exposure.exposure"][0].set_value(1.6)
    ed.clip_btn.set_active(True)
    pump(3000)
    s.snap("clipping", mark=[ed.hist_area])
    ed.clip_btn.set_active(False)
    for key in ("exposure.exposure", "hazeremoval.strength", "vignette.brightness", "shadhi.shadows"):       # as it was, for the next pictures
        ed._scales[key][0].set_value(0)
    pump(3500)


def tools(s):
    ed = s.open("Coneflowers")
    for title, name in (("Tone curve", "curve"), ("Color mixer", "color_mixer"), ("Color grading", "color_grading")):
        btn = ed.tool_btns.get(title) or next(b for t, b in ed.tool_btns.items() if t.lower().startswith(title.lower()[:7]))
        btn.set_active(True)
        if name == "curve":
            ed.curve_panel.set_curve([[0, 0], [0.25, 0.18], [0.75, 0.84], [1, 1]], ed.curve_panel.curves()["rgb"][1], notify=True)
            ed.curve_panel.active = True
            ed._curve_changed()
        pump(3000)
        s.snap(name, mark=[btn])
        btn.set_active(False)
        pump(400)


def crop(s):
    ed = s.open("Lake")
    ed.crop_btn.set_active(True)
    pump(2500)
    ed._choose_shape("16:9", 16 / 9)
    pump(1500)
    s.snap("crop", mark=[ed.crop_btn, ed.crop_shape_btn])
    ed.crop_angle.set_value(3.0)
    pump(900)
    s.snap("straighten", mark=[ed.crop_angle])
    ed._crop_reset()
    pump(1000)
    ed.crop_btn.set_active(False)
    pump(1500)


def masks(s):
    ed = s.open("Autumn")
    ed.mask_btn.set_active(True)
    p = ed.local_panel
    pump(1500)
    s.snap("masks_panel", mark=[ed.mask_btn, p])
    for kind, name, ev in (("gradient", "mask_gradient", -1.2), ("ellipse", "mask_radial", 1.4)):
        p._add(kind)
        p.selected.set("exposure.exposure", ev)
        p.changed()
        p.refresh()
        s.show_slider(p, "Exposure")
        s.snap(name)
        p._remove(p.selected)
        pump(600)
    p._add("brush")
    sh = p.selected.shape
    sh.update(size=0.07, hardness=0.5)
    local.begin_stroke(sh)
    sh["points"] += [[0.50 + 0.004 * i, 0.15 + 0.03 * i] for i in range(16)]
    p.selected.set("exposure.exposure", 1.0)
    p.changed()
    p.refresh()
    ed.mask_view.queue_draw()
    s.show_slider(p, "Hardness")
    s.snap("mask_brush")
    p._remove(p.selected)
    pump(600)

    p._add("gradient")
    a = p.selected
    a.set("exposure.exposure", 1.5)
    p._combine(a, "subtract", "ellipse")
    p._combine(a, "add", "ellipse")
    a.parts[1].shape["center"] = [0.2, 0.75]
    p._show_part(a, a.parts[0])
    p.changed()
    pump(2500)
    m = labeled(p, "Combine with another mask", Gtk.MenuButton)
    v = m.get_ancestor(Gtk.ScrolledWindow)
    ok, b = m.compute_bounds(p)
    v.get_vadjustment().set_value(b.get_y() - 330)
    pump(1500)
    rows = [labeled(p, t, Gtk.ToggleButton) for t in ("Without radial", "Plus radial")]
    m = labeled(p, "Combine with another mask", Gtk.MenuButton)
    s.snap("mask_combine", mark=rows + [m])
    m.popup()
    pump(1200)
    s.snap("mask_combine_menu", crop=(520, 180, SIZE[0], SIZE[1]))
    m.popdown()
    pump(300)
    p._remove(p.selected)
    pump(600)
    ed.mask_btn.set_active(False)

    ed = s.open("Lake")
    ed.mask_btn.set_active(True)
    ed.local_panel._add("luminance")
    ed.local_panel.selected.set("exposure.exposure", -1.0)
    ed.local_panel.changed()
    ed.local_panel.refresh()
    s.show_slider(ed.local_panel, "Darkest")
    s.snap("mask_luminance")
    ed.mask_btn.set_active(False)


def subject(s):
    models = s.eng.call("list_ai_models").result(30)
    if models.is_error or not any(x.get("task") == "mask" and x.get("status") == "downloaded" for x in models.json):
        print("no mask model: subject pictures left out")
        return
    ed = s.open("Autumn")
    ed.mask_btn.set_active(True)
    ed.subject.start()
    pump(4000)
    s.snap("subject_click")
    pick, ed.mask_view.pick = ed.mask_view.pick, None
    pick(0.68, 0.35)
    pump(60000, lambda: bool(ed.local_panel.adjustments))
    pump(3000)
    ed.local_panel.selected.set("exposure.exposure", 1.5)
    ed.local_panel.changed()
    ed.local_panel.refresh()
    s.show_slider(ed.local_panel, "Exposure")
    s.snap("subject_done")


def spots(s):
    ed = s.open("Snowy")
    btn = ed.tool_btns["Heal"]
    btn.set_active(True)
    pump(1500)
    begin = ed.spot_view
    rect = begin._rect()
    x, y, w, h = rect[:4]
    begin._begin(FakeGesture(), x + w * 0.62, y + h * 0.16)
    begin._end()
    pump(3500)
    s.snap("spots", mark=[btn])


class FakeGesture:
    def set_state(self, *_a):
        pass

    def get_current_button(self):
        return 1

    def get_current_event_state(self):
        return 0


def pairs(s):
    grad = {"type": "gradient", "anchor": [0.5, 0.45], "rotation": 0, "compression": 0.4, "curvature": 0.0}

    def disc(x, y, r=0.2, **more):
        return dict({"type": "ellipse", "center": [x, y], "radius": [r, r], "rotation": 0, "border": 0.12}, **more)
    def slid(photo, size=1000, **values):       # as if these sliders had been moved, "op__parameter=value"
        v = {k.replace("__", "."): x for k, x in values.items()}
        return s.render(photo, develop.stack_for(dict(develop.neutral_values(), **v)), size)
    s.row("pair_temp", [("Temp 4500 K", slid("Lake", channelmixerrgb__rel_temperature=4500)), ("As shot", slid("Lake")),
                        ("Temp 9000 K", slid("Lake", channelmixerrgb__rel_temperature=9000))])
    s.row("pair_exposure", [("Exposure -1", slid("Lake", exposure__exposure=-1)), ("As shot", slid("Lake")),
                            ("Exposure +1", slid("Lake", exposure__exposure=1))])
    s.row("pair_shadows", [("As shot", slid("Autumn")), ("Shadows / Blacks +80", slid("Autumn", shadhi__shadows=80))])
    s.row("pair_highlights", [("As shot", slid("Lake")), ("Highlights / Whites -80", slid("Lake", shadhi__highlights=-80))])
    s.row("pair_dehaze", [("As shot", slid("Snowy")), ("Dehaze +60", slid("Snowy", hazeremoval__strength=60))])
    s.row("pair_vibrance", [("As shot", slid("Sand")), ("Vibrance +80", slid("Sand", colorbalancergb__vibrance=80)),
                            ("Saturation +80", slid("Sand", colorbalancergb__saturation_global=80))])
    s.row("pair_sharpen", [("Without", slid("Peak", 2000)), ("Sharpening 150", slid("Peak", 2000, sharpen__amount=150))], crop="620x400+0-100")
    s.row("pair_noise", [("Without", slid("Milky", 2000)), ("Noise reduction 80", slid("Milky", 2000, nlmeans__luma=80, nlmeans__chroma=80))],
          crop="620x400+0+0")
    s.row("pair_vignette", [("Without", slid("Peak")), ("Vignette -80", slid("Peak", vignette__brightness=-80))])
    s.row("pair_grain", [("Without", slid("Lake", 2000)), ("Grain 60", slid("Lake", 2000, grain__strength=60))], crop="620x400+0-200")
    s.row("pair_glow", [("Without", slid("Waterfall")), ("Glow 40", slid("Waterfall", soften__amount=40))])
    s.row("pair_bw", [("Color", s.render("Autumn", [])), ("Black and white", s.render("Autumn", [g("monochrome")]))])
    dark, tree = 2.0, disc(0.70, 0.35, 0.28)
    s.row("pair_combine", [
        ("Gradient alone", s.render("Autumn", [masked(1, [grad], dark)])),
        ("Radial taken out", s.render("Autumn", [masked(1, [grad, dict(tree, op="subtract")], dark)])),
        ("Only the overlap", s.render("Autumn", [masked(1, [grad, dict(tree, op="intersect")], dark)]))])


ALL = {"library": library, "welcome": welcome, "editor": editor, "tools": tools, "crop": crop, "masks": masks, "subject": subject, "spots": spots, "pairs": pairs}


class App(Adw.Application):
    def do_activate(self):
        Adw.StyleManager.get_default().set_color_scheme(
            Adw.ColorScheme.FORCE_DARK if THEME == "dark" else Adw.ColorScheme.FORCE_LIGHT)
        css = Gtk.CssProvider()
        css.load_from_data(A.CSS.encode())
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        bad = 0
        s = Shots(self, self.eng)
        for name in GROUPS or ALL:
            try:
                ALL[name](s)
            except Exception:
                import traceback
                traceback.print_exc()
                bad = 1
        self.eng.close()
        shutil.rmtree(TMP, ignore_errors=True)
        os._exit(bad)


def main():
    os.makedirs(OUT + "/linux", exist_ok=True)
    os.makedirs(PHOTOS + "/new")
    src = os.path.join(REPO, "doc", "sample-photos")
    for f in sorted(os.listdir(src)):
        if f.endswith(".jpg"):
            shutil.copy(os.path.join(src, f), PHOTOS)
    eng = Engine(TMP + "/cfg", BINARY)
    eng.call("import_images", folder=PHOTOS).result(120)
    for f in ("Lake_sunrise_mist", "Snowy_ridge", "Peak_aerial", "Sand_dunes_dawn"):      # a card with new and known photos
        shutil.copy(os.path.join(src, f + ".jpg"), PHOTOS + "/new/" + f + "_2.jpg")
    app = App(application_id="io.github.douggreenak.Lighthouse.Shots", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.eng = eng
    app.run([])


if __name__ == "__main__":
    main()
