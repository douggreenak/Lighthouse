"""Saved ingest presets (no display needed)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.ingest_presets import IngestPresets  # noqa: E402

with tempfile.TemporaryDirectory() as tmp:
    p = IngestPresets(os.path.join(tmp, "sub", "ingest.json"))
    assert p.names() == [] and p.get("x") is None and p.last() == ""
    p.save("Wedding", destination="/photos/wed", rename="{date}_{seq}.{ext}", backup="/bak", style="Warm", keywords="wedding, 2026")
    p.save("Travel", destination="/photos/trip")
    assert p.names() == ["Wedding", "Travel"], p.names()
    assert p.get("Wedding") == {"destination": "/photos/wed", "rename": "{date}_{seq}.{ext}", "backup": "/bak",
                                "style": "Warm", "keywords": "wedding, 2026"}
    assert p.get("Travel")["rename"] == "" and p.last() == "Travel"
    p.save("Wedding", destination="/new")                      # same name replaces, and moves to the end
    assert p.names() == ["Travel", "Wedding"] and p.get("Wedding")["destination"] == "/new" and p.last() == "Wedding"
    p.save("  ")                                                # no name, no preset
    assert len(p.names()) == 2
    p.remember("Travel")
    assert IngestPresets(p.store).last() == "Travel", "kept in the file"
    p.remove("Travel")
    assert p.names() == ["Wedding"] and p.last() == ""
    with open(p.store, "w") as f:
        f.write("not json")
    assert p.names() == [], "a damaged file is an empty list"
print("ingest presets ok")
