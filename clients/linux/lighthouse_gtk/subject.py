"""Select subject: click the subject and the engine's local AI outlines it as a mask for a local adjustment."""
import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib  # noqa: E402

from .engine import EngineError  # noqa: E402

TASK = "mask"


def mask_model(models):
    """The model to use for subject selection from a list_ai_models answer: the default one for the task, or
    the first. None when the engine has none (a build without AI support answers an error instead)."""
    ours = [m for m in models if m.get("task") == TASK]
    return next((m for m in ours if m.get("default")), ours[0] if ours else None)


class SubjectFlow:
    def __init__(self, editor):
        self.editor = editor
        self.busy = False

    def toast(self, message):
        self.editor.window.toast(message)

    def start(self):
        """The Select subject button: make sure the model is there, then wait for a click on the picture."""
        if self.busy:
            return
        if self.editor.zoomed:
            self.toast("Zoom out to the whole photo to select a subject")
            return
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
            self.editor.engine.call("download_ai_model", model=model["id"]).add_done_callback(
                lambda f: GLib.idle_add(self._downloaded, f))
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
        self.editor.mask_view.pick = self._clicked
        self.toast("Click the subject")

    def _clicked(self, fx, fy):
        self.toast("Finding the subject…")
        self.editor.engine.call("segment", imgid=self.editor.photo.imgid, points=[{"x": fx, "y": fy}]).add_done_callback(
            lambda f: GLib.idle_add(self._segmented, f))

    def _segmented(self, fut):
        self.busy = False
        try:
            res = fut.result()
            if res.is_error:
                raise EngineError(res.text)
            shape = res.json["shape"]
        except (EngineError, ValueError, KeyError) as e:
            self.toast("Could not select a subject: %s" % e)
            return
        if not self.editor.local_panel.add_subject(shape):
            self.toast("All six local adjustments are used; remove one first")
