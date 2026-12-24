"""Text for the library grid, free of GTK so it can be tested without a display."""


def rating_text(rating, rejected=False):
    """The caption for a photo's rating: five stars, or "rejected".

    The engine reports a reject as a separate flag and keeps the stars, so a
    rejected photo can still have a rating.
    """
    if rejected or rating < 0:
        return "rejected"
    return "★" * rating + "☆" * (5 - rating)


def describe_photo(name, rating, rejected, labels, flagged=False):
    """What a screen reader says for a grid cell: "name, 3 stars, red label"."""
    parts = [name]
    parts.append("rejected" if rejected or rating < 0 else ("%d star%s" % (rating, "" if rating == 1 else "s")
                                                           if rating else "no stars"))
    parts.extend("%s label" % c for c in labels or [])
    if flagged:
        parts.append("flagged")
    return ", ".join(parts)


def shot_line(meta):
    """How the photo was taken in a few words: shutter, aperture, focal length, ISO. Empty when the file does not say."""
    exif = (meta or {}).get("exif") or {}
    shot = []
    t = exif.get("exposure") or 0
    if t > 0:
        shot.append("1/%d s" % round(1 / t) if t < 0.5 else "%g s" % round(t, 1))
    if (exif.get("aperture") or 0) > 0:
        shot.append("f/%g" % round(exif["aperture"], 1))
    if (exif.get("focal_length") or 0) > 0:
        shot.append("%g mm" % round(exif["focal_length"]))
    if (exif.get("iso") or 0) > 0:
        shot.append("ISO %d" % round(exif["iso"]))
    return "  ·  ".join(shot)


def info_lines(meta):
    """The lines of the photo-info overlay from an engine get_metadata answer: the file, the camera, the exposure and
    when it was taken. Fields the file does not have (zeros, empty text) are left out."""
    meta = meta or {}
    cam, exif, dim = meta.get("camera") or {}, meta.get("exif") or {}, meta.get("dimensions") or {}
    lines = [meta.get("filename") or ""]
    if dim.get("width") and dim.get("height"):
        mp = dim["width"] * dim["height"] / 1e6
        lines.append("%d × %d px (%.1f MP)" % (dim["width"], dim["height"], mp))
    body = " ".join(x for x in (cam.get("maker"), cam.get("model")) if x)
    maker, model = (cam.get("maker") or "").split(), (cam.get("model") or "").split()
    if maker and model and maker[0].lower() == model[0].lower():
        body = " ".join(model)       # the model already starts with the make
    if body:
        lines.append(body)
    if cam.get("lens"):
        lines.append(cam["lens"])
    lines.append(shot_line(meta))
    when = exif.get("datetime_taken") or ""
    if when and not when.startswith("0000"):
        lines.append(when[:19].replace(":", "-", 2))
    return [l for l in lines if l]
