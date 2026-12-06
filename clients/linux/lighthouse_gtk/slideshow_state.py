"""Which photo a slideshow shows and when it moves on (no GTK, so it can be tested without a display)."""
import random

INTERVALS = (2, 3, 5, 8, 12)     # seconds a photo stays up


class Show:
    def __init__(self, photos, interval=5, shuffle=False, loop=True, seed=None):
        self.photos = list(photos)
        if shuffle:
            random.Random(seed).shuffle(self.photos)
        self.index = 0
        self.loop = loop
        self.playing = True
        self.interval = interval if interval in INTERVALS else 5

    @property
    def current(self):
        return self.photos[self.index] if self.photos else None

    def next(self):
        """Move on one photo; returns False when a non-looping show was already on its last."""
        if not self.photos:
            return False
        if self.index + 1 < len(self.photos):
            self.index += 1
            return True
        if self.loop:
            self.index = 0
            return True
        self.playing = False
        return False

    def prev(self):
        if not self.photos:
            return False
        if self.index > 0:
            self.index -= 1
        elif self.loop:
            self.index = len(self.photos) - 1
        return True

    def toggle(self):
        self.playing = not self.playing
        return self.playing

    def faster(self):
        i = INTERVALS.index(self.interval)
        self.interval = INTERVALS[max(i - 1, 0)]
        return self.interval

    def slower(self):
        i = INTERVALS.index(self.interval)
        self.interval = INTERVALS[min(i + 1, len(INTERVALS) - 1)]
        return self.interval

    def upcoming(self):
        """The photo after this one, to fetch ahead of time; None at the end of a show that does not loop."""
        if not self.photos:
            return None
        if self.index + 1 < len(self.photos):
            return self.photos[self.index + 1]
        return self.photos[0] if self.loop and len(self.photos) > 1 else None

    def position(self):
        return "%d / %d" % (self.index + 1, len(self.photos)) if self.photos else "0 / 0"
