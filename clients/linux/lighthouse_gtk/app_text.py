"""Text for the library grid, free of GTK so it can be tested without a display."""


def rating_text(rating, rejected=False):
    """The caption for a photo's rating: five stars, or "rejected".

    The engine reports a reject as a separate flag and keeps the stars, so a
    rejected photo can still have a rating.
    """
    if rejected or rating < 0:
        return "rejected"
    return "★" * rating + "☆" * (5 - rating)
