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

#include "mcp/mcp_tools.h"
#include "mcp/mcp_remote.h"
#include "mcp/dt_bridge.h"
#include "mcp/mcp_proof.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

// ---------------------------------------------------------------------------
// result builders
// ---------------------------------------------------------------------------

// { "content": [ { "type":"text", "text": <text> } ], "isError": <is_error> }
static JsonNode *_text_result(const char *text, gboolean is_error)
{
  JsonObject *block = json_object_new();
  json_object_set_string_member(block, "type", "text");
  json_object_set_string_member(block, "text", text ? text : "");

  JsonArray *content = json_array_new();
  json_array_add_object_element(content, block);

  JsonObject *res = json_object_new();
  json_object_set_array_member(res, "content", content);
  json_object_set_boolean_member(res, "isError", is_error);

  JsonNode *node = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(node, res);
  return node;
}

static const char *_arg_string(JsonObject *args, const char *key)
{
  if(!args || !json_object_has_member(args, key)) return NULL;
  JsonNode *n = json_object_get_member(args, key);
  if(json_node_get_value_type(n) != G_TYPE_STRING) return NULL;
  return json_node_get_string(n);
}

static int _arg_int(JsonObject *args, const char *key, int fallback)
{
  if(!args || !json_object_has_member(args, key)) return fallback;
  return (int)json_object_get_int_member(args, key);
}

static JsonArray *_arg_array(JsonObject *args, const char *key)
{
  if(!args || !json_object_has_member(args, key)) return NULL;
  JsonNode *n = json_object_get_member(args, key);
  return JSON_NODE_HOLDS_ARRAY(n) ? json_node_get_array(n) : NULL;
}

static gboolean _arg_bool(JsonObject *args, const char *key, gboolean fallback)
{
  if(!args || !json_object_has_member(args, key)) return fallback;
  return json_object_get_boolean_member(args, key);
}

// image result: { content:[{ type:image, mimeType:image/png, data:<base64> }] }
static JsonNode *_image_result(const uint8_t *png, size_t len, const char *mime)
{
  gchar *b64 = g_base64_encode(png, len);
  JsonObject *block = json_object_new();
  json_object_set_string_member(block, "type", "image");
  json_object_set_string_member(block, "mimeType", mime);
  json_object_set_string_member(block, "data", b64);
  g_free(b64);

  JsonArray *content = json_array_new();
  json_array_add_object_element(content, block);

  JsonObject *res = json_object_new();
  json_object_set_array_member(res, "content", content);
  json_object_set_boolean_member(res, "isError", FALSE);

  JsonNode *node = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(node, res);
  return node;
}

// input:{path|imgid}, shared by everything that names one image
static void _parse_image_input(JsonObject *args, const char **path, int *imgid)
{
  *path = NULL; *imgid = 0;
  if(!args || !json_object_has_member(args, "input")) return;
  JsonNode *in = json_object_get_member(args, "input");
  if(!JSON_NODE_HOLDS_OBJECT(in)) return;
  JsonObject *io = json_node_get_object(in);
  if(json_object_has_member(io, "path"))
    *path = json_object_get_string_member(io, "path");
  if(json_object_has_member(io, "imgid"))
    *imgid = (int)json_object_get_int_member(io, "imgid");
}

// shared parsing of the render/image_stats input arguments
static gboolean _parse_render_inputs(JsonObject *args, const char **path,
                                     int *imgid, int *w, int *h, int *he,
                                     gboolean *dtm, JsonArray **stack)
{
  *stack = NULL;
  _parse_image_input(args, path, imgid);
  if(!args) return FALSE;
  *w = _arg_int(args, "width", 0);
  *h = _arg_int(args, "height", 0);
  *he = _arg_int(args, "history_end", -1);
  *dtm = _arg_bool(args, "disable_tone_mappers", FALSE);
  if(json_object_has_member(args, "stack"))
  {
    JsonNode *s = json_object_get_member(args, "stack");
    if(JSON_NODE_HOLDS_ARRAY(s)) *stack = json_node_get_array(s);
  }
  return (*path != NULL) || (*imgid > 0);
}

// ---------------------------------------------------------------------------
// tool handlers
// ---------------------------------------------------------------------------

static JsonNode *_tool_list_modules(JsonObject *args)
{
  (void)args;
  char *json = dt_bridge_list_modules_json();
  JsonNode *r = _text_result(json, FALSE);
  g_free(json);
  return r;
}

static JsonNode *_tool_module_schema(JsonObject *args)
{
  const char *op = _arg_string(args, "operation");
  if(!op) return _text_result("missing required string argument 'operation'", TRUE);
  char *err = NULL;
  char *json = dt_bridge_module_schema_json(op, &err);
  if(!json)
  {
    JsonNode *r = _text_result(err ? err : "error", TRUE);
    g_free(err);
    return r;
  }
  JsonNode *r = _text_result(json, FALSE);
  g_free(json);
  return r;
}

static JsonNode *_tool_decode_params(JsonObject *args)
{
  const char *op = _arg_string(args, "operation");
  const char *hex = _arg_string(args, "blob_hex");
  if(!op || !hex)
    return _text_result("missing required arguments 'operation' and 'blob_hex'", TRUE);
  char *err = NULL;
  char *json = dt_bridge_decode_params_json(op, hex, &err);
  if(!json)
  {
    JsonNode *r = _text_result(err ? err : "error", TRUE);
    g_free(err);
    return r;
  }
  JsonNode *r = _text_result(json, FALSE);
  g_free(json);
  return r;
}

static JsonNode *_tool_encode_params(JsonObject *args)
{
  const char *op = _arg_string(args, "operation");
  if(!op) return _text_result("missing required string argument 'operation'", TRUE);
  JsonObject *fields = NULL;
  if(args && json_object_has_member(args, "fields"))
  {
    JsonNode *fn = json_object_get_member(args, "fields");
    if(JSON_NODE_HOLDS_OBJECT(fn)) fields = json_node_get_object(fn);
  }
  char *err = NULL;
  char *hex = dt_bridge_encode_params_hex(op, fields, &err);
  if(!hex)
  {
    JsonNode *r = _text_result(err ? err : "error", TRUE);
    g_free(err);
    return r;
  }
  char *out = g_strdup_printf("{\"operation\":\"%s\",\"blob_hex\":\"%s\"}", op, hex);
  JsonNode *r = _text_result(out, FALSE);
  g_free(out);
  g_free(hex);
  return r;
}

// the photo's original cannot be read: the edit waits in the library until it can (dt_bridge_apply_pending)
static JsonNode *_keep_edit(const int imgid, JsonArray *stack)
{
  JsonNode *node = json_node_new(JSON_NODE_ARRAY);
  json_node_set_array(node, stack);
  char *text = json_to_string(node, FALSE);
  json_node_unref(node);
  char *err = NULL;
  const gboolean kept = dt_bridge_commit_later(imgid, text, &err);
  g_free(text);
  JsonNode *r = _text_result(kept ? "{\"ok\":true,\"deferred\":true}" : err, !kept);
  g_free(err);
  return r;
}

// a render of a library photo with a stack is how the apps save an edit: that is kept for later, not refused
static gboolean _saves_edit(const char *name, JsonObject *args)
{
  const char *path = NULL;
  int imgid = 0;
  _parse_image_input(args, &path, &imgid);
  return !g_strcmp0(name, "render") && imgid > 0 && _arg_array(args, "stack") && !json_object_has_member(args, "history_end")
         && !_arg_bool(args, "unedited", FALSE);
}

