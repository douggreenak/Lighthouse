"""Projects: a small file the user saves wherever they like, and the library folder that sits beside it.

`Holiday.lighthouse` is JSON (name, created, the library folder's name); the engine's config directory, which holds
the catalog, is `Holiday.library/` next to it. Moving the two together moves the project. A list of recent projects
is kept apart from any project, in the user's config directory. Free of GTK so it can be tested without a display.
"""
import json
import os
import time

EXTENSION = ".lighthouse"
FORMAT = 1
MAX_RECENT = 12


class ProjectError(Exception):
    pass


class Project:
    def __init__(self, path, name, library):
        self.path = path            # the project file
        self.name = name
        self.configdir = library    # the engine's config directory (an absolute path)

    def __repr__(self):
        return "Project(%r)" % self.path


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
    return Project(path, name, os.path.join(os.path.dirname(path), library))


def load(path):
    """Read a project file; raises ProjectError when it is missing or is not one."""
    path = os.path.abspath(path)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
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
    return Project(path, data.get("name") or os.path.splitext(os.path.basename(path))[0],
                   os.path.join(os.path.dirname(path), library))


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
        return [i for i in self._read() if os.path.isfile(i["path"])]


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
