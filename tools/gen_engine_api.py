#!/usr/bin/env python3
"""Generate doc/ENGINE_API.md from data/mcp_tools.json.

usage: gen_engine_api.py            write doc/ENGINE_API.md
       gen_engine_api.py --check    fail if the file is out of date
"""
import json
import os
import re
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

## Progress notifications

`"progress":true` beside `"changes"` in the same `initialize` asks for progress of long calls (`download_ai_model`,
`import_images`) while they run: `{"method":"notifications/lighthouse/progress","params":{"what":"import_images",
"id":"","progress":0.4}}`, `progress` from 0 to 1, sent before the call's reply.

## Change notifications

A client that wants them asks in `initialize` (a plain client that reads one line per request never gets one):

    -> {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"capabilities":{"lighthouse":{"changes":true}}}}

After a call that changed the library, the engine then sends a notification (no `id`, no reply expected):

    <- {"jsonrpc":"2.0","method":"notifications/lighthouse/changed",
        "params":{"what":["ratings"],"imgids":[12,13]}}

`what` lists the kinds of state that changed, so a window can refresh only that:
`images` (photos added or copied), `rolls` (film rolls), `ratings` (stars and rejects), `labels`
(colour labels), `tags`, `history` (edits, styles applied, history reset or committed by a render),
`styles`. `imgids` names the photos the call touched and is left out when it touched none. The
notification follows the reply to the call that caused it. A call that fails, and a call that only
reads, send none.

When the library is changed by another process (a second window or the desktop app opening the same
library), the engine notices within about a second and sends `{"what":["external"]}`: refresh
everything. Edits made through this engine are never announced as external.

A client that asked for notifications should ignore any message that has no `id` it does not handle.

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


def unlisted():
    """Tools the engine answers to but does not list: a handler with no entry in the data file."""
    code = open(os.path.join(ROOT, "src", "mcp", "mcp_tools.c")).read()
    handled = re.findall(r'\{\s*"([a-z0-9_]+)",\s*_tool_[a-z0-9_]+\s*\}', code)
    listed = {t["name"] for t in json.load(open(os.path.join(ROOT, "data", "mcp_tools.json")))}
    assert handled, "the handler table was not found"
    return [n for n in handled if n not in listed]


def main():
    if unlisted():
        sys.exit("no entry in data/mcp_tools.json for: %s" % ", ".join(unlisted()))
    text = render()
    if "--check" in sys.argv:
        if not os.path.exists(OUT) or open(OUT).read() != text:
            sys.exit("doc/ENGINE_API.md is out of date; run tools/gen_engine_api.py")
        return
    open(OUT, "w").write(text)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
