"""Projects: a small file the user saves wherever they like, and the library folder that sits beside it.

`Holiday.lighthouse` is JSON (name, created, the library folder's name); the engine's config directory, which holds
the catalog, is `Holiday.library/` next to it. Moving the two together moves the project. A list of recent projects
is kept apart from any project, in the user's config directory. Free of GTK so it can be tested without a display.
"""
import hashlib
import json
import os
import re
import shutil
import threading
import time

EXTENSION = ".lighthouse"
FORMAT = 1
MAX_RECENT = 12


class ProjectError(Exception):
    pass


class Project:
    def __init__(self, path, name, library, remote=None):
        self.path = path            # the project file
        self.name = name
        self.configdir = library    # the engine's config directory (an absolute path)
        # on a network share the catalog is a database, and a database does not work over SMB or NFS (file locks that
        # do not lock, writes that arrive late). The engine uses a copy on this computer's disk, `configdir`, and the
        # copy on the share, `remote`, is brought up to date when the project is closed; see prepare() and push()
        self.remote = remote

    def __repr__(self):
        return "Project(%r)" % self.path


NETWORK_FS = {"nfs", "nfs3", "nfs4", "cifs", "smb", "smb2", "smb3", "smbfs", "afs", "ceph", "9p", "ncpfs", "davfs",
              "fuse.sshfs", "fuse.davfs", "fuse.rclone", "fuse.gvfsd-fuse", "fuse.smbnetfs", "fuse.s3fs", "fuse.curlftpfs",
              "fuse.cifs", "lustre", "glusterfs", "fuse.glusterfs", "afpfs", "webdav", "fuse.afpfs"}


def _mounts():
    try:
        with open("/proc/mounts", encoding="utf-8", errors="replace") as f:
            for line in f:
                bits = line.split()
                if len(bits) >= 3:
                    yield bits[1].replace("\\040", " "), bits[2]
    except OSError:
        return


def is_network_path(path, resolve=True):
    """True when `path` is on a network share: a mounted SMB, NFS, SSHFS or gvfs location, or a Windows UNC path.
    LIGHTHOUSE_FORCE_NETWORK=1 says yes to everything (for tests)."""
    if os.environ.get("LIGHTHOUSE_FORCE_NETWORK") == "1":
        return True
    if path.startswith("\\\\") or path.startswith("//"):
        return True                         # a Windows UNC path
    # `resolve` follows links to find the real place, which asks the disk (a share that is away makes that slow)
    path = os.path.realpath(path) if resolve and os.path.exists(os.path.dirname(os.path.abspath(path))) else os.path.abspath(path)
    if path.startswith("\\\\") or re.match(r"^/run/user/\d+/gvfs/", path) or "/.gvfs/" in path:
        return True
    best, kind = "", ""
    for mount, fstype in _mounts():
        if (path == mount or path.startswith(mount.rstrip("/") + "/")) and len(mount) >= len(best):
            best, kind = mount, fstype
    return kind in NETWORK_FS


def work_dir(path):
    """Where the engine keeps the catalog of a project that is on a network share: on this computer's disk."""
    base = os.environ.get("LIGHTHOUSE_DATA_DIR") or os.path.join(
        os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "lighthouse")
    stem = os.path.splitext(os.path.basename(path))[0]
    key = hashlib.sha1(os.path.abspath(path).encode("utf-8", "replace")).hexdigest()[:10]
    return os.path.join(base, "network-libraries", "%s-%s.library" % (stem, key))


def _library_dir(path):
    stem = os.path.splitext(os.path.basename(path))[0]
    return stem + ".library"


def normalize(path):
    """The project file's path with the extension on it."""
    path = os.path.abspath(path)
    return path if path.lower().endswith(EXTENSION) else path + EXTENSION


