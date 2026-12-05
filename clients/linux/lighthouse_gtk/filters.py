"""The library filter and sort: what to ask the engine for, and how to order the answer.

Free of GTK so it can be tested without a display.
"""
import os
from dataclasses import dataclass

COLORS = ("red", "yellow", "green", "blue", "purple")
SORTS = (("import", "Import order"), ("name", "File name"), ("rating", "Rating, best first"))


@dataclass
class LibraryFilter:
    rating: int = 0            # minimum stars; 0 means any
    color: str | None = None   # only photos carrying this label
    rejected: bool = False     # only rejected photos
    unrated: bool = False      # cull mode: only photos with no decision yet (no stars, not rejected)
    sort: str = "import"
    text: str = ""             # part of the file name, any case

    @property
    def active(self):
        """True when some photos may be hidden; sorting alone hides nothing."""
        return bool(self.rating or self.color or self.rejected or self.unrated or self.text.strip())

    def query(self, film_roll=None, tag=None):
        """Arguments for the engine's list_images."""
        args = {}
        if film_roll is not None:
            args["film_roll"] = film_roll
        if tag:
            args["tag"] = tag
        if self.rating:
            args["rating"] = self.rating
        if self.color:
            args["color"] = self.color
        if self.rejected:
            args["rejected"] = True
        return args

    def order(self, images):
        """`images` as list_images returned them, in the chosen order."""
        needle = self.text.strip().lower()
        if needle:
            images = [im for im in images if needle in os.path.basename(im["path"]).lower()]
        if self.unrated:
            images = [im for im in images if not im.get("rating") and not im.get("rejected")]
        if self.sort == "name":
            return sorted(images, key=lambda im: (os.path.basename(im["path"]).lower(), im["imgid"]))
        if self.sort == "rating":
            # a rejected photo goes last whatever stars it kept
            return sorted(images, key=lambda im: (bool(im.get("rejected")), -im.get("rating", 0),
                                                  im["imgid"]))
        return sorted(images, key=lambda im: im["imgid"])
