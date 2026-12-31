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

// The companion: a small web server in the engine, so a tablet's browser can be a remote control for the library
// (the sliders, back and forward; the photo itself is watched on the computer). It is the engine's own, so it is the same on Linux, macOS and Windows,
// and it works with whichever app has the engine open: what it changes is told to that app like any other change.
//
// It is off until a client asks for it, signs a browser in with a PIN, and only answers a short list of tools.
// The page is plain HTTP/1.1, one request per connection except for slider values, which keep theirs open.

#ifdef _WIN32
#define _CRT_RAND_S
#endif

#include "mcp_qr.h"
#include "mcp/mcp_remote.h"

#include <gio/gio.h>
#include <glib.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#include <io.h>
#endif

#include "mcp/mcp_jsonrpc.h"

#define MAX_HEADER 16384
#define MAX_BODY (4 * 1024 * 1024)
#define MAX_TOKENS 24
#define PIN_TRIES 5
#define PIN_LOCK_SECONDS 30
#define MAX_UNSIGNED_BODY 4096   // all that a browser that has not signed in needs to send: the PIN
#define REQUEST_SECONDS 20       // for a whole request to arrive, however slowly it is sent
#define KEEP_SECONDS 15          // a connection that carries slider values is kept this long while nothing moves

// the only tools a browser may run: looking, rating, editing. Nothing that reads or writes other places on the
// computer (import, export, backups, settings, file paths) is here
static const char *const _allowed[] = {
  "list_images", "list_film_rolls", "folder_status", "get_history", "get_metadata", "set_rating", "set_color_label", "list_styles",
  "apply_style", "keep_history", "reset_history", "auto_settings", "commit_edit", "list_tags", NULL
};

static GMutex _lock;
static GSocketService *_svc = NULL;
static int _port = 0;
static gchar *_pin = NULL;
static gchar *_webdir = NULL;
// the tokens of the browsers that are signed in
static GHashTable *_tokens = NULL;

// wrong PINs are counted per network address, so that a stranger cannot lock the owner out
typedef struct tries_t
{
  int fails;
  gint64 locked_until;
} tries_t;
static GHashTable *_tries = NULL;         // address -> tries_t

static gboolean _token_ok(const char *token);
static void _live_set_state(JsonNode *state);

// ---------------------------------------------------------------------------
// live slider values: what the app and the browser are doing right now, passed across without being saved
// ---------------------------------------------------------------------------

#define LIVE_WAIT_SECONDS 20     // a browser's question is held this long when nothing happens
#define LIVE_WAITERS 8           // so that waiting browsers never use up the server's workers

typedef struct live_value_t
{
  double value;
  guint64 serial;
} live_value_t;

static GMutex _live_lock;
static GCond _live_cond;
static guint64 _live_serial = 1;
static guint64 _live_open_serial = 0;      // when the app last opened a photo
static int _live_imgid = 0;                // the photo open in the app
static GHashTable *_live_values = NULL;    // slider key -> live_value_t, of that photo
// what the app's editor says about that photo, passed on as it is: what can be undone, and the mask being worked on
static JsonNode *_live_state = NULL;
static guint64 _live_state_serial = 0;
static int _live_waiting = 0;
static gboolean _live_quit = FALSE;
static int _serving = 0;                  // requests being answered, under _live_lock
// wrong PINs from all addresses together: an address of its own for each guess gets round the lock on one
#define PIN_FREE_WRONG 20
#define PIN_WINDOW_SECONDS 600
static GMutex _guess_lock;
static int _wrong = 0;
static gint64 _wrong_since = 0;

void mcp_remote_live_from_app(JsonObject *params)
{
  if(!params || !json_object_has_member(params, "imgid")) return;
  const int imgid = (int)json_object_get_int_member(params, "imgid");
  if(imgid <= 0) return;
  g_mutex_lock(&_live_lock);
  if(!_live_values) _live_values = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
  _live_serial++;
  if(imgid != _live_imgid) { _live_imgid = imgid; g_hash_table_remove_all(_live_values); _live_set_state(NULL); }
  if(json_object_has_member(params, "state")) _live_set_state(json_object_get_member(params, "state"));
  if(json_object_has_member(params, "open") && json_object_get_boolean_member(params, "open"))
  {
    _live_open_serial = _live_serial;
    g_hash_table_remove_all(_live_values);
  }
  JsonNode *vn = json_object_has_member(params, "values") ? json_object_get_member(params, "values") : NULL;
  if(vn && JSON_NODE_HOLDS_OBJECT(vn))
  {
    JsonObject *values = json_node_get_object(vn);
    GList *keys = json_object_get_members(values);
    for(GList *k = keys; k && g_hash_table_size(_live_values) < 512; k = k->next)
    {
      live_value_t *v = g_new0(live_value_t, 1);
      v->value = json_object_get_double_member(values, k->data);
      v->serial = _live_serial;
      g_hash_table_replace(_live_values, g_strdup(k->data), v);
    }
    g_list_free(keys);
  }
  g_cond_broadcast(&_live_cond);
  g_mutex_unlock(&_live_lock);
}

