"""Putting culled photos back: the calls undo_calls makes."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.culling import FLAG_TAG, state_of, undo_calls  # noqa: E402


class P:
    def __init__(self, rating=0, rejected=False, labels=(), flagged=False):
        self.rating, self.rejected, self.labels, self.flagged = rating, rejected, list(labels), flagged


a = state_of(P(2))
assert a == (2, False, (), False)
# rated 2, then 5: back to 2
assert undo_calls([(1, a, state_of(P(5)))]) == [("set_rating", {"imgids": [1], "rating": 2})]
# rejected (stars kept 3), undone: stars come back, no reject call
assert undo_calls([(1, state_of(P(3)), state_of(P(3, True)))]) == [("set_rating", {"imgids": [1], "rating": 3})]
# was rejected, then rated: stars then reject again
assert undo_calls([(1, state_of(P(3, True)), state_of(P(4)))]) == [
    ("set_rating", {"imgids": [1], "rating": 3}), ("set_rating", {"imgids": [1], "reject": True})]
# unrated photo (-1 never sent) and flags both ways
c = undo_calls([(1, state_of(P(0)), state_of(P(0, flagged=True))), (2, state_of(P(0, flagged=True)), state_of(P(0)))])
assert c == [("tag_images", {"imgids": [2], "tags": [FLAG_TAG], "remove": False}),
             ("tag_images", {"imgids": [1], "tags": [FLAG_TAG], "remove": True})], c
# labels: only the differences are toggled, per colour
c = undo_calls([(1, state_of(P(labels=["red"])), state_of(P(labels=["red", "blue"]))),
                (2, state_of(P()), state_of(P(labels=["blue"])))])
assert c == [("set_color_label", {"imgids": [1, 2], "color": "blue", "toggle": True})], c
assert undo_calls([(1, a, a)]) == []
print("cull undo ok")
