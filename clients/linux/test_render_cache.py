#!/usr/bin/env python3
"""The temporary on-disk cache of renders (pure)."""
import os
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.render_cache import RenderCache  # noqa: E402

d = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
os.makedirs(d + "/run-99999999")
c = RenderCache(d)
assert not os.path.exists(d + "/run-99999999"), "the folder of a run that is gone is swept"
c[1] = b"abc"
c[2] = b"de"
assert c.get(1) == b"abc" and 2 in c and len(c) == 2 and c.total() == 5 and c.average() == 2.5
assert list(c) == [2, 1], "a read makes it the most recently used"
c.pop(1)
assert 1 not in c and c.get(1) is None and not os.path.exists(c._file(1))
c.clear()
assert len(c) == 0 and os.listdir(c.path) == []
c[3] = b"x"
c.close()
assert not os.path.exists(c.path)
print("render cache ok")