// call with _live_lock held
static void _live_set_state(JsonNode *state)
{
  if(_live_state) json_node_unref(_live_state);
  _live_state = state && JSON_NODE_HOLDS_OBJECT(state) ? json_node_copy(state) : NULL;
  _live_state_serial = _live_serial;
}

void mcp_remote_poke(void)
{
  g_mutex_lock(&_live_lock);
  _live_serial++;
  g_cond_broadcast(&_live_cond);
  g_mutex_unlock(&_live_lock);
}

void mcp_remote_set_webdir(const char *dir)
{
  g_mutex_lock(&_lock);
  g_free(_webdir);
  _webdir = g_strdup(dir);
  g_mutex_unlock(&_lock);
}

// ---------------------------------------------------------------------------
// random text for the PIN and the tokens
// ---------------------------------------------------------------------------

static void _random_bytes(guint8 *buf, size_t n)
{
#ifdef _WIN32
  for(size_t i = 0; i < n; i += sizeof(unsigned int))
  {
    unsigned int r = 0;
    rand_s(&r);
    memcpy(buf + i, &r, MIN(sizeof(r), n - i));
  }
#else
  FILE *f = fopen("/dev/urandom", "rb");
  size_t got = f ? fread(buf, 1, n, f) : 0;
  if(f) fclose(f);
  if(got != n)
    for(size_t i = got; i < n; i++) buf[i] = (guint8)g_random_int_range(0, 256);
#endif
}

static gchar *_new_token(void)
{
  guint8 b[16];
  _random_bytes(b, sizeof(b));
  GString *s = g_string_new(NULL);
  for(int i = 0; i < 16; i++) g_string_append_printf(s, "%02x", b[i]);
  return g_string_free(s, FALSE);
}

static gchar *_new_pin(void)
{
  guint8 b[4];
  _random_bytes(b, sizeof(b));
  const guint32 v = ((guint32)b[0] << 24 | b[1] << 16 | b[2] << 8 | b[3]) % 1000000u;
  return g_strdup_printf("%06u", v);
}

// ---------------------------------------------------------------------------
// where to find it: the addresses this computer has on its network
// ---------------------------------------------------------------------------

// the address the computer uses to reach the rest of the network: a UDP socket "connected" to a far address sends
// nothing, but the system picks the interface it would use. Works the same on every platform
static gchar *_lan_address(void)
{
  GError *e = NULL;
  GSocket *s = g_socket_new(G_SOCKET_FAMILY_IPV4, G_SOCKET_TYPE_DATAGRAM, G_SOCKET_PROTOCOL_DEFAULT, &e);
  if(!s) { g_clear_error(&e); return NULL; }
  gchar *out = NULL;
  GInetAddress *far = g_inet_address_new_from_string("192.0.2.1");
  GSocketAddress *to = g_inet_socket_address_new(far, 9);
  if(g_socket_connect(s, to, NULL, NULL))
  {
    GSocketAddress *me = g_socket_get_local_address(s, NULL);
    if(me && G_IS_INET_SOCKET_ADDRESS(me))
      out = g_inet_address_to_string(g_inet_socket_address_get_address(G_INET_SOCKET_ADDRESS(me)));
    if(me) g_object_unref(me);
  }
  g_object_unref(to);
  g_object_unref(far);
  g_object_unref(s);
  if(out && (!g_strcmp0(out, "0.0.0.0") || g_str_has_prefix(out, "127."))) g_clear_pointer(&out, g_free);
  return out;
}

JsonObject *mcp_remote_status(void)
{
  JsonObject *o = json_object_new();
  g_mutex_lock(&_lock);
  const gboolean on = _svc != NULL;
  json_object_set_boolean_member(o, "running", on);
  if(on)
  {
    json_object_set_int_member(o, "port", _port);
    json_object_set_string_member(o, "pin", _pin ? _pin : "");
    json_object_set_int_member(o, "clients", _tokens ? g_hash_table_size(_tokens) : 0);
    JsonArray *urls = json_array_new();
    gchar *ip = _lan_address();
    if(ip)
    {
      gchar *u = g_strdup_printf("http://%s:%d/", ip, _port);
      json_array_add_string_element(urls, u);
      g_free(u);
    }
    const char *host = g_get_host_name();
    if(host && *host && !strchr(host, ' ') && g_strcmp0(host, "localhost"))
    {
      gchar *u = g_strdup_printf("http://%s:%d/", host, _port);
      json_array_add_string_element(urls, u);
      g_free(u);
    }
    json_object_set_array_member(o, "urls", urls);
    if(ip)
    {
      // what the QR code holds: the address with the PIN after '#', which the browser keeps to itself, so that
      // scanning signs the tablet in
      gchar *link = g_strdup_printf("http://%s:%d/#pin=%s", ip, _port, _pin ? _pin : "");
      json_object_set_string_member(o, "link", link);
      JsonArray *rows = mcp_qr_rows(link);
      if(rows) json_object_set_array_member(o, "qr", rows);
      g_free(link);
    }
    g_free(ip);
  }
  g_mutex_unlock(&_lock);
  return o;
}

