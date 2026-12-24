#!/usr/bin/env python3
"""Saved map places: kept by name, moved when saved again, forgotten. usage: test_places.py"""
import os
import sys
import tempfile
import tmpclean  # noqa: F401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.places import Places  # noqa: E402

places = Places(os.path.join(tempfile.mkdtemp(), "places.json"))
assert places.items() == []
places.save("Home", 61.2, -149.9)
places.save("cabin", 62.0, -150.0)
places.save(" Home ", 61.3, -149.8)
assert places.items() == [("cabin", 62.0, -150.0), ("Home", 61.3, -149.8)], places.items()
places.remove("cabin")
assert places.items() == [("Home", 61.3, -149.8)]
print("places ok")
