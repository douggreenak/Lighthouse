"""The photo-info overlay text."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.app_text import info_lines  # noqa: E402

full = {"filename": "A.NEF", "camera": {"maker": "NIKON CORPORATION", "model": "NIKON Z 6", "lens": "24-70mm f/4"},
        "exif": {"iso": 400.0, "exposure": 0.004, "aperture": 4.0, "focal_length": 35.0,
                 "datetime_taken": "2026:05:01 18:30:12.000"},
        "dimensions": {"width": 6048, "height": 4024}}
assert info_lines(full) == ["A.NEF", "6048 × 4024 px (24.3 MP)", "NIKON Z 6", "24-70mm f/4",
                            "1/250 s  ·  f/4  ·  35 mm  ·  ISO 400", "2026-05-01 18:30:12"], info_lines(full)
bare = {"filename": "B.jpg", "camera": {"maker": "", "model": "", "lens": ""},
        "exif": {"iso": 0.0, "exposure": 0.0, "aperture": 0.0, "focal_length": 0.0, "datetime_taken": "0000:00:00 00:00:00"},
        "dimensions": {"width": 100, "height": 50}}
assert info_lines(bare) == ["B.jpg", "100 × 50 px (0.0 MP)"], info_lines(bare)
assert info_lines(None) == []
assert info_lines({"filename": "C", "exif": {"exposure": 2.5}})[1] == "2.5 s"
print("info text ok")
