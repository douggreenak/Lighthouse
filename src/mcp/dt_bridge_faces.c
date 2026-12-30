/*
    This file is part of Lighthouse, a fork of darktable.

    Lighthouse is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.
*/

// the engine's faces tool, for the People window: one model finds the faces in a picture, another turns each into 128
// numbers that are close for the same person. both run on this computer. faces are kept in the library beside the photos;
// a name becomes an ordinary keyword, so finding a person's photos needs nothing new

#include "mcp/dt_bridge.h"
#include "mcp/dt_bridge_matte.h"

#include <glib.h>
#include <json-glib/json-glib.h>
#include <string.h>

#include "common/darktable.h"

static void _err(char **err, const char *fmt, ...) G_GNUC_PRINTF(2, 3);
static void _err(char **err, const char *fmt, ...)
{
  if(!err) return;
  va_list ap;
  va_start(ap, fmt);
  g_free(*err);
  *err = g_strdup_vprintf(fmt, ap);
  va_end(ap);
}

#ifdef HAVE_AI
#include <cairo.h>
#include <math.h>
#include <sqlite3.h>

#include "ai/backend.h"
#include "common/ai_models.h"
#include "control/conf.h"
#include "common/database.h"
#include "common/math.h"
#include "common/tags.h"

#define DETECT "lighthouse-face-detect"
#define MATCH "lighthouse-face-match"
#define LOOK 1280                  // the long edge a photo is looked at with
#define SEEN 640                   // what the detector sees
#define ALIGNED 112                // what the matcher sees
#define NUMBERS 128
#define SAME 0.363f                // cosine likeness above which two faces are one person (the matcher's authors')
#define THUMB 96

typedef struct _face_t
{
  float x, y, w, h, score;         // fractions of the picture
  float marks[10];                 // eyes, nose, mouth corners, in pixels of the looked-at picture
} _face_t;

static sqlite3 *_db(void)
{
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_exec(db,
               "CREATE TABLE IF NOT EXISTS main.lighthouse_faces (id INTEGER PRIMARY KEY, imgid INTEGER, x REAL, y REAL,"
               " w REAL, h REAL, name TEXT NOT NULL DEFAULT '', numbers BLOB, thumb BLOB);"
               "CREATE TABLE IF NOT EXISTS main.lighthouse_faces_seen (imgid INTEGER PRIMARY KEY);",
               NULL, NULL, NULL);
  return db;
}

static dt_ai_context_t *_load(const char *id)
{
  dt_ai_environment_t *env = dt_ai_env_init(NULL);      // scanned afresh: the model may just have been downloaded
  dt_ai_context_t *ctx = env ? dt_ai_load_model(env, id, "model.onnx", DT_AI_PROVIDER_CONFIGURED) : NULL;
  if(env) dt_ai_env_destroy(env);
  return ctx;
}

// run `ctx` on a 3 x side x side picture; outputs[i] holds the i-th output, to be freed
static gboolean _run(dt_ai_context_t *ctx, float *input, const int side, float **outputs, const int max)
{
  const int n = dt_ai_get_output_count(ctx);
  if(n < 1 || n > max) return FALSE;
  dt_ai_tensor_t outs[16];
  int64_t shapes[16][4];
  gboolean ok = TRUE;
  for(int i = 0; i < n; i++)
  {
    const int nd = dt_ai_get_output_shape(ctx, i, shapes[i], 4);
    size_t count = 1;
    for(int d = 0; d < nd && d < 4; d++) count *= MAX(shapes[i][d], 1);
    outputs[i] = g_try_malloc(sizeof(float) * count);
    outs[i] = (dt_ai_tensor_t){ outputs[i], DT_AI_FLOAT, shapes[i], nd };
    ok = ok && nd > 0 && outputs[i];
  }
  int64_t shape[4] = { 1, 3, side, side };
  dt_ai_tensor_t in = { input, DT_AI_FLOAT, shape, 4 };
  return ok && dt_ai_run(ctx, &in, 1, outs, n) == 0;
}

