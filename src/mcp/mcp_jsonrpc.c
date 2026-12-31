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

#include "mcp/mcp_jsonrpc.h"
#include "mcp/mcp_remote.h"
#include "mcp/dt_bridge.h"
#include "mcp/mcp_tools.h"

#include <glib/gstdio.h>
#include <json-glib/json-glib.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#include "win/getdelim.h" // getline() is not declared by MinGW
#endif

#define SERVER_NAME "darktable-mcp"
#define SERVER_VERSION "0.1.0"
#define PROTOCOL_VERSION "2025-06-18"

// JSON-RPC error codes
#define ERR_PARSE -32700
#define ERR_INVALID_REQUEST -32600
#define ERR_METHOD_NOT_FOUND -32601
#define ERR_INVALID_PARAMS -32602

// whether the current peer uses LSP-style Content-Length framing (else the MCP
// stdio default of one JSON object per line)
static gboolean _use_framing = FALSE;
// change notifications are sent only to a client that asked for them in `initialize`, so a plain
// MCP client that reads one line per request never meets a line it did not ask for
static gboolean _notify = FALSE;

// ---------------------------------------------------------------------------
// output
// ---------------------------------------------------------------------------

// replies are written by the request thread and by the thumbnail workers; one reply must not interleave with another
static GMutex _out_lock;

static void _send_node(FILE *out, JsonNode *root)
{
  JsonGenerator *gen = json_generator_new();
  json_generator_set_root(gen, root);
  gsize len = 0;
  gchar *s = json_generator_to_data(gen, &len);
  g_mutex_lock(&_out_lock);
  if(_use_framing) fprintf(out, "Content-Length: %zu\r\n\r\n", (size_t)len);
  fwrite(s, 1, len, out);
  if(!_use_framing) fputc('\n', out);
  const gboolean failed = fflush(out) != 0 && (errno == EPIPE || errno == EBADF || errno == EIO
#ifdef _WIN32
                                               || errno == EINVAL // what a pipe without a reader gives there
#endif
                                               );
  g_mutex_unlock(&_out_lock);
  // nobody is reading the answers any more (the client closed its end or is gone): there is nothing left to do, and an
  // engine that stays would keep the library locked. SIGTERM is how the engine is always ended, so it ends the same way
  if(failed) raise(SIGTERM);
  g_free(s);
  g_object_unref(gen);
}

static JsonNode *_empty_object(void)
{
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, json_object_new());
  return n;
}

// builds { jsonrpc, id, result }, takes ownership of `result`
static void _send_result(FILE *out, JsonNode *id, JsonNode *result)
{
  JsonObject *o = json_object_new();
  json_object_set_string_member(o, "jsonrpc", "2.0");
  if(id) json_object_set_member(o, "id", json_node_copy(id));
  else    json_object_set_null_member(o, "id");
  json_object_set_member(o, "result", result);
  JsonNode *root = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(root, o);
  _send_node(out, root);
  json_node_unref(root);
}

// a request that cannot be parsed (a bad escape in a string, say) still carries its id near the start: finding it lets
// the error go to the caller that is waiting, which would otherwise wait for ever for an answer with a null id
static JsonNode *_salvage_id(const char *msg)
{
  const char *p = msg ? strstr(msg, "\"id\"") : NULL;
  if(!p) return NULL;
  p += 4;
  while(*p == ' ' || *p == '\t') p++;
  if(*p != ':') return NULL;
  p++;
  while(*p == ' ' || *p == '\t') p++;
  char *end = NULL;
  const gint64 v = g_ascii_strtoll(p, &end, 10);
  if(end == p) return NULL;
  JsonNode *n = json_node_new(JSON_NODE_VALUE);
  json_node_set_int(n, v);
  return n;
}

static void _send_error(FILE *out, JsonNode *id, int code, const char *msg)
{
  JsonObject *err = json_object_new();
  json_object_set_int_member(err, "code", code);
  json_object_set_string_member(err, "message", msg ? msg : "");

  JsonObject *o = json_object_new();
  json_object_set_string_member(o, "jsonrpc", "2.0");
  if(id) json_object_set_member(o, "id", json_node_copy(id));
  else    json_object_set_null_member(o, "id");
  json_object_set_object_member(o, "error", err);

  JsonNode *root = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(root, o);
  _send_node(out, root);
  json_node_unref(root);
}

