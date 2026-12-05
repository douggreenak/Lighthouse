"""The ingest dialog's argument building (no display needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.ingest_args import ingest_args, summary  # noqa: E402

a = ingest_args("/card", "/photos", " {name}.{ext} ", "/bak", "Warm", "trip, 2026 ,,")
assert a == {"folder": "/card", "recursive": True, "destination": "/photos", "rename": "{name}.{ext}",
             "backup": "/bak", "style": "Warm", "keywords": ["trip", "2026"]}, a
assert ingest_args("/c", "/p", "", "", "", "") == {"folder": "/c", "recursive": True, "destination": "/p"}
assert summary({"import": {"imported": 1}, "already_in_destination": 2, "backed_up": 3}) == \
    "Imported 1 new photo, 2 already there, 3 backed up"
print("ingest args ok")