// the value of the picture at (x, y), black outside it
static inline float _sample(const float *rgba, const int w, const int h, const float x, const float y, const int c)
{
  if(x < 0 || y < 0 || x > w - 1 || y > h - 1) return 0.0f;
  const int x0 = (int)x, y0 = (int)y, x1 = MIN(x0 + 1, w - 1), y1 = MIN(y0 + 1, h - 1);
  const float fx = x - x0, fy = y - y0;
  const float top = rgba[4 * ((size_t)y0 * w + x0) + c] * (1 - fx) + rgba[4 * ((size_t)y0 * w + x1) + c] * fx;
  const float bottom = rgba[4 * ((size_t)y1 * w + x0) + c] * (1 - fx) + rgba[4 * ((size_t)y1 * w + x1) + c] * fx;
  return CLIP(top * (1 - fy) + bottom * fy);
}

static int _likelier(const void *a, const void *b)
{
  const float d = ((const _face_t *)b)->score - ((const _face_t *)a)->score;
  return (d > 0) - (d < 0);
}

// YuNet: outputs are named cls, obj, bbox, kps for the strides 8, 16 and 32
static int _detect(dt_ai_context_t *ctx, const float *rgba, const int w, const int h, _face_t *found, const int max)
{
  float *input = g_try_malloc(sizeof(float) * 3 * SEEN * SEEN);
  float *outs[16] = { 0 };
  const float k = (float)MAX(w, h) / SEEN;      // the picture sits at the top left, the rest is black
  if(input)
    for(int c = 0; c < 3; c++)
      for(int y = 0; y < SEEN; y++)
        for(int x = 0; x < SEEN; x++)
          // blue, green, red, 0..255
          input[((size_t)c * SEEN + y) * SEEN + x] = 255.0f * _sample(rgba, w, h, (x + 0.5f) * k - 0.5f,
                                                                     (y + 0.5f) * k - 0.5f, 2 - c);
  GArray *all = g_array_new(FALSE, FALSE, sizeof(_face_t));
  if(input && _run(ctx, input, SEEN, outs, 16))
  {
    float *cls[3] = { 0 }, *obj[3] = { 0 }, *box[3] = { 0 }, *kps[3] = { 0 };
    for(int i = 0; i < dt_ai_get_output_count(ctx); i++)
    {
      const char *name = dt_ai_get_output_name(ctx, i);
      const char *under = name ? strchr(name, '_') : NULL;
      const int stride = under ? atoi(under + 1) : 0;
      const int s = stride == 8 ? 0 : stride == 16 ? 1 : stride == 32 ? 2 : -1;
      if(s < 0) continue;
      if(g_str_has_prefix(name, "cls")) cls[s] = outs[i];
      else if(g_str_has_prefix(name, "obj")) obj[s] = outs[i];
      else if(g_str_has_prefix(name, "bbox")) box[s] = outs[i];
      else if(g_str_has_prefix(name, "kps")) kps[s] = outs[i];
    }
    for(int s = 0; s < 3; s++)
    {
      const int stride = 8 << s, cols = SEEN / stride;
      if(!cls[s] || !obj[s] || !box[s] || !kps[s]) continue;
      for(int i = 0; i < cols * cols; i++)
      {
        const float score = sqrtf(CLIP(cls[s][i]) * CLIP(obj[s][i]));
        if(score < 0.8f) continue;
        const int col = i % cols, row = i / cols;
        const float cx = (col + box[s][4 * i]) * stride * k, cy = (row + box[s][4 * i + 1]) * stride * k;
        const float bw = expf(box[s][4 * i + 2]) * stride * k, bh = expf(box[s][4 * i + 3]) * stride * k;
        _face_t f = { (cx - bw / 2) / w, (cy - bh / 2) / h, bw / w, bh / h, score, { 0 } };
        for(int m = 0; m < 5; m++)
        {
          f.marks[2 * m] = (col + kps[s][10 * i + 2 * m]) * stride * k;
          f.marks[2 * m + 1] = (row + kps[s][10 * i + 2 * m + 1]) * stride * k;
        }
        // too small a face says nothing about who it is
        if(MAX(bw, bh) >= 36) g_array_append_val(all, f);
      }
    }
  }
  if(all->len > 1) qsort(all->data, all->len, sizeof(_face_t), _likelier);
  int n = 0;
  for(guint i = 0; i < all->len && n < max; i++)
  {
    const _face_t *f = &g_array_index(all, _face_t, i);
    gboolean taken = FALSE;
    for(int j = 0; j < n && !taken; j++)
    {
      const float ix = MAX(0.0f, MIN(f->x + f->w, found[j].x + found[j].w) - MAX(f->x, found[j].x));
      const float iy = MAX(0.0f, MIN(f->y + f->h, found[j].y + found[j].h) - MAX(f->y, found[j].y));
      taken = ix * iy > 0.3f * (f->w * f->h + found[j].w * found[j].h - ix * iy);
    }
    if(!taken) found[n++] = *f;
  }
  g_array_free(all, TRUE);
  for(int i = 0; i < 16; i++) g_free(outs[i]);
  g_free(input);
  return n;
}

