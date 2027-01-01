"""The screen's own color profile, so that a wide-gamut or calibrated screen shows the photo as it is.

Only under X11: a Wayland desktop manages color itself and takes a program's pictures to be sRGB, so converting them
here as well would do it twice.
"""
import functools
import os
import re
import shutil
import subprocess


@functools.lru_cache(maxsize=1)
def profile():
    """The path of the first screen's ICC profile, or None to leave pictures sRGB. Asked once a run."""
    forced = os.environ.get("LIGHTHOUSE_SCREEN_PROFILE")
    if forced is not None:
        return forced or None
    if os.environ.get("XDG_SESSION_TYPE") != "x11" or not shutil.which("colormgr"):
        return None
    try:
        out = subprocess.run(["colormgr", "get-devices-by-kind", "display"], capture_output=True, text=True,
                             timeout=5, env=dict(os.environ, LC_ALL="C")).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return first_profile(out)


def args():
    """What a `preview` call is given so that its picture is for this screen."""
    path = profile()
    return {"screen": path} if path else {}


def first_profile(listing):
    """The file of the first device's first profile in what `colormgr` lists."""
    first = listing.split("\n\n")[0]
    found = re.search(r"^\s+(/.+\.ic[cm])\s*$", first, re.MULTILINE | re.IGNORECASE)
    return found.group(1) if found else None