// ---------------------------------------------------------------------------
// HTTP
// ---------------------------------------------------------------------------

// set by the handler of a request whose answer should leave the connection open
static __thread gboolean _keep_alive = FALSE;

typedef struct request_t
{
  gchar *method;
  gchar *path;        // without the query
  gchar *query;       // after the "?", or NULL
  gchar *token;       // X-Token header
  gchar *body;
  gsize body_len;
} request_t;

static void _request_clear(request_t *r)
{
  g_free(r->method);
  g_free(r->path);
  g_free(r->query);
  g_free(r->token);
  g_free(r->body);
}

static gboolean _send(GOutputStream *out, int status, const char *type, const guint8 *data, gsize len,
                      const char *extra)
{
  const char *text = status == 200 ? "OK" : status == 204 ? "No Content" : status == 400 ? "Bad Request"
                     : status == 401 ? "Unauthorized" : status == 403 ? "Forbidden" : status == 404 ? "Not Found"
                     : status == 429 ? "Too Many Requests" : "Error";
  gchar *head = g_strdup_printf("HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %" G_GSIZE_FORMAT "\r\n"
                                "Cache-Control: no-store\r\nConnection: %s\r\n"
                                "X-Content-Type-Options: nosniff\r\n%s\r\n",
                                status, text, type, len, _keep_alive ? "keep-alive" : "close", extra ? extra : "");
  // in one write: on a connection that stays open, a second small one would wait for the first to be acknowledged
  GByteArray *all = g_byte_array_new();
  g_byte_array_append(all, (const guint8 *)head, strlen(head));
  if(len) g_byte_array_append(all, data, len);
  const gboolean ok = g_output_stream_write_all(out, all->data, all->len, NULL, NULL, NULL);
  g_byte_array_free(all, TRUE);
  g_free(head);
  return ok;
}

static void _send_text(GOutputStream *out, int status, const char *msg)
{
  _send(out, status, "text/plain; charset=utf-8", (const guint8 *)msg, strlen(msg), NULL);
}

static void _send_json(GOutputStream *out, int status, JsonNode *node)
{
  JsonGenerator *gen = json_generator_new();
  json_generator_set_root(gen, node);
  gsize len = 0;
  gchar *s = json_generator_to_data(gen, &len);
  _send(out, status, "application/json; charset=utf-8", (const guint8 *)s, len, NULL);
  g_free(s);
  g_object_unref(gen);
}

// the value of ?name= in a query string, or NULL
static gchar *_query_value(const char *query, const char *name)
{
  if(!query) return NULL;
  gchar **pairs = g_strsplit(query, "&", -1);
  gchar *out = NULL;
  const size_t n = strlen(name);
  for(int i = 0; pairs[i] && !out; i++)
    if(!strncmp(pairs[i], name, n) && pairs[i][n] == '=') out = g_uri_unescape_string(pairs[i] + n + 1, NULL);
  g_strfreev(pairs);
  return out;
}

static gboolean _read_request(GInputStream *in, request_t *r, gboolean *heard)
{
  GByteArray *buf = g_byte_array_new();
  guint8 chunk[2048];
  gssize head_end = -1;
  const gint64 deadline = g_get_monotonic_time() + (gint64)REQUEST_SECONDS * G_USEC_PER_SEC;
  while(head_end < 0)
  {
    if(g_get_monotonic_time() > deadline) { g_byte_array_free(buf, TRUE); return FALSE; }
    const gssize n = g_input_stream_read(in, chunk, sizeof(chunk), NULL, NULL);
    if(n <= 0) { g_byte_array_free(buf, TRUE); return FALSE; }
    *heard = TRUE;
    g_byte_array_append(buf, chunk, n);
    if(buf->len > MAX_HEADER + MAX_BODY) { g_byte_array_free(buf, TRUE); return FALSE; }
    for(guint i = 3; i < buf->len && head_end < 0; i++)
      if(buf->data[i] == '\n' && buf->data[i - 1] == '\r' && buf->data[i - 2] == '\n' && buf->data[i - 3] == '\r')
        head_end = i + 1;
    if(head_end < 0 && buf->len > MAX_HEADER) { g_byte_array_free(buf, TRUE); return FALSE; }
  }
  gchar *head = g_strndup((const gchar *)buf->data, head_end);
  gchar **lines = g_strsplit(head, "\r\n", -1);
  gboolean ok = FALSE;
  gsize want = 0;
  if(lines[0])
  {
    gchar **parts = g_strsplit(lines[0], " ", 3);
    if(parts[0] && parts[1])
    {
      r->method = g_strdup(parts[0]);
      const char *q = strchr(parts[1], '?');
      r->path = q ? g_strndup(parts[1], q - parts[1]) : g_strdup(parts[1]);
      r->query = q ? g_strdup(q + 1) : NULL;
      ok = TRUE;
    }
    g_strfreev(parts);
  }
  for(int i = 1; ok && lines[i] && *lines[i]; i++)
  {
    if(!g_ascii_strncasecmp(lines[i], "content-length:", 15)) want = (gsize)g_ascii_strtoull(lines[i] + 15, NULL, 10);
    else if(!g_ascii_strncasecmp(lines[i], "x-token:", 8)) r->token = g_strstrip(g_strdup(lines[i] + 8));
  }
  g_strfreev(lines);
  g_free(head);
  gsize limit = MAX_UNSIGNED_BODY;
  if(ok && want > limit)
  {
    gchar *qt = _query_value(r->query, "t");
    if(_token_ok(r->token) || _token_ok(qt)) limit = MAX_BODY;
    g_free(qt);
  }
  if(!ok || want > limit) { g_byte_array_free(buf, TRUE); return FALSE; }
  GByteArray *body = g_byte_array_new();
  if((gsize)head_end < buf->len) g_byte_array_append(body, buf->data + head_end, buf->len - head_end);
  while(body->len < want)
  {
    if(g_get_monotonic_time() > deadline) { g_byte_array_free(buf, TRUE); g_byte_array_free(body, TRUE); return FALSE; }
    const gssize n = g_input_stream_read(in, chunk, sizeof(chunk), NULL, NULL);
    if(n <= 0) { g_byte_array_free(buf, TRUE); g_byte_array_free(body, TRUE); return FALSE; }
    g_byte_array_append(body, chunk, n);
  }
  r->body_len = want;
  r->body = g_malloc(want + 1);
  memcpy(r->body, body->data, want);
  r->body[want] = '\0';
  g_byte_array_free(buf, TRUE);
  g_byte_array_free(body, TRUE);
  return TRUE;
}

