"""Finished pictures kept on the computer's own disk between sessions.

Opening a photo means decoding the original, often over a network, then rendering it. A picture made once is kept here,
named for everything it was made from (the file, its size and date, the edits, the size of the picture and the version of
Lighthouse), so the next time the photo opens it is on screen at local-disk speed while the sharp render is made again
behind it. Change the photo or an edit and the old picture is simply never asked for. It is only a cache: the oldest
pictures go when it outgrows its share of the disk, and deleting the folder loses nothing."""
import hashlib
import json
import os
import re
import shutil

from . import __version__
from .render_cache import disk_budget

_KEEP_CHECK = 25            # writes between looks at how big the folder has grown


def default_dir():
    base = os.environ.get("LIGHTHOUSE_CACHE_DIR") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "lighthouse")
    return os.path.join(base, "previews")


def _key(path, stack):
    """A name for the photo as it is now plus its edits, or None when the file cannot be looked at."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    text = json.dumps([__version__, os.path.abspath(path), st.st_size, st.st_mtime_ns, stack], sort_keys=True, default=str)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


class PreviewStore:
    def __init__(self, path=None, budget=None):
        self.path = path or default_dir()
        self._budget = budget
        self._writes = 0
        try:
            os.makedirs(self.path, exist_ok=True)
        except OSError:
            pass

    def get(self, photo_path, stack, size):
        """JPEG bytes of the picture nearest `size` for this photo and these edits, or None."""
        key = _key(photo_path, stack)
        if key is None:
            return None
        best = None
        try:
            names = os.listdir(self.path)
        except OSError:
            return None
        for name in names:
            m = re.fullmatch(re.escape(key) + r"-(\d+)\.jpg", name)
            if m and (best is None or abs(int(m.group(1)) - size) < abs(best[0] - size)):
                best = (int(m.group(1)), name)
        if best is None:
            return None
        full = os.path.join(self.path, best[1])
        try:
            with open(full, "rb") as f:
                data = f.read()
            os.utime(full)                      # used just now: the last to be dropped
        except OSError:
            return None
        return data or None

    def put(self, photo_path, stack, size, data):
        key = _key(photo_path, stack)
        if key is None or not data:
            return False
        full = os.path.join(self.path, "%s-%d.jpg" % (key, size))
        tmp = full + ".tmp"
        try:
            os.makedirs(self.path, exist_ok=True)
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, full)
        except OSError:                          # a full disk: this one is simply not kept
            try:
                os.remove(tmp)
            except OSError:
                pass
            return False
        self._writes += 1
        if self._writes % _KEEP_CHECK == 1:
            self.trim()
        return True

    def trim(self):
        """Drop the least recently used pictures until the folder fits its share of the disk."""
        budget = self._budget or disk_budget(self.path)
        files = []
        try:
            for name in os.listdir(self.path):
                full = os.path.join(self.path, name)
                st = os.stat(full)
                files.append((st.st_mtime, st.st_size, full))
        except OSError:
            return
        total = sum(f[1] for f in files)
        for _mtime, size, full in sorted(files):
            if total <= budget:
                break
            try:
                os.remove(full)
                total -= size
            except OSError:
                pass

    def total(self):
        try:
            return sum(os.path.getsize(os.path.join(self.path, n)) for n in os.listdir(self.path))
        except OSError:
            return 0

    def clear(self):
        shutil.rmtree(self.path, ignore_errors=True)
