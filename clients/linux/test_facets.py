#!/usr/bin/env python3
"""Narrowing the library by camera, lens and month (no engine, no display)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.filters import LibraryFilter, facets  # noqa: E402

images = [{"imgid": 1, "path": "a", "camera": "X100", "lens": "23mm", "month": "2025-01"},
          {"imgid": 2, "path": "b", "camera": "X100", "month": "2026-03"},
          {"imgid": 3, "path": "c", "camera": "R5", "lens": "50mm", "month": "2026-03"}]
found = facets(images)
assert found["camera"] == [("R5", 1), ("X100", 2)], found
assert found["month"] == [("2026-03", 2), ("2025-01", 1)], found
assert [i["imgid"] for i in LibraryFilter(camera="X100", month="2026-03").order(images)] == [2]
assert [i["imgid"] for i in LibraryFilter(lens="50mm").order(images)] == [3]
assert LibraryFilter(lens="50mm").active and not LibraryFilter().active
print("facets ok")
