"""Select subject, sky or background: the engine's local AI outlines it as a mask for a local adjustment. Subject and
background start from a click on the subject (background inverts the outline); sky is found from the picture itself."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from . import local  # noqa: E402
from .engine import EngineError  # noqa: E402
from .local import mask_model  # noqa: E402

HOVER_MS = 80                  # a moment's rest before asking what is under the pointer


class SubjectFlow:
    def __init__(self, editor):
        self.editor = editor
        self.busy = False
        self.mode = "subject"
        self.hint = None              # the message shown while waiting for a click
        self._over, self._wait, self._asking = None, 0, False

    def toast(self, message):
        self.editor.window.toast(message)

    then = None

    def ask_for_remove(self, then):
        """Offer the model "Fill with AI" needs, and run `then` once it is here."""
        if self.busy:
            return
        self.busy = True
        self._ask({"id": "lighthouse-inpaint", "name": "LaMa"}, "Download the fill model?",
                  "Lighthouse fills in what you remove on this computer; nothing about your photos is sent anywhere. "
                  "It needs a model (208 MB) downloaded once, from Hugging Face.", then)

    def start(self, mode="subject", values=None):
        """The Select subject, sky or background button: make sure the model is there, then wait for a click on the
        picture (sky needs none)."""
        self.cancel()                 # another choice while waiting for the click
        if self.busy:
            return
        self.then = None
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
                  "It needs model files (about 500 MB) downloaded once, from GitHub and Hugging Face.", then=None):
        dlg = Adw.AlertDialog(heading=heading, body=body)
        dlg.add_response("cancel", "Not now")
        dlg.add_response("download", "Download")
        dlg.set_response_appearance("download", Adw.ResponseAppearance.SUGGESTED)

        def answered(_d, response):
            if response != "download":
                self.busy = False
                return
            self.then = then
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
        then, self.then = self.then, None
        if then:                      # a model for something other than selecting
            self.busy = False
            then()
        else:
            self._arm()

    def _arm(self):
        if self.mode == "sky":
            self._clicked(0.5, 0.0)       # the engine finds the sky itself
            return
        # the slow part looks at the whole photo: it starts now, not with the click
        if self.mode != "depth":
            self.editor.engine.call("segment", imgid=self.editor.photo.imgid, prepare=True)
        view = self.editor.mask_view
        view.pick = self._clicked
        view.hover = self._hover if self.mode in ("subject", "background") else None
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
        self._hover_off()
        self.busy = False
        return True

    # -- what a click would select, shown as the pointer moves ---------------
    def _hover(self, point):
        self._over = point
        if point is None:
            self._outlined(None)
        elif not self._wait and not self._asking:
            self._wait = GLib.timeout_add(HOVER_MS, self._ask_hover)

    def _ask_hover(self):
        self._wait = 0
        point = self._over
        if point is None or self.hint is None:
            return GLib.SOURCE_REMOVE
        self._asking = True
        fut = self.editor.engine.call("segment", imgid=self.editor.photo.imgid, target="hover",
                                      points=[{"x": point[0], "y": point[1]}])

        def ready(f):
            self._asking = False
            if self.hint is None or self._over is None:
                return GLib.SOURCE_REMOVE
            try:
                res = f.result().json
                # most of the frame is not a thing someone is pointing at
                self._outlined(res["shape"]["nodes"] if res["area"] < 0.5 else None)
            except (EngineError, ValueError, KeyError, TypeError):
                self._outlined(None)
            if self._over != point:
                self._hover(self._over)       # the pointer moved on while the engine looked
            return GLib.SOURCE_REMOVE
        fut.add_done_callback(lambda f: GLib.idle_add(ready, f))
        return GLib.SOURCE_REMOVE

    def _outlined(self, nodes):
        view = self.editor.mask_view
        if view.outline != nodes:
            view.outline = nodes
            view.queue_draw()

    def _hover_off(self):
        if self._wait:
            GLib.source_remove(self._wait)
            self._wait = 0
        self._over = None
        self.editor.mask_view.hover = None
        self._outlined(None)

    def _clicked(self, fx, fy):
        self._hover_off()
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
