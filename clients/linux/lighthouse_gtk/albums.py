"""Collections are tags under "Collections|", so they travel with a photo's metadata like any keyword (no GTK)."""

PREFIX = "Collections|"
QUICK = PREFIX + "Quick Collection"


def tag_name(typed):
    """The tag for a collection's name as typed, or None when nothing was. "|" would make it a nested one."""
    name = " ".join(typed.replace("|", "/").split())
    return PREFIX + name if name else None