// ---------------------------------------------------------------------------
// method results
// ---------------------------------------------------------------------------

static JsonNode *_initialize_result(void)
{
  JsonObject *tools = json_object_new();
  json_object_set_boolean_member(tools, "listChanged", FALSE);

  JsonObject *caps = json_object_new();
  json_object_set_object_member(caps, "tools", tools);

  JsonObject *info = json_object_new();
  json_object_set_string_member(info, "name", SERVER_NAME);
  json_object_set_string_member(info, "version", SERVER_VERSION);

  JsonObject *o = json_object_new();
  json_object_set_string_member(o, "protocolVersion", PROTOCOL_VERSION);
  json_object_set_object_member(o, "capabilities", caps);
  json_object_set_object_member(o, "serverInfo", info);

  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, o);
  return n;
}

static JsonNode *_tools_list_result(void)
{
  JsonObject *o = json_object_new();
  json_object_set_member(o, "tools", mcp_tools_list_node());
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, o);
  return n;
}

// { jsonrpc, method: "notifications/lighthouse/changed", params: { what, imgids? } }: the library
// state that changed, so a window can refresh just that. no id, so nothing answers it
static void _send_changed(FILE *out, JsonArray *what, JsonArray *imgids)
{
  JsonObject *params = json_object_new();
  json_object_set_array_member(params, "what", json_array_ref(what));
  if(imgids && json_array_get_length(imgids) > 0)
    json_object_set_array_member(params, "imgids", json_array_ref(imgids));
  JsonObject *o = json_object_new();
  json_object_set_string_member(o, "jsonrpc", "2.0");
  json_object_set_string_member(o, "method", "notifications/lighthouse/changed");
  json_object_set_object_member(o, "params", params);
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, o);
  _send_node(out, n);
  json_node_unref(n);
}

static FILE *_loop_out = NULL;
static gboolean _progress = FALSE;   // the client asked for progress notifications

// { method: "notifications/lighthouse/progress", params: { what, id, progress } }: how far a long job has got (0..1)
void mcp_jsonrpc_notify_progress(const char *what, const char *id, double progress)
{
  if(!_loop_out || !_progress) return;
  JsonObject *params = json_object_new();
  json_object_set_string_member(params, "what", what);
  json_object_set_string_member(params, "id", id ? id : "");
  json_object_set_double_member(params, "progress", progress);
  JsonObject *o = json_object_new();
  json_object_set_string_member(o, "jsonrpc", "2.0");
  json_object_set_string_member(o, "method", "notifications/lighthouse/progress");
  json_object_set_object_member(o, "params", params);
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, o);
  _send_node(_loop_out, n);
  json_node_unref(n);
}

// what a browser is doing to a photo's sliders, told to the app at once; takes `params`
void mcp_jsonrpc_notify_live(JsonObject *params)
{
  if(!_loop_out || !_notify) { json_object_unref(params); return; }
  JsonObject *o = json_object_new();
  json_object_set_string_member(o, "jsonrpc", "2.0");
  json_object_set_string_member(o, "method", "notifications/lighthouse/live");
  json_object_set_object_member(o, "params", params);
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, o);
  _send_node(_loop_out, n);
  json_node_unref(n);
}

// the tool this thread is running, for the crash report (see main.c)
__thread char mcp_current_tool[48] = "";

static void _handle_tools_call(FILE *out, JsonNode *id, JsonObject *req)
{
  JsonObject *params = NULL;
  if(json_object_has_member(req, "params"))
  {
    JsonNode *pn = json_object_get_member(req, "params");
    if(JSON_NODE_HOLDS_OBJECT(pn)) params = json_node_get_object(pn);
  }
  const char *name = params && json_object_has_member(params, "name")
                       ? json_object_get_string_member(params, "name") : NULL;
  if(!name) { _send_error(out, id, ERR_INVALID_PARAMS, "missing tool name"); return; }

  JsonObject *args = NULL;
  if(params && json_object_has_member(params, "arguments"))
  {
    JsonNode *an = json_object_get_member(params, "arguments");
    if(JSON_NODE_HOLDS_OBJECT(an)) args = json_node_get_object(an);
  }

  gboolean found = FALSE;
  g_strlcpy(mcp_current_tool, name, sizeof(mcp_current_tool));
  JsonNode *result = mcp_tools_call_node(name, args, &found);
  mcp_current_tool[0] = '\0';
  if(!found)
  {
    if(result) json_node_unref(result);
    _send_error(out, id, ERR_METHOD_NOT_FOUND, "unknown tool");
    return;
  }
  // tell the client what changed after it has its answer; a failed call changed nothing
  gboolean failed = FALSE;
  JsonObject *ro = result && JSON_NODE_HOLDS_OBJECT(result) ? json_node_get_object(result) : NULL;
  if(ro && json_object_has_member(ro, "isError")) failed = json_object_get_boolean_member(ro, "isError");
  JsonArray *imgids = json_array_new();
  JsonArray *what = failed || !_notify ? json_array_new() : mcp_tools_changes(name, args, imgids);
  _send_result(out, id, result);
  if(json_array_get_length(what) > 0)
  {
    _send_changed(out, what, imgids);
    mcp_remote_poke();
  }
  json_array_unref(what);
  json_array_unref(imgids);
}

