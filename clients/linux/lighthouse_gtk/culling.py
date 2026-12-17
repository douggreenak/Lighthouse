"""Rating, rejecting and color labels: which key does what, and what to tell the engine.

Free of GTK so it can be tested without a display. The engine's semantics, as
measured (see test_culling.py): rejecting sets a flag and keeps the stars,
doing it twice changes nothing, and setting stars clears the flag; a color
label toggles per photo.
"""

FLAG_TAG = "Lighthouse|Flagged"   # the pick flag is a tag, so it travels with the XMP sidecar
LABEL_KEYS = {"6": "red", "7": "yellow", "8": "green", "9": "blue"}   # as in Lightroom


def action_for(char):
    """The action a typed character stands for, or None."""
    if char in "012345" and len(char) == 1:
        return ("rating", int(char))
    if char in ("x", "X"):
        return ("reject",)
    if char in ("p", "P"):
        return ("flag",)
    if char in LABEL_KEYS:
        return ("label", LABEL_KEYS[char])
    return None


def plan(photos, action):
    """What to do for `action` on `photos` (objects with imgid, rating, rejected, labels).

    Returns (calls, after): `calls` is a list of (tool, arguments) for the
    engine; `after` maps imgid to the (rating, rejected, labels) the photo has
    once they have run, so the grid can show it at once.
    """
    calls, after = [], {}
    kind = action[0]
    if kind == "rating":
        calls.append(("set_rating", {"imgids": [p.imgid for p in photos], "rating": action[1]}))
        for p in photos:
            after[p.imgid] = (action[1], False, list(p.labels or []))
    elif kind == "reject":
        if all(p.rejected for p in photos):
            # un-reject: the engine only does that by setting stars, so give each
            # photo back the stars it kept
            by_stars = {}
            for p in photos:
                by_stars.setdefault(p.rating, []).append(p.imgid)
            for stars, ids in sorted(by_stars.items()):
                calls.append(("set_rating", {"imgids": ids, "rating": max(stars, 0)}))
            for p in photos:
                after[p.imgid] = (p.rating, False, list(p.labels or []))
        else:
            todo = [p for p in photos if not p.rejected]
            calls.append(("set_rating", {"imgids": [p.imgid for p in todo], "reject": True}))
            for p in photos:
                after[p.imgid] = (p.rating, True, list(p.labels or []))
    elif kind == "flag":
        # all flagged: take the flag off; otherwise flag them all
        off = all(getattr(p, "flagged", False) for p in photos)
        calls.append(("tag_images", {"imgids": [p.imgid for p in photos], "tags": [FLAG_TAG], "remove": off}))
        for p in photos:
            after[p.imgid] = (p.rating, p.rejected, list(p.labels or []))
    elif kind == "label":
        color = action[1]
        calls.append(("set_color_label",
                      {"imgids": [p.imgid for p in photos], "color": color, "toggle": True}))
        for p in photos:
            labels = list(p.labels or [])
            labels.remove(color) if color in labels else labels.append(color)
            after[p.imgid] = (p.rating, p.rejected, labels)
    return calls, after


def state_of(p):
    """The part of a photo that culling changes, as a tuple that can be put back."""
    return (p.rating, bool(p.rejected), tuple(p.labels or ()), bool(getattr(p, "flagged", False)))


def undo_calls(items):
    """Engine calls that put photos back as they were. `items` is a list of (imgid, before, now), each state from
    state_of(). Stars are set first, because setting stars clears the reject flag, then the flag, then the labels."""
    calls = []
    groups = {}
    for imgid, old, now in items:
        if (old[0], old[1]) != (now[0], now[1]):
            groups.setdefault((max(old[0], 0), old[1]), []).append(imgid)
    for (stars, rejected), ids in sorted(groups.items()):
        calls.append(("set_rating", {"imgids": ids, "rating": stars}))
        if rejected:
            calls.append(("set_rating", {"imgids": ids, "reject": True}))
    for want in (True, False):
        ids = [i for i, old, now in items if old[3] != now[3] and old[3] == want]
        if ids:
            calls.append(("tag_images", {"imgids": ids, "tags": [FLAG_TAG], "remove": not want}))
    colors = {}
    for imgid, old, now in items:
        for c in set(old[2]) ^ set(now[2]):
            colors.setdefault(c, []).append(imgid)
    for c, ids in sorted(colors.items()):
        calls.append(("set_color_label", {"imgids": ids, "color": c, "toggle": True}))
    return calls
