"""What the import-with-options dialog sends the engine (no GTK, so it can be tested anywhere)."""

DEFAULT_RENAME = "{date}/{date}_{seq}_{name}.{ext}"


def ingest_args(source, destination, rename, backup, style, keywords, paths=None, move=False):
    """The ingest_images arguments for what the dialog holds; keywords are comma separated."""
    args = {"paths": list(paths)} if paths else {"folder": source, "recursive": True}
    args["destination"] = destination
    if rename.strip():
        args["rename"] = rename.strip()
    if backup:
        args["backup"] = backup
    if style:
        args["style"] = style
    if move:
        args["move"] = True
    words = [w.strip() for w in keywords.split(",") if w.strip()]
    if words:
        args["keywords"] = words
    return args


def summary(result):
    """One line for the toast after an ingest."""
    imp = result.get("import", {})
    text = "Imported %d new photo%s" % (imp.get("imported", 0), "" if imp.get("imported", 0) == 1 else "s")
    if imp.get("failed"):
        text += ", %d could not be imported" % imp["failed"]
    if result.get("already_in_library"):
        text += ", %d skipped as already in the library" % result["already_in_library"]
    if result.get("already_in_destination"):
        text += ", %d already there" % result["already_in_destination"]
    if result.get("backed_up"):
        text += ", %d backed up" % result["backed_up"]
    if "moved" in result:
        text += ", %d original%s removed" % (result["moved"], "" if result["moved"] == 1 else "s")
    return text


KNOWN_TOKENS = ("name", "ext", "seq", "date", "year", "month", "day")


def rename_problem(template):
    """Why `template` would make a bad import, or None. The engine copies a name it does not know (a typo such as
    {nmae}) into the file name as plain text, and a pattern that gives two photos the same name leaves the second one
    uncopied, reported only as already there."""
    import re
    template = (template or "").strip()
    if not template:
        return None
    for tok in re.findall(r"\{([^{}]*)\}", template):
        if tok not in KNOWN_TOKENS:
            return "{%s} is not a rename word. Use %s." % (tok, " ".join("{%s}" % t for t in KNOWN_TOKENS))
    if "{name}" not in template and "{seq}" not in template:
        return "Add {name} or {seq} to the rename pattern, or photos taken on the same day would overwrite each other."
    return None