// a tool called from another thread than the stdio loop (the companion web server): the same lock as the loop's own
// calls, and the client is told what changed, so a photo rated on a tablet shows its stars in the app
JsonNode *mcp_jsonrpc_run_tool(const char *name, JsonObject *args, gboolean *found)
{
  // thumbnails run beside everything else, as in the loop's thread pool
  const gboolean light = !g_strcmp0(name, "thumbnail");
  static __thread gboolean marked = FALSE;
  if(light && !marked) { dt_bridge_mark_pool_thread(); marked = TRUE; }
  if(!light) dt_bridge_pipe_lock();
  g_strlcpy(mcp_current_tool, name ? name : "", sizeof(mcp_current_tool));
  JsonNode *result = mcp_tools_call_node(name, args, found);
  mcp_current_tool[0] = '\0';
  if(!light) dt_bridge_pipe_unlock();
  if(result && _notify && _loop_out)
  {
    JsonObject *ro = JSON_NODE_HOLDS_OBJECT(result) ? json_node_get_object(result) : NULL;
    const gboolean failed = ro && json_object_has_member(ro, "isError") && json_object_get_boolean_member(ro, "isError");
    if(!failed)
    {
      JsonArray *imgids = json_array_new();
      JsonArray *what = mcp_tools_changes(name, args, imgids);
      // a slider moved on the tablet: the app has to redraw that photo. Its own saves it knows about
      if(!g_strcmp0(name, "commit_edit") && args && json_object_has_member(args, "imgid"))
      {
        json_array_add_string_element(what, "history");
        json_array_add_int_element(imgids, json_object_get_int_member(args, "imgid"));
      }
      if(json_array_get_length(what) > 0) _send_changed(_loop_out, what, imgids);
      json_array_unref(what);
      json_array_unref(imgids);
      // the app's sliders follow live values; a reset or a preset has none, so the app reads the photo again
      if((!g_strcmp0(name, "reset_history") || !g_strcmp0(name, "apply_style")) && args && json_object_has_member(args, "imgid"))
      {
        JsonObject *params = json_object_new();
        json_object_set_int_member(params, "imgid", json_object_get_int_member(args, "imgid"));
        json_object_set_boolean_member(params, "reload", TRUE);
        mcp_jsonrpc_notify_live(params);
      }
      mcp_remote_poke();
    }
  }
  return result;
}

guint64 mcp_jsonrpc_db_version(void)
{
  return dt_bridge_db_version() + mcp_tools_writes();
}

// the answer to a preview that a newer request has made pointless
static JsonNode *_cancelled_result(void)
{
  JsonObject *block = json_object_new();
  json_object_set_string_member(block, "type", "text");
  json_object_set_string_member(block, "text", "{\"cancelled\":true}");
  JsonArray *content = json_array_new();
  json_array_add_object_element(content, block);
  JsonObject *res = json_object_new();
  json_object_set_array_member(res, "content", content);
  json_object_set_boolean_member(res, "isError", FALSE);
  json_object_set_boolean_member(res, "cancelled", TRUE);
  JsonNode *node = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(node, res);
  return node;
}

// ---------------------------------------------------------------------------
// read loop
// ---------------------------------------------------------------------------

static void _rstrip(char *s, ssize_t *n)
{
  while(*n > 0 && (s[*n - 1] == '\n' || s[*n - 1] == '\r')) s[--(*n)] = '\0';
}