def create(path, name=None):
    """Make a project file at `path` and its library folder; raises ProjectError if one is already there."""
    path = normalize(path)
    if os.path.exists(path):
        raise ProjectError("%s already exists" % os.path.basename(path))
    name = (name or os.path.splitext(os.path.basename(path))[0]).strip() or "Untitled"
    library = _library_dir(path)
    try:
        os.makedirs(os.path.join(os.path.dirname(path), library), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"lighthouse_project": FORMAT, "name": name, "created": int(time.time()),
                       "library": library}, f, indent=2)
    except OSError as e:
        raise ProjectError("Could not create the project: %s" % (e.strerror or e)) from e
    remote = os.path.join(os.path.dirname(path), library)
    if is_network_path(path):
        try:
            os.makedirs(work_dir(path), exist_ok=True)
        except OSError as e:
            raise ProjectError("Could not create the project: %s" % (e.strerror or e)) from e
        return Project(path, name, work_dir(path), remote)
    return Project(path, name, remote)


# how long a project file may take to answer before its share counts as away
READ_WAIT = 8


def _read_text(path):
    """The file's text, giving up on a share that has stopped answering (an OSError then, as for one that is gone)."""
    got = []

    def read():
        try:
            with open(path, encoding="utf-8") as f:
                got.append(f.read())
        except (OSError, ValueError) as e:
            got.append(e)
    t = threading.Thread(target=read, daemon=True)
    t.start()
    t.join(READ_WAIT)
    if not got:
        raise OSError(110, "the share is not answering")
    if isinstance(got[0], Exception):
        raise got[0]
    return got[0]


def has_local_copy(path):
    """True when this computer keeps a copy of the library of the project at `path`, one on a share."""
    return os.path.isfile(os.path.join(work_dir(path), "library.db"))


def load(path):
    """Read a project file; raises ProjectError when it is missing or is not one."""
    path = os.path.abspath(path)
    try:
        data = json.loads(_read_text(path))
    except OSError as e:
        if has_local_copy(path):       # its share is away: what was last open here can still be worked on
            stem = os.path.splitext(os.path.basename(path))[0]
            return Project(path, stem, work_dir(path), os.path.join(os.path.dirname(path), _library_dir(path)))
        raise ProjectError("Could not open %s: %s" % (os.path.basename(path), e.strerror)) from e
    except ValueError as e:
        raise ProjectError("%s is not a Lighthouse project" % os.path.basename(path)) from e
    if not isinstance(data, dict) or "lighthouse_project" not in data:
        raise ProjectError("%s is not a Lighthouse project" % os.path.basename(path))
    version = data["lighthouse_project"]
    if isinstance(version, bool) or not isinstance(version, int):
        raise ProjectError("%s is not a Lighthouse project" % os.path.basename(path))    # a text version would crash the compare
    if version > FORMAT:
        raise ProjectError("%s was made by a newer Lighthouse" % os.path.basename(path))
    library = data.get("library") or _library_dir(path)
    if os.path.isabs(library) or ".." in library.replace("\\", "/").split("/"):
        raise ProjectError("%s names a library outside its folder" % os.path.basename(path))
    name = data.get("name") or os.path.splitext(os.path.basename(path))[0]
    remote = os.path.join(os.path.dirname(path), library)
    if is_network_path(path):
        return Project(path, name, work_dir(path), remote)
    return Project(path, name, remote)


# -- a project on a network share ---------------------------------------------------------------------------------
STAMP = ".lighthouse-sync.json"
_DB_FILES = ("data.db", "library.db")
# what the engine keeps beside the catalog: merged photos, saved versions, AI masks
_FOLDERS = ("merged", "saved-versions", "lighthouse-mattes")


def _is_state_file(name):
    """The files that make up a library's state: not caches, backups, locks or the engine's own scratch."""
    return not (name.startswith(".") and name != STAMP) and "lock" not in name.lower() and not name.endswith(".tmp-lh")


def _signature(folder):
    """What the catalog databases in `folder` look like now: (name, size, mtime in whole seconds) of each."""
    sig = []
    for name in _DB_FILES:
        try:
            st = os.stat(os.path.join(folder, name))
        except OSError:
            continue
        sig.append([name, st.st_size, int(st.st_mtime)])
    return sig


