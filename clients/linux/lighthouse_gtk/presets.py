"""Presets are the engine's saved styles. The engine names them as paths."""
from dataclasses import dataclass

MARK = "_l10n_"          # darktable marks translatable parts of built-in names
BUILT_IN_SHOWN = 40      # the camera styles run to hundreds; show a few until searched


@dataclass(frozen=True)
class Preset:
    name: str            # what apply_style takes
    title: str           # the last part of the path
    group: str           # the parts before it, joined with " / "
    built_in: bool

    @classmethod
    def parse(cls, name):
        parts = name.split("|")
        built_in = parts[0].startswith(MARK)
        parts = [p[len(MARK):] if p.startswith(MARK) else p for p in parts]
        if built_in and len(parts) > 1 and parts[0].lower() == "darktable":
            parts = parts[1:]              # the engine's own top-level group; it is just "built in" to the user
        title = parts[-1] or name
        if built_in:
            title = title[:1].upper() + title[1:]
        return cls(name, title, " / ".join(parts[:-1]), built_in)


def parse_list(styles):
    """Presets from list_styles' "styles" array."""
    return [Preset.parse(s["name"]) for s in styles if s.get("name")]


def matching(presets, query=""):
    q = query.strip().lower()
    return [p for p in presets if not q or q in p.title.lower() or q in p.group.lower()]


def is_camera(heading):
    """The styles that copy a camera maker's look: hundreds, so a list folds them away."""
    return heading.lower().startswith("camera styles")


def heading_for(group):
    """A built-in group's name as shown: "examples / spot color" is "Spot color"."""
    name = group.split(" / ", 1)[1] if group.startswith("examples / ") else group
    return name[:1].upper() + name[1:] if name else "Built in"


def sections(presets, query=""):
    """[(heading, [Preset])]: the user's own first, then built-ins by group, the camera styles last."""
    shown = matching(presets, query)
    out = []
    mine = [p for p in shown if not p.built_in]
    if mine:
        out.append(("My presets", mine))
    groups = {}
    for p in shown:
        if p.built_in:
            groups.setdefault(p.group, []).append(p)
    limit = BUILT_IN_SHOWN if not query.strip() else 400
    for g in sorted(groups, key=lambda g: (is_camera(g), g != "looks", g)):     # the looks come first
        out.append((heading_for(g), groups[g][:limit]))
    return out


def revert_call(n_before, stack):
    """The engine call that drops what a preset added, as (tool, arguments).

    History before the preset had `n_before` entries. Render with history_end
    and a stack cuts the history back to that length; with an empty stack it
    changes nothing, so an image that had no edits is reset instead, and one
    with edits but nothing for the stack to say gets a neutral exposure entry.
    """
    if n_before <= 0:
        return "reset_history", {}
    stack = stack or [{"operation": "exposure", "enabled": True, "fields": {"exposure": 0.0}}]
    return "render", {"width": 64, "height": 64, "history_end": n_before, "stack": stack}