// the 128 numbers of a face, after turning and scaling it so that eyes, nose and mouth are where the model expects them
static gboolean _numbers(dt_ai_context_t *ctx, const float *rgba, const int w, const int h, const _face_t *f,
                         float out[NUMBERS])
{
  static const float want[10] = { 38.2946f, 51.6963f, 73.5318f, 51.5014f, 56.0252f, 71.7366f,
                                  41.5493f, 92.3655f, 70.7299f, 92.2041f };
  // least squares fit of picture = [a -b; b a] * aligned + t
  float mx = 0, my = 0, ux = 0, uy = 0, num_a = 0, num_b = 0, den = 0;
  for(int m = 0; m < 5; m++)
  {
    mx += want[2 * m] / 5, my += want[2 * m + 1] / 5;
    ux += f->marks[2 * m] / 5, uy += f->marks[2 * m + 1] / 5;
  }
  for(int m = 0; m < 5; m++)
  {
    const float x = want[2 * m] - mx, y = want[2 * m + 1] - my, u = f->marks[2 * m] - ux, v = f->marks[2 * m + 1] - uy;
    num_a += x * u + y * v;
    num_b += x * v - y * u;
    den += x * x + y * y;
  }
  const float a = num_a / den, b = num_b / den;
  float *input = g_try_malloc(sizeof(float) * 3 * ALIGNED * ALIGNED);
  if(!input) return FALSE;
  for(int y = 0; y < ALIGNED; y++)
    for(int x = 0; x < ALIGNED; x++)
    {
      const float u = a * (x - mx) - b * (y - my) + ux, v = b * (x - mx) + a * (y - my) + uy;
      // red, green, blue, 0..255
      for(int c = 0; c < 3; c++) input[((size_t)c * ALIGNED + y) * ALIGNED + x] = 255.0f * _sample(rgba, w, h, u, v, c);
    }
  float *outs[1] = { 0 };
  const gboolean ok = _run(ctx, input, ALIGNED, outs, 1);
  if(ok)
  {
    float len = 0;
    for(int i = 0; i < NUMBERS; i++) len += outs[0][i] * outs[0][i];
    len = sqrtf(MAX(len, 1e-12f));
    for(int i = 0; i < NUMBERS; i++) out[i] = outs[0][i] / len;
  }
  g_free(outs[0]);
  g_free(input);
  return ok;
}

static cairo_status_t _png_add(void *closure, const unsigned char *data, unsigned int length)
{
  g_byte_array_append(closure, data, length);
  return CAIRO_STATUS_SUCCESS;
}

// a small square picture of the face, with a little room around it
static GByteArray *_thumb(const float *rgba, const int w, const int h, const _face_t *f)
{
  const float cx = (f->x + f->w / 2) * w, cy = (f->y + f->h / 2) * h, side = 1.3f * MAX(f->w * w, f->h * h);
  cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, THUMB, THUMB);
  uint8_t *data = cairo_image_surface_get_data(s);
  const int stride = cairo_image_surface_get_stride(s);
  for(int y = 0; y < THUMB; y++)
    for(int x = 0; x < THUMB; x++)
    {
      uint32_t pixel = 0;
      for(int c = 0; c < 3; c++)
      {
        // the average of a few points, so that a large face does not come out jagged
        float sum = 0;
        for(int j = 0; j < 9; j++)
          sum += _sample(rgba, w, h, cx + side * ((x + (j % 3 + 0.5f) / 3) / THUMB - 0.5f),
                         cy + side * ((y + (j / 3 + 0.5f) / 3) / THUMB - 0.5f), c);
        pixel = (pixel << 8) | (uint32_t)lroundf(255.0f * sum / 9);
      }
      memcpy(data + (size_t)y * stride + 4 * x, &pixel, 4);
    }
  cairo_surface_mark_dirty(s);
  GByteArray *png = g_byte_array_new();
  cairo_surface_write_to_png_stream(s, _png_add, png);
  cairo_surface_destroy(s);
  return png;
}