// ---------------------------------------------------------------------------
// input queue
//
// a reader thread takes messages off stdin as they arrive, so the loop can see
// what is waiting behind the request it is about to run. that is what lets a
// client send a preview for every slider tick while only the newest is rendered
// ---------------------------------------------------------------------------

typedef struct mcp_input_t
{
  FILE *in;
  GMutex lock;
  GCond ready;
  GQueue messages;  // gchar*, one complete JSON message each
  gboolean eof;
} mcp_input_t;

// one message: a bare line, or a Content-Length framed body. NULL at EOF
static gchar *_read_message(FILE *in, char **line, size_t *cap)
{
  ssize_t n;
  while((n = getline(line, cap, in)) != -1)
  {
    _rstrip(*line, &n);
    if(n == 0) continue; // blank line between messages

    if(g_ascii_strncasecmp(*line, "Content-Length:", 15) != 0)
      return g_strdup(*line);

    _use_framing = TRUE;
    const long clen = strtol(*line + 15, NULL, 10);
    // consume any remaining header lines up to the blank separator
    while((n = getline(line, cap, in)) != -1)
    {
      _rstrip(*line, &n);
      if(n == 0) break;
    }
    if(clen <= 0) continue;
    gchar *body = g_malloc(clen + 1);
    const size_t got = fread(body, 1, clen, in);
    body[got] = '\0';
    return body;
  }
  return NULL;
}

// the app's live slider values are taken as they arrive: in the queue they would wait for the picture being drawn
static gboolean _take_live(const char *msg)
{
  // cheap filter before parsing; a writer may also spell the slash "\/"
  if(!strstr(msg, "\"lighthouse/live\"") && !strstr(msg, "\"lighthouse\\/live\"")) return FALSE;
  gboolean taken = FALSE;
  JsonParser *parser = json_parser_new();
  if(json_parser_load_from_data(parser, msg, -1, NULL))
  {
    JsonNode *root = json_parser_get_root(parser);
    JsonObject *req = root && JSON_NODE_HOLDS_OBJECT(root) ? json_node_get_object(root) : NULL;
    if(req && json_object_has_member(req, "method")
       && !g_strcmp0(json_object_get_string_member(req, "method"), "lighthouse/live"))
    {
      JsonNode *pn = json_object_has_member(req, "params") ? json_object_get_member(req, "params") : NULL;
      if(pn && JSON_NODE_HOLDS_OBJECT(pn)) mcp_remote_live_from_app(json_node_get_object(pn));
      taken = TRUE;
    }
  }
  g_object_unref(parser);
  return taken;
}

static gpointer _reader_thread(gpointer data)
{
  mcp_input_t *q = data;
  char *line = NULL;
  size_t cap = 0;
  gchar *msg;
  while((msg = _read_message(q->in, &line, &cap)))
  {
    if(_take_live(msg)) { g_free(msg); continue; }
    if(g_getenv("LIGHTHOUSE_TIMING_IPC") && strstr(msg, "\"preview\""))
    {
      const char *idat = strstr(msg, "\"id\":");
      FILE *f = g_fopen(g_getenv("LIGHTHOUSE_TIMING_IPC"), "a");
      if(f) { fprintf(f, "E recv %d %lld\n", idat ? atoi(idat + 5) : -1, (long long)g_get_real_time()); fclose(f); }
    }
    // a preview request while a much bigger one renders: tell the render to stop, as the request would wait behind it
    if(strstr(msg, "\"preview\""))
    {
      const char *at = strstr(msg, "\"size\":");
      if(at) dt_bridge_preview_interrupt(atoi(at + 7));
    }
    g_mutex_lock(&q->lock);
    g_queue_push_tail(&q->messages, msg);
    g_cond_signal(&q->ready);
    g_mutex_unlock(&q->lock);
  }
  free(line);
  g_mutex_lock(&q->lock);
  q->eof = TRUE;
  g_cond_signal(&q->ready);
  g_mutex_unlock(&q->lock);
  return NULL;
}

// slow work a client queues in bulk (a view marked "background" is a neighbour or the whole library being got ready,
// not the picture the person is waiting for). a cheap text test, not a parse: it runs over every waiting
// message each time one is taken, and a wrong guess only changes the order
static gboolean _is_bulk(const char *msg)
{
  return strstr(msg, "\"thumbnail\"") || strstr(msg, "\"export_images\"") || (strstr(msg, "\"view\"") && strstr(msg, "\"background\""));
}

