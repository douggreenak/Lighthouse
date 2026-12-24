/*
    This file is part of darktable,
    Copyright (C) 2026 darktable developers.

    darktable is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.

    darktable is distributed in the hope that it will be useful,
    but WITHOUT ANY WARRANTY; without even the implied warranty of
    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
    GNU General Public License for more details.

    You should have received a copy of the GNU General Public License
    along with darktable.  If not, see <http://www.gnu.org/licenses/>.
*/

#pragma once

#include <stdio.h>

/** blocking MCP (JSON-RPC 2.0 over stdio) event loop: reads requests from `in`,
    writes responses to `out`, returns on EOF or a `shutdown` request */
void mcp_jsonrpc_loop(FILE *in, FILE *out);

/** tell the client how far a long job has got: a notification, `progress` 0..1 */
void mcp_jsonrpc_notify_progress(const char *what, const char *id, double progress);

/** tell the client what a browser is doing to a photo's sliders; takes `params` */
#include <json-glib/json-glib.h>
void mcp_jsonrpc_notify_live(JsonObject *params);

/** run a tool from any thread (the companion web server), as the loop would: under the render lock, with the client
    told what changed. returns the tool's result, or NULL with *found FALSE for an unknown tool */
#include <json-glib/json-glib.h>
JsonNode *mcp_jsonrpc_run_tool(const char *name, JsonObject *args, gboolean *found);

/** the library's change counter, which a browser polls to see that something moved */
guint64 mcp_jsonrpc_db_version(void);