static gboolean _ready(void)
{
  return dt_matte_have_model(DETECT) && dt_matte_have_model(MATCH);
}

static int _seen(sqlite3 *db, const int imgid)
{
  sqlite3_stmt *st = NULL;
  sqlite3_prepare_v2(db, "SELECT 1 FROM main.lighthouse_faces_seen WHERE imgid = ?1", -1, &st, NULL);
  sqlite3_bind_int(st, 1, imgid);
  const int seen = sqlite3_step(st) == SQLITE_ROW;
  sqlite3_finalize(st);
  return seen;
}

static char *_scan(JsonArray *ids, char **err)
{
  if(!_ready())
  {
    _err(err, "the face models are not downloaded: call faces with action download first");
    return NULL;
  }
  dt_conf_set_bool("plugins/ai/enabled", TRUE);     // AI starts switched off; asking for faces is asking for it
  dt_ai_registry_set_enabled(TRUE);
  sqlite3 *db = _db();
  dt_ai_context_t *detect = NULL, *match = NULL;
  int found = 0, failed = 0;
  for(guint i = 0; ids && i < json_array_get_length(ids); i++)
  {
    const int imgid = json_array_get_int_element(ids, i);
    if(_seen(db, imgid)) continue;
    if(!detect) detect = _load(DETECT);
    if(!match) match = _load(MATCH);
    if(!detect || !match)
    {
      _err(err, "the face models could not be read");
      break;
    }
    int w = 0, h = 0;
    char *why = NULL;
    float *rgba = dt_bridge_render_rgba(imgid, LOOK, &w, &h, &why);
    g_free(why);
    if(!rgba)
    {
      failed++;      // not marked as seen: its file may be back later
      continue;
    }
    _face_t faces[40];
    const int n = _detect(detect, rgba, w, h, faces, G_N_ELEMENTS(faces));
    for(int k = 0; k < n; k++)
    {
      float numbers[NUMBERS];
      if(!_numbers(match, rgba, w, h, &faces[k], numbers)) continue;
      GByteArray *thumb = _thumb(rgba, w, h, &faces[k]);
      sqlite3_stmt *st = NULL;
      sqlite3_prepare_v2(db, "INSERT INTO main.lighthouse_faces (imgid, x, y, w, h, numbers, thumb)"
                             " VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)", -1, &st, NULL);
      sqlite3_bind_int(st, 1, imgid);
      sqlite3_bind_double(st, 2, faces[k].x);
      sqlite3_bind_double(st, 3, faces[k].y);
      sqlite3_bind_double(st, 4, faces[k].w);
      sqlite3_bind_double(st, 5, faces[k].h);
      sqlite3_bind_blob(st, 6, numbers, sizeof(numbers), SQLITE_TRANSIENT);
      sqlite3_bind_blob(st, 7, thumb->data, thumb->len, SQLITE_TRANSIENT);
      if(sqlite3_step(st) == SQLITE_DONE) found++;
      sqlite3_finalize(st);
      g_byte_array_free(thumb, TRUE);
    }
    dt_free_align(rgba);
    sqlite3_stmt *st = NULL;
    sqlite3_prepare_v2(db, "INSERT OR IGNORE INTO main.lighthouse_faces_seen VALUES (?1)", -1, &st, NULL);
    sqlite3_bind_int(st, 1, imgid);
    sqlite3_step(st);
    sqlite3_finalize(st);
  }
  if(detect) dt_ai_unload_model(detect);
  if(match) dt_ai_unload_model(match);
  if(err && *err) return NULL;
  return g_strdup_printf("{\"found\":%d,\"failed\":%d}", found, failed);
}

