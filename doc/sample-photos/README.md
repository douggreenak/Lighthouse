# Sample photos

Twelve landscape photos for demos, screenshots and tests, resized to at most
2000 px on the long side. Each has an XMP sidecar with a star rating, a color
label for some, and keywords, so a library grid has something to show.

All are CC0 or public domain on Wikimedia Commons, with no people in them.
The original titles, licenses and links are in
[../screenshots/CREDITS.md](../screenshots/CREDITS.md).

Use these, and only these, for screenshots that go in this repository.
Do not use desktop wallpapers, stock photos or anything else whose license
you have not checked.

Import a copy, not this folder: Lighthouse writes its own edits and metadata
into the sidecars next to the photos, which would show up as changes here.

    cp -r doc/sample-photos /tmp/sample-photos
    clients/linux/lighthouse-gtk --import-dir /tmp/sample-photos
