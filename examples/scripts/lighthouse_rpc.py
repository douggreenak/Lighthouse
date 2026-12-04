"""A small, dependency-free client for the Lighthouse engine, for your own scripts.

    from lighthouse_rpc import Engine
    with Engine("~/lighthouse-library") as eng:
        eng.call("import_images", folder="/photos/2026-12", recursive=True)
        print(eng.call("list_images", limit=5))

The engine speaks JSON-RPC 2.0, one message per line on stdin and stdout. doc/ENGINE_API.md lists every tool.
Only one program can hold a library at a time: close the Lighthouse window before running a script on it.
"""
import json
import os
import shutil
import subprocess


class EngineError(Exception):
    pass


def find_engine():
    return os.environ.get("LIGHTHOUSE_ENGINE") or shutil.which("lighthouse-engine") or shutil.which("darktable-mcp")


class Engine:
    def __init__(self, configdir, binary=None):
        configdir = os.path.expanduser(configdir)
        binary = binary or find_engine()
        if not binary:
            raise EngineError("lighthouse-engine not found; set LIGHTHOUSE_ENGINE")
        self.proc = subprocess.Popen(
            [binary, "--core", "--configdir", configdir, "--cachedir", os.path.join(configdir, "cache"), "--disable-opencl"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self._id = 0
        self._request("initialize", {})

    def _request(self, method, params):
        self._id += 1
        self.proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params}) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                raise EngineError("the engine stopped")
            msg = json.loads(line)
            if msg.get("id") == self._id:
                if "error" in msg:
                    raise EngineError(msg["error"].get("message", "error"))
                return msg["result"]

    def call(self, tool, **arguments):
        """Run a tool and return its JSON result (a list or dict), or the raw image result for image tools."""
        res = self._request("tools/call", {"name": tool, "arguments": arguments})
        block = (res.get("content") or [{}])[0]
        if res.get("isError"):
            raise EngineError(block.get("text", "error"))
        if block.get("type") == "image":
            return res
        return json.loads(block.get("text") or "null")

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
