"""The engine's progress notifications reach `on_progress` and are not mistaken for replies."""
import json
import os
import sys
import threading
from concurrent.futures import Future

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lighthouse_gtk.engine import Engine  # noqa: E402

e = Engine.__new__(Engine)
e._lock = threading.Lock()
e._pending = {7: Future()}
e.on_change = None
seen = []
e.progress = {"download_ai_model": lambda mid, f: seen.append(("download_ai_model", mid, f))}
e._handle(json.dumps({"jsonrpc": "2.0", "method": "notifications/lighthouse/progress",
                      "params": {"what": "download_ai_model", "id": "m", "progress": 0.25}}))
assert seen == [("download_ai_model", "m", 0.25)], seen
assert 7 in e._pending, "a notification is not a reply"
e.progress = {"": lambda *a: 1 / 0}
e._handle(json.dumps({"method": "notifications/lighthouse/progress", "params": {}}))   # a bad listener is survived
e._handle(json.dumps({"id": 7, "result": {"ok": 1}}))
assert e._pending == {}
print("engine progress ok")
