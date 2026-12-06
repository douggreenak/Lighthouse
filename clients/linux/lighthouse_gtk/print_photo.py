"""The print command: develop the photo, then hand it to GTK's print dialog."""
import os

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import GdkPixbuf, GLib, Gtk  # noqa: E402

from .engine import EngineError  # noqa: E402
from .printing import develop_path, fit, pixels_for  # noqa: E402


def print_photo(window, photo, action=Gtk.PrintOperationAction.PRINT_DIALOG, pdf_path=None, done=None):
    """Develop `photo` at print size and print it. With action EXPORT and `pdf_path` it writes a PDF instead
    (what the tests use). `done(message)` is called on the main thread when it is over."""
    path = develop_path()
    page_pts = _page_size(window)
    size = pixels_for(*page_pts)

    def developed(fut):
        try:
            res = fut.result()
            if res.is_error:
                raise EngineError(res.text)
        except Exception as e:                   # noqa: BLE001
            GLib.idle_add(_finish, path, done, "Could not prepare the print: %s" % e)
            return
        GLib.idle_add(_run, window, path, action, pdf_path, done, os.path.basename(photo.path))

    window.engine.call("export_images", input={"imgid": photo.imgid}, out_path=path, format="jpeg", quality=95,
                       width=size, height=size, high_quality=True).add_done_callback(developed)


def _page_size(window):
    setup = Gtk.PageSetup()
    return setup.get_paper_width(Gtk.Unit.POINTS), setup.get_paper_height(Gtk.Unit.POINTS)


def _finish(path, done, message):
    try:
        os.remove(path)
    except OSError:
        pass
    if done:
        done(message)
    return GLib.SOURCE_REMOVE


def _run(window, path, action, pdf_path, done, title):
    try:
        pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
    except GLib.Error as e:
        return _finish(path, done, "Could not read the developed photo: %s" % e.message)
    op = Gtk.PrintOperation(job_name="Lighthouse: " + title, n_pages=1, embed_page_setup=True)
    op.set_default_page_setup(Gtk.PageSetup())
    if pdf_path:
        op.set_export_filename(pdf_path)

    def draw(_op, ctx, _n):
        cr = ctx.get_cairo_context()
        x, y, w, h = fit(ctx.get_width(), ctx.get_height(), pixbuf.get_width(), pixbuf.get_height())
        cr.translate(x, y)
        cr.scale(w / pixbuf.get_width(), h / pixbuf.get_height())
        from gi.repository import Gdk
        Gdk.cairo_set_source_pixbuf(cr, pixbuf, 0, 0)
        cr.paint()

    op.connect("draw-page", draw)
    try:
        result = op.run(action, window)
    except GLib.Error as e:
        return _finish(path, done, "Could not print: %s" % e.message)
    message = {Gtk.PrintOperationResult.APPLY: "Sent to the printer",
               Gtk.PrintOperationResult.IN_PROGRESS: "Printing…",
               Gtk.PrintOperationResult.CANCEL: ""}.get(result, "")
    return _finish(path, done, message)
