"""What an export does about photos that go wrong, and what it says at the end. No engine needed."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.export_run import ExportRun, progress, short_path  # noqa: E402

r = ExportRun(5, "/x/Wedding prints/")
r.exported()
r.went_wrong("the file is missing")
assert not r.over, "one bad photo does not end the batch"
assert progress([r]) == ("Exporting 3 of 5", 0.4), progress([r])
for _ in range(3):
    r.exported()
assert r.over and r.summary() == ("Exported 4 of 5 photos to Wedding prints. The first problem: the file is missing", True), r.summary()

r = ExportRun(200, "/x/out")
for _ in range(3):
    r.went_wrong("No space left on device")
assert r.over, "nothing works: do not try the other 197"
assert r.summary() == ("Export failed: No space left on device", False), r.summary()

r = ExportRun(20, "/x/out")
r.exported()
r.cancelled = True
assert r.over and r.summary() == ("Export stopped after 1 of 20 photos", True), r.summary()

r = ExportRun(1, "/x/out")
r.exported()
assert r.summary() == ("Exported 1 photo to out", True)
assert progress([ExportRun(3, "/a"), r]) == ("Exporting 2 of 4", 0.25)
assert short_path("/home/a/Pictures", "/home/a") == "~/Pictures" and short_path("/home/ab/x", "/home/a") == "/home/ab/x"
print("export run ok")