static gboolean _token_ok(const char *token)
{
  if(!token || !*token) return FALSE;
  g_mutex_lock(&_lock);
  const gboolean ok = _tokens && g_hash_table_contains(_tokens, token);
  g_mutex_unlock(&_lock);
  return ok;
}

// ---------------------------------------------------------------------------
// files of the page
// ---------------------------------------------------------------------------

static const char *_type_for(const char *name)
{
  if(g_str_has_suffix(name, ".html")) return "text/html; charset=utf-8";
  if(g_str_has_suffix(name, ".js")) return "application/javascript; charset=utf-8";
  if(g_str_has_suffix(name, ".css")) return "text/css; charset=utf-8";
  if(g_str_has_suffix(name, ".png")) return "image/png";
  if(g_str_has_suffix(name, ".svg")) return "image/svg+xml";
  if(g_str_has_suffix(name, ".json")) return "application/json";
  if(g_str_has_suffix(name, ".webmanifest")) return "application/manifest+json";
  return "application/octet-stream";
}

static void _serve_file(GOutputStream *out, const char *rel)
{
  // a file name of letters, digits, dot, dash and underscore: no folder, no ".."
  if(!*rel) rel = "index.html";
  for(const char *c = rel; *c; c++)
    if(!g_ascii_isalnum(*c) && *c != '.' && *c != '-' && *c != '_') { _send_text(out, 404, "not found"); return; }
  if(rel[0] == '.') { _send_text(out, 404, "not found"); return; }
  g_mutex_lock(&_lock);
  gchar *path = _webdir ? g_build_filename(_webdir, rel, NULL) : NULL;
  g_mutex_unlock(&_lock);
  gchar *data = NULL;
  gsize len = 0;
  if(path && g_file_get_contents(path, &data, &len, NULL))
    _send(out, 200, _type_for(rel), (const guint8 *)data, len, NULL);
  else
    _send_text(out, 404, "not found");
  g_free(data);
  g_free(path);
}

// ---------------------------------------------------------------------------
// the API
// ---------------------------------------------------------------------------

static gboolean _tool_allowed(const char *name)
{
  for(int i = 0; _allowed[i]; i++)
    if(!g_strcmp0(name, _allowed[i])) return TRUE;
  return FALSE;
}

static JsonObject *_parse_body(const request_t *r)
{
  if(!r->body || !*r->body) return json_object_new();
  JsonParser *p = json_parser_new();
  JsonObject *o = NULL;
  if(json_parser_load_from_data(p, r->body, -1, NULL))
  {
    JsonNode *root = json_parser_get_root(p);
    if(root && JSON_NODE_HOLDS_OBJECT(root)) o = json_object_ref(json_node_get_object(root));
  }
  g_object_unref(p);
  return o;
}

// the text of a tool result's first text block, or NULL
static const char *_result_text(JsonObject *res)
{
  if(!res || !json_object_has_member(res, "content")) return NULL;
  JsonArray *c = json_object_get_array_member(res, "content");
  for(guint i = 0; c && i < json_array_get_length(c); i++)
  {
    JsonObject *b = json_array_get_object_element(c, i);
    if(b && !g_strcmp0(json_object_get_string_member(b, "type"), "text"))
      return json_object_get_string_member(b, "text");
  }
  return NULL;
}