static JsonNode *_tool_render(JsonObject *args)
{
  const char *path; int imgid, w, h, he; gboolean dtm; JsonArray *stack;
  if(!_parse_render_inputs(args, &path, &imgid, &w, &h, &he, &dtm, &stack))
    return _text_result("render: provide input.path or input.imgid", TRUE);

  uint8_t *png = NULL;
  size_t len = 0;
  char *err = NULL;
  if(_saves_edit("render", args) && !dt_bridge_original_readable(imgid, NULL))
    return _keep_edit(imgid, _arg_array(args, "stack"));
  const gboolean before = imgid > 0 && _arg_bool(args, "unedited", FALSE);
  const gboolean jpeg = args && json_object_has_member(args, "format")
                        && !g_strcmp0(json_object_get_string_member(args, "format"), "jpeg");
  dt_bridge_render_set_jpeg(jpeg);
  const gboolean drawn = before ? dt_bridge_render_before_png(imgid, w, h, &png, &len, &err)
                                : dt_bridge_render_png(path, imgid, w, h, stack, dtm, he, &png, &len, &err);
  dt_bridge_render_set_jpeg(FALSE);
  if(!drawn)
  {
    JsonNode *r = _text_result(err ? err : "render failed", TRUE);
    g_free(err);
    return r;
  }
  JsonNode *r = _image_result(png, len, jpeg ? "image/jpeg" : "image/png");
  g_free(png);
  return r;
}

static JsonNode *_tool_commit_edit(JsonObject *args)
{
  char *err = NULL;
  const int imgid = _arg_int(args, "imgid", 0);
  JsonArray *stack = _arg_array(args, "stack");
  if(stack && !dt_bridge_original_readable(imgid, NULL)) return _keep_edit(imgid, stack);
  if(!dt_bridge_commit_edit(imgid, stack, &err))
  {
    JsonNode *r = _text_result(err ? err : "commit_edit failed", TRUE);
    g_free(err);
    return r;
  }
  return _text_result("{\"ok\":true}", FALSE);
}

static JsonNode *_tool_auto_settings(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_auto_settings_json(_arg_int(args, "imgid", 0), &err);
  if(!json)
  {
    JsonNode *r = _text_result(err ? err : "auto_settings failed", TRUE);
    g_free(err);
    return r;
  }
  JsonNode *r = _text_result(json, FALSE);
  g_free(json);
  return r;
}

static JsonNode *_tool_thumbnail(JsonObject *args)
{
  const int imgid = _arg_int(args, "imgid", 0);
  if(imgid <= 0) return _text_result("thumbnail: imgid is required", TRUE);

  uint8_t *png = NULL;
  size_t len = 0;
  gboolean cached = FALSE;
  char *err = NULL;
  if(_arg_bool(args, "build", FALSE))
  {
    if(!dt_bridge_thumbnail_build(imgid, CLAMP(_arg_int(args, "size", 256), 16, 4096), &cached, &err))
    {
      JsonNode *r = _text_result(err ? err : "thumbnail failed", TRUE);
      g_free(err);
      return r;
    }
    return _text_result(cached ? "{\"ok\":true,\"cached\":true}" : "{\"ok\":true,\"cached\":false}", FALSE);
  }
  if(_arg_bool(args, "quick", FALSE))
  {
    if(!dt_bridge_quick_look_png(imgid, _arg_int(args, "size", 1600), &png, &len, &err))
    {
      JsonNode *r = _text_result(err ? err : "thumbnail failed", TRUE);
      g_free(err);
      return r;
    }
    JsonNode *r = _image_result(png, len, "image/png");
    g_free(png);
    json_object_set_boolean_member(json_node_get_object(r), "cached", FALSE);
    return r;
  }
  if(!dt_bridge_thumbnail_png(imgid, CLAMP(_arg_int(args, "size", 256), 16, 4096), &png, &len,
                              &cached, &err))
  {
    JsonNode *r = _text_result(err ? err : "thumbnail failed", TRUE);
    g_free(err);
    return r;
  }
  JsonNode *r = _image_result(png, len, "image/png");
  g_free(png);
  // tell the caller whether the cache answered, so tests and clients can see it
  JsonObject *res = json_node_get_object(r);
  json_object_set_boolean_member(res, "cached", cached);
  return r;
}

static JsonNode *_tool_view(JsonObject *args)
{
  uint8_t *jpg = NULL;
  size_t len = 0;
  gboolean cached = FALSE;
  char *err = NULL;
  if(!dt_bridge_view_jpeg(_arg_int(args, "imgid", 0), CLAMP(_arg_int(args, "size", 1600), 16, 8192), &jpg, &len, &cached, &err))
  {
    JsonNode *r = _text_result(err ? err : "view failed", TRUE);
    g_free(err);
    return r;
  }
  // a caller that only wants the picture on disk (the Mac client's background build of every photo) asks for no
  // image: the reply is a few bytes instead of a megabyte of base64 to encode, send, parse and throw away
  if(_arg_bool(args, "no_image", FALSE))
  {
    g_free(jpg);
    JsonNode *r = _text_result("{\"ok\":true}", FALSE);
    json_object_set_boolean_member(json_node_get_object(r), "cached", cached);
    return r;
  }
  JsonNode *r = _image_result(jpg, len, "image/jpeg");
  g_free(jpg);
  json_object_set_boolean_member(json_node_get_object(r), "cached", cached);
  return r;
}

