"""Where a window for choosing a folder or a file opens."""
import os

from gi.repository import Gio, GLib

from . import projects


def start(*wanted):
    """The first of `wanted` that is there, else the user's pictures; without it such a window opens wherever the app was started."""
    for path in (*wanted, GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_PICTURES), GLib.get_home_dir()):
        # a folder on a share is not looked for, which could hang
        if path and (projects.is_network_path(path, resolve=False) or os.path.isdir(path)):
            return Gio.File.new_for_path(path)
    return None
