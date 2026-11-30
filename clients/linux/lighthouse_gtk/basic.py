"""The Basic panel's sliders and how they map onto engine modules.

Kept free of GTK so it can be tested without a display.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Slider:
    label: str
    op: str          # engine module
    field: str       # parameter in that module
    lo: float
    hi: float
    step: float
    scale: float = 1.0   # shown value = parameter * scale
    unit: str = ""

    def show(self, value):
        shown = value * self.scale
        text = "%+.2f" % shown if self.scale == 1.0 and self.step < 0.1 else "%+.0f" % shown
        return text + self.unit


SLIDERS = [
    Slider("Exposure", "exposure", "exposure", -5.0, 5.0, 0.05, 1.0, " EV"),
    Slider("Contrast", "colorbalancergb", "contrast", -1.0, 1.0, 0.01, 100),
    Slider("Highlights", "shadhi", "highlights", -100.0, 100.0, 1.0),
    Slider("Shadows", "shadhi", "shadows", -100.0, 100.0, 1.0),
    Slider("Texture", "contrastntexture", "gain_fine", -1.0, 1.0, 0.01, 100),
    Slider("Clarity", "contrastntexture", "gain_coarse", -1.0, 1.0, 0.01, 100),
    Slider("Dehaze", "hazeremoval", "strength", -1.0, 1.0, 0.01, 100),
    Slider("Vibrance", "colorbalancergb", "vibrance", -1.0, 1.0, 0.01, 100),
    Slider("Saturation", "colorbalancergb", "saturation_global", -1.0, 1.0, 0.01, 100),
]


def zero_values():
    return {(s.op, s.field): 0.0 for s in SLIDERS}


def values_from_history(history):
    """Slider values from the engine's get_history output.

    The last enabled entry of a module wins; a module that is absent or
    disabled reads as zero.
    """
    values = zero_values()
    state = {}
    for item in history:
        if item.get("multi_priority", 0) == 0:
            state[item["operation"]] = item
    for s in SLIDERS:
        item = state.get(s.op)
        if item and item.get("enabled"):
            v = item.get("fields", {}).get(s.field)
            if isinstance(v, (int, float)):
                values[(s.op, s.field)] = float(v)
    return values


def stack_for(values, active_ops=()):
    """The stack that makes the image match `values`.

    A module with every slider at zero is left out, or switched off if it was
    on before (`active_ops`), so resetting a slider really removes its effect.
    """
    stack = []
    for op in dict.fromkeys(s.op for s in SLIDERS):
        params = {s.field: values[(s.op, s.field)] for s in SLIDERS if s.op == op}
        if any(abs(v) > 1e-9 for v in params.values()):
            stack.append({"operation": op, "params": params})
        elif op in active_ops:
            stack.append({"operation": op, "enabled": False})
    return stack


def ops_in_stack(stack):
    return {e["operation"] for e in stack if e.get("enabled", True)}


def rating_text(rating, rejected=False):
    """The caption for a photo's rating: five stars, or "rejected".

    The engine reports a reject as a separate flag and keeps the stars, so a
    rejected photo can still have a rating.
    """
    if rejected or rating < 0:
        return "rejected"
    return "\u2605" * rating + "\u2606" * (5 - rating)