// the first image block's bytes and type
static guchar *_result_image(JsonObject *res, gsize *len, const char **mime)
{
  if(!res || !json_object_has_member(res, "content")) return NULL;
  JsonArray *c = json_object_get_array_member(res, "content");
  for(guint i = 0; c && i < json_array_get_length(c); i++)
  {
    JsonObject *b = json_array_get_object_element(c, i);
    if(b && !g_strcmp0(json_object_get_string_member(b, "type"), "image"))
    {
      *mime = json_object_get_string_member(b, "mimeType");
      return g_base64_decode(json_object_get_string_member(b, "data"), len);
    }
  }
  return NULL;
}

static gboolean _is_error(JsonObject *res)
{
  return res && json_object_has_member(res, "isError") && json_object_get_boolean_member(res, "isError");
}

static void _api_call(GOutputStream *out, const request_t *r)
{
  JsonObject *body = _parse_body(r);
  const char *name = body && json_object_has_member(body, "name") ? json_object_get_string_member(body, "name") : NULL;
  if(!name || !_tool_allowed(name))
  {
    _send_text(out, 403, "that tool is not available here");
    if(body) json_object_unref(body);
    return;
  }
  JsonObject *args = NULL;
  if(json_object_has_member(body, "arguments"))
  {
    JsonNode *an = json_object_get_member(body, "arguments");
    if(JSON_NODE_HOLDS_OBJECT(an)) args = json_node_get_object(an);
  }
  gboolean found = FALSE;
  JsonNode *res = mcp_jsonrpc_run_tool(name, args, &found);
  if(!found || !res || !JSON_NODE_HOLDS_OBJECT(res))
  {
    _send_text(out, 404, "unknown tool");
  }
  else
  {
    JsonObject *ro = json_node_get_object(res);
    JsonObject *answer = json_object_new();
    json_object_set_boolean_member(answer, "isError", _is_error(ro));
    const char *text = _result_text(ro);
    JsonParser *p = json_parser_new();
    if(text && json_parser_load_from_data(p, text, -1, NULL) && json_parser_get_root(p))
      json_object_set_member(answer, "data", json_node_copy(json_parser_get_root(p)));
    else
      json_object_set_string_member(answer, "data", text ? text : "");
    g_object_unref(p);
    JsonNode *an = json_node_new(JSON_NODE_OBJECT);
    json_node_take_object(an, answer);
    _send_json(out, 200, an);
    json_node_unref(an);
  }
  if(res) json_node_unref(res);
  json_object_unref(body);
}

static void _api_picture(GOutputStream *out, const char *tool, JsonObject *args)
{
  gboolean found = FALSE;
  JsonNode *res = mcp_jsonrpc_run_tool(tool, args, &found);
  if(!res || !JSON_NODE_HOLDS_OBJECT(res)) { _send_text(out, 404, "unknown tool"); if(res) json_node_unref(res); return; }
  JsonObject *ro = json_node_get_object(res);
  if(json_object_has_member(ro, "cancelled") && json_object_get_boolean_member(ro, "cancelled"))
    _send(out, 204, "text/plain", NULL, 0, "X-Cancelled: 1\r\n");
  else
  {
    gsize len = 0;
    const char *mime = NULL;
    guchar *img = _is_error(ro) ? NULL : _result_image(ro, &len, &mime);
    if(img)
    {
      _send(out, 200, mime ? mime : "image/jpeg", img, len, "Cache-Control: private, max-age=3600\r\n");
      g_free(img);
    }
    else
    {
      const char *t = _result_text(ro);
      _send_text(out, 400, t && *t ? t : "no picture");
    }
  }
  json_node_unref(res);
}

static void _api_thumb(GOutputStream *out, const request_t *r)
{
  gchar *id = _query_value(r->query, "id");
  gchar *size = _query_value(r->query, "size");
  JsonObject *args = json_object_new();
  json_object_set_int_member(args, "imgid", id ? g_ascii_strtoll(id, NULL, 10) : 0);
  json_object_set_int_member(args, "size", size ? g_ascii_strtoll(size, NULL, 10) : 256);
  _api_picture(out, "thumbnail", args);
  json_object_unref(args);
  g_free(id);
  g_free(size);
}

// past a few wrong PINs, wrong answers are given one a second, whoever asks. the right PIN never waits for its own
// sake, so nobody can be locked out this way
static void _slow_wrong_answers(void)
{
  g_mutex_lock(&_guess_lock);
  const gint64 now = g_get_monotonic_time();
  if(now - _wrong_since > (gint64)PIN_WINDOW_SECONDS * G_USEC_PER_SEC)
  {
    _wrong = 0;
    _wrong_since = now;
  }
  g_mutex_lock(&_live_lock);
  const gboolean quit = _live_quit;
  g_mutex_unlock(&_live_lock);
  if(++_wrong > PIN_FREE_WRONG && !quit) g_usleep(G_USEC_PER_SEC);
  g_mutex_unlock(&_guess_lock);
}

