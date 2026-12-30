"""AI Denoise: the window that asks, and the bar that shows how far it is while the photos stay usable. The engine makes a
new, clean raw beside the old one in the grid; the photo itself is not changed."""
import threading
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import prefs  # noqa: E402
from .denoise_run import ENLARGE_MODEL, MODEL, DenoiseRun, is_raw  # noqa: E402
from .engine import EngineError  # noqa: E402


class DenoiseActions:
    _denoising = None           # the DenoiseRun on its way

    def denoise_bar(self):
        self.denoise_label = Gtk.Label(xalign=0, css_classes=["numeric"])
        self.denoise_progress = Gtk.ProgressBar(hexpand=True, valign=Gtk.Align.CENTER)
        self.denoise_stop = Gtk.Button(label="Stop", tooltip_text="Stop. The photos already done stay.")
        self.denoise_stop.connect("clicked", lambda _b: self._stop_denoise())
        bar = Gtk.Box(spacing=12, margin_start=12, margin_end=12, margin_top=6, margin_bottom=6)
        for w in (self.denoise_label, self.denoise_progress, self.denoise_stop):
            bar.append(w)
        self.denoise_reveal = Gtk.Revealer(child=bar, transition_type=Gtk.RevealerTransitionType.SLIDE_UP)
        return self.denoise_reveal

    def ask_denoise(self):
        """For the photo in the editor, or the picked ones."""
        if self._denoising:
            self.toast("Photos are already being denoised")
            return
        photos = [self.editor.photo] if self.editor is not None else self.picked_photos()
        raws = [p for p in photos if is_raw(p.path)]
        if not raws:
            self.toast("AI Denoise works on raw photos" if photos else "Select the photos to denoise")
            return

        def models(fut):
            try:
                res = fut.result()
                if res.is_error:
                    raise EngineError(res.text)
                have = any(m["id"] == MODEL and m["status"] == "downloaded" for m in res.json)
            except (EngineError, ValueError, KeyError) as e:
                self.toast("AI Denoise is not available: %s" % e)
                return
            self._show_denoise(raws, len(photos) - len(raws), have)
        self.engine.call("list_ai_models").add_done_callback(lambda f: GLib.idle_add(models, f))

    def ask_enlarge(self):
        """Super Resolution for the photo in the editor, or the picked ones."""
        if self._denoising:
            self.toast("Photos are already being worked on")
            return
        photos = [self.editor.photo] if self.editor is not None else self.picked_photos()
        if not photos:
            self.toast("Select the photos to enlarge")
            return

        def models(fut):
            try:
                res = fut.result()
                if res.is_error:
                    raise EngineError(res.text)
                have = any(m["id"] == ENLARGE_MODEL and m["status"] == "downloaded" for m in res.json)
            except (EngineError, ValueError, KeyError) as e:
                self.toast("Super Resolution is not available: %s" % e)
                return
            self._show_enlarge(photos, have)
        self.engine.call("list_ai_models").add_done_callback(lambda f: GLib.idle_add(models, f))

    def _show_enlarge(self, photos, have):
        n = len(photos)
        body = ("Makes a copy of %s twice as wide and twice as high, edits included, and stacks it with the original. "
                "This can take several minutes for each photo; you can go on working."
                % ("this photo" if n == 1 else "each of the %d photos" % n))
        if not have:
            body += ("\n\nThe first time, a 55 MB model is downloaded from GitHub. It runs on this computer: your photos "
                     "are not sent anywhere.")
        dlg = Adw.AlertDialog(heading="Super Resolution", body=body)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("go", "Enlarge" if have else "Download and enlarge")
        dlg.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("go")

        def answered(_d, response):
            if response == "go" and not self._denoising:
                self._start_denoise([p.imgid for p in photos], None, have)
        dlg.connect("response", answered)
        dlg.present(self)

    def _show_denoise(self, raws, skipped, have):
        n = len(raws)
        body = ("Makes a clean copy of %s, with the same edits, and stacks it with the original. This takes from half a "
                "minute to a few minutes for each photo; you can go on working." % ("this photo" if n == 1 else "each of the %d photos" % n))
        if skipped:
            body += "\n\n%d of the photos you picked %s not raw and will be left out." % (skipped, "is" if skipped == 1 else "are")
        if not have:
            body += ("\n\nThe first time, a 55 MB model is downloaded from GitHub. It runs on this computer: your photos are "
                     "not sent anywhere.")
        dlg = Adw.AlertDialog(heading="AI Denoise", body=body)
        amount = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 10, 100, 5)
        amount.set_value(prefs.get("denoise_amount", 100))
        amount.set_draw_value(True)
        amount.set_value_pos(Gtk.PositionType.RIGHT)
        amount.set_format_value_func(lambda _s, v: "%d%%" % v)
        amount.set_hexpand(True)
        amount.update_property([Gtk.AccessibleProperty.LABEL], ["Amount"])
        row = Gtk.Box(spacing=12)
        row.append(Gtk.Label(label="Amount"))
        row.append(amount)
        dlg.set_extra_child(row)
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("go", "Denoise" if have else "Download and denoise")
        dlg.set_response_appearance("go", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("go")

        def answered(_d, response):
            if response == "go" and not self._denoising:
                prefs.put("denoise_amount", int(amount.get_value()))
                self._start_denoise([p.imgid for p in raws], amount.get_value(), have)
        dlg.connect("response", answered)
        dlg.present(self)

    def _start_denoise(self, ids, amount, have):
        """`amount` None enlarges instead of denoising."""
        enlarge = amount is None
        tool, model = ("enlarge_photo", ENLARGE_MODEL) if enlarge else ("denoise_photo", MODEL)
        run = self._denoising = DenoiseRun(len(ids), enlarge)
        self.denoise_stop.set_sensitive(have)
        self.denoise_reveal.set_reveal_child(True)
        self._show_denoise_progress(run)
        engine = self.engine

        def downloading(_model, fraction):
            GLib.idle_add(lambda: (self.denoise_label.set_text("Downloading the model, %d%%" % (fraction * 100)),
                                   self.denoise_progress.set_fraction(fraction), False)[-1])

        def ask(**args):
            res = engine.call(tool, **args).result(300)
            if res.is_error:
                raise EngineError(res.text)
            return res.json

        def work():
            try:
                if not have:
                    engine.progress["download_ai_model"] = downloading
                    res = engine.call("download_ai_model", model=model).result(3600)
                    if res.is_error:
                        raise EngineError(res.text)
                    GLib.idle_add(self.denoise_stop.set_sensitive, True)
            except EngineError as e:
                run.went_wrong(str(e))
                run.cancelled = True
            finally:
                engine.progress.pop("download_ai_model", None)
            for imgid in ids:
                if run.over:
                    break
                try:
                    GLib.idle_add(self._show_denoise_progress, run)
                    now = ask(imgid=imgid) if enlarge else ask(imgid=imgid, amount=amount)
                    while now["state"] == "running":
                        time.sleep(0.5)
                        now = ask(action="stop" if run.cancelled else "status")
                        run.fraction = now.get("progress", 1.0)
                        GLib.idle_add(self._show_denoise_progress, run)
                    if now["state"] == "done":
                        run.finished(now["imgid"])
                        GLib.idle_add(self.refresh)
                except (EngineError, ValueError, KeyError) as e:
                    run.went_wrong(str(e))
                    if not engine.alive:
                        break
            GLib.idle_add(self._denoise_finished, run)
        threading.Thread(target=work, daemon=True).start()

    def _stop_denoise(self):
        if self._denoising:
            self._denoising.cancelled = True
            self.denoise_label.set_text("Stopping…")
            self.denoise_stop.set_sensitive(False)

    def _show_denoise_progress(self, run):
        if not run.cancelled:
            text, fraction = run.progress()
            self.denoise_label.set_text(text)
            self.denoise_progress.set_fraction(fraction)
        return GLib.SOURCE_REMOVE

    def _denoise_finished(self, run):
        self._denoising = None
        self.denoise_reveal.set_reveal_child(False)
        t = Adw.Toast(title=run.summary(), timeout=10)
        if run.made:
            t.set_button_label("Open")
            t.connect("button-clicked", lambda _t: self.open_when_listed(run.made[-1]))
        self._show_toast(t)
        return GLib.SOURCE_REMOVE