static JsonNode *_tool_preview(JsonObject *args)
{
  const int imgid = _arg_int(args, "imgid", 0);
  if(imgid <= 0) return _text_result("preview: imgid is required", TRUE);
  JsonArray *stack = _arg_array(args, "stack");

  uint8_t *png = NULL;
  size_t len = 0;
  char *err = NULL;
  const char *fmt = args && json_object_has_member(args, "format") ? json_object_get_string_member(args, "format") : "png";
  gboolean jpeg = !g_strcmp0(fmt, "jpeg");
  if(g_strcmp0(fmt, "png") && !jpeg) return _text_result("preview: format must be png or jpeg", TRUE);
  dt_bridge_preview_set_jpeg_quality(_arg_int(args, "quality", 95));
  dt_bridge_preview_set_dust(_arg_bool(args, "show_dust", FALSE));
  const char *style = _arg_string(args, "style");
  if(style && !dt_bridge_style_exists(style)) return _text_result("preview: no style of that name", TRUE);
  JsonArray *region = _arg_array(args, "region");
  if(!region && args && json_object_has_member(args, "region") && !json_object_get_null_member(args, "region"))
    return _text_result("preview: region must be [x, y, width, height] in fractions of the picture", TRUE);
  double xywh[4] = { 0.0, 0.0, 1.0, 1.0 };
  if(region)
  {
    gboolean good = json_array_get_length(region) == 4;
    for(guint i = 0; good && i < 4; i++)
    {
      JsonNode *n = json_array_get_element(region, i);
      const GType kind = JSON_NODE_HOLDS_VALUE(n) ? json_node_get_value_type(n) : G_TYPE_INVALID;
      good = kind == G_TYPE_INT64 || kind == G_TYPE_DOUBLE;
      if(good) xywh[i] = json_node_get_double(n);
      good = good && isfinite(xywh[i]);
    }
    if(!good || xywh[2] <= 0.0 || xywh[3] <= 0.0)
      return _text_result("preview: region must be [x, y, width, height] in fractions of the picture", TRUE);
  }
  JsonNode *pn = args ? json_object_get_member(args, "proof") : NULL;
  if(pn && JSON_NODE_HOLDS_OBJECT(pn))
  {
    JsonObject *proof = json_node_get_object(pn);
    const char *profile = _arg_string(proof, "profile");
    if(!profile) return _text_result("preview: proof needs a profile", TRUE);
    dt_bridge_preview_set_proof(profile, !g_strcmp0(_arg_string(proof, "intent"), "relative"), _arg_bool(proof, "warn", FALSE));
  }
  // a proof shows what an sRGB file would give, so it stays sRGB. a tagged picture needs a format that carries the tag
  const char *screen = pn ? NULL : _arg_string(args, "screen");
  if(!g_strcmp0(screen, "p3")) jpeg = TRUE;
  dt_bridge_preview_set_screen(screen);
  dt_bridge_preview_set_region(region ? xywh : NULL);
  dt_bridge_preview_set_style(style);
  const gboolean drawn = dt_bridge_preview_png(imgid, CLAMP(_arg_int(args, "size", 1024), 16, region ? 65536 : 8192), stack, jpeg, &png,
                                               &len, &err);
  dt_bridge_preview_set_region(NULL);
  dt_bridge_preview_set_style(NULL);
  dt_bridge_preview_set_proof(NULL, FALSE, FALSE);
  dt_bridge_preview_set_screen(NULL);
  if(!drawn)
  {
    if(dt_bridge_preview_cancelled())
    {
      // stopped for a newer request: the client reads this as "a newer picture is coming"
      JsonNode *c = _text_result("{\"cancelled\":true}", FALSE);
      json_object_set_boolean_member(json_node_get_object(c), "cancelled", TRUE);
      g_free(err);
      return c;
    }
    JsonNode *r = _text_result(err ? err : "preview failed", TRUE);
    g_free(err);
    return r;
  }
  JsonNode *r = _image_result(png, len, jpeg ? "image/jpeg" : "image/png");
  g_free(png);
  if(region)
  {
    int place[6];
    dt_bridge_preview_get_place(place);
    JsonArray *at = json_array_new();
    for(int i = 0; i < 6; i++) json_array_add_int_element(at, place[i]);
    json_object_set_array_member(json_node_get_object(r), "place", at);
  }
  int photo_w = 0, photo_h = 0;
  dt_bridge_preview_get_photo_size(&photo_w, &photo_h);
  if(photo_w > 0 && photo_h > 0)
  {
    JsonArray *own = json_array_new();
    json_array_add_int_element(own, photo_w);
    json_array_add_int_element(own, photo_h);
    json_object_set_array_member(json_node_get_object(r), "photo", own);
  }
  return r;
}

static JsonNode *_json_text_or_err(char *json, char *err);