static void _api_login(GOutputStream *out, const request_t *r, const char *from)
{
  JsonObject *body = _parse_body(r);
  const char *pin = body && json_object_has_member(body, "pin") ? json_object_get_string_member(body, "pin") : "";
  g_mutex_lock(&_lock);
  const gint64 now = g_get_monotonic_time();
  if(!_tries) _tries = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
  tries_t *t = g_hash_table_lookup(_tries, from);
  if(!t)
  {
    // only what has run out goes: emptying the table would lift the locks in it. full of live locks, a new address
    // goes uncounted, and the slowing of all wrong answers holds it back instead
    if(g_hash_table_size(_tries) >= 1024)
    {
      GHashTableIter it;
      gpointer value;
      g_hash_table_iter_init(&it, _tries);
      while(g_hash_table_iter_next(&it, NULL, &value))
        if(((tries_t *)value)->locked_until <= now) g_hash_table_iter_remove(&it);
    }
    t = g_new0(tries_t, 1);
    g_hash_table_insert(_tries, g_strdup(from), t);
  }
  if(now < t->locked_until)
  {
    g_mutex_unlock(&_lock);
    _send_text(out, 429, "too many wrong PINs; wait a little");
  }
  else if(_pin && pin && !g_strcmp0(pin, _pin))
  {
    t->fails = 0;
    if(!_tokens) _tokens = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    if(g_hash_table_size(_tokens) >= MAX_TOKENS) g_hash_table_remove_all(_tokens);   // the oldest devices sign in again
    gchar *token = _new_token();
    g_hash_table_add(_tokens, g_strdup(token));
    g_mutex_unlock(&_lock);
    JsonObject *o = json_object_new();
    json_object_set_string_member(o, "token", token);
    JsonNode *n = json_node_new(JSON_NODE_OBJECT);
    json_node_take_object(n, o);
    _send_json(out, 200, n);
    json_node_unref(n);
    g_free(token);
  }
  else
  {
    if(++t->fails >= PIN_TRIES) { t->fails = 0; t->locked_until = now + (gint64)PIN_LOCK_SECONDS * G_USEC_PER_SEC; }
    g_mutex_unlock(&_lock);
    _slow_wrong_answers();
    _send_text(out, 401, "wrong PIN");
  }
  if(body) json_object_unref(body);
}

static void _api_status(GOutputStream *out)
{
  JsonObject *o = json_object_new();
  json_object_set_int_member(o, "db_version", (gint64)mcp_jsonrpc_db_version());
  json_object_set_string_member(o, "app", "Lighthouse");
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, o);
  _send_json(out, 200, n);
  json_node_unref(n);
}

// GET /api/live?since=N&db=V: answered as soon as there is something newer than what the browser has
static void _api_live(GOutputStream *out, const request_t *r)
{
  gchar *qs = _query_value(r->query, "since");
  gchar *qd = _query_value(r->query, "db");
  guint64 since = qs ? g_ascii_strtoull(qs, NULL, 10) : 0;
  const gint64 have_db = qd ? g_ascii_strtoll(qd, NULL, 10) : -1;
  g_free(qs);
  g_free(qd);
  const gint64 until = g_get_monotonic_time() + LIVE_WAIT_SECONDS * G_USEC_PER_SEC;
  gint64 db = (gint64)mcp_jsonrpc_db_version();

  g_mutex_lock(&_live_lock);
  if(since > _live_serial) since = 0;          // the engine was restarted since this browser last asked
  const gboolean may_wait = since > 0 && _live_waiting < LIVE_WAITERS;
  if(may_wait)
  {
    _live_waiting++;
    while(!_live_quit && _live_serial <= since && db == have_db && g_get_monotonic_time() < until)
    {
      // a second at a time: another program's changes to the library are not announced here
      if(!g_cond_wait_until(&_live_cond, &_live_lock, g_get_monotonic_time() + G_USEC_PER_SEC))
      {
        g_mutex_unlock(&_live_lock);
        db = (gint64)mcp_jsonrpc_db_version();
        g_mutex_lock(&_live_lock);
      }
    }
    _live_waiting--;
  }
  JsonObject *o = json_object_new(), *values = json_object_new();
  json_object_set_int_member(o, "serial", (gint64)_live_serial);
  json_object_set_int_member(o, "imgid", _live_imgid);
  json_object_set_boolean_member(o, "open", since > 0 && _live_open_serial > since);
  json_object_set_boolean_member(o, "busy", !may_wait && since > 0);   // ask again a little later
  if(since > 0 && _live_values)
  {
    GHashTableIter it;
    gpointer key, value;
    g_hash_table_iter_init(&it, _live_values);
    while(g_hash_table_iter_next(&it, &key, &value))
    {
      const live_value_t *v = value;
      if(v->serial > since) json_object_set_double_member(values, key, v->value);
    }
  }
  if(since == 0 || _live_state_serial > since)
    json_object_set_member(o, "state", _live_state ? json_node_copy(_live_state) : json_node_new(JSON_NODE_NULL));
  g_mutex_unlock(&_live_lock);
  json_object_set_object_member(o, "values", values);
  json_object_set_int_member(o, "db_version", (gint64)mcp_jsonrpc_db_version());
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, o);
  _send_json(out, 200, n);
  json_node_unref(n);
}

