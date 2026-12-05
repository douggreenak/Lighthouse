"""What the import-with-options dialog sends the engine (no GTK, so it can be tested anywhere)."""

DEFAULT_RENAME = "{date}/{date}_{seq}_{name}.{ext}"


def ingest_args(source, destination, rename, backup, style, keywords):
    """The ingest_images arguments for what the dialog holds; keywords are comma separated."""
    args = {"folder": source, "recursive": True, "destination": destination}
    if rename.strip():
        args["rename"] = rename.strip()
    if backup:
        args["backup"] = backup
    if style:
        args["style"] = style
    words = [w.strip() for w in keywords.split(",") if w.strip()]
    if words:
        args["keywords"] = words
    return args


def summary(result):
    """One line for the toast after an ingest."""
    imp = result.get("import", {})
    text = "Imported %d new photo%s" % (imp.get("imported", 0), "" if imp.get("imported", 0) == 1 else "s")
    if result.get("already_in_destination"):
        text += ", %d already there" % result["already_in_destination"]
    if result.get("backed_up"):
        text += ", %d backed up" % result["backed_up"]
    return text
