"""Notice a camera card being inserted and offer to import from it.

The folder logic is plain Python (tested without a card); CardWatcher only wires it to GIO's mount events."""
import os

PICTURE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".heif", ".avif", ".jxl", ".webp",
    ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".raf", ".orf", ".rw2", ".pef",
    ".srw", ".x3f", ".3fr", ".erf", ".kdc", ".mrw", ".raw", ".iiq", ".rwl",
}
MAX_SCAN = 20000        # a card holds a few thousand pictures; stop counting well past that


def is_picture(name):
    return os.path.splitext(name)[1].lower() in PICTURE_EXTENSIONS


def count_pictures(folder, limit=MAX_SCAN):
    """How many pictures are under `folder` (a card has them one or two levels down, in DCIM/100CANON), up to `limit`."""
    n = 0
    for _root, _dirs, files in os.walk(folder):
        n += sum(1 for f in files if is_picture(f) and not f.startswith("."))
        if n >= limit:
            return limit
    return n


def card_source(mount_root):
    """The folder to import from when something is mounted at `mount_root`, and how many pictures it holds; (None, 0)
    when it is not a camera card. A card has a DCIM folder; any other disk is left alone, since an external drive
    full of pictures is a library, not something to copy in."""
    if not mount_root or not os.path.isdir(mount_root):
        return None, 0
    for name in os.listdir(mount_root):
        if name.upper() == "DCIM" and os.path.isdir(os.path.join(mount_root, name)):
            folder = os.path.join(mount_root, name)
            n = count_pictures(folder)
            return (folder, n) if n else (None, 0)
    return None, 0


def message(label, count):
    what = "%d photo%s" % (count, "" if count == 1 else "s") if count < MAX_SCAN else "many photos"
    return "%s inserted: %s" % (label or "A camera card", what)


class CardWatcher:
    """Calls `found(folder, label, count)` on the main loop when a card with pictures on it is mounted."""

    def __init__(self, found):
        import threading

        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
        self._found, self._glib, self._threading = found, GLib, threading
        self.monitor = Gio.VolumeMonitor.get()
        self._id = self.monitor.connect("mount-added", self._mounted)

    def _mounted(self, _monitor, mount):
        root = mount.get_root()
        path = root.get_path() if root else None
        label = mount.get_name()

        def scan():
            folder, n = card_source(path)
            if folder:
                self._glib.idle_add(self._found, folder, label, n)
        self._threading.Thread(target=scan, daemon=True).start()

    def stop(self):
        if self._id:
            self.monitor.disconnect(self._id)
            self._id = 0
