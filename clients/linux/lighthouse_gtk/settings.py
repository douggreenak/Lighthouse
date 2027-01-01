"""Copy the edits of one photo and paste them onto others (Lightroom's copy/paste settings).

Pure logic, no GTK: the window feeds it an engine history and gets a stack back.
"""

# the engine adds these on its own, or they belong to one photo, so they are never copied
NOT_COPIED = frozenset(["colorin", "colorout", "gamma", "flip", "rawprepare", "demosaic", "highlights",
                        "finalscale", "dither", "temperature", "lens", "mask_manager",
                        "lighthousefill"])


# the red, green and blue tone curves live in an instance of their own (curve.CHANNEL_INSTANCE)
CHANNEL_CURVES = ("rgbcurve", 7)


def stack_from_history(history):
    """The latest settings of each module in an engine `get_history` result, as a stack.

    Plain number and text settings travel, and the tone curves. A module that also holds a list of points or shapes
    the engine does not report (`partial`: spot removal, the darktable curves) is left out.
    """
    last = {}
    for item in history:
        op = item.get("operation")
        instance = item.get("multi_priority", 0)
        if not op or op in NOT_COPIED or (instance != 0 and (op, instance) != CHANNEL_CURVES):
            continue
        if str(item.get("multi_name") or "").startswith("_builtin"):
            continue
        last[op, instance] = item
    stack = []
    for (op, instance), item in sorted(last.items()):
        enabled = bool(item.get("enabled", True))
        if item.get("partial"):
            if not item.get("curves"):
                continue
            entry = {"operation": op, "params": {}, "curve": item["curves"], "enabled": enabled}
        else:
            fields = item.get("fields")
            if not isinstance(fields, dict) or not all(isinstance(v, (int, float, str)) for v in fields.values()):
                continue
            entry = {"operation": op, "params": fields, "enabled": enabled}
        if instance:
            entry.update(multi_priority=instance, create=True)
        stack.append(entry)
    return stack


def only_sections(stack, ops):
    """`stack` limited to the modules in `ops` (a set of operation names)."""
    return [e for e in stack if e["operation"] in ops]


def describe(n, name):
    if n == 0:
        return "%s has no edits to copy" % name
    return "Copied %d edit%s from %s" % (n, "" if n == 1 else "s", name)


def section_ops(section):
    """The engine modules whose sliders sit in a develop panel section.

    Pasting a section applies whole modules, so a module that feeds sliders in two sections
    (color balance rgb) comes along with either.
    """
    return {s.op for s in section.sliders}