typedef struct _person_t
{
  char *name;
  float middle[NUMBERS];       // the sum of its faces' numbers
  GArray *faces;               // ids
  GArray *images;
} _person_t;

static float _likeness(const _person_t *p, const float *numbers)
{
  float dot = 0, len = 0;
  for(int i = 0; i < NUMBERS; i++)
  {
    dot += p->middle[i] * numbers[i];
    len += p->middle[i] * p->middle[i];
  }
  return dot / sqrtf(MAX(len, 1e-12f));
}

static int _more_photos(gconstpointer a, gconstpointer b)
{
  const _person_t *pa = *(_person_t *const *)a, *pb = *(_person_t *const *)b;
  if(!*pa->name != !*pb->name) return !*pa->name ? 1 : -1;     // those with a name first
  return (int)pb->faces->len - (int)pa->faces->len;
}

static char *_groups(void)
{
  sqlite3 *db = _db();
  GPtrArray *people = g_ptr_array_new();
  sqlite3_stmt *st = NULL;
  // named faces first: the unnamed ones can then join them
  sqlite3_prepare_v2(db, "SELECT f.id, f.imgid, f.name, f.numbers FROM main.lighthouse_faces AS f"
                         " JOIN main.images AS i ON i.id = f.imgid ORDER BY f.name = '', f.id", -1, &st, NULL);
  while(sqlite3_step(st) == SQLITE_ROW)
  {
    const int id = sqlite3_column_int(st, 0), imgid = sqlite3_column_int(st, 1);
    const char *name = (const char *)sqlite3_column_text(st, 2);
    const float *numbers = sqlite3_column_blob(st, 3);
    if(!numbers || sqlite3_column_bytes(st, 3) != sizeof(float) * NUMBERS) continue;
    _person_t *best = NULL;
    float best_like = SAME;
    for(guint i = 0; i < people->len; i++)
    {
      _person_t *p = g_ptr_array_index(people, i);
      if(name && *name)
      {
        if(!strcmp(p->name, name)) best = p, best_like = 2;
        continue;
      }
      const float like = _likeness(p, numbers);
      if(like > best_like) best = p, best_like = like;
    }
    if(!best)
    {
      best = g_new0(_person_t, 1);
      best->name = g_strdup(name ? name : "");
      best->faces = g_array_new(FALSE, FALSE, sizeof(int));
      best->images = g_array_new(FALSE, FALSE, sizeof(int));
      g_ptr_array_add(people, best);
    }
    for(int i = 0; i < NUMBERS; i++) best->middle[i] += numbers[i];
    g_array_append_val(best->faces, id);
    g_array_append_val(best->images, imgid);
  }
  sqlite3_finalize(st);
  g_ptr_array_sort(people, _more_photos);

  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  sqlite3_prepare_v2(db, "SELECT thumb FROM main.lighthouse_faces WHERE id = ?1", -1, &st, NULL);
  for(guint i = 0; i < people->len; i++)
  {
    _person_t *p = g_ptr_array_index(people, i);
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "name");
    json_builder_add_string_value(b, p->name);
    json_builder_set_member_name(b, "faces");
    json_builder_begin_array(b);
    for(guint k = 0; k < p->faces->len; k++)
    {
      const int id = g_array_index(p->faces, int, k);
      json_builder_begin_object(b);
      json_builder_set_member_name(b, "face");
      json_builder_add_int_value(b, id);
      json_builder_set_member_name(b, "imgid");
      json_builder_add_int_value(b, g_array_index(p->images, int, k));
      // a few pictures tell who it is
      if(k < 4)
      {
        sqlite3_reset(st);
        sqlite3_bind_int(st, 1, id);
        if(sqlite3_step(st) == SQLITE_ROW)
        {
          gchar *text = g_base64_encode(sqlite3_column_blob(st, 0), sqlite3_column_bytes(st, 0));
          json_builder_set_member_name(b, "thumb");
          json_builder_add_string_value(b, text);
          g_free(text);
        }
      }
      json_builder_end_object(b);
    }
    json_builder_end_array(b);
    json_builder_end_object(b);
    g_free(p->name);
    g_array_free(p->faces, TRUE);
    g_array_free(p->images, TRUE);
    g_free(p);
  }
  sqlite3_finalize(st);
  g_ptr_array_free(people, TRUE);
  json_builder_end_array(b);
  JsonNode *root = json_builder_get_root(b);
  char *out = json_to_string(root, FALSE);
  json_node_free(root);
  g_object_unref(b);
  return out;
}

