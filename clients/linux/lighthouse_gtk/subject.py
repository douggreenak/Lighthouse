"""Select subject, sky or background: the engine's local AI outlines it as a mask for a local adjustment. Subject and
background start from a click on the subject (background inverts the outline); sky is found from the picture itself."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import local  # noqa: E402
from .engine import EngineError  # noqa: E402
from .local import mask_model  # noqa: E402

class SubjectFlow:
    def __init__(self, editor):
        self.editor = editor
        self.busy = False
        self.mode = "subject"
        self.hint = None              # the message shown while waiting for a click

    def toast(self, message):
        self.editor.window.toast(message)

    def start(self, mode="subject", values=None):
        """The Select subject, sky or background button: make sure the model is there, then wait for a click on the
        picture (sky needs none)."""
        self.cancel()                 # another choice while waiting for the click
        if self.busy:
            return
        self.mode = mode
        self.values = values          # the sliders an adaptive preset gives the new mask
        self.busy = True
        if mode == "depth":           # a model of its own: nothing else needs to be there
            self.editor.engine.call("segment", imgid=self.editor.photo.imgid, target="depth", prepare=True
                                    ).add_done_callback(lambda f: GLib.idle_add(self._depth_ready, f))
            return
        self.editor.engine.call("list_ai_models").add_done_callback(lambda f: GLib.idle_add(self._models, f))

    def _models(self, fut):
        try:
            res = fut.result()
            if res.is_error:
                raise EngineError(res.text)
            model = mask_model(res.json)
        except (EngineError, ValueError) as e:
            self.busy = False
            self.toast("Subject selection is not available: %s" % e)
            return
        if model is None:
            self.busy = False
            self.toast("This engine has no subject selection model")
        elif model.get("status") == "downloaded":
            self._arm()
        else:
            self._ask(model)

    def _depth_ready(self, fut):
        try:
            res = fut.result()
            if res.is_error:
                raise EngineError(res.text)
            ready = res.json["ready"]
        except (EngineError, ValueError, KeyError) as e:
            self.busy = False
            self.toast("Depth blur is not available: %s" % e)
            return
        if ready:
            self._arm()
        else:
            self._ask({"id": "lighthouse-depth", "name": "Depth Anything V2 Small"},
                      "Download the depth model?",
                      "Lighthouse works out how far away things are on this computer; nothing about your photos is sent "
                      "anywhere. It needs a model (99 MB) downloaded once, from Hugging Face.")

    def _ask(self, model, heading="Download the subject selection model?",
             body="Lighthouse finds the subject on this computer; nothing about your photos is sent anywhere. "
                  "It needs model files (about 500 MB) downloaded once, from GitHub and Hugging Face."):
        dlg = Adw.AlertDialog(heading=heading, body=body)
        dlg.add_response("cancel", "Not now")
        dlg.add_response("download", "Download")
        dlg.set_response_appearance("download", Adw.ResponseAppearance.SUGGESTED)

        def answered(_d, response):
            if response != "download":
                self.busy = False
                return
            self._download(model)
        dlg.connect("response", answered)
        dlg.present(self.editor.get_root())

    def _download(self, model):
        """Download with a progress bar in a dialog (the engine reports how far it has got)."""
        bar = Gtk.ProgressBar(show_text=True, text="Starting…")
        dlg = Adw.AlertDialog(heading="Downloading the model", body="%s\nIt is downloaded once, then kept." % model.get("name", model["id"]))
        dlg.set_extra_child(bar)
        dlg.add_response("hide", "Hide")
        engine = self.editor.engine

        def progress(mid, fraction):
            if mid == model["id"]:
                GLib.idle_add(lambda: (bar.set_fraction(fraction), bar.set_text("%d%%" % round(fraction * 100)), False)[-1])
        engine.progress["download_ai_model"] = progress
        pulse = GLib.timeout_add(250, lambda: (bar.pulse() if bar.get_fraction() == 0 else None, True)[-1])
        self.bar = bar
        fut = engine.call("download_ai_model", model=model["id"])

        def done(f):
            def finish():
                GLib.source_remove(pulse)
                engine.progress.pop("download_ai_model", None)
                dlg.force_close()
                self._downloaded(f)
                return False
            GLib.idle_add(finish)
        fut.add_done_callback(done)
        dlg.present(self.editor.get_root())

    def _downloaded(self, fut):
        try:
            res = fut.result()
            if res.is_error:
                raise EngineError(res.text)
        except EngineError as e:
            self.busy = False
            self.toast("Could not download the model: %s" % e)
            return
        self._arm()

    def _arm(self):
        if self.mode == "sky":
            self._clicked(0.5, 0.0)       # the engine finds the sky itself
            return
        # the slow part looks at the whole photo: it starts now, not with the click
        if self.mode != "depth":
            self.editor.engine.call("segment", imgid=self.editor.photo.imgid, prepare=True)
        self.editor.mask_view.pick = self._clicked
        # stays until the click: gone after a few seconds, nothing would say what the next click does
        words = {"subject": "Click the subject", "depth": "Click what should stay sharp"}
        self.hint = Adw.Toast(title=words.get(self.mode, "Click the subject to keep out of the selection"),
                              button_label="Cancel", timeout=0)
        self.hint.connect("button-clicked", lambda *_a: self.cancel())
        self.editor.window._show_toast(self.hint)

    def cancel(self):
        """No longer wait for a click. True when it was."""
        if self.hint is None:
            return False
        hint, self.hint = self.hint, None
        hint.dismiss()
        self.editor.mask_view.pick = None
        self.busy = False
        return True

    def _clicked(self, fx, fy):
        self.hint = None              # the next message takes its place
        words = {"sky": "Finding the sky…", "depth": "Measuring the depth…"}
        self.finding = Adw.Toast(title=words.get(self.mode, "Finding the subject…"), timeout=0)
        self.editor.window._show_toast(self.finding)
        win = self.editor.get_root()
        args = {"target": "sky"} if self.mode == "sky" else {"points": [{"x": fx, "y": fy}]}
        if self.mode == "depth":
            args["target"] = "depth"
        fut = self.editor.engine.call("segment", imgid=self.editor.photo.imgid, **args)
        if hasattr(win, "busy_for"):
            win.busy_for(fut)
        fut.add_done_callback(lambda f: GLib.idle_add(self._segmented, f))

    def _segmented(self, fut):
        self.busy = False
        self.finding.dismiss()
        try:
            res = fut.result()
            if res.is_error:
                raise EngineError(res.text)
            matte = res.json.get("matte")
            shape = {"type": "raster", "matte": matte} if matte else res.json["shape"]
            far = res.json.get("far")
        except (EngineError, ValueError, KeyError) as e:
            self.toast("Could not blur by depth: %s" % e if self.mode == "depth" else
                       "Could not select the %s: %s" % (self.mode, e))
            return
        if not self.editor.local_panel.add_subject(shape, invert=self.mode == "background", values=self.values):
            self.toast("All six local adjustments are used; remove one first")
        elif far:
            self.editor.local_panel.add_subject({"type": "raster", "matte": far}, values=local.DEPTH_FAR)
