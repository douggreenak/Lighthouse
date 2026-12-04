"""restore.py: a sound backup replaces the library and the old one is kept; a bad file changes nothing."""
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.restore import RestoreError, check_backup, restore  # noqa: E402


def make(path, n):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE images(id INTEGER)")
    db.executemany("INSERT INTO images VALUES (?)", [(i,) for i in range(n)])
    db.commit()
    db.close()


with tempfile.TemporaryDirectory() as tmp:
    lib, bak = os.path.join(tmp, "library.db"), os.path.join(tmp, "old.db")
    make(lib, 5)
    make(bak, 2)
    assert check_backup(bak) == 2
    bad = os.path.join(tmp, "bad.db")
    open(bad, "w").write("not a database")
    try:
        restore(lib, bad)
        raise AssertionError("a bad file must be refused")
    except RestoreError:
        pass
    assert sqlite3.connect(lib).execute("SELECT COUNT(*) FROM images").fetchone()[0] == 5
    kept = restore(lib, bak)
    assert sqlite3.connect(lib).execute("SELECT COUNT(*) FROM images").fetchone()[0] == 2
    assert sqlite3.connect(kept).execute("SELECT COUNT(*) FROM images").fetchone()[0] == 5
print("restore test ok")
