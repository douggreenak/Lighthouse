"""An AI Denoise of one or more photos on its way: how far it is and what to say at the end. No GTK in here."""
import os

MODEL = "rawdenoise-nind"
ENLARGE_MODEL = "upscale-realplksr"     # Super Resolution runs the same way, one bar for both
RAW_EXTENSIONS = {
    ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".raf", ".orf", ".rw2", ".pef",
    ".srw", ".x3f", ".3fr", ".erf", ".kdc", ".mrw", ".raw", ".iiq", ".rwl",
}


def is_raw(name):
    return os.path.splitext(name or "")[1].lower() in RAW_EXTENSIONS


class DenoiseRun:
    def __init__(self, total, enlarge=False):
        self.total = total
        self.enlarge = enlarge
        self.made = []              # the new photos
        self.failed = 0
        self.fraction = 0.0         # of the photo being worked on
        self.reason = ""
        self.cancelled = False

    @property
    def tried(self):
        return len(self.made) + self.failed

    @property
    def over(self):
        return self.cancelled or self.tried >= self.total

    def finished(self, imgid):
        self.made.append(imgid)
        self.fraction = 0.0

    def went_wrong(self, reason):
        self.failed += 1
        self.fraction = 0.0
        self.reason = self.reason or reason

    def progress(self):
        """(text, fraction) for the bar"""
        part = min(self.tried + self.fraction, self.total) / self.total if self.total else 0.0
        doing = "Enlarging" if self.enlarge else "Denoising"
        if self.total == 1:
            return "%s, %d%%" % (doing, part * 100), part
        return "%s %d of %d" % (doing, min(self.tried + 1, self.total), self.total), part

    def summary(self):
        n = len(self.made)
        verb, done, noun = ("enlarge", "enlarged", "Enlarging") if self.enlarge else ("denoise", "denoised", "Denoise")
        if not n and self.failed:
            return "Could not %s: %s" % (verb, self.reason)
        if self.cancelled and self.tried < self.total:
            return "%s stopped" % noun if self.total == 1 else "%s stopped after %d of %d photos" % (noun, n, self.total)
        if self.failed:
            return "%s %d of %d photos. The first problem: %s" % (done.capitalize(), n, self.total, self.reason)
        return "The %s photo is ready" % done if n == 1 else "%d %s photos are ready" % (n, done)
