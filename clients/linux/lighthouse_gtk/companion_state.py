"""What the window remembers about the tablet companion (the engine's web server): whether it is on, its PIN and its port.

Free of GTK so it can be tested. The PIN is kept so a tablet that has the page bookmarked only needs it once per start;
it is not a password to anything but the pictures and edits of the open library on this network.
"""
import secrets

from . import prefs

DEFAULT_PORT = 8765


def load():
    d = prefs.get("companion", {})
    d = d if isinstance(d, dict) else {}
    pin = d.get("pin")
    if not (isinstance(pin, str) and pin.isdigit() and 4 <= len(pin) <= 12):
        pin = new_pin()
    port = d.get("port")
    return {"on": bool(d.get("on")), "pin": pin, "port": port if isinstance(port, int) and 0 <= port < 65536 else DEFAULT_PORT}


def save(state):
    prefs.put("companion", {"on": bool(state["on"]), "pin": state["pin"], "port": state["port"]})


def new_pin():
    return "%06d" % secrets.randbelow(1000000)


def start_args(state):
    return {"port": state["port"], "pin": state["pin"]}
