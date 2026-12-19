"""Camera card detection: which folder to import from, and how many photos it holds (no card needed)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import cards  # noqa: E402


def touch(*parts):
    p = os.path.join(*parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "wb").write(b"x")


with tempfile.TemporaryDirectory() as t:
    card = os.path.join(t, "EOS_DIGITAL")
    for i in range(3):
        touch(card, "DCIM", "100CANON", "IMG_%04d.CR2" % i)
    touch(card, "DCIM", "100CANON", "IMG_0000.JPG")
    touch(card, "DCIM", "100CANON", "._IMG_0001.JPG")     # macOS resource fork debris
    touch(card, "DCIM", "100CANON", "MVI_0001.THM")
    touch(card, "MISC", "AUTPRINT.MRK")
    folder, n = cards.card_source(card)
    assert folder == os.path.join(card, "DCIM") and n == 4, (folder, n)

    lower = os.path.join(t, "SD")
    touch(lower, "dcim", "100", "a.jpg")                   # FAT cards vary in case
    assert cards.card_source(lower) == (os.path.join(lower, "dcim"), 1)

    empty = os.path.join(t, "EMPTY")
    os.makedirs(os.path.join(empty, "DCIM", "100CANON"))
    assert cards.card_source(empty) == (None, 0), "a card with nothing on it is not offered"

    drive = os.path.join(t, "BACKUP")                      # an external drive of photos is a library, not a card
    for i in range(5):
        touch(drive, "Photos", "p%d.jpg" % i)
    assert cards.card_source(drive) == (None, 0)
    assert cards.card_source(None) == (None, 0) and cards.card_source("/no/such/dir") == (None, 0)

assert cards.message("EOS_DIGITAL", 1) == "EOS_DIGITAL inserted: 1 photo"
assert cards.message(None, 12) == "A camera card inserted: 12 photos"
assert cards.message("X", cards.MAX_SCAN) == "X inserted: many photos"
print("cards test ok")