// POST /api/live { imgid, values, open, before, undo, kept, mask }: hand what the browser is doing to the app at once
static void _api_live_push(GOutputStream *out, const request_t *r)
{
  JsonObject *body = _parse_body(r);
  if(!body || !json_object_has_member(body, "imgid")) _send_text(out, 400, "no photo");
  else
  {
    JsonObject *params = json_object_new();
    const char *keep[] = { "imgid", "values", "open", "before", "undo", "kept", "mask", NULL };
    for(int i = 0; keep[i]; i++)
      if(json_object_has_member(body, keep[i])) json_object_set_member(params, keep[i], json_node_copy(json_object_get_member(body, keep[i])));
    // the photo picked there is the one to come back to, say after a reload of the page. Not an "open" of the
    // app's own, which would send the tablet that just stepped on back to the one before
    if(json_object_has_member(body, "open"))
    {
      const int imgid = (int)json_object_get_int_member(body, "imgid");
      g_mutex_lock(&_live_lock);
      if(imgid > 0 && imgid != _live_imgid)
      {
        _live_imgid = imgid;
        if(_live_values) g_hash_table_remove_all(_live_values);
        _live_set_state(NULL);
      }
      g_mutex_unlock(&_live_lock);
    }
    mcp_jsonrpc_notify_live(params);      // takes the object
    _send_text(out, 200, "ok");
  }
  if(body) json_object_unref(body);
}

// answer one request; TRUE when the connection is to carry another
static gboolean _serve(GSocketConnection *conn, const gboolean again)
{
  GInputStream *in = g_io_stream_get_input_stream(G_IO_STREAM(conn));
  GOutputStream *out = g_io_stream_get_output_stream(G_IO_STREAM(conn));
  request_t r = { 0 };
  gboolean heard = FALSE;
  _keep_alive = FALSE;
  if(!_read_request(in, &r, &heard))
  {
    if(heard || !again) _send_text(out, 400, "bad request");
    _request_clear(&r);
    return FALSE;
  }

  // none is taken up once the server is stopping, and those in hand are waited for before the engine is torn down
  g_mutex_lock(&_live_lock);
  const gboolean stopping = _live_quit;
  if(!stopping) _serving++;
  g_mutex_unlock(&_live_lock);
  if(stopping)
  {
    _request_clear(&r);
    return FALSE;
  }

  const gboolean get = !g_strcmp0(r.method, "GET"), post = !g_strcmp0(r.method, "POST");
  if(get && !g_strcmp0(r.path, "/")) _serve_file(out, "index.html");
  // at the root, so that the service worker's scope is the whole page
  else if(get && !g_strcmp0(r.path, "/sw.js")) _serve_file(out, "sw.js");
  else if(get && g_str_has_prefix(r.path, "/web/")) _serve_file(out, r.path + 5);
  else if(post && !g_strcmp0(r.path, "/api/login"))
  {
    GSocketAddress *peer = g_socket_connection_get_remote_address(conn, NULL);
    gchar *from = peer && G_IS_INET_SOCKET_ADDRESS(peer)
                    ? g_inet_address_to_string(g_inet_socket_address_get_address(G_INET_SOCKET_ADDRESS(peer)))
                    : g_strdup("?");
    _api_login(out, &r, from);
    g_free(from);
    if(peer) g_object_unref(peer);
  }
  else if(g_str_has_prefix(r.path, "/api/"))
  {
    gchar *qt = _query_value(r.query, "t");
    const char *token = _token_ok(r.token) ? r.token : _token_ok(qt) ? qt : NULL;
    if(!token) _send_text(out, 401, "sign in");
    else if(get && !g_strcmp0(r.path, "/api/status")) _api_status(out);
    else if(get && !g_strcmp0(r.path, "/api/thumb")) _api_thumb(out, &r);
    else if(get && !g_strcmp0(r.path, "/api/live")) _api_live(out, &r);
    else if(post && !g_strcmp0(r.path, "/api/live"))
    {
      // a slider is moving: keeping the connection saves a round trip for every value that follows
      _keep_alive = TRUE;
      _api_live_push(out, &r);
    }
    else if(post && !g_strcmp0(r.path, "/api/call")) _api_call(out, &r);
    else _send_text(out, 404, "not found");
    g_free(qt);
  }
  else _send_text(out, 404, "not found");
  _request_clear(&r);
  g_mutex_lock(&_live_lock);
  _serving--;
  g_cond_broadcast(&_live_cond);
  g_mutex_unlock(&_live_lock);
  return _keep_alive;
}

static gboolean _handle(GThreadedSocketService *svc, GSocketConnection *conn, GObject *src, gpointer data)
{
  (void)svc; (void)src; (void)data;
  GSocket *sock = g_socket_connection_get_socket(conn);
  g_socket_set_timeout(sock, 10);   // a connection that goes quiet is let go
  for(gboolean again = FALSE; _serve(conn, again); again = TRUE)
  {
    g_socket_set_timeout(sock, KEEP_SECONDS);
    g_mutex_lock(&_live_lock);
    const gboolean quit = _live_quit;
    g_mutex_unlock(&_live_lock);
    if(quit) break;
  }
  return TRUE;
}

// ---------------------------------------------------------------------------
// start and stop
// ---------------------------------------------------------------------------

