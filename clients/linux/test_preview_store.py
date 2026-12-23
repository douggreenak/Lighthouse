#!/usr/bin/env python3
"""The disk store of finished pictures: found by file + edits, never for a changed file or other edits, trimmed to a budget."""
import os
import sys
import tempfile
import tmpclean  # noqa: F401
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.preview_store import PreviewStore  # noqa: E402

tmp = tempfile.mkdtemp(dir=os.environ.get("TMPDIR"))
photo = tmp + "/p.jpg"
open(photo, "wb").write(b"original")
st = PreviewStore(tmp + "/store", budget=10_000)
edits = [[], [{"op": "exposure", "v": 0.5}]]
assert st.get(photo, edits, 1600) is None
assert st.put(photo, edits, 1600, b"A" * 100)
assert st.get(photo, edits, 1600) == b"A" * 100
assert st.get(photo, edits, 1500) == b"A" * 100, "the nearest size is used"
assert st.get(photo, [[], [{"op": "exposure", "v": 0.6}]], 1600) is None, "other edits"
open(photo, "wb").write(b"changed original!")
assert st.get(photo, edits, 1600) is None, "a changed file"
assert st.get(tmp + "/missing.jpg", edits, 1600) is None
assert not st.put(tmp + "/missing.jpg", edits, 1600, b"x")
# trimmed: the least recently used go first
other = tmp + "/q.jpg"
open(other, "wb").write(b"q")
for n in range(30):
    st.put(other, [n], 1600, b"B" * 1000)
    time.sleep(0.005)
st.trim()
assert st.total() <= 10_000, st.total()
assert st.get(other, [29], 1600) is not None, "the newest stays"
assert st.get(other, [0], 1600) is None, "the oldest goes"
print("preview store ok")
