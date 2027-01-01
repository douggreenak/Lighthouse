"""Which ICC file `colormgr` says the screen has (no display or engine needed)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk import screen_color  # noqa: E402

listing = """Object Path:   /org/freedesktop/ColorManager/devices/xrandr_a
Type:          display
Profile 1:     icc-1234
               /home/someone/.local/share/icc/edid-abc.icc
Profile 2:     icc-5678
               /var/lib/colord/icc/other.icc

Object Path:   /org/freedesktop/ColorManager/devices/xrandr_b
Profile 1:     icc-9
               /second.icc
"""
assert screen_color.first_profile(listing) == "/home/someone/.local/share/icc/edid-abc.icc"
assert screen_color.first_profile("Type: display\nModel: x\n") is None
assert screen_color.first_profile("") is None
os.environ["LIGHTHOUSE_SCREEN_PROFILE"] = "/forced.icc"
assert screen_color.profile() == "/forced.icc"
print("screen profile ok")
