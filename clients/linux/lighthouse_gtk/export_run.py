"""An export on its way: which photos went wrong, when to give up, and what to say at the end. No GTK in here."""
import os

GIVE_UP = 3         # this many failures one after the other: a full disk or a folder that is gone, not a bad photo


class ExportRun:
    def __init__(self, total, folder):
        self.total, self.folder = total, folder
        self.done = self.failed = self._in_a_row = 0
        self.reason = ""
        self.cancelled = False      # by the person; the photo being exported is finished

    @property
    def tried(self):
        return self.done + self.failed

    @property
    def over(self):
        return self.cancelled or self._in_a_row >= GIVE_UP or self.tried >= self.total

    def exported(self):
        self.done += 1
        self._in_a_row = 0

    def went_wrong(self, reason):
        self.failed += 1
        self._in_a_row += 1
        self.reason = self.reason or reason

    def summary(self):
        """(what to say, whether there is anything in the folder to show)"""
        name = os.path.basename(self.folder.rstrip("/")) or self.folder
        if not self.done and self.failed:
            return "Export failed: %s" % self.reason, False
        if self.cancelled and self.tried < self.total:
            return "Export stopped after %d of %d photos" % (self.done, self.total), self.done > 0
        if self.failed:
            return "Exported %d of %d photos to %s. The first problem: %s" % (self.done, self.total, name, self.reason), True
        return "Exported %d photo%s to %s" % (self.done, "" if self.done == 1 else "s", name), True


def progress(runs):
    """(text, fraction) for the bar, over all the exports that are running."""
    total = sum(r.total for r in runs)
    tried = sum(r.tried for r in runs)
    return "Exporting %d of %d" % (min(tried + 1, total), total), tried / total if total else 0.0


def short_path(path, home=None):
    """A folder as people say it: from their home folder on."""
    home = (home or os.path.expanduser("~")).rstrip("/")
    return "~" + path[len(home):] if home and (path == home or path.startswith(home + "/")) else path
