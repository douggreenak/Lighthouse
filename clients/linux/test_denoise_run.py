"""What the denoise bar shows and what is said at the end. No engine needed."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.denoise_run import DenoiseRun, is_raw  # noqa: E402

assert is_raw("a.CR3") and is_raw("/x/b.dng") and not is_raw("a.jpg") and not is_raw(None)

r = DenoiseRun(1)
r.fraction = 0.345
assert r.progress() == ("Denoising, 34%", 0.345), r.progress()
r.finished(7)
assert r.over and r.made == [7] and r.summary() == "The denoised photo is ready"

r = DenoiseRun(4)
r.finished(7)
r.fraction = 0.5
assert r.progress() == ("Denoising 2 of 4", 0.375), r.progress()
r.went_wrong("not a raw photo")
assert r.fraction == 0 and not r.over
r.cancelled = True
assert r.over and r.summary() == "Denoise stopped after 1 of 4 photos"

r = DenoiseRun(2)
r.finished(7)
r.went_wrong("not a raw photo")
assert r.summary() == "Denoised 1 of 2 photos. The first problem: not a raw photo"
r = DenoiseRun(1)
r.went_wrong("no room")
assert r.summary() == "Could not denoise: no room"
r = DenoiseRun(1)
r.cancelled = True
assert r.summary() == "Denoise stopped"
print("denoise run ok")
