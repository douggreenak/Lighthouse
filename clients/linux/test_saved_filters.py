#!/usr/bin/env python3
"""Saved filters keep what is set and clear the rest when applied (no engine, no display)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.filters import LibraryFilter, restore, snapshot  # noqa: E402

f = LibraryFilter(rating=4, camera="R5", sort="taken")
kept = snapshot(f)
assert kept == {"rating": 4, "camera": "R5", "sort": "taken"}, kept
assert snapshot(LibraryFilter()) == {}
now = LibraryFilter(color="red", text="x", lens="50mm")
for k, v in restore(kept).items():
    setattr(now, k, v)
assert now == f, now
print("saved filters ok")