// a picture to draw: it can take seconds, and changes nothing
static gboolean _is_picture(const char *msg)
{
  return strstr(msg, "\"preview\"") || strstr(msg, "\"view\"");
}

// how long the loop waits for a message before looking for edits made by another process
#define CHANGE_POLL_USEC (750 * G_TIME_SPAN_MILLISECOND)

static void _send_changed(FILE *out, JsonArray *what, JsonArray *imgids);

// the next message, or NULL at end of input. while idle, a change to the library by another
// process (a second window, the desktop app) is announced as { what: ["external"] }
static gchar *_next_message(mcp_input_t *q, FILE *out, guint64 *seen)
{
  g_mutex_lock(&q->lock);
  while(g_queue_is_empty(&q->messages) && !q->eof)
  {
    if(g_cond_wait_until(&q->ready, &q->lock, g_get_monotonic_time() + CHANGE_POLL_USEC)) continue;
    g_mutex_unlock(&q->lock);
    if(dt_bridge_ai_is_idle())
    {
      dt_bridge_pipe_lock();
      dt_bridge_ai_release();
      dt_bridge_pipe_unlock();
    }
    const guint64 now = _notify ? dt_bridge_db_version() : 0;
    // a thumbnail worker that rendered a photo may have written its history: that is not another process
    if(dt_bridge_pool_busy() || dt_bridge_pool_take_dirty())
    {
      if(now) *seen = now;
      g_mutex_lock(&q->lock);
      continue;
    }
    if(now && *seen && now != *seen)
    {
      JsonArray *what = json_array_new();
      json_array_add_string_element(what, "external");
      _send_changed(out, what, NULL);
      json_array_unref(what);
    }
    if(now) *seen = now;
    g_mutex_lock(&q->lock);
  }
  // input ended with nothing left to run: tell the loop. without this the code below took the head of an empty
  // queue and the engine crashed (SIGSEGV) every time a client simply closed its end of the pipe
  if(g_queue_is_empty(&q->messages))
  {
    g_mutex_unlock(&q->lock);
    return NULL;
  }
  // an interactive request (a preview, a list, an edit) goes ahead of queued bulk work, so a long
  // run of thumbnails or exports delays it by one item at most
  GList *pick = q->messages.head;
  for(GList *i = q->messages.head; i; i = i->next)
    if(!_is_bulk(i->data))
    {
      pick = i;
      break;
    }
  // an edit is saved before the pictures that wait in front of it are drawn, or closing the app right after a change
  // would wait for all of them. it never passes another change
  if(_is_picture(pick->data))
    for(GList *i = pick->next; i && (_is_picture(i->data) || _is_bulk(i->data) || strstr(i->data, "\"commit_edit\"")); i = i->next)
      if(strstr(i->data, "\"commit_edit\""))
      {
        pick = i;
        break;
      }
  gchar *msg = pick->data;
  g_queue_delete_link(&q->messages, pick);
  g_mutex_unlock(&q->lock);
  return msg;
}

// the imgid of a tools/call preview request, or 0 when `msg` is anything else
static int _preview_target(const char *msg)
{
  if(!strstr(msg, "\"preview\"")) return 0; // cheap filter before parsing
  JsonParser *parser = json_parser_new();
  int imgid = 0;
  if(json_parser_load_from_data(parser, msg, -1, NULL))
  {
    JsonNode *root = json_parser_get_root(parser);
    JsonObject *req = root && JSON_NODE_HOLDS_OBJECT(root) ? json_node_get_object(root) : NULL;
    const char *method = req && json_object_has_member(req, "method")
                           ? json_object_get_string_member(req, "method") : NULL;
    JsonNode *pn = req && json_object_has_member(req, "params")
                     ? json_object_get_member(req, "params") : NULL;
    JsonObject *params = pn && JSON_NODE_HOLDS_OBJECT(pn) ? json_node_get_object(pn) : NULL;
    const char *name = params && json_object_has_member(params, "name")
                         ? json_object_get_string_member(params, "name") : NULL;
    if(method && !strcmp(method, "tools/call") && name && !strcmp(name, "preview")
       && json_object_has_member(params, "arguments"))
    {
      JsonNode *an = json_object_get_member(params, "arguments");
      if(JSON_NODE_HOLDS_OBJECT(an))
      {
        JsonObject *a = json_node_get_object(an);
        if(json_object_has_member(a, "imgid"))
          imgid = (int)json_object_get_int_member(a, "imgid");
      }
    }
  }
  g_object_unref(parser);
  return imgid;
}

