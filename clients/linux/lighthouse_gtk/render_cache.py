"""A temporary cache of rendered pictures on the local disk.

Editing photos that live on a network share, every render reads the original over the network. The pictures kept ready
for the neighbouring photos used to be held in memory; here they are files in a folder on the computer's own disk, so
they cost no RAM, many more can be kept, and a photo seen before opens at local-disk speed. The folder is emptied when
Lighthouse starts and when it quits: it is only a cache, never something to keep."""
import collections
import os
import shutil
import tempfile


def default_dir():
    base = os.environ.get("LIGHTHOUSE_CACHE_DIR") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"), "lighthouse")
    return os.path.join(base, "renders")


def _sweep_dead(root):
    """Remove what runs that are no longer there left: one folder for each running Lighthouse."""
    try:
        names = os.listdir(root)
    except OSError:
        return
    for name in names:
        pid = name.rsplit("-", 1)[-1]
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            os.kill(int(pid), 0)
        except ProcessLookupError:
            shutil.rmtree(os.path.join(root, name), ignore_errors=True)
        except OSError:
            pass            # not ours to ask about: left alone


def disk_budget(path):
    """Bytes of disk worth using: a tenth of what is free (at least 256 MB, at most 4 GB)."""
    try:
        free = shutil.disk_usage(path).free
    except OSError:
        return 512 << 20
    return int(min(max(free * 0.1, 256 << 20), 4 << 30))


class RenderCache:
    """imgid -> PNG bytes, kept as files, least recently used first. Dict-like for what the window needs."""

    def __init__(self, path=None):
        root = path or default_dir()
        _sweep_dead(root)
        self.path = os.path.join(root, "run-%d" % os.getpid())
        shutil.rmtree(self.path, ignore_errors=True)       # what an earlier run left is of no use
        try:
            os.makedirs(self.path, exist_ok=True)
            self.ok = True
        except OSError:
            self.path = tempfile.mkdtemp(prefix="lighthouse-renders-")
            self.ok = True
        self._sizes = collections.OrderedDict()            # imgid -> bytes on disk, oldest first

    def _file(self, key):
        return os.path.join(self.path, "%s.png" % key)

    def __len__(self):
        return len(self._sizes)

    def __contains__(self, key):
        return key in self._sizes

    def __iter__(self):
        return iter(list(self._sizes))

    def __setitem__(self, key, data):
        tmp = self._file(key) + ".tmp"
        try:
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, self._file(key))
        except OSError:                                    # a full disk: this one is simply not kept
            try:
                os.remove(tmp)
            except OSError:
                pass
            self._sizes.pop(key, None)
            return
        self._sizes[key] = len(data)
        self._sizes.move_to_end(key)

    def get(self, key, default=None):
        if key not in self._sizes:
            return default
        try:
            with open(self._file(key), "rb") as f:
                data = f.read()
        except OSError:
            self._sizes.pop(key, None)
            return default
        self._sizes.move_to_end(key)
        return data

    def pop(self, key, default=None):
        if key not in self._sizes:
            return default
        self._sizes.pop(key)
        try:
            os.remove(self._file(key))
        except OSError:
            pass
        return True

    def clear(self):
        for key in list(self._sizes):
            self.pop(key)

    def total(self):
        """Bytes on disk."""
        return sum(self._sizes.values())

    def average(self):
        return self.total() / len(self._sizes) if self._sizes else 0

    def close(self):
        shutil.rmtree(self.path, ignore_errors=True)
        try:
            os.rmdir(os.path.dirname(self.path))
        except OSError:
            pass
        self._sizes.clear()
