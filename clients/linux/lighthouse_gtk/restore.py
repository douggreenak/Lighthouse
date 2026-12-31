"""Restore the library database from one of its backups (made by the engine's backup_library)."""
import os
import pathlib
import shutil
import sqlite3
import time


def read_only_uri(path):
    """A SQLite address for `path`: a # or ? in a folder name must not end it."""
    return pathlib.Path(os.path.abspath(path)).as_uri() + "?mode=ro"


class RestoreError(Exception):
    pass


def check_backup(path):
    """The number of photos in a backup, or RestoreError when it is not a sound library."""
    try:
        db = sqlite3.connect(read_only_uri(path), uri=True)
        try:
            if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RestoreError("That backup is damaged.")
            return db.execute("SELECT COUNT(*) FROM images").fetchone()[0]
        finally:
            db.close()
    except sqlite3.Error as e:
        raise RestoreError("That is not a Lighthouse library backup (%s)." % e)


def restore(library, backup):
    """Replace `library` with `backup`, keeping the library it replaces as library-before-restore-*.db
    beside the backups. The engine must not be running. Returns the path of the kept copy."""
    check_backup(backup)
    folder = os.path.join(os.path.dirname(library), "backups")
    os.makedirs(folder, exist_ok=True)
    kept = os.path.join(folder, "library-before-restore-%s.db" % time.strftime("%Y%m%d-%H%M%S"))
    if os.path.exists(library):
        # copying the file alone would leave out what still sits in its write-ahead log; the next lines delete that log
        try:
            src, dst = sqlite3.connect(library), sqlite3.connect(kept)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
        except sqlite3.Error:
            shutil.copy2(library, kept)         # not a readable database: keep the bytes as they are
    for ext in ("-wal", "-shm"):
        if os.path.exists(library + ext):
            os.remove(library + ext)
    tmp = library + ".restoring"
    shutil.copy2(backup, tmp)
    os.replace(tmp, library)
    return kept
