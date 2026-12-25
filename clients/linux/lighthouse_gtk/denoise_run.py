"""An AI Denoise of one or more photos on its way: how far it is and what to say at the end. No GTK in here."""
import os

MODEL = "rawdenoise-nind"
RAW_EXTENSIONS = {
    ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".dng", ".raf", ".orf", ".rw2", ".pef",
    ".srw", ".x3f", ".3fr", ".erf", ".kdc", ".mrw", ".raw", ".iiq", ".rwl",
}


def is_raw(name):
    return os.path.splitext(name or "")[1].lower() in RAW_EXTENSIONS


class DenoiseRun:
    def __init__(self, total):
        self.total = total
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
        if self.total == 1:
            return "Denoising, %d%%" % (part * 100), part
        return "Denoising %d of %d" % (min(self.tried + 1, self.total), self.total), part

    def summary(self):
        n = len(self.made)
        if not n and self.failed:
            return "Could not denoise: %s" % self.reason
        if self.cancelled and self.tried < self.total:
            return "Denoise stopped" if self.total == 1 else "Denoise stopped after %d of %d photos" % (n, self.total)
        if self.failed:
            return "Denoised %d of %d photos. The first problem: %s" % (n, self.total, self.reason)
        return "The denoised photo is ready" if n == 1 else "%d denoised photos are ready" % n
