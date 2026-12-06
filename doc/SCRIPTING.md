# Scripting Lighthouse

The engine has a Lua API. Lighthouse does not carry it into the native clients: the three clients
(GTK, SwiftUI, WinUI) have no Lua host, and a script that pokes at one client's widgets could not run in the
others. What carries over is the part that matters for automation, and it is the same on every platform:

**the engine is the scripting interface.** `lighthouse-engine` is a headless program that speaks JSON-RPC 2.0
over stdio (one message per line). Everything the clients do goes through it, so anything a client can do a
script can do: import (with copy and rename, `ingest_images`), list and filter, rate and label, copy edits as
stacks, apply presets, export, check and back up the library. [ENGINE_API.md](ENGINE_API.md) lists every tool
with its arguments.

## A first script

[`examples/scripts/lighthouse_rpc.py`](../examples/scripts/lighthouse_rpc.py) is a 60-line client with no
dependencies (copy it next to your script):

```python
from lighthouse_rpc import Engine

with Engine("~/lighthouse-library") as eng:          # the folder the Lighthouse app uses, or any new one
    eng.call("import_images", folder="/photos/2026-12", recursive=True)
    for p in eng.call("list_images", rating=0, limit=50):
        print(p["imgid"], p["path"])
```

[`examples/scripts/cull_and_export.py`](../examples/scripts/cull_and_export.py) is a longer one: it imports a
shoot, rejects tiny files, gives five stars to the largest few and exports them.

## Rules

- One program holds a library at a time. Close the Lighthouse window before running a script on its library, or
  point the script at its own library folder.
- The engine writes XMP sidecars next to photos it edits, as the apps do.
- Set `LIGHTHOUSE_ENGINE` to the engine binary if it is not on `PATH` (the AppImage and installers ship one).
- Any language works: start the process with `--core --configdir DIR --cachedir DIR/cache`, send
  `initialize`, then `tools/call` with `{"name": ..., "arguments": {...}}`.

## What is not planned

Hooks that run inside the apps (on import, on export), user-written panels, and a Lua compatibility layer. If
you need a reaction to something happening in the library, see the notification design in issue #3.
