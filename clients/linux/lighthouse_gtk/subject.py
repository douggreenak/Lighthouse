"""Select subject, sky or background: the engine's local AI outlines it as a mask for a local adjustment. Subject and
background start from a click on the subject (background inverts the outline); sky is found from the picture itself."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from .engine import EngineError  # noqa: E402
from .local import mask_model  # noqa: E402

class SubjectFlow:
    def __init__(self, editor):
        self.editor = editor
        self.busy = False
        self.mode = "subject"

    def toast(self, message):
        self.editor.window.toast(message)

    def start(self, mode="subject"):
        """The Select subject, sky or background button: make sure the model is there, then wait for a click on the
        picture (sky needs none)."""
        if self.busy:
            return
        if self.editor.zoomed:
            self.toast("Zoom out to the whole photo to make a selection")
            return
        self.mode = mode
        self.busy = True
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

    def _ask(self, model):
        dlg = Adw.AlertDialog(
            heading="Download the subject selection model?",
            body="Lighthouse finds the subject on this computer; nothing about your photos is sent anywhere. "
                 "It needs a model file (a few hundred MB) downloaded once from GitHub.")
        dlg.add_response("cancel", "Not now")
        dlg.add_response("download", "Download")
        dlg.set_response_appearance("download", Adw.ResponseAppearance.SUGGESTED)

        def answered(_d, response):
            if response != "download":
                self.busy = False
                return
            self.toast("Downloading the model… this takes a minute")
            win = self.editor.get_root()
            fut = self.editor.engine.call("download_ai_model", model=model["id"])
            if hasattr(win, "busy_for"):
                win.busy_for(fut)
            fut.add_done_callback(lambda f: GLib.idle_add(self._downloaded, f))
        dlg.connect("response", answered)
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
        self.editor.mask_view.pick = self._clicked
        self.toast({"subject": "Click the subject", "remove": "Click what to remove"}.get(
            self.mode, "Click the subject to keep out of the selection"))

    def _clicked(self, fx, fy):
        self.toast({"sky": "Finding the sky…", "remove": "Finding the object…"}.get(self.mode, "Finding the subject…"))
        win = self.editor.get_root()
        args = {"target": "sky"} if self.mode == "sky" else {"points": [{"x": fx, "y": fy}]}
        fut = self.editor.engine.call("segment", imgid=self.editor.photo.imgid, **args)
        if hasattr(win, "busy_for"):
            win.busy_for(fut)
        fut.add_done_callback(lambda f: GLib.idle_add(self._segmented, f))

    def _segmented(self, fut):
        self.busy = False
        try:
            res = fut.result()
            if res.is_error:
                raise EngineError(res.text)
            shape = res.json["shape"]
        except (EngineError, ValueError, KeyError) as e:
            self.toast("Could not find the object: %s" % e if self.mode == "remove" else "Could not select the %s: %s" % (self.mode, e))
            return
        if self.mode == "remove":
            self.editor.remove_object(shape)
            return
        if not self.editor.local_panel.add_subject(shape, invert=self.mode == "background"):
            self.toast("All six local adjustments are used; remove one first")