static void _keyword(const char *name, const int imgid, const gboolean on)
{
  if(!name || !*name) return;
  gchar *word = g_strconcat("people|", name, NULL);
  guint tag = 0;
  if(dt_tag_new(word, &tag))
  {
    if(on) dt_tag_attach(tag, imgid, FALSE, FALSE);
    else dt_tag_detach(tag, imgid, FALSE, FALSE);
  }
  g_free(word);
}

static char *_name(JsonArray *faces, const char *name, char **err)
{
  if(!faces || !json_array_get_length(faces))
  {
    _err(err, "faces: naming needs 'faces'");
    return NULL;
  }
  gchar *clean = g_strstrip(g_strdup(name ? name : ""));
  g_strdelimit(clean, "|,", ' ');
  sqlite3 *db = _db();
  int changed = 0;
  for(guint i = 0; i < json_array_get_length(faces); i++)
  {
    const int id = json_array_get_int_element(faces, i);
    sqlite3_stmt *st = NULL;
    sqlite3_prepare_v2(db, "SELECT imgid, name FROM main.lighthouse_faces WHERE id = ?1", -1, &st, NULL);
    sqlite3_bind_int(st, 1, id);
    int imgid = 0;
    gchar *was = NULL;
    if(sqlite3_step(st) == SQLITE_ROW)
    {
      imgid = sqlite3_column_int(st, 0);
      was = g_strdup((const char *)sqlite3_column_text(st, 1));
    }
    sqlite3_finalize(st);
    if(imgid > 0)
    {
      sqlite3_prepare_v2(db, "UPDATE main.lighthouse_faces SET name = ?2 WHERE id = ?1", -1, &st, NULL);
      sqlite3_bind_int(st, 1, id);
      sqlite3_bind_text(st, 2, clean, -1, SQLITE_TRANSIENT);
      sqlite3_step(st);
      sqlite3_finalize(st);
      // the old name stays on the photo while another face in it still has it
      if(was && *was && strcmp(was, clean))
      {
        sqlite3_prepare_v2(db, "SELECT 1 FROM main.lighthouse_faces WHERE imgid = ?1 AND name = ?2", -1, &st, NULL);
        sqlite3_bind_int(st, 1, imgid);
        sqlite3_bind_text(st, 2, was, -1, SQLITE_TRANSIENT);
        const gboolean still = sqlite3_step(st) == SQLITE_ROW;
        sqlite3_finalize(st);
        if(!still) _keyword(was, imgid, FALSE);
      }
      _keyword(clean, imgid, TRUE);
      changed++;
    }
    g_free(was);
  }
  g_free(clean);
  return g_strdup_printf("{\"changed\":%d}", changed);
}

static void _quiet_progress(const char *id, const double progress, gpointer data)
{
}

char *dt_bridge_faces_json(const char *action, void *imgids_jsonarray, void *faces_jsonarray, const char *name,
                           char **err)
{
  if(!action || !*action || !strcmp(action, "status"))
    return g_strdup_printf("{\"ready\":%s}", _ready() ? "true" : "false");
  if(!strcmp(action, "download"))
    return dt_matte_download(DETECT, _quiet_progress, err) && dt_matte_download(MATCH, _quiet_progress, err)
             ? g_strdup("{\"ready\":true}") : NULL;
  if(!strcmp(action, "scan")) return _scan(imgids_jsonarray, err);
  if(!strcmp(action, "groups")) return _groups();
  if(!strcmp(action, "name")) return _name(faces_jsonarray, name, err);
  _err(err, "faces: unknown action '%s'", action);
  return NULL;
}

#else

char *dt_bridge_faces_json(const char *action, void *imgids_jsonarray, void *faces_jsonarray, const char *name,
                           char **err)
{
  _err(err, "this engine was built without AI support");
  return NULL;
}

#endif
