"""What went wrong, written down: an error nobody caught (in the window's code or in a thread) and a crash of the program
itself (faulthandler) leave their trace in a log in the user's state folder, so a report can say more than "it closed".
Kept small: the file is started again when it passes a megabyte."""
import faulthandler
import os
import sys
import threading
import time
import traceback

_MAX = 1 << 20
_file = None


def path():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "lighthouse", "gtk-errors.log")


def _write(text):
    try:
        with open(path(), "a", encoding="utf-8", errors="replace") as f:
            f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except OSError:
        pass


def install():
    """Log uncaught errors and native crashes; the program carries on as before. Safe to call more than once."""
    global _file
    p = path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        if os.path.exists(p) and os.path.getsize(p) > _MAX:
            os.replace(p, p + ".1")
        if _file is None:
            _file = open(p, "a", buffering=1)
            _file.write("%s  --- started (python %s)\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), sys.version.split()[0]))
            faulthandler.enable(file=_file, all_threads=True)
    except OSError:
        return
    old_hook = sys.excepthook

    def hook(kind, value, tb):
        _write("uncaught %s\n%s" % (kind.__name__, "".join(traceback.format_exception(kind, value, tb))))
        old_hook(kind, value, tb)
    sys.excepthook = hook

    def thread_hook(args):
        _write("uncaught %s in thread %s\n%s" % (args.exc_type.__name__, getattr(args.thread, "name", "?"),
                                                 "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))))
    threading.excepthook = thread_hook