// true when a later preview of the same image is already waiting, so the one
// about to run is out of date before it starts
static gboolean _preview_superseded(mcp_input_t *q, const char *msg)
{
  const int imgid = _preview_target(msg);
  if(imgid <= 0) return FALSE;
  gboolean newer = FALSE;
  g_mutex_lock(&q->lock);
  for(GList *i = q->messages.head; i && !newer; i = i->next)
    newer = _preview_target(i->data) == imgid;
  g_mutex_unlock(&q->lock);
  return newer;
}

// ---------------------------------------------------------------------------
// thumbnail workers
//
// a thumbnail is mostly a JPEG or raw decode and a downscale, and a library of thousands asks for them all at once
// when it is first shown. the request thread hands each one to a small pool, so they run on several cores while it
// stays free for the request a person is waiting on
// ---------------------------------------------------------------------------

static gboolean _is_thumbnail(const char *msg)
{
  // the tool name, not any text that mentions it: `"name"` then a colon (any spacing) then "thumbnail"
  if(!strstr(msg, "\"tools/call\"") && !strstr(msg, "\"tools\\/call\"")) return FALSE;
  for(const char *k = strstr(msg, "\"name\""); k; k = strstr(k + 6, "\"name\""))
  {
    const char *c = k + 6;
    while(*c == ' ' || *c == '\t') c++;
    if(*c != ':') continue;
    c++;
    while(*c == ' ' || *c == '\t') c++;
    if(!strncmp(c, "\"thumbnail\"", 11)) return TRUE;
  }
  return FALSE;
}

typedef struct { FILE *out; } pool_ctx_t;

static void _thumbnail_worker(gpointer data, gpointer user)
{
  gchar *msg = data;
  FILE *out = ((pool_ctx_t *)user)->out;
  static __thread gboolean marked = FALSE;
  if(!marked) { dt_bridge_mark_pool_thread(); marked = TRUE; }
  JsonParser *parser = json_parser_new();
  if(json_parser_load_from_data(parser, msg, -1, NULL))
  {
    JsonNode *root = json_parser_get_root(parser);
    if(root && JSON_NODE_HOLDS_OBJECT(root))
    {
      JsonObject *req = json_node_get_object(root);
      JsonNode *id = json_object_has_member(req, "id") ? json_object_get_member(req, "id") : NULL;
      _handle_tools_call(out, id, req);
    }
  }
  g_object_unref(parser);
  g_free(msg);
}