def _folder_files(root):
    """The files in the folders beside the catalog, as sorted "folder/.../name" paths."""
    def fail(e):
        raise e             # a share that stops answering must not look like a folder emptied on purpose
    found = []
    for folder in _FOLDERS:
        top = os.path.join(root, folder)
        if not os.path.isdir(top):
            continue
        for at, _dirs, names in os.walk(top, onerror=fail):
            found += [os.path.relpath(os.path.join(at, n), root).replace(os.sep, "/") for n in names if _is_state_file(n)]
    return sorted(found)


def _unchanged(a, b):
    try:
        sa, sb = os.stat(a), os.stat(b)
    except OSError:
        return False
    return sa.st_size == sb.st_size and int(sa.st_mtime) == int(sb.st_mtime)


def _sync(src, dst, synced, progress=None):
    """Bring `dst` up to date with `src`: the catalog files and the folders beside them. A file is deleted from `dst`
    only if it is in `synced`, those both sides had when they last met, so one this computer or this version of the
    app has never seen is left alone. Returns the folder files both sides now have."""
    there = _folder_files(src)
    # the folders first: a catalog must not name a file that has not arrived
    _copy_files(src, dst, progress, [n for n in there if not _unchanged(os.path.join(src, n), os.path.join(dst, n))])
    for name in set(synced) - set(there):
        if name.split("/")[0] in _FOLDERS and ".." not in name.split("/"):
            try:
                os.remove(os.path.join(dst, name))
            except FileNotFoundError:
                pass
    return there


def _copy_files(src, dst, progress=None, extra=()):
    """Copy the state files of `src` into `dst`, each written aside and renamed so a broken link leaves the old one.
    `progress(text)` hears what is being copied and how much of it is done."""
    os.makedirs(dst, exist_ok=True)
    names = list(extra) + [n for n in sorted(os.listdir(src))
                           if n != STAMP and os.path.isfile(os.path.join(src, n)) and _is_state_file(n)]
    total = sum(os.path.getsize(os.path.join(src, n)) for n in names) or 1
    done = 0
    for name in names:
        full = os.path.join(src, name)
        tmp = os.path.join(dst, name + ".tmp-lh")
        os.makedirs(os.path.dirname(tmp), exist_ok=True)
        with open(full, "rb") as fin, open(tmp, "wb") as fout:
            while True:
                chunk = fin.read(8 << 20)          # big reads: each one is a round trip on a share
                if not chunk:
                    break
                fout.write(chunk)
                done += len(chunk)
                if progress:
                    progress("Copying the catalog: %d of %d MB" % (done >> 20, total >> 20))
        shutil.copystat(full, tmp)
        os.replace(tmp, os.path.join(dst, name))


