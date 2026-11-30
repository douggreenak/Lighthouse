"""A stand-in for lighthouse-engine: the same line-per-message JSON-RPC, a few tools.

echo      returns its arguments as text
fail      returns an isError result
image     returns a one-pixel PNG as an image block
rpcerror  answers with a JSON-RPC error
die       exits at once, with requests still outstanding
slow      waits, then answers; later requests overtake it
"""
import base64
import json
import sys
import threading
import time

PNG = base64.b64encode(bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c6360f8cf000002000100e5fb3fd70000000049454e44ae426082")).decode()
out_lock = threading.Lock()


def send(msg):
    with out_lock:
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()


def handle(msg):
    rid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": rid, "result": {}})
        return
    name, args = params.get("name"), params.get("arguments") or {}
    if name == "echo":
        res = {"content": [{"type": "text", "text": json.dumps(args)}]}
    elif name == "fail":
        res = {"content": [{"type": "text", "text": "it failed"}], "isError": True}
    elif name == "image":
        res = {"content": [{"type": "image", "data": PNG, "mimeType": "image/png"}]}
    elif name == "rpcerror":
        send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32000, "message": "bad call"}})
        return
    elif name == "slow":
        time.sleep(0.5)
        res = {"content": [{"type": "text", "text": "slow"}]}
    elif name == "die":
        sys.stderr.write("dying now\n")
        sys.stderr.flush()
        import os
        os._exit(3)
    else:
        res = {"content": [{"type": "text", "text": "unknown"}], "isError": True}
    send({"jsonrpc": "2.0", "id": rid, "result": res})


if "--lock" in sys.argv:
    sys.stderr.write("the database lock file contains a pid that seems to be alive\n")
    sys.exit(1)
for line in sys.stdin:
    msg = json.loads(line)
    # slow answers on its own thread so that a later request can overtake it
    if (msg.get("params") or {}).get("name") == "slow":
        threading.Thread(target=handle, args=(msg,), daemon=True).start()
    else:
        handle(msg)
