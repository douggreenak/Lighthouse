"""The import dialog's check of the rename pattern."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.ingest_args import DEFAULT_RENAME, rename_problem  # noqa: E402

assert rename_problem("") is None and rename_problem("   ") is None
assert rename_problem(DEFAULT_RENAME) is None
assert rename_problem("{name}.{ext}") is None and rename_problem("{date}_{seq}.{ext}") is None
assert "{nmae}" in rename_problem("{date}/{nmae}.{ext}")
assert "{seq}" in rename_problem("{date}.{ext}")        # every photo of a day would get one name
assert rename_problem("{year}/{month}/{day}/{seq}") is None
print("ingest rename ok")
