"""The library filter and sort: what to ask the engine for, and how to order the answer.

Free of GTK so it can be tested without a display.
"""
import os
import re
from dataclasses import dataclass

from . import stacks
from .culling import FLAG_TAG

COLORS = ("red", "yellow", "green", "blue", "purple")
SORTS = (("import", "Import order"), ("taken", "Date taken"), ("edited", "Last edited"), ("name", "File name"),
         ("type", "File type"), ("rating", "Rating, best first"), ("sharp", "Sharpest first"))


# what the library can be narrowed by besides ratings and labels: the fields of a list_images answer
FACETS = ("camera", "lens", "month")


def facets(images):
    """{"camera": [(value, count), ...], "lens": ..., "month": newest first} for what is in `images`."""
    out = {}
    for field in FACETS:
        counts = {}
        for im in images:
            if im.get(field):
                counts[im[field]] = counts.get(im[field], 0) + 1
        out[field] = sorted(counts.items(), reverse=field == "month")
    return out


# what a saved filter keeps, and what each is when not set
SAVED = {"rating": 0, "color": None, "rejected": False, "text": "", "camera": None, "lens": None, "month": None,
         "sort": "import"}


def snapshot(f):
    """A filter as a saved filter keeps it: only what differs from no filter at all."""
    return {k: getattr(f, k) for k, unset in SAVED.items() if getattr(f, k) != unset}


def restore(saved):
    """Every saved field for a saved filter, so that applying it leaves nothing of the filter before."""
    return {k: saved.get(k, unset) for k, unset in SAVED.items()}


def natural_key(name):
    """File names as people count them: IMG_2 before IMG_10 (plain text order puts IMG_10 first). Numbers are padded so
    the rest of the comparison stays ordinary text order."""
    return re.sub(r"\d+", lambda m: m.group().zfill(12), name.lower())


def strip_key(photo):
    """The filmstrip's order: by the date taken, undated photos last; a burst within one tick by file name."""
    return (photo.taken <= 0, photo.taken, os.path.basename(photo.path).lower(), photo.imgid)


@dataclass
class LibraryFilter:
    rating: int = 0            # minimum stars; 0 means any
    color: str | None = None   # only photos carrying this label
    rejected: bool = False     # only rejected photos
    unrated: bool = False      # cull mode: only photos with no decision yet (no stars, not rejected)
    sort: str = "import"
    text: str = ""             # part of the file name, any case
    camera: str | None = None  # only photos from this camera, lens or month ("2026-12")
    lens: str | None = None
    month: str | None = None

    @property
    def active(self):
        """True when some photos may be hidden; sorting alone hides nothing."""
        return bool(self.rating or self.color or self.rejected or self.unrated or self.text.strip()
                    or self.camera or self.lens or self.month)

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
        for field in FACETS:
            want = getattr(self, field)
            if want:
                images = [im for im in images if im.get(field) == want]
        if self.sort == "taken":          # oldest first, undated last
            return sorted(images, key=lambda im: (not im.get("taken"), im.get("taken", 0),
                                                  natural_key(os.path.basename(im["path"])), im["imgid"]))
        if self.sort == "edited":         # the latest edit first, unedited photos last
            return sorted(images, key=lambda im: (-im.get("changed", 0), im["imgid"]))
        if self.sort == "type":
            return sorted(images, key=lambda im: (os.path.splitext(im["path"])[1].lower(),
                                                  natural_key(os.path.basename(im["path"])), im["imgid"]))
        if self.sort == "name":
            return sorted(images, key=lambda im: (natural_key(os.path.basename(im["path"])), im["imgid"]))
        if self.sort == "rating":
            # a rejected photo goes last whatever stars it kept
            return sorted(images, key=lambda im: (bool(im.get("rejected")), -im.get("rating", 0),
                                                  im["imgid"]))
        if self.sort == "sharp":
            # measured by the engine and put in each answer before this; the unmeasured and the rejected go last
            return sorted(images, key=lambda im: (bool(im.get("rejected")), -im.get("sharpness", -1.0), im["imgid"]))
        return stacks.import_order(images)


def apply_view(args, view):
    """The list_images arguments narrowed by a sidebar quick filter: "rejected", "label:red" or "stars:3". ("edited" is
    narrowed from the answer, see view_images.)"""
    out = dict(args)
    if view == "rejected":
        out["rejected"] = True
    elif view == "flagged":
        out["tag"] = FLAG_TAG
    elif view and view.startswith("label:"):
        out["color"] = view[6:]
    elif view and view.startswith("stars:"):
        out["rating"] = max(int(view[6:]), out.get("rating", 0))
    return out


def view_images(images, view):
    """The part of a list_images answer a sidebar quick filter shows, for those the engine does not narrow itself."""
    return [im for im in images if im.get("edited")] if view == "edited" else images


def view_counts(images):
    """How many photos each quick filter would show: {"rejected": n, "label:red": n, ..., "stars:5": n}."""
    counts = {"edited": 0, "flagged": 0, "rejected": 0, **{"label:" + c: 0 for c in COLORS}, **{"stars:%d" % n: 0 for n in range(1, 6)}}
    for im in images:
        rejected = bool(im.get("rejected"))
        if im.get("edited"):
            counts["edited"] += 1
        if im.get("flagged"):
            counts["flagged"] += 1
        if rejected:
            counts["rejected"] += 1
        for label in im.get("color_labels", []):
            key = "label:" + str(label).lower()
            if key in counts:
                counts[key] += 1
        if not rejected:
            for n in range(1, min(im.get("rating", 0), 5) + 1):
                counts["stars:%d" % n] += 1
    return counts