static JsonNode *_tool_pick_white_balance(JsonObject *args)
{
  const int imgid = _arg_int(args, "imgid", 0);
  if(imgid > 0 && args && json_object_has_member(args, "kelvin"))
  {
    char *why = NULL;
    char *json = dt_bridge_white_balance_preset_json(imgid, json_object_get_double_member(args, "kelvin"),
                                                     _arg_int(args, "tint", 0), &why);
    return _json_text_or_err(json, why);
  }
  if(imgid <= 0 || !args || !json_object_has_member(args, "x") || !json_object_has_member(args, "y"))
    return _text_result("pick_white_balance: imgid, x and y are required", TRUE);
  const double x = json_object_get_double_member(args, "x"), y = json_object_get_double_member(args, "y");
  if(!(x >= 0.0 && x <= 1.0 && y >= 0.0 && y <= 1.0))
    return _text_result("pick_white_balance: x and y are fractions of the picture, 0 to 1", TRUE);
  char *err = NULL;
  char *json = dt_bridge_pick_white_balance_json(imgid, x, y, _arg_array(args, "stack"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_image_stats(JsonObject *args)
{
  const char *path; int imgid, w, h, he; gboolean dtm; JsonArray *stack;
  if(!_parse_render_inputs(args, &path, &imgid, &w, &h, &he, &dtm, &stack))
    return _text_result("image_stats: provide input.path or input.imgid", TRUE);

  char *err = NULL;
  char *json = dt_bridge_image_stats_json(path, imgid, w, h, stack, dtm, he, &err);
  if(!json)
  {
    JsonNode *r = _text_result(err ? err : "image_stats failed", TRUE);
    g_free(err);
    return r;
  }
  JsonNode *r = _text_result(json, FALSE);
  g_free(json);
  return r;
}

static JsonNode *_json_text_or_err(char *json, char *err)
{
  if(!json)
  {
    JsonNode *r = _text_result(err ? err : "error", TRUE);
    g_free(err);
    return r;
  }
  JsonNode *r = _text_result(json, FALSE);
  g_free(json);
  return r;
}

static JsonNode *_tool_list_images(JsonObject *args)
{
  char *err = NULL;
  // sequenced: reading err in the same argument list would be unordered
  char *json = dt_bridge_list_images_json(_arg_int(args, "limit", 0),
                                          _arg_string(args, "folder"),
                                          _arg_int(args, "rating", -1),
                                          _arg_string(args, "color"),
                                          _arg_bool(args, "rejected", FALSE),
                                          _arg_int(args, "film_roll", 0),
                                          _arg_string(args, "tag"), _arg_bool(args, "include_hidden", FALSE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_get_history(JsonObject *args)
{
  if(!args || !json_object_has_member(args, "imgid"))
    return _text_result("get_history: requires integer 'imgid'", TRUE);
  char *err = NULL;
  char *json = dt_bridge_get_history_json(_arg_int(args, "imgid", 0), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_list_styles(JsonObject *args)
{
  return _json_text_or_err(dt_bridge_list_styles_json(_arg_string(args, "filter"),
                                                      _arg_int(args, "limit", 0)),
                           NULL);
}

static JsonNode *_tool_apply_style(JsonObject *args)
{
  const char *name = _arg_string(args, "name");
  const int imgid = _arg_int(args, "imgid", 0);
  char *err = NULL;
  if(!dt_bridge_apply_style(name, imgid, _arg_bool(args, "overwrite", FALSE),
                            _arg_array(args, "imgids"), &err))
  { JsonNode *r = _text_result(err ? err : "error", TRUE); g_free(err); return r; }
  return _text_result("{\"ok\":true}", FALSE);
}

static JsonNode *_tool_save_style(JsonObject *args)
{
  char *err = NULL;
  if(!dt_bridge_save_style(_arg_string(args, "name"), _arg_string(args, "description"),
                           _arg_int(args, "imgid", 0), &err))
  { JsonNode *r = _text_result(err ? err : "error", TRUE); g_free(err); return r; }
  return _text_result("{\"ok\":true}", FALSE);
}

static JsonNode *_tool_rename_film_roll(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_rename_film_roll_json(_arg_int(args, "film_roll", 0), _arg_string(args, "name"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_rename_folder(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_rename_folder_json(_arg_int(args, "film_roll", 0), _arg_string(args, "name"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_delete_folder(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_delete_folder_json(_arg_int(args, "film_roll", 0), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_write_sidecars(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_write_sidecars_json(_arg_array(args, "imgids"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_set_rating(JsonObject *args)
{
  char *err = NULL;
  if(!dt_bridge_set_rating(_arg_array(args, "imgids"),
                           _arg_int(args, "rating", -1),
                           _arg_bool(args, "reject", FALSE), &err))
  { JsonNode *r = _text_result(err ? err : "error", TRUE); g_free(err); return r; }
  return _text_result("{\"ok\":true}", FALSE);
}

static JsonNode *_tool_list_locations(JsonObject *args)
{
  return _json_text_or_err(dt_bridge_list_locations_json(_arg_int(args, "film_roll", 0)), NULL);
}

static JsonNode *_tool_set_location(JsonObject *args)
{
  if(args && json_object_has_member(args, "gpx"))
  {
    double offset = 0.0;
    const gboolean given = json_object_has_member(args, "utc_offset");
    if(given) offset = json_object_get_double_member(args, "utc_offset");
    char *why = NULL;
    char *json = dt_bridge_geotag_gpx_json(_arg_array(args, "imgids"), _arg_string(args, "gpx"), given ? &offset : NULL, &why);
    return _json_text_or_err(json, why);
  }
  char *err = NULL;
  const gboolean clear = _arg_bool(args, "clear", FALSE);
  double lat = 0, lon = 0;
  if(!clear)
  {
    if(!json_object_has_member(args, "latitude") || !json_object_has_member(args, "longitude"))
      return _text_result("latitude and longitude are required (or clear:true)", TRUE);
    lat = json_object_get_double_member(args, "latitude");
    lon = json_object_get_double_member(args, "longitude");
  }
  if(!dt_bridge_set_location(_arg_array(args, "imgids"), lat, lon, clear, &err))
  { JsonNode *r = _text_result(err ? err : "error", TRUE); g_free(err); return r; }
  return _text_result("{\"ok\":true}", FALSE);
}

static JsonNode *_tool_source_files(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_source_files_json(_arg_string(args, "folder"), _arg_bool(args, "recursive", TRUE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_source_thumbnail(JsonObject *args)
{
  const char *path = _arg_string(args, "path");
  if(!path) return _text_result("source_thumbnail: path is required", TRUE);
  uint8_t *jpg = NULL;
  size_t len = 0;
  char *err = NULL;
  if(!dt_bridge_source_thumbnail(path, _arg_int(args, "size", 240), &jpg, &len, &err))
  {
    JsonNode *r = _text_result(err ? err : "source_thumbnail failed", TRUE);
    g_free(err);
    return r;
  }
  JsonNode *r = _image_result(jpg, len, "image/jpeg");
  g_free(jpg);
  return r;
}

static JsonNode *_tool_score_sharpness(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_sharpness_json(_arg_array(args, "imgids"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_copy_with_edits(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_copy_with_edits_json(_arg_array(args, "imgids"), _arg_string(args, "destination"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_watch_folder(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_watch_folder_json(_arg_string(args, "folder"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_move_images(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_move_images_json(_arg_array(args, "imgids"), _arg_string(args, "folder"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_detect_level(JsonObject *args)
{
  const int imgid = _arg_int(args, "imgid", 0);
  if(imgid <= 0) return _text_result("detect_level: imgid is required", TRUE);
  dt_bridge_preview_set_dust(FALSE);
  char *err = NULL;
  char *json = dt_bridge_detect_level_json(imgid, _arg_array(args, "stack"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_make_pages(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_make_pages_json(_arg_array(args, "imgids"), _arg_string(args, "path"),
                                         _arg_string(args, "layout"), _arg_string(args, "paper"),
                                         json_object_get_boolean_member_with_default(args, "captions", FALSE),
                                         json_object_get_double_member_with_default(args, "margin_mm", 8.0), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_make_gallery(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_make_gallery_json(_arg_array(args, "imgids"), _arg_string(args, "folder"),
                                           _arg_string(args, "title"),
                                           json_object_get_boolean_member_with_default(args, "captions", FALSE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_offline_copies(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_offline_copies_json(_arg_array(args, "imgids"),
                                             json_object_get_boolean_member_with_default(args, "keep", TRUE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_list_videos(JsonObject *args)
{
  return _json_text_or_err(dt_bridge_list_videos_json(), NULL);
}

static JsonNode *_tool_faces(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_faces_json(_arg_string(args, "action"), _arg_array(args, "imgids"), _arg_array(args, "faces"),
                                    _arg_string(args, "name"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_find_dust(JsonObject *args)
{
  const int imgid = _arg_int(args, "imgid", 0);
  if(imgid <= 0) return _text_result("find_dust: imgid is required", TRUE);
  dt_bridge_preview_set_dust(FALSE);
  char *err = NULL;
  char *json = dt_bridge_find_dust_json(imgid, _arg_array(args, "stack"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_list_proof_profiles(JsonObject *args)
{
  JsonNode *n = mcp_proof_profiles();
  char *json = json_to_string(n, FALSE);
  json_node_unref(n);
  return _json_text_or_err(json, NULL);
}

static JsonNode *_tool_auto_perspective(JsonObject *args)
{
  const int imgid = _arg_int(args, "imgid", 0);
  if(imgid <= 0) return _text_result("auto_perspective: imgid is required", TRUE);
  dt_bridge_preview_set_dust(FALSE);
  char *err = NULL;
  char *json = dt_bridge_auto_perspective_json(imgid, _arg_array(args, "stack"), _arg_bool(args, "full", FALSE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_change_tag(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_change_tag_json(_arg_string(args, "name"), _arg_string(args, "to"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_stack_images(JsonObject *args)
{
  char *err = NULL;
  const double gap = args && json_object_has_member(args, "burst_seconds")
                     ? json_object_get_double_member(args, "burst_seconds") : 0.0;
  char *json = dt_bridge_stack_images_json(_arg_array(args, "imgids"), _arg_bool(args, "remove", FALSE), gap, &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_list_ai_models(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_ai_models_json(&err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_download_ai_model(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_ai_download_json(_arg_string(args, "model"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_segment(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_segment_json(_arg_int(args, "imgid", 0), _arg_array(args, "points"),
                                      _arg_string(args, "model"), _arg_string(args, "target"),
                                      _arg_bool(args, "prepare", FALSE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_ai_remove(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_fill_json(_arg_int(args, "imgid", 0), _arg_array(args, "strokes"),
                                   args && json_object_has_member(args, "radius")
                                     ? json_object_get_double_member(args, "radius") : 0.02, &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_denoise_photo(JsonObject *args)
{
  char *err = NULL;
  const double amount = args && json_object_has_member(args, "amount") ? json_object_get_double_member(args, "amount") : 100.0;
  char *json = dt_bridge_denoise_json(_arg_int(args, "imgid", 0), amount / 100.0, FALSE, _arg_string(args, "action"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_enlarge_photo(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_denoise_json(_arg_int(args, "imgid", 0), 1.0, TRUE, _arg_string(args, "action"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_matte_preview(JsonObject *args)
{
  uint8_t *png = NULL;
  size_t len = 0;
  char *err = NULL;
  if(!dt_bridge_matte_preview_png(_arg_int(args, "imgid", 0), _arg_string(args, "matte"), _arg_int(args, "size", 1024),
                                  _arg_bool(args, "invert", FALSE), _arg_bool(args, "edge", FALSE), &png, &len, &err))
  {
    JsonNode *r = _text_result(err ? err : "matte_preview failed", TRUE);
    g_free(err);
    return r;
  }
  JsonNode *r = _image_result(png, len, "image/png");
  g_free(png);
  return r;
}

static JsonNode *_tool_set_color_label(JsonObject *args)
{
  char *err = NULL;
  if(!dt_bridge_set_color_label(_arg_array(args, "imgids"),
                                _arg_string(args, "color"),
                                _arg_bool(args, "toggle", FALSE), &err))
  { JsonNode *r = _text_result(err ? err : "error", TRUE); g_free(err); return r; }
  return _text_result("{\"ok\":true}", FALSE);
}

static JsonNode *_tool_import_images(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_import_images_json(_arg_array(args, "paths"),
                                            _arg_string(args, "folder"),
                                            _arg_bool(args, "recursive", FALSE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_ingest_images(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_ingest_images_json(_arg_string(args, "folder"), _arg_array(args, "paths"),
                                            _arg_bool(args, "recursive", FALSE),
                                            _arg_string(args, "destination"), _arg_string(args, "rename"),
                                            _arg_string(args, "backup"), _arg_string(args, "style"),
                                            _arg_array(args, "keywords"), _arg_bool(args, "move", FALSE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_list_tags(JsonObject *args)
{
  return _json_text_or_err(dt_bridge_list_tags_json(), NULL);
}

static JsonNode *_tool_tag_images(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_tag_images_json(_arg_array(args, "imgids"), _arg_array(args, "tags"),
                                         _arg_bool(args, "remove", FALSE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_list_film_rolls(JsonObject *args)
{
  return _json_text_or_err(dt_bridge_list_film_rolls_json(), NULL);
}

static JsonNode *_tool_folder_status(JsonObject *args)
{
  return _json_text_or_err(dt_bridge_folder_status_json(), NULL);
}

static JsonNode *_tool_duplicate_image(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_duplicate_image_json(_arg_int(args, "imgid", 0),
                                              _arg_bool(args, "copy_edits", FALSE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_get_info(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_get_info_json(_arg_array(args, "imgids"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_set_info(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_set_info_json(_arg_array(args, "imgids"), args, &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_transform_images(JsonObject *args)
{
  char *err = NULL;
  const char *op = args && json_object_has_member(args, "op") ? json_object_get_string_member(args, "op") : NULL;
  char *json = dt_bridge_transform_images_json(_arg_array(args, "imgids"), op, &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_rename_images(JsonObject *args)
{
  char *err = NULL;
  const char *pattern = args && json_object_has_member(args, "pattern") ? json_object_get_string_member(args, "pattern") : NULL;
  char *json = dt_bridge_rename_images_json(_arg_array(args, "imgids"), pattern, &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_set_capture_time(JsonObject *args)
{
  char *err = NULL;
  const char *to = args && json_object_has_member(args, "to") ? json_object_get_string_member(args, "to") : NULL;
  char *json = dt_bridge_set_capture_time_json(_arg_array(args, "imgids"), to, &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_remove_images(JsonObject *args)
{
  JsonNode *ids = args ? json_object_get_member(args, "imgids") : NULL;
  if(!ids || !JSON_NODE_HOLDS_ARRAY(ids)) return _json_text_or_err(NULL, g_strdup("remove_images: imgids is required"));
  char *err = NULL;
  char *json = dt_bridge_remove_images_json(json_node_get_array(ids), _arg_bool(args, "trash", FALSE), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_backup_library(JsonObject *args)
{
  char *err = NULL;
  double hours = 0.0;
  if(json_object_has_member(args, "if_older_than_hours"))
    hours = json_object_get_double_member(args, "if_older_than_hours");
  char *json = dt_bridge_backup_library_json(hours, _arg_int(args, "keep", 10), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_list_library_backups(JsonObject *args)
{
  return _json_text_or_err(dt_bridge_list_library_backups_json(), NULL);
}

static JsonNode *_tool_check_library(JsonObject *args)
{
  return _json_text_or_err(dt_bridge_check_library_json(_arg_bool(args, "deep", FALSE)), NULL);
}

static JsonNode *_tool_relink_film_roll(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_relink_film_roll_json(_arg_int(args, "film_roll", 0),
                                               _arg_string(args, "folder"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_get_metadata(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_get_metadata_json(_arg_int(args, "imgid", 0), &err);
  if(!json)
  { JsonNode *r = _text_result(err ? err : "error", TRUE); g_free(err); return r; }
  JsonNode *r = _text_result(json, FALSE);
  g_free(json);
  return r;
}

static JsonNode *_tool_get_conf(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_get_conf_json(_arg_string(args, "key"), &err);
  if(!json)
  { JsonNode *r = _text_result(err ? err : "error", TRUE); g_free(err); return r; }
  JsonNode *r = _text_result(json, FALSE);
  g_free(json);
  return r;
}

static JsonNode *_tool_list_conf(JsonObject *args)
{
  char *json = dt_bridge_list_conf_json(_arg_string(args, "prefix"));
  JsonNode *r = _text_result(json ? json : "[]", FALSE);
  g_free(json);
  return r;
}

static JsonNode *_tool_reset_history(JsonObject *args)
{
  char *err = NULL;
  const int imgid = _arg_int(args, "imgid", 0);
  // "snapshot" and "history_end", as an earlier reset returned them, put the edits back
  if(args && json_object_has_member(args, "snapshot"))
  {
    if(!dt_bridge_restore_history(imgid, _arg_int(args, "snapshot", -1), _arg_int(args, "history_end", 0), &err))
    { JsonNode *r = _text_result(err ? err : "error", TRUE); g_free(err); return r; }
    return _text_result("{\"ok\":true}", FALSE);
  }
  int snapshot = 0, history_end = 0;
  if(!dt_bridge_reset_history(imgid, &snapshot, &history_end, &err))
  { JsonNode *r = _text_result(err ? err : "error", TRUE); g_free(err); return r; }
  gchar *text = g_strdup_printf("{\"ok\":true,\"snapshot\":%d,\"history_end\":%d}", snapshot, history_end);
  JsonNode *r = _text_result(text, FALSE);
  g_free(text);
  return r;
}

static JsonNode *_tool_keep_history(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_keep_history_json(_arg_array(args, "imgids"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_history_marks(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_history_marks_json(_arg_array(args, "imgids"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_list_history(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_list_history_json(_arg_int(args, "imgid", 0), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_change_history(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_change_history_json(_arg_int(args, "imgid", 0), _arg_string(args, "action"),
                                             _arg_int(args, "end", 0), _arg_string(args, "name"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_edit_copy(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_edit_copy_json(_arg_int(args, "imgid", 0), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_match_exposures(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_match_exposures_json(_arg_int(args, "reference", 0), _arg_array(args, "imgids"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_import_style(JsonObject *args)
{
  char *err = NULL;
  if(!dt_bridge_import_style(_arg_string(args, "path"), &err))
  { JsonNode *r = _text_result(err ? err : "error", TRUE); g_free(err); return r; }
  return _text_result("{\"ok\":true}", FALSE);
}

static JsonObject *_arg_object(JsonObject *args, const char *key)
{
  if(!args || !json_object_has_member(args, key)) return NULL;
  JsonNode *n = json_object_get_member(args, key);
  return n && JSON_NODE_HOLDS_OBJECT(n) ? json_node_get_object(n) : NULL;
}

static JsonNode *_tool_merge_images(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_merge_images_json(_arg_array(args, "imgids"), _arg_string(args, "mode"),
                                           _arg_object(args, "settings"), _arg_bool(args, "hide_sources", FALSE),
                                           _arg_string(args, "out_path"), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_get_merge(JsonObject *args)
{
  char *err = NULL;
  char *json = dt_bridge_get_merge_json(_arg_int(args, "imgid", 0), &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_remerge(JsonObject *args)
{
  char *err = NULL;
  const int hide = json_object_has_member(args, "hide_sources") ? (_arg_bool(args, "hide_sources", FALSE) ? 1 : 0) : -1;
  char *json = dt_bridge_remerge_json(_arg_int(args, "imgid", 0), _arg_object(args, "settings"), hide, &err);
  return _json_text_or_err(json, err);
}

static JsonNode *_tool_export_images(JsonObject *args)
{
  // deliberately not _parse_render_inputs: an export must not carry a stack or
  // the tone-mapper switch, both of which are committed to the image's history
  const char *path = NULL;
  int imgid = 0;
  _parse_image_input(args, &path, &imgid);
  const int w = _arg_int(args, "width", 0);
  const int h = _arg_int(args, "height", 0);
  const int he = _arg_int(args, "history_end", -1);
  // export never edits, so a client sending these should be told rather than
  // have them quietly dropped
  if(args && (json_object_has_member(args, "stack")
              || json_object_has_member(args, "disable_tone_mappers")))
    return _text_result("export_images: 'stack' and 'disable_tone_mappers' are"
                        " edits and belong to render; export writes the image"
                        " as it already is", TRUE);

  const char *out_path = _arg_string(args, "out_path");
  const char *out_dir = _arg_string(args, "out_dir");
  JsonArray *ids = _arg_array(args, "imgids");
  const gboolean batch = ids && json_array_get_length(ids) > 0;
  if(!batch && !path && imgid <= 0)
    return _text_result("export_images: requires input.path/imgid, or 'imgids'",
                        TRUE);
  char *err = NULL;
  GPtrArray *written = g_ptr_array_new_with_free_func(g_free);
  GPtrArray *skipped = g_ptr_array_new_with_free_func(g_free);
  const dt_bridge_export_options_t options = {
    .strip_metadata = _arg_bool(args, "strip_metadata", FALSE),
    .remove_location = _arg_bool(args, "remove_location", FALSE),
    .name_template = _arg_string(args, "name_template"),
    .color_space = _arg_string(args, "color_space"),
    .sharpen_for = _arg_string(args, "sharpen_for"),
    .watermark = _arg_string(args, "watermark"),
    .watermark_position = _arg_int(args, "watermark_position", 8),
    .watermark_opacity = CLAMP(_arg_int(args, "watermark_opacity", 70), 1, 100),
    .watermark_size = CLAMP(_arg_int(args, "watermark_size", 30), 1, 100),
    .max_kb = _arg_int(args, "max_kb", 0),
    .hdr = _arg_bool(args, "hdr", FALSE),
    .sequence = _arg_int(args, "sequence", 1),
  };
  dt_bridge_export_options(&options);
  if(!dt_bridge_export_images(path, imgid, w, h, he, out_path,
                              ids, out_dir, _arg_string(args, "format"),
                              _arg_int(args, "quality", 0),
                              _arg_bool(args, "upscale", FALSE),
                              _arg_bool(args, "high_quality", FALSE),
                              written, skipped, &err))
  {
    // a batch that failed part way still put files on disk; discarding the list
    // would leave the caller unable to see them, and a retry would duplicate
    GString *m = g_string_new(err ? err : "error");
    if(written->len)
    {
      g_string_append_printf(m, " (%u already written:", written->len);
      for(guint i = 0; i < written->len; i++)
        g_string_append_printf(m, "%s %s", i ? "," : "",
                               (const char *)g_ptr_array_index(written, i));
      g_string_append_c(m, ')');
    }
    // and the ones the policy left alone: without them a retry cannot tell a
    // file that was deliberately kept from one the batch never reached
    if(skipped->len)
    {
      g_string_append_printf(m, " (%u skipped, already on disk with"
                                " plugins/imageio/storage/disk/overwrite set"
                                " to skip:", skipped->len);
      for(guint i = 0; i < skipped->len; i++)
        g_string_append_printf(m, "%s %s", i ? "," : "",
                               (const char *)g_ptr_array_index(skipped, i));
      g_string_append_c(m, ')');
    }
    JsonNode *r = _text_result(m->str, TRUE);
    g_string_free(m, TRUE);
    g_ptr_array_free(written, TRUE);
    g_ptr_array_free(skipped, TRUE);
    g_free(err);
    return r;
  }

  // report where the files actually landed: with no out_path/out_dir the
  // target comes from darktable's own export setting, which the caller cannot
  // work out from the request
  JsonArray *paths = json_array_new();
  for(guint i = 0; i < written->len; i++)
    json_array_add_string_element(paths, g_ptr_array_index(written, i));

  JsonObject *o = json_object_new();
  json_object_set_boolean_member(o, "ok", TRUE);
  json_object_set_int_member(o, "exported", written->len);
  json_object_set_array_member(o, "paths", paths);

  // an export that wrote nothing because every target was already there looks
  // exactly like one that succeeded, so name the files and say why
  json_object_set_int_member(o, "skipped", skipped->len);
  if(skipped->len)
  {
    JsonArray *sp = json_array_new();
    for(guint i = 0; i < skipped->len; i++)
      json_array_add_string_element(sp, g_ptr_array_index(skipped, i));
    json_object_set_array_member(o, "skipped_paths", sp);
    json_object_set_string_member(o, "skipped_reason",
                                  "the file already exists and"
                                  " plugins/imageio/storage/disk/overwrite is"
                                  " set to skip; set it to 0 to pick a free"
                                  " name, or 1 to overwrite");
  }

  JsonNode *root = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(root, o);
  JsonGenerator *g = json_generator_new();
  json_generator_set_root(g, root);
  char *msg = json_generator_to_data(g, NULL);
  g_object_unref(g);
  json_node_unref(root);
  g_ptr_array_free(written, TRUE);
  g_ptr_array_free(skipped, TRUE);

  JsonNode *r = _text_result(msg, FALSE);
  g_free(msg);
  return r;
}

// ---------------------------------------------------------------------------
// registry
// ---------------------------------------------------------------------------

typedef JsonNode *(*mcp_tool_fn)(JsonObject *args);

typedef struct mcp_handler_t
{
  const char *name;
  mcp_tool_fn fn;
} mcp_handler_t;

static JsonNode *_remote_result(JsonObject *status)
{
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, status);
  JsonGenerator *gen = json_generator_new();
  json_generator_set_root(gen, n);
  gchar *text = json_generator_to_data(gen, NULL);
  JsonNode *r = _text_result(text, FALSE);
  g_free(text);
  g_object_unref(gen);
  json_node_unref(n);
  return r;
}

static JsonNode *_tool_remote_start(JsonObject *args)
{
  char *err = NULL;
  const char *pin = args && json_object_has_member(args, "pin") ? json_object_get_string_member(args, "pin") : NULL;
  JsonObject *st = mcp_remote_start((int)_arg_int(args, "port", 0), pin, &err);
  if(!st)
  {
    JsonNode *r = _text_result(err ? err : "remote_start failed", TRUE);
    g_free(err);
    return r;
  }
  return _remote_result(st);
}

static JsonNode *_tool_remote_stop(JsonObject *args)
{
  (void)args;
  mcp_remote_stop();
  return _remote_result(mcp_remote_status());
}

static JsonNode *_tool_remote_status(JsonObject *args)
{
  (void)args;
  return _remote_result(mcp_remote_status());
}

// tool behaviour lives in C; the presentation (name/description/inputSchema)
// is loaded from mcp_tools.json in the data folder and matched here by name
static const mcp_handler_t _handlers[] = {
  { "list_modules",     _tool_list_modules },
  { "module_schema",    _tool_module_schema },
  { "decode_params",    _tool_decode_params },
  { "encode_params",    _tool_encode_params },
  { "render",           _tool_render },
  { "thumbnail",        _tool_thumbnail },
  { "matte_preview",    _tool_matte_preview },
  { "view",             _tool_view },
  { "commit_edit",      _tool_commit_edit },
  { "auto_settings",    _tool_auto_settings },
  { "preview",          _tool_preview },
  { "pick_white_balance", _tool_pick_white_balance },
  { "image_stats",      _tool_image_stats },
  { "list_images",      _tool_list_images },
  { "get_history",      _tool_get_history },
  { "list_styles",      _tool_list_styles },
  { "apply_style",      _tool_apply_style },
  { "save_style",       _tool_save_style },
  { "import_style",     _tool_import_style },
  { "reset_history",    _tool_reset_history },
  { "keep_history",     _tool_keep_history },
  { "history_marks",    _tool_history_marks },
  { "list_history",     _tool_list_history },
  { "change_history",   _tool_change_history },
  { "match_exposures",  _tool_match_exposures },
  { "edit_copy",        _tool_edit_copy },
  { "list_film_rolls",  _tool_list_film_rolls },
  { "folder_status",    _tool_folder_status },
  { "check_library",    _tool_check_library },
  { "list_library_backups", _tool_list_library_backups },
  { "backup_library",   _tool_backup_library },
  { "ingest_images",    _tool_ingest_images },
  { "list_tags",        _tool_list_tags },
  { "tag_images",       _tool_tag_images },
  { "duplicate_image",  _tool_duplicate_image },
  { "get_info",         _tool_get_info },
  { "set_info",         _tool_set_info },
  { "remove_images",    _tool_remove_images },
  { "transform_images", _tool_transform_images },
  { "rename_images",    _tool_rename_images },
  { "set_capture_time", _tool_set_capture_time },
  { "relink_film_roll", _tool_relink_film_roll },
  { "import_images",    _tool_import_images },
  { "set_rating",       _tool_set_rating },
  { "write_sidecars",   _tool_write_sidecars },
  { "rename_film_roll", _tool_rename_film_roll },
  { "rename_folder",    _tool_rename_folder },
  { "delete_folder",    _tool_delete_folder },
  { "set_color_label",  _tool_set_color_label },
  { "list_locations",   _tool_list_locations },
  { "list_ai_models",   _tool_list_ai_models },
  { "download_ai_model", _tool_download_ai_model },
  { "segment",          _tool_segment },
  { "ai_remove",        _tool_ai_remove },
  { "denoise_photo",    _tool_denoise_photo },
  { "enlarge_photo",    _tool_enlarge_photo },
  { "set_location",     _tool_set_location },
  { "stack_images",     _tool_stack_images },
  { "change_tag",       _tool_change_tag },
  { "detect_level",     _tool_detect_level },
  { "auto_perspective", _tool_auto_perspective },
  { "find_dust",        _tool_find_dust },
  { "faces",            _tool_faces },
  { "list_videos",      _tool_list_videos },
  { "offline_copies",   _tool_offline_copies },
  { "make_pages",       _tool_make_pages },
  { "make_gallery",     _tool_make_gallery },
  { "list_proof_profiles", _tool_list_proof_profiles },
  { "move_images",      _tool_move_images },
  { "watch_folder",     _tool_watch_folder },
  { "copy_with_edits",  _tool_copy_with_edits },
  { "score_sharpness",  _tool_score_sharpness },
  { "source_files",     _tool_source_files },
  { "source_thumbnail", _tool_source_thumbnail },
  { "get_metadata",     _tool_get_metadata },
  { "get_conf",         _tool_get_conf },
  { "list_conf",        _tool_list_conf },
  { "export_images",    _tool_export_images },
  { "merge_images",     _tool_merge_images },
  { "get_merge",        _tool_get_merge },
  { "remerge",          _tool_remerge },
  { "remote_start",     _tool_remote_start },
  { "remote_stop",      _tool_remote_stop },
  { "remote_status",    _tool_remote_status },
};
static const size_t _n_handlers = sizeof(_handlers) / sizeof(_handlers[0]);

// tool metadata array (name/description/inputSchema) loaded from mcp_tools.json
static JsonNode *_tools_meta = NULL;

int mcp_tools_load(const char *path)
{
  JsonParser *parser = json_parser_new();
  GError *e = NULL;
  if(!json_parser_load_from_file(parser, path, &e))
  {
    fprintf(stderr, "darktable-mcp: could not load tools file '%s': %s\n",
            path, e ? e->message : "?");
    if(e) g_error_free(e);
    g_object_unref(parser);
    return -1;
  }
  JsonNode *root = json_parser_get_root(parser);
  if(!root || !JSON_NODE_HOLDS_ARRAY(root))
  {
    fprintf(stderr, "darktable-mcp: tools file '%s' is not a JSON array\n", path);
    g_object_unref(parser);
    return -1;
  }
  if(_tools_meta) json_node_unref(_tools_meta);
  _tools_meta = json_node_copy(root);
  g_object_unref(parser);

  // warn about metadata entries with no C handler (they cannot be called)
  JsonArray *arr = json_node_get_array(_tools_meta);
  const guint len = json_array_get_length(arr);
  for(guint k = 0; k < len; k++)
  {
    JsonObject *o = json_array_get_object_element(arr, k);
    const char *name = o && json_object_has_member(o, "name")
                         ? json_object_get_string_member(o, "name") : NULL;
    gboolean known = FALSE;
    for(size_t i = 0; i < _n_handlers; i++)
      if(!g_strcmp0(name, _handlers[i].name)) { known = TRUE; break; }
    if(!known)
      fprintf(stderr, "darktable-mcp: tool '%s' has no handler; not callable\n",
              name ? name : "(unnamed)");
  }

  // warn about handlers missing from the metadata (callable but not advertised)
  for(size_t i = 0; i < _n_handlers; i++)
  {
    gboolean listed = FALSE;
    for(guint k = 0; k < len; k++)
    {
      JsonObject *o = json_array_get_object_element(arr, k);
      const char *name = o && json_object_has_member(o, "name")
                           ? json_object_get_string_member(o, "name") : NULL;
      if(!g_strcmp0(name, _handlers[i].name)) { listed = TRUE; break; }
    }
    if(!listed)
      fprintf(stderr, "darktable-mcp: handler '%s' has no metadata; not listed\n",
              _handlers[i].name);
  }
  return (int)len;
}

JsonNode *mcp_tools_list_node(void)
{
  if(_tools_meta) return json_node_copy(_tools_meta);
  JsonNode *node = json_node_new(JSON_NODE_ARRAY);
  json_node_take_array(node, json_array_new());
  return node;
}

// which library state each tool can change. a tool that only reads is not listed
static const struct { const char *tool; const char *what; } _changes[] = {
  { "import_images",    "images,rolls" },
  { "ingest_images",    "images,rolls" },
  { "relink_film_roll", "images,rolls" },
  { "duplicate_image",  "images" },
  { "remove_images",    "images,rolls,tags" },
  { "rename_folder",    "images,rolls" },
  { "delete_folder",    "images,rolls,tags" },
  { "transform_images", "history" },
  { "rename_images",    "images" },
  { "move_images",      "images,rolls" },
  { "watch_folder",     "images,rolls" },
  { "set_capture_time", "images" },
  { "tag_images",       "tags" },
  { "set_info",         "images" },
  { "set_rating",       "ratings" },
  { "change_history",   "images" },
  { "match_exposures",  "images" },
  { "edit_copy",        "images,rolls" },
  { "set_location",     "images" },
  { "stack_images",     "images" },
  { "change_tag",       "tags" },
  { "set_color_label",  "labels" },
  { "apply_style",      "history" },
  { "reset_history",    "history" },
  { "save_style",       "styles" },
  { "import_style",     "styles" },
};

JsonArray *mcp_tools_changes(const char *name, JsonObject *args, JsonArray *imgids)
{
  JsonArray *what = json_array_new();
  const char *list = NULL;
  for(size_t i = 0; i < G_N_ELEMENTS(_changes); i++)
    if(!g_strcmp0(name, _changes[i].tool)) list = _changes[i].what;
  // a render of a stored photo with a stack commits it to the history
  if(!list && !g_strcmp0(name, "render") && args && json_object_has_member(args, "stack")
     && json_object_has_member(args, "input"))
    list = "history";
  if(!list) return what;

  gchar **parts = g_strsplit(list, ",", -1);
  for(char **p = parts; *p; p++) json_array_add_string_element(what, *p);
  g_strfreev(parts);

  if(args && imgids)
  {
    JsonObject *src = args;
    if(!g_strcmp0(name, "render") && json_object_has_member(args, "input")
       && JSON_NODE_HOLDS_OBJECT(json_object_get_member(args, "input")))
      src = json_object_get_object_member(args, "input");
    if(json_object_has_member(src, "imgid"))
      json_array_add_int_element(imgids, json_object_get_int_member(src, "imgid"));
    if(json_object_has_member(src, "imgids")
       && JSON_NODE_HOLDS_ARRAY(json_object_get_member(src, "imgids")))
    {
      JsonArray *ids = json_object_get_array_member(src, "imgids");
      for(guint i = 0; i < json_array_get_length(ids); i++)
        json_array_add_int_element(imgids, json_array_get_int_element(ids, i));
    }
  }
  return what;
}

// how often this engine has changed the library itself: the database's own version number only counts other
// programs' writes, and the companion page has to notice the ones made here too
static gint _writes = 0;

guint mcp_tools_writes(void)
{
  return (guint)g_atomic_int_get(&_writes);
}

static gboolean _writes_library(const char *name, JsonObject *args)
{
  if(!g_strcmp0(name, "commit_edit")) return TRUE;
  JsonArray *what = mcp_tools_changes(name, args, NULL);
  const gboolean any = json_array_get_length(what) > 0;
  json_array_unref(what);
  return any;
}

// these read or write the photos' own files. when a share or drive is away they are refused at once with the
// reason, where trying would hang or fail with something about pipelines
static const char *const _need_originals[] = {
  "preview", "render", "matte_preview", "image_stats", "pick_white_balance", "auto_settings", "export_images",
  "denoise_photo", "enlarge_photo", "segment", "ai_remove", "merge_images", "remerge", "detect_level", "auto_perspective", "find_dust", "faces", "make_pages", "make_gallery", "score_sharpness", "match_exposures",
  "edit_copy", "copy_with_edits", "rename_images", "move_images", "duplicate_image", "set_capture_time",
  "write_sidecars", "reset_history", "apply_style", "change_history", "transform_images", NULL };

// the reason the first unreadable photo a call names cannot be read, or NULL
static JsonNode *_originals_away(const char *name, JsonObject *args)
{
  const gboolean needs = g_strv_contains(_need_originals, name);
  // edits kept while a share was away go in before anything that would show or build on the photo without them
  if(needs || !g_strcmp0(name, "folder_status") || !g_strcmp0(name, "commit_edit") || !g_strcmp0(name, "get_history"))
    dt_bridge_apply_pending();
  if(!args || !needs || _saves_edit(name, args)) return NULL;
  GArray *ids = g_array_new(FALSE, FALSE, sizeof(int));
  const char *path = NULL;
  int imgid = 0;
  _parse_image_input(args, &path, &imgid);
  if(imgid <= 0) imgid = _arg_int(args, "imgid", 0);
  if(imgid > 0) g_array_append_val(ids, imgid);
  JsonNode *list = json_object_get_member(args, "imgids");
  if(list && JSON_NODE_HOLDS_ARRAY(list))
  {
    JsonArray *a = json_node_get_array(list);
    for(guint i = 0; i < json_array_get_length(a); i++)
    {
      const int id = (int)json_array_get_int_element(a, i);
      g_array_append_val(ids, id);
    }
  }
  int away = 0;
  char *why = NULL;
  for(guint i = 0; i < ids->len; i++)
    if(!dt_bridge_original_readable(g_array_index(ids, int, i), why ? NULL : &why)) away++;
  JsonNode *answer = NULL;
  if(away)
  {
    gchar *text = ids->len > 1 ? g_strdup_printf("%s (%d of %u photos)", why, away, ids->len) : g_strdup(why);
    answer = _text_result(text, TRUE);
    g_free(text);
  }
  g_free(why);
  g_array_unref(ids);
  return answer;
}

// all that --read-only allows: what is not listed here is refused, so that a new tool is covered until someone says
// otherwise. a render with a stack refuses for itself
static const char *const _read_only_ok[] = {
  "list_modules", "module_schema", "decode_params", "encode_params", "render", "thumbnail", "matte_preview", "view",
  "preview", "pick_white_balance", "image_stats", "auto_settings", "list_images", "get_history", "history_marks",
  "list_history", "list_styles", "list_film_rolls", "folder_status", "check_library", "list_library_backups",
  "backup_library", "list_tags", "get_info", "list_locations", "list_ai_models", "download_ai_model", "segment",
  "detect_level", "auto_perspective", "find_dust", "get_merge", "list_videos", "source_files", "source_thumbnail",
  "get_metadata", "get_conf", "list_conf", "export_images", "list_proof_profiles", "make_pages", "make_gallery",
  "score_sharpness", "remote_start", "remote_stop", "remote_status", NULL };

static gboolean _refused_read_only(const char *name, JsonObject *args)
{
  if(!dt_bridge_read_only() || g_strv_contains(_read_only_ok, name)) return FALSE;
  const char *action = args && json_object_has_member(args, "action") ? json_object_get_string_member(args, "action") : "";
  return g_strcmp0(name, "faces") || g_strcmp0(action, "status");
}

JsonNode *mcp_tools_call_node(const char *name, JsonObject *arguments, gboolean *found)
{
  for(size_t i = 0; i < _n_handlers; i++)
  {
    if(!g_strcmp0(name, _handlers[i].name))
    {
      if(found) *found = TRUE;
      if(_refused_read_only(name, arguments))
      {
        gchar *text = g_strdup_printf("server is --read-only: %s would change the library", name);
        JsonNode *refused = _text_result(text, TRUE);
        g_free(text);
        return refused;
      }
      JsonNode *away = _originals_away(name, arguments);
      if(away) return away;
      // previews keep a hidden duplicate row between calls; anything else
      // must see the library as it really is
      // (these never list the library, so they leave the preview's pipeline alone: a thumbnail, a history read or the
      // save that follows a slider move would otherwise cost the next move a rebuild)
      if(g_strcmp0(name, "preview") && g_strcmp0(name, "pick_white_balance") && g_strcmp0(name, "thumbnail") && g_strcmp0(name, "view") && g_strcmp0(name, "commit_edit") && g_strcmp0(name, "auto_settings") && g_strcmp0(name, "get_history")
         && g_strcmp0(name, "get_metadata") && g_strcmp0(name, "folder_status") && g_strcmp0(name, "render") && g_strcmp0(name, "export_images"))
        dt_bridge_preview_release();
      JsonNode *answer = _handlers[i].fn(arguments);
      if(_writes_library(name, arguments)) g_atomic_int_inc(&_writes);
      return answer;
    }
  }
  if(found) *found = FALSE;
  return NULL;
}
