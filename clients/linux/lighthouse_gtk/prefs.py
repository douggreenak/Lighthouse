"""Small settings the window remembers between runs (window size, export choices), kept as one JSON file in the
user's config folder. Free of GTK so it can be tested without a display; a damaged or unreadable file is ignored."""
import json
import os


def path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "lighthouse", "gtk-prefs.json")


def load():
    try:
        with open(path(), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def get(key, default=None):
    return load().get(key, default)


def put(key, value):
    """Remember `value` under `key`; a folder that cannot be written is not worth an error."""
    data = load()
    data[key] = value
    p = path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f)
        os.replace(tmp, p)
    except OSError:
        pass