// GIO hands out new connections from a main loop, which the engine does not have: the server gets a thread of its own
// with one. The threaded service then runs each connection on a worker
typedef struct start_t
{
  int port;
  gboolean ok;
  gchar *err;
  GMutex lock;
  GCond done;
  gboolean finished;
} start_t;

static GThread *_thread = NULL;
static GMainLoop *_loop = NULL;

static gpointer _server_thread(gpointer data)
{
  start_t *st = data;
  GMainContext *ctx = g_main_context_new();
  g_main_context_push_thread_default(ctx);
  GSocketService *svc = g_threaded_socket_service_new(32);
  GError *e = NULL;
  int got = st->port;
  gboolean ok = got > 0 && g_socket_listener_add_inet_port(G_SOCKET_LISTENER(svc), got, NULL, &e);
  // taken by another program or a second window: the QR code and the address shown carry whichever port it is
  if(!ok)
  {
    g_clear_error(&e);
    got = g_socket_listener_add_any_inet_port(G_SOCKET_LISTENER(svc), NULL, &e);
    ok = got > 0;
  }
  GMainLoop *loop = NULL;
  if(ok)
  {
    g_signal_connect(svc, "run", G_CALLBACK(_handle), NULL);
    g_socket_service_start(svc);
    loop = g_main_loop_new(ctx, FALSE);
  }
  g_mutex_lock(&_lock);
  _loop = loop;
  _svc = ok ? svc : NULL;
  _port = ok ? got : 0;
  g_mutex_unlock(&_lock);
  g_mutex_lock(&st->lock);
  st->ok = ok;
  st->err = ok ? NULL : g_strdup_printf("cannot listen%s%s", e ? ": " : "", e ? e->message : "");
  st->finished = TRUE;
  g_cond_signal(&st->done);
  g_mutex_unlock(&st->lock);
  g_clear_error(&e);
  if(ok)
  {
    g_main_loop_run(loop);
    g_socket_service_stop(svc);
    g_socket_listener_close(G_SOCKET_LISTENER(svc));
    // the canceled accept still has to be delivered: until then it holds the service and this context, files and all
    while(g_main_context_iteration(ctx, FALSE)) {}
    g_main_loop_unref(loop);
  }
  g_object_unref(svc);
  g_main_context_pop_thread_default(ctx);
  g_main_context_unref(ctx);
  return NULL;
}

static gboolean _quit_loop(gpointer loop)
{
  g_main_loop_quit(loop);
  return G_SOURCE_REMOVE;
}

JsonObject *mcp_remote_start(int port, const char *pin, char **err)
{
  g_mutex_lock(&_lock);
  const gboolean already = _thread != NULL;
  g_mutex_unlock(&_lock);
  if(already) return mcp_remote_status();

  start_t st = { .port = port };
  g_mutex_init(&st.lock);
  g_cond_init(&st.done);
  g_mutex_lock(&_lock);
  g_free(_pin);
  _pin = pin && strlen(pin) >= 4 && strlen(pin) <= 12 ? g_strdup(pin) : _new_pin();
  if(_tries) g_hash_table_remove_all(_tries);
  if(_tokens) g_hash_table_remove_all(_tokens);
  g_mutex_unlock(&_lock);
  g_mutex_lock(&_live_lock);
  _live_quit = FALSE;
  g_mutex_unlock(&_live_lock);
  GThread *t = g_thread_new("remote-server", _server_thread, &st);
  g_mutex_lock(&st.lock);
  while(!st.finished) g_cond_wait(&st.done, &st.lock);
  g_mutex_unlock(&st.lock);
  const gboolean ok = st.ok;
  if(!ok)
  {
    g_thread_join(t);
    if(err) *err = st.err; else g_free(st.err);
    return NULL;
  }
  g_mutex_lock(&_lock);
  _thread = t;
  g_mutex_unlock(&_lock);
  return mcp_remote_status();
}

void mcp_remote_drain(void)
{
  g_mutex_lock(&_live_lock);
  while(_serving) g_cond_wait(&_live_cond, &_live_lock);
  g_mutex_unlock(&_live_lock);
}

void mcp_remote_stop(void)
{
  g_mutex_lock(&_lock);
  GThread *t = _thread;
  GMainLoop *loop = _loop;
  _thread = NULL;
  g_mutex_unlock(&_lock);
  g_mutex_lock(&_live_lock);
  _live_quit = TRUE;                      // browsers being held are answered now
  g_cond_broadcast(&_live_cond);
  g_mutex_unlock(&_live_lock);
  if(t)
  {
    if(loop)
    {
      // from inside the loop: a quit that arrives before the thread has begun to run the loop is lost, and the join
      // below would then wait forever
      GSource *quit = g_idle_source_new();
      g_source_set_callback(quit, _quit_loop, loop, NULL);
      g_source_attach(quit, g_main_loop_get_context(loop));
      g_source_unref(quit);
    }
    g_thread_join(t);
  }
  g_mutex_lock(&_lock);
  _svc = NULL;
  _loop = NULL;
  if(_tokens) g_hash_table_remove_all(_tokens);
  g_mutex_unlock(&_lock);
}
