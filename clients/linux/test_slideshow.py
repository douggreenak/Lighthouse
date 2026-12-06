"""The slideshow's order and timing rules (no display needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.slideshow_state import INTERVALS, Show  # noqa: E402

s = Show([1, 2, 3], interval=3)
assert s.current == 1 and s.position() == "1 / 3" and s.interval == 3 and s.playing
assert s.upcoming() == 2
assert s.next() and s.next() and s.current == 3
assert s.upcoming() == 1, "a looping show comes round"
assert s.next() and s.current == 1
assert s.prev() and s.current == 3, "back from the first goes to the last when looping"

s = Show([1, 2], loop=False)
assert s.next() and s.current == 2 and s.upcoming() is None
assert not s.next() and not s.playing, "a show that does not loop stops on the last photo"
assert s.prev() and s.current == 1
assert s.toggle() and s.playing and not s.toggle() and not s.playing

s = Show([1, 2, 3, 4, 5, 6], shuffle=True, seed=7)
assert sorted(s.photos) == [1, 2, 3, 4, 5, 6] and s.photos != [1, 2, 3, 4, 5, 6]
assert Show([1, 2, 3, 4, 5, 6], shuffle=True, seed=7).photos == s.photos, "same seed, same order"

s = Show([1], interval=99)
assert s.interval == 5, "an unknown interval falls back"
assert s.upcoming() is None, "nothing to fetch ahead with one photo"
s.interval = INTERVALS[0]
assert s.faster() == INTERVALS[0] and s.slower() == INTERVALS[1]
s.interval = INTERVALS[-1]
assert s.slower() == INTERVALS[-1]

e = Show([])
assert e.current is None and not e.next() and not e.prev() and e.position() == "0 / 0" and e.upcoming() is None
print("slideshow ok")