def _read_stamp(folder):
    try:
        with open(os.path.join(folder, STAMP), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_stamp(project, files, local=None):
    with open(os.path.join(project.configdir, STAMP), "w", encoding="utf-8") as f:
        json.dump({"remote": _signature(project.remote), "files": files,
                   "local": _signature(project.configdir) if local is None else local,
                   "synced": int(time.time())}, f)


def prepare(project, progress=None):
    """Before the engine opens a project that is on a network share: make sure the copy on this computer's disk is the
    right one. Returns a sentence to tell the user when something needed their attention, else None. Projects on a local
    disk need nothing. Raises ProjectError when the share cannot be read."""
    if not project.remote:
        return None
    try:
        _read_text(project.path)
    except (OSError, ValueError):
        if has_local_copy(project.path):
            return ("The project's share or drive cannot be reached, so the copy on this computer is open. "
                    "It is written back when the project is closed with the share connected.")
    try:
        os.makedirs(project.configdir, exist_ok=True)
        remote_sig = _signature(project.remote)
        stamp = _read_stamp(project.configdir)
        local_sig = _signature(project.configdir)
        if not remote_sig:
            return None                                    # nothing on the share yet: the local copy is the project
        synced = stamp.get("files") or []
        if not stamp or not local_sig:
            synced = _sync(project.remote, project.configdir, synced, progress)     # first time on this computer
        elif remote_sig == stamp.get("remote"):
            return None                                    # the share is as it was: this computer's copy is current
        elif local_sig == stamp.get("local"):
            synced = _sync(project.remote, project.configdir, synced, progress)     # changed on the share only: take it
        elif all(e in (stamp.get("remote") or []) or e in local_sig for e in remote_sig):
            # nothing there but what was last synced and what is here: our own write-back, cut off part way. this
            # computer's copy is the whole one, and is written back at the next close
            _write_stamp(project, synced, stamp.get("local"))
            return None
        else:
            # edited on both sides since they last met: the share's wins, and what was here is kept beside it
            aside = "%s.conflict-%s" % (project.configdir.rstrip("/\\"), time.strftime("%Y%m%d-%H%M%S"))
            shutil.copytree(project.configdir, aside, ignore=shutil.ignore_patterns("cache", "backups"))
            synced = _sync(project.remote, project.configdir, synced, progress)
            _write_stamp(project, synced)
            return ("This project was changed on the share by someone else while it was edited here. The share's version "
                    "is open; the version from this computer is kept in %s" % aside)
        _write_stamp(project, synced)
    except OSError as e:
        raise ProjectError("Could not read the project on the network share: %s" % (e.strerror or e)) from e
    return None


def push(project):
    """After the engine has closed: write this computer's copy of the library back to the share. True when written."""
    if not project.remote:
        return False
    try:
        # not there: an unmounted share leaves an empty folder, and writing into that would only look like saving
        _read_text(project.path)
        # changed there since the two last met: left alone, and prepare() sorts it out the next time
        stamp = _read_stamp(project.configdir)
        theirs = _signature(project.remote)
        if theirs and stamp and theirs != stamp.get("remote"):
            return False
        _write_stamp(project, _sync(project.configdir, project.remote, stamp.get("files") or []))
    except (OSError, ValueError):
        return False        # the share is away: the copy here stays, and the next time the project is opened pushes it
    return True


class Recents:
    """The recent projects, newest first, kept in a JSON file."""

    def __init__(self, store):
        self.store = store

    def _read(self):
        try:
            with open(self.store, encoding="utf-8") as f:
                items = json.load(f)
        except (OSError, ValueError):
            return []
        return [i for i in items if isinstance(i, dict) and isinstance(i.get("path"), str)] \
            if isinstance(items, list) else []

    def _write(self, items):
        try:
            os.makedirs(os.path.dirname(self.store), exist_ok=True)
            tmp = self.store + ".tmp"       # written aside and renamed, so a crash cannot leave half a list
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(items, f, indent=2)
            os.replace(tmp, self.store)
        except OSError:
            pass                    # a list that cannot be saved only costs the shortcut

    def add(self, project):
        items = [i for i in self._read() if i["path"] != project.path]
        items.insert(0, {"path": project.path, "name": project.name, "opened": int(time.time())})
        self._write(items[:MAX_RECENT])

    def remove(self, path):
        self._write([i for i in self._read() if i["path"] != path])

    def items(self):
        """Recent projects whose file still exists, newest first, as dicts with path, name and opened."""
        # a project on a share is not looked up: a stat on a share that is away can hold the window for half a minute,
        # and opening it says so plainly if it is gone
        return [i for i in self._read() if is_network_path(i["path"], resolve=False) or has_local_copy(i["path"])
                or os.path.isfile(i["path"])]


def ago(then, now=None):
    """'just now', '5 minutes ago', 'yesterday'..."""
    secs = max(0, int((now if now is not None else time.time()) - then))
    if secs < 60:
        return "just now"
    for size, unit in ((86400 * 365, "year"), (86400 * 30, "month"), (86400 * 7, "week"), (86400, "day"),
                       (3600, "hour"), (60, "minute")):
        if secs >= size:
            n = secs // size
            if unit == "day" and n == 1:
                return "yesterday"
            return "%d %s%s ago" % (n, unit, "" if n == 1 else "s")
    return "just now"