void mcp_jsonrpc_loop(FILE *in, FILE *out)
{
  _loop_out = out;
  mcp_input_t q = { .in = in };
  g_mutex_init(&q.lock);
  g_cond_init(&q.ready);
  g_queue_init(&q.messages);
  GThread *reader = g_thread_new("mcp-reader", _reader_thread, &q);
  pool_ctx_t pool_ctx = { out };
  const int ncpu = (int)g_get_num_processors();
  GThreadPool *pool = g_thread_pool_new(_thumbnail_worker, &pool_ctx, CLAMP(ncpu / 2, 2, 4), FALSE, NULL);

  gboolean done = FALSE;
  gchar *msg;
  guint64 seen = dt_bridge_db_version();
  while(!done && (msg = _next_message(&q, out, &seen)))
  {
    if(pool && _is_thumbnail(msg))
    {
      g_thread_pool_push(pool, msg, NULL);
      continue;
    }
    JsonParser *parser = json_parser_new();
    GError *e = NULL;
    if(!json_parser_load_from_data(parser, msg, -1, &e))
    {
      JsonNode *salvaged = _salvage_id(msg);
      _send_error(out, salvaged, ERR_PARSE, e ? e->message : "parse error");
      if(salvaged) json_node_unref(salvaged);
      if(e) g_error_free(e);
      g_object_unref(parser);
      g_free(msg);
      continue;
    }

    JsonNode *root = json_parser_get_root(parser);
    if(!root || !JSON_NODE_HOLDS_OBJECT(root))
    {
      _send_error(out, NULL, ERR_INVALID_REQUEST, "not a JSON-RPC object");
      g_object_unref(parser);
      g_free(msg);
      continue;
    }

    JsonObject *req = json_node_get_object(root);
    const char *method = json_object_has_member(req, "method")
                           ? json_object_get_string_member(req, "method") : NULL;
    JsonNode *id = json_object_has_member(req, "id")
                     ? json_object_get_member(req, "id") : NULL;

    if(!method)
    {
      if(id) _send_error(out, id, ERR_INVALID_REQUEST, "missing method");
    }
    else if(!strcmp(method, "initialize"))
    {
      // { params: { capabilities: { lighthouse: { changes: true } } } }
      JsonNode *pn = json_object_has_member(req, "params") ? json_object_get_member(req, "params") : NULL;
      JsonObject *po = pn && JSON_NODE_HOLDS_OBJECT(pn) ? json_node_get_object(pn) : NULL;
      JsonNode *cn = po && json_object_has_member(po, "capabilities") ? json_object_get_member(po, "capabilities") : NULL;
      JsonObject *co = cn && JSON_NODE_HOLDS_OBJECT(cn) ? json_node_get_object(cn) : NULL;
      JsonNode *ln = co && json_object_has_member(co, "lighthouse") ? json_object_get_member(co, "lighthouse") : NULL;
      JsonObject *lo = ln && JSON_NODE_HOLDS_OBJECT(ln) ? json_node_get_object(ln) : NULL;
      _notify = lo && json_object_has_member(lo, "changes") && json_object_get_boolean_member(lo, "changes");
      _progress = lo && json_object_has_member(lo, "progress") && json_object_get_boolean_member(lo, "progress");
      _send_result(out, id, _initialize_result());
    }
    else if(!strcmp(method, "tools/list"))
      _send_result(out, id, _tools_list_result());
    else if(!strcmp(method, "tools/call"))
    {
      const gint64 th0 = g_get_monotonic_time();
      const gboolean superseded = _preview_superseded(&q, msg);
      const gint64 th1 = g_get_monotonic_time();
      if(superseded)
        _send_result(out, id, _cancelled_result());
      else
      {
        dt_bridge_pipe_lock();
        _handle_tools_call(out, id, req);
        dt_bridge_pipe_unlock();
      }
      if(g_getenv("LIGHTHOUSE_TIMING_IPC") && strstr(msg, "\"preview\""))
      {
        const char *idat = strstr(msg, "\"id\":");
        FILE *f = g_fopen(g_getenv("LIGHTHOUSE_TIMING_IPC"), "a");
        if(f) { fprintf(f, "E sent %d %lld\n", idat ? atoi(idat + 5) : -1, (long long)g_get_real_time()); fclose(f); }
      }
      if(g_getenv("LIGHTHOUSE_TIMING") && strstr(msg, "\"preview\""))
      {
        FILE *f = g_fopen(g_getenv("LIGHTHOUSE_TIMING"), "a");
        if(f)
        {
          fprintf(f, "loop: preview %s, superseded check %.1f ms, handled+sent %.1f ms\n", superseded ? "cancelled" : "run",
                  (th1 - th0) / 1000.0, (g_get_monotonic_time() - th1) / 1000.0);
          fclose(f);
        }
      }
    }
    else if(!strcmp(method, "ping"))
      _send_result(out, id, _empty_object());
    else if(g_str_has_prefix(method, "notifications/"))
      { /* notifications get no response */ }
    else if(!strcmp(method, "shutdown"))
    {
      _send_result(out, id, _empty_object());
      done = TRUE;
    }
    else if(id)
      _send_error(out, id, ERR_METHOD_NOT_FOUND, "method not found");

    g_object_unref(parser);
    g_free(msg);
    const gint64 tv0 = g_get_monotonic_time();
    seen = dt_bridge_db_version();   // what this call wrote is not an outside change
    if(g_getenv("LIGHTHOUSE_TIMING"))
    {
      FILE *f = g_fopen(g_getenv("LIGHTHOUSE_TIMING"), "a");
      if(f) { fprintf(f, "loop: db_version %.1f ms\n", (g_get_monotonic_time() - tv0) / 1000.0); fclose(f); }
    }
  }

  // thumbnails already handed out are finished and answered before the engine goes
  if(pool) g_thread_pool_free(pool, FALSE, TRUE);

  // the reader may still be blocked on stdin after a shutdown request; the
  // process is about to exit, so it is left to die with it rather than joined
  if(q.eof) g_thread_join(reader);
  else g_thread_unref(reader);
}
