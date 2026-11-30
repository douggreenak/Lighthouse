#!/usr/bin/env python3
"""Generate doc/ENGINE_API.md from data/mcp_tools.json.

usage: gen_engine_api.py            write doc/ENGINE_API.md
       gen_engine_api.py --check    fail if the file is out of date
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "doc", "ENGINE_API.md")

HEAD = """# Engine API

Lighthouse's engine runs as a headless process, `darktable-mcp`, speaking
JSON-RPC 2.0 over stdio. Native clients and AI agents use the same interface.
This file is generated from `data/mcp_tools.json` by `tools/gen_engine_api.py`;
do not edit it by hand. Behavior notes that do not fit a schema are in
`src/mcp/README.md`.

## Starting the engine

    darktable-mcp [--read-only] --core --configdir DIR --cachedir DIR/cache

Give the engine its own config directory so it never fights the GUI over the
library lock. Messages are newline-delimited JSON on stdin and stdout; logging
goes to stderr.

## Calling a tool

    -> {"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}
    -> {"jsonrpc":"2.0","id":2,"method":"tools/call",
        "params":{"name":"list_images","arguments":{"limit":10}}}
    <- {"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"..."}],"isError":false}}

Results are a `content` array. Text results hold JSON in `text`. Image results
hold `{type:"image", mimeType:"image/png", data:<base64>}`. On failure
`isError` is true and the text says why.

## Tools
"""


def type_of(p):
    t = p.get("type", "any")
    if t == "array":
        t += " of " + p.get("items", {}).get("type", "any")
    return t


def render():
    tools = json.load(open(os.path.join(ROOT, "data", "mcp_tools.json")))
    out = [HEAD]
    for t in tools:
        schema = t.get("inputSchema", {})
        props = schema.get("properties", {})
        req = set(schema.get("required", []))
        out.append("\n### `%s`\n\n%s\n" % (t["name"], t.get("description", "").strip()))
        if not props:
            out.append("\nNo arguments.\n")
            continue
        out.append("\n| Argument | Type | Required | Description |\n|---|---|---|---|\n")
        for name, p in props.items():
            desc = p.get("description", "").replace("\n", " ").replace("|", "\\|")
            out.append("| `%s` | %s | %s | %s |\n"
                       % (name, type_of(p), "yes" if name in req else "no", desc))
    return "".join(out)


def main():
    text = render()
    if "--check" in sys.argv:
        if not os.path.exists(OUT) or open(OUT).read() != text:
            sys.exit("doc/ENGINE_API.md is out of date; run tools/gen_engine_api.py")
        return
    open(OUT, "w").write(text)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
