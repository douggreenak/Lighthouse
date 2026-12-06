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
