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

#ifndef _WIN32
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>
#endif
#include <png.h>
#include <setjmp.h>
#include "mcp/dt_bridge.h"
#include "mcp/dt_bridge_matte.h"
#include "mcp/mcp_reach.h"
#include "mcp/mcp_proof.h"
#include "mcp/mcp_dust.h"
#include "mcp/mcp_jsonrpc.h"

#include "common/colorspaces.h"
#include "common/colorspaces_inline_conversions.h"
#include "common/darktable.h"
#include "control/conf.h"
#include "common/database.h"
#include "common/debug.h"
#include "common/film.h"
#include "common/variables.h"
#include "common/image.h"
#include "common/image_cache.h"
#include "common/datetime.h"
#include "common/gpx.h"
#include "common/colorlabels.h"
#include "common/ratings.h"
#include "views/view.h"
#include "common/introspection.h"
#include "common/iop_order.h"
#include "common/illuminants.h"
#include "common/history.h"
#include "common/file_location.h"
#include "common/exif.h"
#include "common/history_snapshot.h"
#include "common/styles.h"
#include "common/metadata.h"
#include "common/tags.h"
#include "common/usermanual_url.h"
#include "develop/develop.h"
#include "develop/imageop.h"
#include "develop/pixelpipe.h"
#include "common/mipmap_cache.h"
#include "imageio/imageio_common.h"
#include "imageio/imageio_jpeg.h"
#include "imageio/imageio_module.h"

#include <cairo/cairo.h>
#include <json-glib/json-glib.h>
#include <glib/gstdio.h>
#include <stdio.h>
#include <jpeglib.h>
#include <limits.h>
#include <time.h>
#include <utime.h>
#include <sqlite3.h>
#include <stdlib.h>
#include <string.h>

// ---------------------------------------------------------------------------
// small helpers
// ---------------------------------------------------------------------------

// when set, every tool that would change the library refuses instead
static gboolean _read_only = FALSE;

guint64 dt_bridge_db_version(void)
{
  if(!darktable.db) return 0;
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_stmt *st = NULL;
  guint64 v = 0;
  if(sqlite3_prepare_v2(db, "PRAGMA data_version", -1, &st, NULL) == SQLITE_OK
     && sqlite3_step(st) == SQLITE_ROW)
    v = (guint64)sqlite3_column_int64(st, 0);
  sqlite3_finalize(st);
  return v;
}

gboolean dt_bridge_read_only(void)
{
  return _read_only;
}

void dt_bridge_set_read_only(const gboolean on)
{
  _read_only = on;
}

static void _seterr(char **err, const char *fmt, ...)
{
  if(!err) return;
  va_list ap;
  va_start(ap, fmt);
  *err = g_strdup_vprintf(fmt, ap);
  va_end(ap);
}

static uint8_t *_hex_to_bytes(const char *hex, size_t *outlen)
{
  if(!hex) return NULL;
  const size_t n = strlen(hex);
  if(n % 2) return NULL;
  const size_t bl = n / 2;
  uint8_t *b = g_malloc(bl ? bl : 1);
  for(size_t i = 0; i < bl; i++)
  {
    const int hi = g_ascii_xdigit_value(hex[2 * i]);
    const int lo = g_ascii_xdigit_value(hex[2 * i + 1]);
    if(hi < 0 || lo < 0)
    {
      g_free(b);
      return NULL;
    }
    b[i] = (uint8_t)((hi << 4) | lo);
  }
  *outlen = bl;
  return b;
}

static char *_bytes_to_hex(const uint8_t *b, size_t n)
{
  char *s = g_malloc(2 * n + 1);
  static const char hexd[] = "0123456789abcdef";
  for(size_t i = 0; i < n; i++)
  {
    s[2 * i] = hexd[b[i] >> 4];
    s[2 * i + 1] = hexd[b[i] & 0xf];
  }
  s[2 * n] = '\0';
  return s;
}

static dt_iop_module_so_t *_find_so(const char *op)
{
  if(!op) return NULL;
  return dt_iop_get_module_so(op);
}

// full usermanual URL for a module op, or NULL (caller frees)
static char *_doc_url(const char *op)
{
  const char *topic = dt_get_help_url(op); // pointer into a static table; do not free
  return topic ? dt_get_manual_url(topic) : NULL;
}

static void _add_doc_url(JsonBuilder *b, const char *op)
{
  char *url = _doc_url(op);
  if(url)
  {
    json_builder_set_member_name(b, "doc_url");
    json_builder_add_string_value(b, url);
    g_free(url);
  }
}

static const char *_type_name(dt_introspection_type_t t)
{
  switch(t)
  {
    case DT_INTROSPECTION_TYPE_FLOAT:  return "float";
    case DT_INTROSPECTION_TYPE_DOUBLE: return "double";
    case DT_INTROSPECTION_TYPE_INT:    return "int";
    case DT_INTROSPECTION_TYPE_UINT:   return "uint";
    case DT_INTROSPECTION_TYPE_INT8:   return "int8";
    case DT_INTROSPECTION_TYPE_UINT8:  return "uint8";
    case DT_INTROSPECTION_TYPE_SHORT:  return "short";
    case DT_INTROSPECTION_TYPE_USHORT: return "ushort";
    case DT_INTROSPECTION_TYPE_BOOL:   return "bool";
    case DT_INTROSPECTION_TYPE_ENUM:   return "enum";
    default:                           return "other";
  }
}

// is this a flat scalar leaf we can read/write generically?
static gboolean _is_scalar(dt_introspection_type_t t)
{
  switch(t)
  {
    case DT_INTROSPECTION_TYPE_FLOAT:
    case DT_INTROSPECTION_TYPE_DOUBLE:
    case DT_INTROSPECTION_TYPE_INT:
    case DT_INTROSPECTION_TYPE_UINT:
    case DT_INTROSPECTION_TYPE_INT8:
    case DT_INTROSPECTION_TYPE_UINT8:
    case DT_INTROSPECTION_TYPE_SHORT:
    case DT_INTROSPECTION_TYPE_USHORT:
    case DT_INTROSPECTION_TYPE_BOOL:
    case DT_INTROSPECTION_TYPE_ENUM:
      return TRUE;
    default:
      return FALSE;
  }
}

// read the scalar at p (of introspection type t) and add it to the builder
static void _add_value(JsonBuilder *b, dt_introspection_field_t *f, const void *p)
{
  switch(f->header.type)
  {
    case DT_INTROSPECTION_TYPE_FLOAT:
      json_builder_add_double_value(b, *(const float *)p);
      break;
    case DT_INTROSPECTION_TYPE_DOUBLE:
      json_builder_add_double_value(b, *(const double *)p);
      break;
    case DT_INTROSPECTION_TYPE_INT:
      json_builder_add_int_value(b, *(const int *)p);
      break;
    case DT_INTROSPECTION_TYPE_UINT:
      json_builder_add_int_value(b, *(const unsigned int *)p);
      break;
    case DT_INTROSPECTION_TYPE_INT8:
      json_builder_add_int_value(b, *(const int8_t *)p);
      break;
    case DT_INTROSPECTION_TYPE_UINT8:
      json_builder_add_int_value(b, *(const uint8_t *)p);
      break;
    case DT_INTROSPECTION_TYPE_SHORT:
      json_builder_add_int_value(b, *(const short *)p);
      break;
    case DT_INTROSPECTION_TYPE_USHORT:
      json_builder_add_int_value(b, *(const unsigned short *)p);
      break;
    case DT_INTROSPECTION_TYPE_BOOL:
      json_builder_add_boolean_value(b, (*(const gboolean *)p) != 0);
      break;
    case DT_INTROSPECTION_TYPE_ENUM:
    {
      const int v = *(const int *)p;
      const char *name = NULL;
      for(dt_introspection_type_enum_tuple_t *e = f->Enum.values; e && e->name; e++)
        if(e->value == v) { name = e->name; break; }
      if(name) json_builder_add_string_value(b, name);
      else     json_builder_add_int_value(b, v);
      break;
    }
    default:
      json_builder_add_null_value(b);
      break;
  }
}

// write default value of a scalar field into blob at p
static void _write_default(dt_introspection_field_t *f, void *p)
{
  switch(f->header.type)
  {
    case DT_INTROSPECTION_TYPE_FLOAT:  *(float *)p = f->Float.Default; break;
    case DT_INTROSPECTION_TYPE_DOUBLE: *(double *)p = f->Double.Default; break;
    case DT_INTROSPECTION_TYPE_INT:    *(int *)p = f->Int.Default; break;
    case DT_INTROSPECTION_TYPE_UINT:   *(unsigned int *)p = f->UInt.Default; break;
    case DT_INTROSPECTION_TYPE_INT8:   *(int8_t *)p = f->Int8.Default; break;
    case DT_INTROSPECTION_TYPE_UINT8:  *(uint8_t *)p = f->UInt8.Default; break;
    case DT_INTROSPECTION_TYPE_SHORT:  *(short *)p = f->Short.Default; break;
    case DT_INTROSPECTION_TYPE_USHORT: *(unsigned short *)p = f->UShort.Default; break;
    case DT_INTROSPECTION_TYPE_BOOL:   *(gboolean *)p = f->Bool.Default; break;
    case DT_INTROSPECTION_TYPE_ENUM:   *(int *)p = f->Enum.Default; break;
    default: break;
  }
}

// the bounds module_schema publishes. a field whose source carries no range
// comment gets its type's full range (introspection.h:77), so this only ever
// rejects what a module actually declares out of bounds
static gboolean _num_in_range(dt_introspection_field_t *f, const double num,
                              double *lo, double *hi)
{
  *lo = 0.0;
  *hi = 0.0;
  switch(f->header.type)
  {
    case DT_INTROSPECTION_TYPE_FLOAT:
      // a module's own default may lie outside what its slider offers (borders: -1 for the photo's own shape)
      *lo = f->Float.Min;  *hi = f->Float.Max;
      if((float)num == f->Float.Default) return TRUE;
      break;
    case DT_INTROSPECTION_TYPE_DOUBLE: *lo = f->Double.Min; *hi = f->Double.Max; break;
    case DT_INTROSPECTION_TYPE_INT:    *lo = f->Int.Min;    *hi = f->Int.Max;    break;
    case DT_INTROSPECTION_TYPE_UINT:   *lo = f->UInt.Min;   *hi = f->UInt.Max;   break;
    case DT_INTROSPECTION_TYPE_INT8:   *lo = f->Int8.Min;   *hi = f->Int8.Max;   break;
    case DT_INTROSPECTION_TYPE_UINT8:  *lo = f->UInt8.Min;  *hi = f->UInt8.Max;  break;
    case DT_INTROSPECTION_TYPE_SHORT:  *lo = f->Short.Min;  *hi = f->Short.Max;  break;
    case DT_INTROSPECTION_TYPE_USHORT: *lo = f->UShort.Min; *hi = f->UShort.Max; break;
    default: return TRUE;   // bool and enum carry no range
  }
  return num >= *lo && num <= *hi;
}

static void _write_num(dt_introspection_field_t *f, void *p, double num)
{
  switch(f->header.type)
  {
    case DT_INTROSPECTION_TYPE_FLOAT:  *(float *)p = (float)num; break;
    case DT_INTROSPECTION_TYPE_DOUBLE: *(double *)p = num; break;
    case DT_INTROSPECTION_TYPE_INT:    *(int *)p = (int)num; break;
    case DT_INTROSPECTION_TYPE_UINT:   *(unsigned int *)p = (unsigned int)num; break;
    case DT_INTROSPECTION_TYPE_INT8:   *(int8_t *)p = (int8_t)num; break;
    case DT_INTROSPECTION_TYPE_UINT8:  *(uint8_t *)p = (uint8_t)num; break;
    case DT_INTROSPECTION_TYPE_SHORT:  *(short *)p = (short)num; break;
    case DT_INTROSPECTION_TYPE_USHORT: *(unsigned short *)p = (unsigned short)num; break;
    case DT_INTROSPECTION_TYPE_BOOL:   *(gboolean *)p = (num != 0.0); break;
    case DT_INTROSPECTION_TYPE_ENUM:   *(int *)p = (int)num; break;
    default: break;
  }
}

static char *_builder_to_string(JsonBuilder *b)
{
  JsonNode *root = json_builder_get_root(b);
  JsonGenerator *gen = json_generator_new();
  json_generator_set_root(gen, root);
  gchar *out = json_generator_to_data(gen, NULL);
  g_object_unref(gen);
  json_node_unref(root);
  return out;
}

// ---------------------------------------------------------------------------
// public API
// ---------------------------------------------------------------------------

char *dt_bridge_list_modules_json(void)
{
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  for(GList *m = darktable.iop; m; m = g_list_next(m))
  {
    dt_iop_module_so_t *so = (dt_iop_module_so_t *)m->data;
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "operation");
    json_builder_add_string_value(b, so->op);
    json_builder_set_member_name(b, "version");
    json_builder_add_int_value(b, so->version ? so->version() : -1);
    json_builder_set_member_name(b, "have_introspection");
    json_builder_add_boolean_value(b, so->have_introspection);
    _add_doc_url(b, so->op);
    json_builder_end_object(b);
  }
  json_builder_end_array(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

char *dt_bridge_module_schema_json(const char *op, char **err)
{
  dt_iop_module_so_t *so = _find_so(op);
  if(!so)
  {
    _seterr(err, "unknown module operation '%s'", op ? op : "(null)");
    return NULL;
  }
  if(!so->have_introspection || !so->get_introspection || !so->get_introspection_linear)
  {
    _seterr(err, "module '%s' has no introspection", op);
    return NULL;
  }

  dt_introspection_t *intro = so->get_introspection();
  dt_introspection_field_t *lin = so->get_introspection_linear();

  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "operation");
  json_builder_add_string_value(b, so->op);
  json_builder_set_member_name(b, "params_version");
  json_builder_add_int_value(b, intro->params_version);
  json_builder_set_member_name(b, "params_size");
  json_builder_add_int_value(b, (gint64)intro->size);
  _add_doc_url(b, so->op);
  json_builder_set_member_name(b, "fields");
  json_builder_begin_array(b);

  for(dt_introspection_field_t *f = lin;
      f && f->header.type != DT_INTROSPECTION_TYPE_NONE; f++)
  {
    if(!_is_scalar(f->header.type)) continue;  // skip root struct / arrays / unions
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "name");
    json_builder_add_string_value(b, f->header.field_name);
    json_builder_set_member_name(b, "type");
    json_builder_add_string_value(b, _type_name(f->header.type));
    json_builder_set_member_name(b, "offset");
    json_builder_add_int_value(b, (gint64)f->header.offset);
    switch(f->header.type)
    {
      case DT_INTROSPECTION_TYPE_FLOAT:
        json_builder_set_member_name(b, "min");
        json_builder_add_double_value(b, f->Float.Min);
        json_builder_set_member_name(b, "max");
        json_builder_add_double_value(b, f->Float.Max);
        json_builder_set_member_name(b, "default");
        json_builder_add_double_value(b, f->Float.Default);
        break;
      case DT_INTROSPECTION_TYPE_INT:
        json_builder_set_member_name(b, "min");
        json_builder_add_int_value(b, f->Int.Min);
        json_builder_set_member_name(b, "max");
        json_builder_add_int_value(b, f->Int.Max);
        json_builder_set_member_name(b, "default");
        json_builder_add_int_value(b, f->Int.Default);
        break;
      case DT_INTROSPECTION_TYPE_UINT:
        json_builder_set_member_name(b, "min");
        json_builder_add_int_value(b, f->UInt.Min);
        json_builder_set_member_name(b, "max");
        json_builder_add_int_value(b, f->UInt.Max);
        json_builder_set_member_name(b, "default");
        json_builder_add_int_value(b, f->UInt.Default);
        break;
      case DT_INTROSPECTION_TYPE_BOOL:
        json_builder_set_member_name(b, "default");
        json_builder_add_boolean_value(b, f->Bool.Default != 0);
        break;
      case DT_INTROSPECTION_TYPE_ENUM:
        json_builder_set_member_name(b, "default");
        json_builder_add_int_value(b, f->Enum.Default);
        json_builder_set_member_name(b, "values");
        json_builder_begin_array(b);
        for(dt_introspection_type_enum_tuple_t *e = f->Enum.values; e && e->name; e++)
        {
          json_builder_begin_object(b);
          json_builder_set_member_name(b, "name");
          json_builder_add_string_value(b, e->name);
          json_builder_set_member_name(b, "value");
          json_builder_add_int_value(b, e->value);
          json_builder_end_object(b);
        }
        json_builder_end_array(b);
        break;
      default: break;
    }
    json_builder_end_object(b);
  }

  json_builder_end_array(b);
  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// write a { field: value, ... } object for all scalar fields of `blob`
// the colour temperature of the picture as it was shot, in K: what the white balance has to be set to for the
// color calibration module to leave the picture alone. A picture without camera coefficients (a JPEG, a PNG)
// has the pipeline's own white, D50 at 5003 K.
static float _as_shot_cct(const dt_image_t *img)
{
  float x = 0.f, y = 0.f;
  if(img && dt_image_is_raw(img))
  {
    const dt_aligned_pixel_t ratios = { 1.f, 1.f, 1.f, 1.f };
    if(find_illuminant_xy_from_as_shot_coeffs(img, ratios, &x, &y))
    {
      const float t = xy_to_CCT(x, y);
      if(isfinite(t)) return CLAMP(t, 2000.f, 25000.f);
    }
  }
  return 5003.f;
}

// the exposure a module starts with on this picture: the scene-referred workflow lifts a raw file by 0.7 EV (plus what a
// DNG asks for) in the first instance, which is what the unedited picture looks like. Same rule as exposure.c reload_defaults.
static float _default_exposure(const dt_image_t *img, const int multi_priority)
{
  if(img && multi_priority == 0 && dt_image_is_rawprepare_supported(img) && dt_is_scene_referred())
    return (dt_image_is_monochrome(img) ? 0.0f : 0.7f) + img->dng_baseline_exposure;
  return 0.0f;
}

// what a history item needs to say its fields the way the clients' sliders do
typedef struct
{
  float as_shot;                // _as_shot_cct, or 0 for none
  float exposure_default;       // _default_exposure of the first instance
  int multi_priority;
  gboolean valid;
  gboolean sideways;     // the photo is shown turned a quarter: see _sideways()
} _slider_ctx_t;

// the pipeline's own white: what a second white balance instance (a mask's) counts from, since the first one has
// already brought the picture to it
#define PIPE_WHITE_CCT 5003.f

// "rel_temperature" is the temperature slider of the clients: 6500 means the picture as shot, and a step up or down
// warms or cools it by the same amount (in mired, the scale the eye follows) as a step in daylight Kelvin would from 6500
#define REL_TEMPERATURE_NEUTRAL 6500.0

static double _rel_to_abs_temperature(const double rel, const float as_shot)
{
  const double mired = 1e6 / as_shot + 1e6 / rel - 1e6 / REL_TEMPERATURE_NEUTRAL;
  return CLAMP(mired > 0.0 ? 1e6 / mired : 25000.0, 1667.0, 25000.0);
}

static double _abs_to_rel_temperature(const double abs_k, const float as_shot)
{
  const double mired = 1e6 / REL_TEMPERATURE_NEUTRAL + 1e6 / abs_k - 1e6 / as_shot;
  return CLAMP(mired > 0.0 ? 1e6 / mired : 25000.0, 100.0, 100000.0);
}

// the clients' tint slider is a step off the daylight line, across it: positive says the light was greener, so the
// correction turns the picture towards magenta. 3000 steps are one unit of CIE 1960 (u, v), the scale Adobe's tint uses
#define TINT_PER_DUV 3000.0
#define TINT_LIMIT 150.0

// the daylight white at `t` K in CIE 1960 (u, v), with the black body one below the daylight range
static void _locus_uv(const float t, double *u, double *v)
{
  float x = 0.f, y = 0.f;
  CCT_to_xy_daylight(t, &x, &y);
  if(x == 0.f || y == 0.f) CCT_to_xy_blackbody(t, &x, &y);
  const double d = -2.0 * x + 12.0 * y + 3.0;
  *u = 4.0 * x / d;
  *v = 6.0 * y / d;
}

// the daylight point at `t` and the unit vector across the line there, towards green
static void _locus_frame(const float t, double *u, double *v, double *nu, double *nv)
{
  // step inwards from the top end, and stay on one side of 4000 K where the two curves meet
  const float step = (t > 24000.f || (t < 4000.f && t > 3960.f)) ? -20.f : 20.f;
  double u1, v1;
  _locus_uv(t, u, v);
  _locus_uv(t + step, &u1, &v1);
  const double du = (u1 - *u) * (step > 0 ? 1 : -1), dv = (v1 - *v) * (step > 0 ? 1 : -1);
  const double len = hypot(du, dv);
  // u falls as the temperature rises, so (dv, -du) points up in v
  *nu = len > 0.0 ? dv / len : 0.0;
  *nv = len > 0.0 ? -du / len : 1.0;
  if(*nv < 0.0) { *nu = -*nu; *nv = -*nv; }
}

static void _tinted_white(const float t, const double tint, float *x, float *y)
{
  double u, v, nu, nv;
  _locus_frame(t, &u, &v, &nu, &nv);
  u += nu * tint / TINT_PER_DUV;
  v += nv * tint / TINT_PER_DUV;
  const double d = 2.0 * u - 8.0 * v + 4.0;
  *x = 3.0 * u / d;
  *y = 2.0 * v / d;
}

// the tint of a custom white that _tinted_white() made for `t`; FALSE for any other white
static gboolean _tint_of_white(const float t, const float x, const float y, double *tint)
{
  const double d = -2.0 * x + 12.0 * y + 3.0;
  if(t < 1667.f || t > 25000.f || d <= 0.0) return FALSE;
  double u, v, nu, nv;
  _locus_frame(t, &u, &v, &nu, &nv);
  const double du = 4.0 * x / d - u, dv = 6.0 * y / d - v;
  const double across = du * nu + dv * nv, along = dv * nu - du * nv;
  *tint = round(across * TINT_PER_DUV * 100.0) / 100.0;
  return fabs(along) < 3e-4 && fabs(*tint) <= TINT_LIMIT + 1.0;
}

// with `as_shot` (> 0, see _as_shot_cct), a color calibration set to a daylight temperature also reports that temperature as "rel_temperature"
// whether the photo is shown turned a quarter from how the sensor holds it. the perspective module works on the
// latter, so its vertical and horizontal lens shift change places for the clients, who mean what they see
static gboolean _turned_sideways(int orientation, const int exif)
{
  if(orientation < 0) orientation = exif;       // the flip module's "as the file says"
  return orientation >= 0 && (orientation & ORIENTATION_SWAP_XY) != 0;
}

static gboolean _sideways(const dt_imgid_t imgid)
{
  int exif = 0, chosen = -1;
  const dt_image_t *img = dt_image_cache_get(imgid, 'r');
  if(img)
  {
    exif = img->orientation;
    dt_image_cache_read_release(img);
  }
  sqlite3_stmt *st = NULL;
  if(sqlite3_prepare_v2(dt_database_get(darktable.db),
                        "SELECT op_params, enabled FROM main.history WHERE imgid = ?1 AND operation = 'flip'"
                        " AND num < IFNULL((SELECT history_end FROM main.images WHERE id = ?1), 2147483647)"
                        " ORDER BY num DESC LIMIT 1", -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    if(sqlite3_step(st) == SQLITE_ROW && sqlite3_column_int(st, 1)
       && sqlite3_column_bytes(st, 0) >= (int)sizeof(int32_t))
      memcpy(&chosen, sqlite3_column_blob(st, 0), sizeof(int32_t));
    sqlite3_finalize(st);
  }
  return _turned_sideways(chosen, exif);
}

// returns TRUE when the module holds settings the fields cannot carry (a list of points or of shapes)
static gboolean _write_fields_object(dt_iop_module_so_t *so, const void *blob,
                                     JsonBuilder *b, const _slider_ctx_t *ctx)
{
  gboolean partial = FALSE;
  dt_introspection_field_t *lin = so->get_introspection_linear();
  json_builder_begin_object(b);
  for(dt_introspection_field_t *f = lin;
      f && f->header.type != DT_INTROSPECTION_TYPE_NONE; f++)
  {
    if(!_is_scalar(f->header.type)) continue;
    void *p = so->get_p((void *)blob, f->header.name);
    if(!p) continue;
    // every name must be one commit_edit takes back: a member of a struct goes by its path, and one inside a list
    // of structs, of which only the first would show, not at all
    const char *name = f->header.field_name;
    dt_introspection_field_t *g = so->get_f(name);
    if(!g || so->get_p((void *)blob, name) != p)
    {
      if(strchr(f->header.name, '['))
      {
        partial = TRUE;
        continue;
      }
      name = f->header.name;
    }
    if(ctx && ctx->sideways && !g_strcmp0(so->op, "ashift"))
      name = !strcmp(name, "lensshift_v") ? "lensshift_h" : !strcmp(name, "lensshift_h") ? "lensshift_v" : name;
    json_builder_set_member_name(b, name);
    _add_value(b, f, p);
  }
  if(ctx && ctx->valid && !g_strcmp0(so->op, "exposure"))
  {
    // the exposure is reported relative to the picture's own default (see _default_exposure): 0 is as imported
    const float *exposure = so->get_p((void *)blob, "exposure");
    if(exposure && ctx->multi_priority == 0)
    {
      json_builder_set_member_name(b, "exposure");
      json_builder_add_double_value(b, *exposure - ctx->exposure_default);
    }
  }
  if(ctx && ctx->valid && ctx->as_shot > 0.f && !g_strcmp0(so->op, "channelmixerrgb"))
  {
    const int *illuminant = so->get_p((void *)blob, "illuminant");
    const float *temperature = so->get_p((void *)blob, "temperature");
    const float *x = so->get_p((void *)blob, "x");
    const float *y = so->get_p((void *)blob, "y");
    double tint = 0.0;
    const gboolean tinted = illuminant && temperature && x && y && *illuminant == DT_ILLUMINANT_CUSTOM
                            && _tint_of_white(*temperature, *x, *y, &tint);
    if(tinted)
    {
      // a tinted daylight is stored as a custom white; to the clients it is still their daylight one
      json_builder_set_member_name(b, "illuminant");
      json_builder_add_string_value(b, "DT_ILLUMINANT_D");
    }
    if(illuminant && temperature && (tinted || *illuminant == DT_ILLUMINANT_D) && *temperature > 0.f)
    {
      json_builder_set_member_name(b, "rel_tint");
      json_builder_add_double_value(b, tint);
      json_builder_set_member_name(b, "rel_temperature");
      json_builder_add_double_value(b, _abs_to_rel_temperature(*temperature, ctx->as_shot));
    }
  }
  json_builder_end_object(b);
  return partial;
}

char *dt_bridge_decode_params_json(const char *op, const char *blob_hex, char **err)
{
  dt_iop_module_so_t *so = _find_so(op);
  if(!so)
  {
    _seterr(err, "unknown module operation '%s'", op ? op : "(null)");
    return NULL;
  }
  if(!so->have_introspection || !so->get_introspection || !so->get_p)
  {
    _seterr(err, "module '%s' has no introspection", op);
    return NULL;
  }

  size_t blen = 0;
  uint8_t *blob = _hex_to_bytes(blob_hex, &blen);
  if(!blob) { _seterr(err, "invalid hex blob"); return NULL; }

  dt_introspection_t *intro = so->get_introspection();
  if(blen != intro->size)
  {
    _seterr(err, "blob size %zu != module '%s' params size %zu"
                 " (version mismatch? pass the current version)",
            blen, op, intro->size);
    g_free(blob);
    return NULL;
  }

  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "operation");
  json_builder_add_string_value(b, so->op);
  json_builder_set_member_name(b, "version");
  json_builder_add_int_value(b, intro->params_version);
  json_builder_set_member_name(b, "fields");
  _write_fields_object(so, blob, b, NULL);
  json_builder_end_object(b);

  char *out = _builder_to_string(b);
  g_object_unref(b);
  g_free(blob);
  return out;
}

// build a params blob from `defaults`, then overwrite the named fields.
// `defaults` is NULL when there is no module instance to take them from
static uint8_t *_seed_and_apply(dt_iop_module_so_t *so, const void *defaults,
                                JsonObject *fields, size_t *size, char **err)
{
  dt_introspection_t *intro = so->get_introspection();
  dt_introspection_field_t *lin = so->get_introspection_linear();

  uint8_t *blob = g_malloc0(intro->size);

  if(defaults)
  {
    // arrays and curve nodes come across intact, so having one no longer
    // rules out setting a module's scalar fields by name
    memcpy(blob, defaults, intro->size);
  }
  else
  {
    // only scalar defaults are reachable here, and a non-scalar left at
    // zero would be worse than refusing
    for(dt_introspection_field_t *f = lin;
        f && f->header.type != DT_INTROSPECTION_TYPE_NONE; f++)
      if(!_is_scalar(f->header.type) && f->header.size != intro->size)
      {
        _seterr(err, "module '%s' has non-scalar parameters; pass a full blob_hex"
                     " instead of fields", so->op);
        g_free(blob);
        return NULL;
      }

    for(dt_introspection_field_t *f = lin;
        f && f->header.type != DT_INTROSPECTION_TYPE_NONE; f++)
    {
      if(!_is_scalar(f->header.type)) continue;
      void *p = so->get_p(blob, f->header.name);
      if(p) _write_default(f, p);
    }
  }

  if(fields)
  {
    GList *members = json_object_get_members(fields);
    for(GList *it = members; it; it = g_list_next(it))
    {
      const char *name = (const char *)it->data;
      dt_introspection_field_t *f = so->get_f(name);
      // text (a char array) and colors (an array of floats), as the watermark has
      if(f && f->header.type == DT_INTROSPECTION_TYPE_ARRAY)
      {
        JsonNode *node = json_object_get_member(fields, name);
        void *p = so->get_p(blob, name);
        if(p && f->Array.type == DT_INTROSPECTION_TYPE_CHAR && JSON_NODE_HOLDS_VALUE(node)
           && json_node_get_value_type(node) == G_TYPE_STRING)
        {
          memset(p, 0, f->header.size);
          g_strlcpy(p, json_node_get_string(node), f->header.size);
          continue;
        }
        if(p && f->Array.type == DT_INTROSPECTION_TYPE_FLOAT && JSON_NODE_HOLDS_ARRAY(node)
           && json_array_get_length(json_node_get_array(node)) == f->Array.count)
        {
          for(guint k = 0; k < f->Array.count; k++)
            ((float *)p)[k] = json_array_get_double_element(json_node_get_array(node), k);
          continue;
        }
      }
      if(!f || !_is_scalar(f->header.type))
      {
        _seterr(err, "unknown or non-scalar field '%s' for module '%s'", name, so->op);
        g_list_free(members);
        g_free(blob);
        return NULL;
      }
      void *p = so->get_p(blob, f->header.name);
      if(!p) continue;
      JsonNode *node = json_object_get_member(fields, name);
      if(f->header.type == DT_INTROSPECTION_TYPE_ENUM
         && json_node_get_value_type(node) == G_TYPE_STRING)
      {
        const char *sym = json_node_get_string(node);
        int val = 0;
        gboolean found = FALSE;
        for(dt_introspection_type_enum_tuple_t *e = f->Enum.values; e && e->name; e++)
          if(!g_strcmp0(e->name, sym)) { val = e->value; found = TRUE; break; }
        if(!found)
        {
          _seterr(err, "unknown enum value '%s' for field '%s'", sym, name);
          g_list_free(members);
          g_free(blob);
          return NULL;
        }
        *(int *)p = val;
      }
      else
      {
        // refuse rather than clamp: a silently corrected value would render
        // fine and leave the caller believing the number they sent was used
        const double num = json_node_get_double(node);
        double lo = 0.0, hi = 0.0;
        if(!_num_in_range(f, num, &lo, &hi))
        {
          _seterr(err, "field '%s' of module '%s' is %g, outside its range"
                       " [%g, %g] (see module_schema)", name, so->op, num, lo, hi);
          g_list_free(members);
          g_free(blob);
          return NULL;
        }
        _write_num(f, p, num);
      }
    }
    g_list_free(members);
  }

  *size = intro->size;
  return blob;
}

char *dt_bridge_encode_params_hex(const char *op, void *fields_jsonobject, char **err)
{
  dt_iop_module_so_t *so = _find_so(op);
  if(!so)
  {
    _seterr(err, "unknown module operation '%s'", op ? op : "(null)");
    return NULL;
  }
  if(!so->have_introspection || !so->get_introspection || !so->get_p || !so->get_f)
  {
    _seterr(err, "module '%s' has no introspection", op);
    return NULL;
  }

  size_t size = 0;
  uint8_t *blob = _seed_and_apply(so, NULL, (JsonObject *)fields_jsonobject, &size, err);
  if(!blob) return NULL;
  char *hex = _bytes_to_hex(blob, size);
  g_free(blob);
  return hex;
}

// ---------------------------------------------------------------------------
// import + render
// ---------------------------------------------------------------------------

// the image cache hands back a blank entry for any positive id, so only the
// database can say whether an image is real
static gboolean _image_exists(dt_imgid_t imgid)
{
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_stmt *st = NULL;
  gboolean found = FALSE;
  if(db && sqlite3_prepare_v2(db, "SELECT 1 FROM main.images WHERE id = ?1",
                              -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    found = sqlite3_step(st) == SQLITE_ROW;
    sqlite3_finalize(st);
  }
  return found;
}

// every tool naming a single image goes through this: dt_is_valid_imgid() only
// rejects the sentinel, and the cache leaks a read lock on an unknown id
static gboolean _require_image(int imgid, const char *tool, char **err)
{
  if(dt_is_valid_imgid((dt_imgid_t)imgid) && _image_exists((dt_imgid_t)imgid))
    return TRUE;
  _seterr(err, "%s: no image with imgid %d", tool, imgid);
  return FALSE;
}

// is this film roll free of images?
static gboolean _film_is_empty(dt_filmid_t filmid)
{
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_stmt *st = NULL;
  gboolean empty = FALSE;
  if(db && sqlite3_prepare_v2(db,
        "SELECT COUNT(*) FROM main.images WHERE film_id = ?1", -1, &st, NULL)
     == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, filmid);
    if(sqlite3_step(st) == SQLITE_ROW) empty = sqlite3_column_int(st, 0) == 0;
    sqlite3_finalize(st);
  }
  return empty;
}

// where the rows an import is about to create begin. -1 when the catalog could
// not be asked: 0 is a real answer (an empty library), and sharing the two
// would make every row in a roll look new
static dt_imgid_t _max_image_id(void)
{
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_stmt *st = NULL;
  dt_imgid_t high = -1;
  if(db && sqlite3_prepare_v2(db, "SELECT IFNULL(MAX(id), 0) FROM main.images",
                              -1, &st, NULL) == SQLITE_OK)
  {
    if(sqlite3_step(st) == SQLITE_ROW) high = sqlite3_column_int(st, 0);
    sqlite3_finalize(st);
  }
  return high;
}

// every row filed under `filmid` after `since`. one dt_image_import() adds more
// than the image asked for: _image_read_duplicates() (image.c:2068) files a row
// per "<name>_NN.<ext>.xmp" sidecar. db is a parameter so the tests can drive it
static GList *_film_images_since(sqlite3 *db, dt_filmid_t filmid, dt_imgid_t since)
{
  // a negative baseline is _max_image_id() saying it could not answer, and
  // "every row in the roll" is the one reply that must never be guessed:
  // _drop_scratch() would delete the user's own images
  if(since < 0) return NULL;

  GList *out = NULL;
  sqlite3_stmt *st = NULL;
  if(db && sqlite3_prepare_v2(db,
        "SELECT id FROM main.images WHERE film_id = ?1 AND id > ?2 ORDER BY id",
        -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, filmid);
    sqlite3_bind_int(st, 2, since);
    while(sqlite3_step(st) == SQLITE_ROW)
      out = g_list_prepend(out, GINT_TO_POINTER(sqlite3_column_int(st, 0)));
    sqlite3_finalize(st);
  }
  return g_list_reverse(out);
}

// nothing filed for this image but its own row. that is the one state the first
// pipeline run only adds to, so taking back what it added restores the image
// exactly; anywhere else a rollback would lose work
static gboolean _image_is_undeveloped(sqlite3 *db, dt_imgid_t imgid)
{
  sqlite3_stmt *st = NULL;
  gboolean bare = FALSE;
  if(db && sqlite3_prepare_v2(db,
        "SELECT i.history_end, i.flags,"
        "       (SELECT COUNT(*) FROM main.history WHERE imgid = i.id)"
        "     + (SELECT COUNT(*) FROM main.masks_history WHERE imgid = i.id)"
        "     + (SELECT COUNT(*) FROM main.module_order WHERE imgid = i.id)"
        "     + (SELECT COUNT(*) FROM main.history_hash WHERE imgid = i.id)"
        " FROM main.images i"
        " WHERE i.id = ?1",
        -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    // a query that could not run leaves this FALSE: nothing is rolled back
    // that was not first read back
    if(sqlite3_step(st) == SQLITE_ROW)
      bare = sqlite3_column_int(st, 0) == 0
          && !(sqlite3_column_int(st, 1) & DT_IMAGE_AUTO_PRESETS_APPLIED)
          && sqlite3_column_int(st, 2) == 0;
    sqlite3_finalize(st);
  }
  return bare;
}

// the catalog matches on the literal folder string (image.c:2138) and
// dt_util_normalize_path() only resolves relative paths (utility.c:784), so
// "/dir/./a.raw" files a second roll and duplicates the image.
// not g_canonicalize_filename(): it is glib 2.58 and the tree caps
// GLIB_VERSION_MAX_ALLOWED at 2.56 (CMakeLists.txt:314). not grealpath.h's
// g_realpath(): it exit()s on failure, which a long-lived server cannot use
static gchar *_canonical_path(const char *path)
{
  gchar *norm = dt_util_normalize_path(path);   // handles file:// and relative
  if(!norm) return NULL;

  const char *rest = g_path_skip_root(norm);
  if(!rest) return norm;
  gchar *root = g_strndup(norm, rest - norm);

  gchar **parts = g_strsplit_set(rest, "/" G_DIR_SEPARATOR_S, -1);
  GPtrArray *keep = g_ptr_array_new();          // borrows the parts, frees none
  for(gchar **p = parts; *p; p++)
  {
    if(!**p || !g_strcmp0(*p, ".")) continue;
    if(!g_strcmp0(*p, ".."))
    {
      if(keep->len) g_ptr_array_remove_index(keep, keep->len - 1);
      continue;
    }
    g_ptr_array_add(keep, *p);
  }
  g_ptr_array_add(keep, NULL);
  gchar *tail = g_strjoinv(G_DIR_SEPARATOR_S, (gchar **)keep->pdata);
  gchar *out = g_strconcat(root, tail, NULL);
  g_free(tail);
  g_ptr_array_free(keep, TRUE);
  g_strfreev(parts);
  g_free(root);
  g_free(norm);

#ifndef _WIN32
  char buf[PATH_MAX] = { 0 };
  if(realpath(out, buf))                        // NULL when the file is absent
  {
    g_free(out);
    out = g_strdup(buf);
  }
#endif
  return out;
}

// the one place a file becomes an image row. import_images keeps the result;
// a render given input.path throws it away again (see _resolve_input)
// a file named .jpg that holds text (a failed download, a renamed document) would otherwise become a photo that
// never shows; the formats whose first bytes are fixed are checked here, an empty file is refused for any type
static gboolean _plausible_image(const char *path, char **why)
{
  FILE *f = g_fopen(path, "rb");
  if(!f)
  {
    if(why) *why = g_strdup_printf("'%s' cannot be opened", path);
    return FALSE;
  }
  unsigned char h[8] = { 0 };
  const size_t n = fread(h, 1, sizeof(h), f);
  fclose(f);
  if(n == 0)
  {
    if(why) *why = g_strdup_printf("'%s' is empty", path);
    return FALSE;
  }
  gchar *low = g_ascii_strdown(path, -1);
  gboolean ok = TRUE;
  if(g_str_has_suffix(low, ".jpg") || g_str_has_suffix(low, ".jpeg"))
    ok = n >= 3 && h[0] == 0xFF && h[1] == 0xD8;
  else if(g_str_has_suffix(low, ".png"))
    ok = n >= 8 && !memcmp(h, "\x89PNG\r\n\x1a\n", 8);
  else if(g_str_has_suffix(low, ".tif") || g_str_has_suffix(low, ".tiff"))
    ok = n >= 4 && (!memcmp(h, "II*\0", 4) || !memcmp(h, "MM\0*", 4));
  g_free(low);
  if(!ok && why) *why = g_strdup_printf("'%s' is not the kind of picture its name says", path);
  return ok;
}

static gboolean _same_bytes(const char *a, const char *b);

// copy `src` to `to` unless something is there already; TRUE when `to` then holds the same as `src`
static gboolean _copy_if_absent(const char *src, const char *to)
{
  if(!g_file_test(to, G_FILE_TEST_EXISTS))
  {
    gchar *dir = g_path_get_dirname(to);
    g_mkdir_with_parents(dir, 0755);
    g_free(dir);
    GFile *a = g_file_new_for_path(src), *b = g_file_new_for_path(to);
    g_file_copy(a, b, G_FILE_COPY_NONE, NULL, NULL, NULL, NULL);
    g_object_unref(a);
    g_object_unref(b);
  }
  return _same_bytes(src, to);
}

// the AI masks the edits of a file (all its versions) read, by their name in the project's lighthouse-mattes folder
static GPtrArray *_mattes_of(const dt_imgid_t imgid)
{
  GPtrArray *files = g_ptr_array_new_with_free_func(g_free);
  static const char *const ops[] = { "rasterfile", "lighthousefill" };
  for(int k = 0; k < 2; k++)
  {
  dt_iop_module_so_t *so = dt_iop_get_module_so(ops[k]);
  sqlite3_stmt *st = NULL;
  if(so && so->have_introspection && so->get_p
     && sqlite3_prepare_v2(dt_database_get(darktable.db),
                           "SELECT DISTINCT h.op_params, h.module FROM main.history AS h, main.images AS o, main.images AS i"
                           " WHERE i.id = ?1 AND o.film_id = i.film_id AND o.filename = i.filename AND h.imgid = o.id"
                           " AND h.operation = ?2", -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    sqlite3_bind_text(st, 2, ops[k], -1, SQLITE_STATIC);
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      const void *params = sqlite3_column_blob(st, 0);
      if(!params || sqlite3_column_int(st, 1) != so->version()) continue;
      const char *file = so->get_p(params, "file");
      if(!file) continue;
      // the field need not be terminated; a name with a folder in it is not one of ours
      gchar *name = g_strndup(file, DT_MAX_FILENAME_LEN - 1), *leaf = g_path_get_basename(name);
      if(*name && !strcmp(name, leaf))
        g_ptr_array_add(files, g_steal_pointer(&name));
      g_free(name);
      g_free(leaf);
    }
    sqlite3_finalize(st);
  }
  }
  return files;
}

// masks that came beside a photo go into the project, where its edit looks for them
static void _bring_mattes(const dt_imgid_t imgid, const char *path)
{
  gchar *dir = g_path_get_dirname(path);
  gchar *beside = g_build_filename(dir, DT_MATTE_DIR, NULL);
  if(g_file_test(beside, G_FILE_TEST_IS_DIR))
  {
    GPtrArray *files = _mattes_of(imgid);
    for(guint i = 0; i < files->len; i++)
    {
      gchar *from = g_build_filename(beside, g_ptr_array_index(files, i), NULL);
      char *to = dt_matte_path(g_ptr_array_index(files, i));
      if(g_file_test(from, G_FILE_TEST_IS_REGULAR)) _copy_if_absent(from, to);
      g_free(from);
      g_free(to);
    }
    g_ptr_array_free(files, TRUE);
  }
  g_free(beside);
  g_free(dir);
}

static dt_imgid_t _import_file_impl(const char *path, const gboolean canonical, dt_filmid_t *created_film,
                                    gboolean *created_image, GList **created_ids, char **err)
{
  if(created_film) *created_film = NO_FILMID;
  if(created_image) *created_image = FALSE;
  if(created_ids) *created_ids = NULL;
  if(!path) { _seterr(err, "no input path or imgid provided"); return NO_IMGID; }

  // dt_image_import() normalizes but does not canonicalize, so the film roll
  // and the image row must both be keyed off the canonical string. A caller that
  // has done it already says so: on a network share every realpath() is a round trip for each folder in the path
  gchar *norm = canonical ? g_strdup(path) : _canonical_path(path);
  if(!norm)
  {
    _seterr(err, "could not resolve '%s'", path);
    return NO_IMGID;
  }
  path = norm;

  if(!g_file_test(path, G_FILE_TEST_IS_REGULAR))
  {
    _seterr(err, "'%s' is not a readable file", path);
    g_free(norm);
    return NO_IMGID;
  }
  {
    char *why = NULL;
    if(!_plausible_image(path, &why))
    {
      _seterr(err, "%s", why);
      g_free(why);
      g_free(norm);
      return NO_IMGID;
    }
  }

  gchar *dir = g_path_get_dirname(path);
  // whether the roll already existed decides if a scratch import may remove it
  const gboolean film_existed = dt_is_valid_filmid(dt_film_get_id(dir));
  dt_film_t film;
  dt_film_init(&film);  // holds a mutex; dt_film_new() does not set it up
  const dt_filmid_t filmid = dt_film_new(&film, dir);
  dt_film_cleanup(&film);
  g_free(dir);
  if(created_film && !film_existed) *created_film = filmid;
  if(!dt_is_valid_filmid(filmid))
  {
    _seterr(err, "could not create a film roll for '%s'", path);
    g_free(norm);
    return NO_IMGID;
  }

  // dt_image_import() hands back the existing id when the file is already in
  // the library, and the caller must not then delete the user's image
  const gboolean had_image = dt_is_valid_imgid(dt_image_get_id_full_path(path));
  const dt_imgid_t high = _max_image_id();
  const dt_imgid_t id = dt_image_import(filmid, path, TRUE, FALSE);
  if(created_image) *created_image = dt_is_valid_imgid(id) && !had_image;
  if(dt_is_valid_imgid(id) && !had_image) _bring_mattes(id, path);
  // sidecar duplicates are rows of their own, so the caller owns all of them.
  // with no baseline it can only prove it owns the one id: a stale row left
  // behind beats sweeping the roll blind and deleting pre-existing images
  if(created_ids && dt_is_valid_imgid(id) && !had_image)
  {
    if(high >= 0)
      *created_ids = _film_images_since(dt_database_get(darktable.db), filmid, high);
    // the row just filed is always above the baseline, so an empty answer is
    // the query failing, not the roll being bare. owning nothing would leave
    // the scratch row behind and refuse every later render of that path
    if(!*created_ids)
      *created_ids = g_list_prepend(NULL, GINT_TO_POINTER(id));
  }
  if(!dt_is_valid_imgid(id))
  {
    _seterr(err, "could not import '%s'", path);
    // the roll was created for this file alone, so a failed import would
    // otherwise leave an empty one behind
    if(!film_existed && _film_is_empty(filmid)) dt_film_remove(filmid);
    if(created_film) *created_film = NO_FILMID;
  }
  g_free(norm);
  return id;
}

static dt_imgid_t _import_file(const char *path, dt_filmid_t *created_film, gboolean *created_image,
                               GList **created_ids, char **err)
{
  return _import_file_impl(path, FALSE, created_film, created_image, created_ids, err);
}

// importing syncs a sidecar (image.c:_image_import_internal), so without muting
// this a scratch import leaves an .xmp beside the user's raw
typedef struct dt_mcp_xmp_mute_t
{
  gchar *saved;
  gboolean active;
} dt_mcp_xmp_mute_t;

static void _xmp_mute(dt_mcp_xmp_mute_t *m)
{
  const char *cur = dt_conf_get_string_const("write_sidecar_files");
  m->saved = g_strdup(cur ? cur : "on import");
  m->active = TRUE;
  dt_conf_set_string("write_sidecar_files", "never");
}

static void _xmp_unmute(dt_mcp_xmp_mute_t *m)
{
  if(!m->active) return;
  dt_conf_set_string("write_sidecar_files", m->saved);
  g_free(m->saved);
  m->saved = NULL;
  m->active = FALSE;
}

// what one request's throwaway import added to the catalog, so _drop_scratch()
// can take back exactly that and nothing else
typedef struct dt_mcp_scratch_t
{
  gboolean active;          // this request imported, so it owes a cleanup
  dt_filmid_t film;         // only when the request created the roll itself
  GList *imgids;            // every row the import filed, duplicates included
  dt_mcp_xmp_mute_t mute;
} dt_mcp_scratch_t;

// resolve a request's input to an imgid. a path already in the catalog is
// refused: reusing the row would make a stack's persistence invisible to the
// caller, and removing it afterwards would delete their image
static dt_imgid_t _resolve_input(const char *path, int imgid_in,
                                 dt_mcp_scratch_t *sc, char **err)
{
  sc->active = FALSE;
  sc->film = NO_FILMID;
  sc->imgids = NULL;
  if(imgid_in > 0)
  {
    // the image cache allocates a blank entry for any positive id and leaks its
    // read lock doing so, wedging the next writer
    if(!_image_exists((dt_imgid_t)imgid_in))
    {
      _seterr(err, "no image with imgid %d", imgid_in);
      return NO_IMGID;
    }
    return (dt_imgid_t)imgid_in;
  }
  if(!path) { _seterr(err, "no input path or imgid provided"); return NO_IMGID; }

  // probe with the string _import_file() files the image under: a relative
  // path, a file:// URI or a "/./" would miss this and the import would then
  // hand back a second row for the caller's own image
  gchar *norm = _canonical_path(path);
  const dt_imgid_t existing = dt_image_get_id_full_path(norm ? norm : path);
  g_free(norm);
  if(dt_is_valid_imgid(existing))
  {
    _seterr(err, "'%s' is already in the catalog as imgid %d: use input.imgid %d"
            " instead, where edits persist and the sidecar follows; add"
            " history_end 0 to that call to ignore its existing edits",
            path, existing, existing);
    return NO_IMGID;
  }

  _xmp_mute(&sc->mute);
  gboolean created = FALSE;
  const dt_imgid_t id = _import_file(path, &sc->film, &created, &sc->imgids, err);
  if(!dt_is_valid_imgid(id)) { _xmp_unmute(&sc->mute); return NO_IMGID; }

  // only a row this request created may be removed again
  if(!created)
  {
    // a roll made for this request has no image of its own to hold it
    if(dt_is_valid_filmid(sc->film) && _film_is_empty(sc->film))
      dt_film_remove(sc->film);
    sc->film = NO_FILMID;
    g_list_free(sc->imgids);
    sc->imgids = NULL;
    _xmp_unmute(&sc->mute);
    _seterr(err, "'%s' is already in the catalog as imgid %d: use input.imgid %d"
            " instead", path, id, id);
    return NO_IMGID;
  }
  sc->active = TRUE;
  return id;
}



// undo a scratch import: the rows go, and their history, tags and labels go
// with them through the foreign keys. the file on disk is never touched
static void _drop_scratch(dt_mcp_scratch_t *sc)
{
  sqlite3 *db = dt_database_get(darktable.db);
  for(GList *i = sc->imgids; i; i = g_list_next(i))
  {
    const dt_imgid_t imgid = GPOINTER_TO_INT(i->data);
    // main.module_order carries no foreign key (database.c:3535), so unlike
    // history and tags it does not go with the image
    sqlite3_stmt *st = NULL;
    if(db && sqlite3_prepare_v2(db, "DELETE FROM main.module_order WHERE imgid = ?1",
                                -1, &st, NULL) == SQLITE_OK)
    {
      sqlite3_bind_int(st, 1, imgid);
      sqlite3_step(st);
      sqlite3_finalize(st);
    }
    dt_image_remove(imgid);
  }
  g_list_free(sc->imgids);
  sc->imgids = NULL;

  // only the roll this request created, and only while empty:
  // dt_film_remove_empty() sweeps every empty roll and rmdirs each folder
  if(dt_is_valid_filmid(sc->film) && _film_is_empty(sc->film))
    dt_film_remove(sc->film);
  sc->film = NO_FILMID;

  sc->active = FALSE;
  _xmp_unmute(&sc->mute);
}

// under --read-only an image has to come back as it was, and the first pipeline
// run on an undeveloped one writes out the auto-applied modules
// (develop.c:2246 sets the flag, :2847 writes the history)
typedef struct dt_mcp_pristine_t
{
  dt_imgid_t imgid;         // NO_IMGID unless this request owes a rollback
  dt_mcp_xmp_mute_t mute;
} dt_mcp_pristine_t;

// arm the rollback, if this run is one that needs it
static void _pristine_hold(dt_imgid_t imgid, dt_mcp_pristine_t *pr)
{
  pr->imgid = NO_IMGID;
  pr->mute.saved = NULL;
  pr->mute.active = FALSE;
  if(!_read_only
     || !dt_is_valid_imgid(imgid)
     || !_image_is_undeveloped(dt_database_get(darktable.db), imgid))
    return;

  pr->imgid = imgid;
  // develop.c:2867 only reaches for the sidecar when the mode is "on import",
  // so muting keeps the auto-applied history off disk in the first place
  _xmp_mute(&pr->mute);
}

// take back what the pipeline auto-applied
static void _pristine_release(dt_mcp_pristine_t *pr)
{
  if(dt_is_valid_imgid(pr->imgid))
  {
    // init_history FALSE keeps this off _remove_preset_flag()'s sidecar-writing
    // cache release (history.c:57), which the mute above cannot reach: it asks
    // for the write whatever the mode is. the flag it clears is cleared here
    dt_history_delete_on_image_ext(pr->imgid, FALSE, FALSE);
    dt_image_t *img = dt_image_cache_get(pr->imgid, 'w');
    if(img)
    {
      img->flags &= ~DT_IMAGE_AUTO_PRESETS_APPLIED;
      dt_image_cache_write_release(img, DT_IMAGE_CACHE_RELAXED);
    }
    pr->imgid = NO_IMGID;
  }
  _xmp_unmute(&pr->mute);
}


// remove the drawn mask a module already carries, so a replayed stack does not pile shapes up
static void _clear_mask_group(dt_develop_t *dev, const dt_mask_id_t gid)
{
  dt_masks_form_t *grp = dt_is_valid_maskid(gid) ? dt_masks_get_from_id(dev, gid) : NULL;
  if(!grp) return;
  for(GList *p = grp->points; p; p = g_list_next(p))
  {
    const dt_masks_point_group_t *pt = p->data;
    if(dt_masks_point_is_marker(pt)) continue;
    dt_masks_form_t *f = dt_masks_get_from_id(dev, pt->formid);
    if(f)
    {
      dev->forms = g_list_remove(dev->forms, f);
      dt_masks_free_form(f);
    }
  }
  dev->forms = g_list_remove(dev->forms, grp);
  dt_masks_free_form(grp);
}

static void _clear_module_mask(dt_develop_t *dev, dt_iop_module_t *mod)
{
  _clear_mask_group(dev, dt_develop_blend_mask_group_id(mod, mod->blend_params));
}

static double _num(JsonObject *o, const char *k, double def)
{
  return json_object_has_member(o, k) ? json_object_get_double_member(o, k) : def;
}

static gboolean _pair(JsonObject *o, const char *k, float out[2], char **err)
{
  JsonArray *a = json_object_has_member(o, k) ? json_object_get_array_member(o, k) : NULL;
  if(!a || json_array_get_length(a) != 2) { _seterr(err, "mask shape needs '%s' as [x, y]", k); return FALSE; }
  out[0] = (float)json_array_get_double_element(a, 0);
  out[1] = (float)json_array_get_double_element(a, 1);
  return TRUE;
}


// ---- the frame a client draws masks in ---------------------------------------------------------------------
// darktable keeps a drawn mask in the frame of the photo as it was read (before any crop, rotation, straighten or
// lens shift), but a client draws and drags it over the picture it shows, which has all of those applied. Shapes
// cross the API in the picture's frame (fractions of what the client sees) and are converted here, in
// `_apply_mask` going in and `_history_mask_json` coming out, with the same distortions the pipe applies
typedef struct
{
  dt_develop_t *dev;
  dt_develop_t own;        // a develop of our own, for reading a saved image's masks
  gboolean owned, open, plain;
  dt_imgid_t imgid;
  dt_dev_pixelpipe_t pipe;
  float iw, ih;            // the photo as read
  float vw, vh;            // the picture a client sees
} _frame_t;
static _frame_t _frame;
// set by a thread that reads history without holding the pipe lock (a thumbnail's cache key): `_frame` is shared, so
// such a thread must neither build nor close it, and takes shapes as they are stored
static __thread gboolean _history_as_stored = FALSE;

static void _frame_close(void)
{
  if(_frame.open)
  {
    dt_dev_pixelpipe_cleanup(&_frame.pipe);
    if(_frame.owned) dt_dev_cleanup(&_frame.own);
  }
  memset(&_frame, 0, sizeof(_frame));
}

static gboolean _frame_build(dt_develop_t *dev)
{
  const int w = dev->image_storage.width, h = dev->image_storage.height;
  if(w < 1 || h < 1 || !dt_dev_pixelpipe_init_dummy(&_frame.pipe, 1, 1)) return FALSE;
  dt_dev_pixelpipe_set_input(&_frame.pipe, dev, NULL, w, h, 1.0f);
  dt_dev_pixelpipe_create_nodes(&_frame.pipe, dev);
  dt_dev_pixelpipe_synch_all(&_frame.pipe, dev);
  int pw = 0, ph = 0;
  dt_dev_pixelpipe_get_dimensions(&_frame.pipe, dev, w, h, &pw, &ph);
  _frame.dev = dev;
  _frame.iw = w; _frame.ih = h; _frame.vw = pw; _frame.vh = ph;
  _frame.open = TRUE;
  if(pw < 1 || ph < 1) { _frame_close(); return FALSE; }
  return TRUE;
}

// the picture is the photo as read: shapes need no conversion, and are left bit for bit as they were
static gboolean _frame_is_plain(void)
{
  if(_frame.vw != _frame.iw || _frame.vh != _frame.ih) return FALSE;
  const float probe[3][2] = { { 0.1f, 0.2f }, { 0.8f, 0.3f }, { 0.4f, 0.9f } };
  for(int i = 0; i < 3; i++)
  {
    float q[2] = { probe[i][0] * _frame.vw, probe[i][1] * _frame.vh };
    if(!dt_dev_distort_backtransform_plus(_frame.dev, &_frame.pipe, 0, DT_DEV_TRANSFORM_DIR_ALL, q, 1)
       || fabsf(q[0] / _frame.iw - probe[i][0]) > 1e-4f || fabsf(q[1] / _frame.ih - probe[i][1]) > 1e-4f)
      return FALSE;
  }
  return TRUE;
}

// the frame of the develop being edited (nothing to do while the picture is the photo as read)
static gboolean _frame_for(dt_develop_t *dev)
{
  if(_frame.open && _frame.dev == dev && !_frame.owned) return !_frame.plain;
  _frame_close();
  if(!_frame_build(dev)) return FALSE;
  _frame.plain = _frame_is_plain();
  return !_frame.plain;
}

// the frame of a saved image's current edits
static gboolean _frame_for_image(const dt_imgid_t imgid)
{
  if(_history_as_stored) return FALSE;
  if(_frame.open && _frame.owned && _frame.imgid == imgid) return !_frame.plain;
  _frame_close();
  dt_dev_init(&_frame.own, FALSE);
  dt_dev_load_image(&_frame.own, imgid);
  _frame.owned = TRUE;
  _frame.imgid = imgid;
  if(!_frame_build(&_frame.own))
  {
    dt_dev_cleanup(&_frame.own);
    memset(&_frame, 0, sizeof(_frame));
    return FALSE;
  }
  _frame.owned = TRUE;
  _frame.imgid = imgid;
  _frame.plain = _frame_is_plain();
  return !_frame.plain;
}

// one point, as fractions of the frame it comes from to fractions of the frame it goes to
static gboolean _frame_pt(const gboolean to_photo, float *xy)
{
  const float fw = to_photo ? _frame.vw : _frame.iw, fh = to_photo ? _frame.vh : _frame.ih;
  const float tw = to_photo ? _frame.iw : _frame.vw, th = to_photo ? _frame.ih : _frame.vh;
  float q[2] = { xy[0] * fw, xy[1] * fh };
  const gboolean ok = to_photo
    ? dt_dev_distort_backtransform_plus(_frame.dev, &_frame.pipe, 0, DT_DEV_TRANSFORM_DIR_ALL, q, 1)
    : dt_dev_distort_transform_plus(_frame.dev, &_frame.pipe, 0, DT_DEV_TRANSFORM_DIR_ALL, q, 1);
  if(!ok || !isfinite(q[0]) || !isfinite(q[1])) return FALSE;
  xy[0] = q[0] / tw; xy[1] = q[1] / th;
  return TRUE;
}

// a point on the view, on the photo without the sensor's unused border: there the models look at it and the raster
// file module reads a matte. Drawn shapes count that border in
static gboolean _frame_pt_matte(const gboolean to_matte, float *xy)
{
  dt_iop_module_t *prepare = dt_iop_get_module_by_op_priority(_frame.dev->iop, "rawprepare", -1);
  dt_dev_pixelpipe_iop_t *piece = prepare ? dt_dev_distort_get_iop_pipe(_frame.dev, &_frame.pipe, prepare) : NULL;
  if(!piece || piece->buf_out.width < 1 || piece->buf_out.height < 1) return _frame_pt(to_matte, xy);
  const float mw = piece->buf_out.width, mh = piece->buf_out.height;
  float q[2] = { xy[0] * (to_matte ? _frame.vw : mw), xy[1] * (to_matte ? _frame.vh : mh) };
  const gboolean ok = to_matte
    ? dt_dev_distort_backtransform_plus(_frame.dev, &_frame.pipe, prepare->iop_order, DT_DEV_TRANSFORM_DIR_FORW_EXCL, q, 1)
    : dt_dev_distort_transform_plus(_frame.dev, &_frame.pipe, prepare->iop_order, DT_DEV_TRANSFORM_DIR_FORW_EXCL, q, 1);
  if(!ok || !isfinite(q[0]) || !isfinite(q[1])) return FALSE;
  xy[0] = q[0] / (to_matte ? mw : _frame.vw);
  xy[1] = q[1] / (to_matte ? mh : _frame.vh);
  return TRUE;
}

// a length given as a fraction of the shorter side, as the same fraction in the other frame, measured near `at`
static float _frame_len_scale(const gboolean to_photo, const float at[2])
{
  const float fu = to_photo ? fminf(_frame.vw, _frame.vh) : fminf(_frame.iw, _frame.ih);
  const float tu = to_photo ? fminf(_frame.iw, _frame.ih) : fminf(_frame.vw, _frame.vh);
  const float fw = to_photo ? _frame.vw : _frame.iw, fh = to_photo ? _frame.vh : _frame.ih;
  float a[2] = { at[0], at[1] }, b[2] = { at[0] + 100.0f / fw, at[1] };
  if(!_frame_pt(to_photo, a) || !_frame_pt(to_photo, b)) return fu / tu;
  const float tw = to_photo ? _frame.iw : _frame.vw, th = to_photo ? _frame.ih : _frame.vh;
  const float d = hypotf((b[0] - a[0]) * tw, (b[1] - a[1]) * th);
  (void)fh;
  return d > 1e-6f ? (d / 100.0f) * fu / tu : fu / tu;
}

static void _frame_gradient(const gboolean to_photo, float anchor[2], float *rotation)
{
  const float fw = to_photo ? _frame.vw : _frame.iw, fh = to_photo ? _frame.vh : _frame.ih;
  const float tw = to_photo ? _frame.iw : _frame.vw, th = to_photo ? _frame.ih : _frame.vh;
  const float r = deg2radf(*rotation);
  float a[2] = { anchor[0], anchor[1] };
  float b[2] = { a[0] + (-sinf(r)) * 100.0f / fw, a[1] + (-cosf(r)) * 100.0f / fh };
  if(!_frame_pt(to_photo, a) || !_frame_pt(to_photo, b)) return;
  const float dx = (b[0] - a[0]) * tw, dy = (b[1] - a[1]) * th;
  if(hypotf(dx, dy) > 1e-6f) *rotation = atan2f(-dx, -dy) * 180.0f / (float)M_PI;
  anchor[0] = a[0]; anchor[1] = a[1];
}

static void _frame_ellipse(const gboolean to_photo, float center[2], float radius[2], float *rotation, float *border)
{
  const float fw = to_photo ? _frame.vw : _frame.iw, fh = to_photo ? _frame.vh : _frame.ih;
  const float tw = to_photo ? _frame.iw : _frame.vw, th = to_photo ? _frame.ih : _frame.vh;
  const float fu = fminf(fw, fh), tu = fminf(tw, th);
  const float r = deg2radf(*rotation);
  float c[2] = { center[0], center[1] };
  float u[2] = { c[0] + cosf(r) * radius[0] * fu / fw, c[1] + sinf(r) * radius[0] * fu / fh };
  float v[2] = { c[0] - sinf(r) * radius[1] * fu / fw, c[1] + cosf(r) * radius[1] * fu / fh };
  if(!_frame_pt(to_photo, c) || !_frame_pt(to_photo, u) || !_frame_pt(to_photo, v)) return;
  const float ux = (u[0] - c[0]) * tw, uy = (u[1] - c[1]) * th;
  const float vx = (v[0] - c[0]) * tw, vy = (v[1] - c[1]) * th;
  const float ru = hypotf(ux, uy) / tu, rv = hypotf(vx, vy) / tu;
  if(ru < 1e-6f || rv < 1e-6f) return;
  const float was = radius[0] + radius[1];
  *border *= (ru + rv) / (was > 1e-6f ? was : 1.0f);
  *rotation = atan2f(uy, ux) * 180.0f / (float)M_PI;
  center[0] = c[0]; center[1] = c[1];
  radius[0] = ru; radius[1] = rv;
}

static gboolean _entry_has_mask(JsonObject *entry)
{
  return entry && (json_object_has_member(entry, "mask") || json_object_has_member(entry, "spots"));
}

#define _FEATHER_MAX 0.03f   // the strongest feather, as a fraction of the photo's long edge (the blur's sigma)
static float _feather_px(const dt_develop_t *dev)
{
  const int w = dev->image_storage.width, h = dev->image_storage.height;
  return _FEATHER_MAX * (float)MAX(MAX(w, h), 1000);
}

// the matte file a mask entry's shape names, or NULL; a bare name only, never a path
static const char *_matte_name(JsonObject *s)
{
  const char *type = s && json_object_has_member(s, "type") ? json_object_get_string_member(s, "type") : NULL;
  if(g_strcmp0(type, "raster") || !json_object_has_member(s, "matte")) return NULL;
  const char *name = json_object_get_string_member(s, "matte");
  return name && name[0] && name[0] != '.' && !strchr(name, '/') && !strchr(name, '\\') ? name : NULL;
}

// the "external raster masks" instance of `dev` that reads the matte `file`, made when there is none yet
static dt_iop_module_t *_matte_instance(dt_develop_t *dev, const char *file)
{
  dt_iop_module_t *base = NULL, *unused = NULL;
  for(GList *l = dev->iop; l; l = g_list_next(l))
  {
    dt_iop_module_t *m = l->data;
    if(!dt_iop_module_is(m, "rasterfile")) continue;
    const char *have = m->get_p(m->params, "file");
    if(!have) return NULL;
    if(!strcmp(have, file) && m->enabled) return m;
    if(m->multi_priority == 0) base = m;
    if(!have[0]) unused = m;
  }
  dt_iop_module_t *mod = unused ? unused : (base ? dt_dev_module_duplicate(dev, base) : NULL);
  if(!mod) return NULL;
  dt_iop_reload_defaults(mod);
  memcpy(mod->params, mod->default_params, mod->params_size);
  char *path = mod->get_p(mod->params, "path"), *name = mod->get_p(mod->params, "file");
  if(!path || !name) return NULL;
  g_strlcpy(path, DT_MATTE_DIR, 2048);
  g_strlcpy(name, file, 2048);
  mod->enabled = TRUE;
  dt_dev_add_history_item_ext(dev, mod, TRUE, TRUE);
  return mod;
}

// give `mod` a drawn mask: {"shapes":[{"type":"gradient"|"ellipse",...}], "opacity":0-100, "invert":bool}
// coordinates are fractions of the image (0..1)
// `member` (a shape, or a group when `is_group`) joins `owner`'s list; the owner's marker folds it in with the others
static void _group_add(dt_masks_form_t *owner, dt_masks_form_t *member, const gboolean is_group)
{
  dt_masks_point_group_t *pt = calloc(1, sizeof(dt_masks_point_group_t));
  pt->formid = member->formid;
  pt->parentid = owner->formid;
  pt->state = DT_MASKS_STATE_SHOW | DT_MASKS_STATE_USE | (is_group ? DT_MASKS_STATE_UNION : 0);
  pt->opacity = 1.0f;
  pt->group_opacity = 1.0f;
  owner->points = g_list_append(owner->points, pt);
}

// a range member keeps what the client asked for here, in a slot no channel is switched on for, so it reads back exactly
#define _RANGE_KEPT 15

// the hue a saturated color of hue `degrees` (as in HSL: 0 red, 120 green) has in a blend color space, 0..1
static float _blend_hue(const int cst, const float degrees)
{
  const float h = fmodf(fmodf(degrees, 360.0f) + 360.0f, 360.0f) / 60.0f;
  if(cst == DEVELOP_BLEND_CS_RGB_DISPLAY) return h / 6.0f;
  const float x = 1.0f - fabsf(fmodf(h, 2.0f) - 1.0f);
  const float rgb[3] = { h < 1 || h >= 5 ? 1.0f : h < 2 || h >= 4 ? x : 0.0f,
                         h >= 1 && h < 3 ? 1.0f : h < 1 || h < 4 ? x : 0.0f,
                         h >= 3 && h < 5 ? 1.0f : h < 2 ? 0.0f : x };
  float lin[3];
  for(int k = 0; k < 3; k++) lin[k] = powf(rgb[k], 2.2f);
  dt_aligned_pixel_t XYZ = { 0.4124f * lin[0] + 0.3576f * lin[1] + 0.1805f * lin[2],
                             0.2126f * lin[0] + 0.7152f * lin[1] + 0.0722f * lin[2],
                             0.0193f * lin[0] + 0.1192f * lin[1] + 0.9505f * lin[2], 0.0f };
  if(cst == DEVELOP_BLEND_CS_LAB)
  {
    dt_aligned_pixel_t Lab;
    dt_XYZ_to_Lab(XYZ, Lab);
    const float turn = atan2f(Lab[2], Lab[1]) / (2.0f * (float)M_PI);
    return turn < 0.0f ? turn + 1.0f : turn;
  }
  dt_aligned_pixel_t Jab, JCh;
  dt_XYZ_2_JzAzBz(XYZ, Jab);
  dt_JzAzBz_2_JzCzhz(Jab, JCh);
  return JCh[2];
}

static void _trapezoid(float *p, const float a, const float b, const float c, const float d)
{
  p[0] = a; p[1] = b; p[2] = c; p[3] = d;
}

// {type:"luminance", range:[low, high], feather} or {type:"color", hue, width, feather}, as a parametric member
static dt_masks_form_t *_range_form(JsonObject *s, const gboolean color, const int cst, char **err)
{
  if(cst != DEVELOP_BLEND_CS_LAB && cst != DEVELOP_BLEND_CS_RGB_DISPLAY && cst != DEVELOP_BLEND_CS_RGB_SCENE)
  {
    _seterr(err, "this adjustment cannot be masked by a range");
    return NULL;
  }
  dt_masks_point_parametric_t *p = calloc(1, sizeof(*p));
  p->colorspace = cst;
  for(int i = 0; i < DEVELOP_BLENDIF_SIZE; i++) _trapezoid(p->blendif_parameters + 4 * i, 0, 0, 1, 1);
  if(cst == DEVELOP_BLEND_CS_RGB_SCENE)
    p->blendif_boost_factors[DEVELOP_BLENDIF_Jz_in] = p->blendif_boost_factors[DEVELOP_BLENDIF_Cz_in] = -6.64385619f;
  const float feather = CLAMP((float)_num(s, "feather", color ? 0.05 : 0.1), 0.001f, 0.5f);
  float *kept = p->blendif_parameters + 4 * _RANGE_KEPT;
  if(!color)
  {
    float range[2];
    if(!_pair(s, "range", range, err)) { free(p); return NULL; }
    const float lo = CLAMP(range[0], 0.0f, 1.0f), hi = CLAMP(range[1], lo, 1.0f);
    _trapezoid(kept, lo, hi, feather, 0);
    float v[4] = { MAX(lo - feather, 0.0f), lo, hi, MIN(hi + feather, 1.0f) };
    // the scene-referred channel is linear light: the range is given as the eye sees it
    if(cst == DEVELOP_BLEND_CS_RGB_SCENE)
      for(int k = 0; k < 4; k++) v[k] = powf(v[k], 2.2f);
    p->channel = 0;
    p->blendif = 1u << DEVELOP_BLENDIF_GRAY_in;     // L in Lab, gray otherwise: both are slot 0
    _trapezoid(p->blendif_parameters, v[0], v[1], v[2], v[3]);
  }
  else
  {
    const float degrees = (float)_num(s, "hue", 0.0);
    const float half = CLAMP((float)_num(s, "width", 40.0), 2.0f, 300.0f) / 720.0f;
    const float soft = MIN(feather, 0.49f - half);
    _trapezoid(kept, degrees, half * 720.0f, feather, 0);
    const int hue = cst == DEVELOP_BLEND_CS_RGB_SCENE ? DEVELOP_BLENDIF_hz_in
                    : cst == DEVELOP_BLEND_CS_LAB ? DEVELOP_BLENDIF_h_in : DEVELOP_BLENDIF_H_in;
    const int chroma = cst == DEVELOP_BLEND_CS_RGB_SCENE ? DEVELOP_BLENDIF_Cz_in
                       : cst == DEVELOP_BLEND_CS_LAB ? DEVELOP_BLENDIF_C_in : DEVELOP_BLENDIF_S_in;
    p->channel = cst == DEVELOP_BLEND_CS_RGB_SCENE ? 6 : 4;
    p->blendif = (1u << hue) | (1u << chroma);
    const float c = _blend_hue(cst, degrees);
    float lo = c - half, hi = c + half;
    if(lo - soft >= 0.0f && hi + soft <= 1.0f)
      _trapezoid(p->blendif_parameters + 4 * hue, lo - soft, lo, hi, hi + soft);
    else
    {
      // the range runs through 0: select everything but what is outside it
      if(lo - soft < 0.0f) { lo += 1.0f; } else { hi -= 1.0f; }
      _trapezoid(p->blendif_parameters + 4 * hue, MAX(hi, 0.0f), MIN(hi + soft, 1.0f), MAX(lo - soft, 0.0f),
                 MIN(lo, 1.0f));
      p->blendif |= 1u << (hue + 16);
    }
    // gray has a hue too, a meaningless one: ask for some color
    _trapezoid(p->blendif_parameters + 4 * chroma, 0.04f, 0.12f, 1.0f, 1.0f);
  }
  dt_masks_form_t *form = dt_masks_create(DT_MASKS_PARAMETRIC);
  form->points = g_list_append(NULL, p);
  return form;
}

// a new group in the develop's forms, without members yet
static dt_masks_form_t *_group_new(dt_develop_t *dev, const int n, const dt_masks_state_t op)
{
  dt_masks_form_t *g = dt_masks_create(DT_MASKS_GROUP);
  g_snprintf(g->name, sizeof(g->name), "group #%d", n);
  g->points = g_list_append(NULL, dt_masks_marker_new(dev->forms, g, op));
  dev->forms = g_list_append(dev->forms, g);
  return g;
}

// a mask that switches between adding and taking away more often than groups may nest. Both ways of taking away are
// multiplications, which spread over the maximum that adds: ((a - b) + c) - d is (a - b - d) + (c - d). So each run of
// added shapes gets a group with everything taken away after it, in order, and the mask is the union of those. With
// "strengthen" the runs are summed, where this differs a little on the soft edge of an eraser.
// _collect_flat() reads it back. NULL when nothing is added
static dt_masks_form_t *_flat_mask(dt_develop_t *dev, GList *built, GList *kinds, const dt_masks_state_t add_op)
{
  dt_masks_form_t *all = NULL;
  int n = 0;
  for(GList *l = built, *k = kinds; l;)
  {
    // nothing to take away from yet; a first shape to intersect with is simply the first shape
    if(!all && GPOINTER_TO_INT(k->data) == 1) { l = g_list_next(l); k = g_list_next(k); continue; }
    if(all && GPOINTER_TO_INT(k->data) != 0) { l = g_list_next(l); k = g_list_next(k); continue; }
    dt_masks_form_t *run = _group_new(dev, ++n, add_op);
    do
    {
      _group_add(run, l->data, FALSE);
      l = g_list_next(l);
      k = g_list_next(k);
    } while(l && GPOINTER_TO_INT(k->data) == 0);
    gboolean product = FALSE;
    for(GList *q = k; q; q = g_list_next(q)) product |= GPOINTER_TO_INT(q->data) == 2;
    // a difference draws only where its shapes are, so the product is for masks that need it
    dt_masks_form_t *part = _group_new(dev, ++n, product ? DT_MASKS_STATE_FLEXI_PRODUCT : DT_MASKS_STATE_FLEXI_DIFFERENCE);
    _group_add(part, run, TRUE);
    for(GList *m = l, *q = k; m; m = g_list_next(m), q = g_list_next(q))
    {
      if(GPOINTER_TO_INT(q->data) == 0) continue;
      _group_add(part, m->data, FALSE);
      if(product && GPOINTER_TO_INT(q->data) == 1)
        ((dt_masks_point_group_t *)g_list_last(part->points)->data)->state |= DT_MASKS_STATE_INVERSE;
    }
    if(!all) all = _group_new(dev, ++n, add_op);
    _group_add(all, part, TRUE);
  }
  return all;
}

static gboolean _apply_mask(dt_develop_t *dev, dt_iop_module_t *mod, JsonObject *mask, char **err)
{
  JsonArray *shapes = json_object_has_member(mask, "shapes") ? json_object_get_array_member(mask, "shapes") : NULL;
  if(!shapes || !json_array_get_length(shapes)) { _seterr(err, "'mask' needs a non-empty 'shapes'"); return FALSE; }
  if(mod->flags() & IOP_FLAGS_NO_MASKS) { _seterr(err, "module '%s' cannot have a mask", mod->op); return FALSE; }

  _clear_module_mask(dev, mod);
  const gboolean conv = _frame_for(dev);   // shapes arrive in the picture's frame, see _frame_t
  dt_masks_form_t *grp = dt_masks_module_group_create(dev, mod);
  GList *built = NULL, *subtract = NULL;
  gboolean any_sub = FALSE;
  for(guint i = 0; i < json_array_get_length(shapes); i++)
  {
    JsonObject *s = json_array_get_object_element(shapes, i);
    const char *type = s && json_object_has_member(s, "type") ? json_object_get_string_member(s, "type") : NULL;
    dt_masks_form_t *form = NULL;
    if(type && !strcmp(type, "gradient"))
    {
      dt_masks_point_gradient_t *g = calloc(1, sizeof(*g));
      if(!_pair(s, "anchor", g->anchor, err)) { free(g); return FALSE; }
      g->rotation = (float)_num(s, "rotation", 0.0);
      g->compression = CLAMP((float)_num(s, "compression", 0.5), 0.001f, 1.0f);
      g->steepness = (float)_num(s, "steepness", 0.0);
      g->curvature = CLAMP((float)_num(s, "curvature", 0.0), -2.0f, 2.0f);
      g->state = DT_MASKS_GRADIENT_STATE_LINEAR;
      if(conv) _frame_gradient(TRUE, g->anchor, &g->rotation);
      form = dt_masks_create(DT_MASKS_GRADIENT);
      form->points = g_list_append(NULL, g);
    }
    else if(type && !strcmp(type, "ellipse"))
    {
      dt_masks_point_ellipse_t *e = calloc(1, sizeof(*e));
      if(!_pair(s, "center", e->center, err) || !_pair(s, "radius", e->radius, err)) { free(e); return FALSE; }
      e->rotation = (float)_num(s, "rotation", 90.0);
      e->border = (float)_num(s, "border", 0.05);
      e->flags = DT_MASKS_ELLIPSE_PROPORTIONAL;
      if(conv) _frame_ellipse(TRUE, e->center, e->radius, &e->rotation, &e->border);
      form = dt_masks_create(DT_MASKS_ELLIPSE);
      form->points = g_list_append(NULL, e);
    }
    else if(type && !strcmp(type, "brush"))
    {
      // a stroke: a list of [x, y] points (fractions of the image) joined by a smooth curve, `size` the brush
      // radius as a fraction of the image, `hardness` and `density` 0..1
      JsonArray *pts = json_object_has_member(s, "points") ? json_object_get_array_member(s, "points") : NULL;
      const guint n = pts ? json_array_get_length(pts) : 0;
      if(n < 1 || n > 1000) { _seterr(err, "a brush shape needs 1 to 1000 'points'"); return FALSE; }
      float size = CLAMP((float)_num(s, "size", 0.05), 0.0002f, 0.5f);
      if(conv && n > 0)
      {
        JsonArray *p0 = json_array_get_array_element(pts, 0);
        if(p0 && json_array_get_length(p0) == 2)
        {
          const float at[2] = { (float)json_array_get_double_element(p0, 0), (float)json_array_get_double_element(p0, 1) };
          size = CLAMP(size * _frame_len_scale(TRUE, at), 0.0002f, 0.5f);
        }
      }
      const float hardness = CLAMP((float)_num(s, "hardness", 0.5), 0.0f, 1.0f);
      const float density = CLAMP((float)_num(s, "density", 1.0), 0.0f, 1.0f);
      form = dt_masks_create(DT_MASKS_BRUSH);
      for(guint k = 0; k < n; k++)
      {
        JsonArray *pt = json_array_get_array_element(pts, k);
        if(!pt || json_array_get_length(pt) != 2)
        {
          _seterr(err, "brush point %u must be [x, y]", k);
          g_list_free_full(form->points, free);
          form->points = NULL;
          dt_masks_free_form(form);
          return FALSE;
        }
        dt_masks_point_brush_t *bp = calloc(1, sizeof(*bp));
        float xy[2] = { (float)json_array_get_double_element(pt, 0), (float)json_array_get_double_element(pt, 1) };
        if(conv) _frame_pt(TRUE, xy);
        bp->corner[0] = CLAMP(xy[0], 0.0f, 1.0f);
        bp->corner[1] = CLAMP(xy[1], 0.0f, 1.0f);
        bp->ctrl1[0] = bp->ctrl2[0] = bp->corner[0];
        bp->ctrl1[1] = bp->ctrl2[1] = bp->corner[1];
        bp->border[0] = bp->border[1] = size;
        bp->density = density;
        bp->hardness = hardness;
        bp->state = DT_MASKS_POINT_STATE_NORMAL;
        form->points = g_list_append(form->points, bp);
      }
      if(n == 1)
      {
        // darktable's brush needs two points to have a path; a dab is a stroke of almost no length
        dt_masks_point_brush_t *first = form->points->data;
        dt_masks_point_brush_t *second = malloc(sizeof(*second));
        *second = *first;
        second->corner[0] = CLAMP(first->corner[0] + 0.002f, 0.0f, 1.0f);
        if(second->corner[0] == first->corner[0]) second->corner[0] = first->corner[0] - 0.002f;
        second->ctrl1[0] = second->ctrl2[0] = second->corner[0];
        form->points = g_list_append(form->points, second);
      }
      dt_masks_brush_init_ctrl_points(form);
    }
    else if(type && !strcmp(type, "path"))
    {
      // a closed outline (what an AI mask is traced into): `nodes` is a list of
      // [x, y, c1x, c1y, c2x, c2y], the point and its two bezier handles, as fractions of the image
      JsonArray *nodes = json_object_has_member(s, "nodes") ? json_object_get_array_member(s, "nodes") : NULL;
      const guint n = nodes ? json_array_get_length(nodes) : 0;
      if(n < 3 || n > 5000) { _seterr(err, "a path shape needs 3 to 5000 'nodes'"); return FALSE; }
      const float border = CLAMP((float)_num(s, "border", 0.003), 0.0f, 0.5f);
      form = dt_masks_create(DT_MASKS_PATH);
      for(guint k = 0; k < n; k++)
      {
        JsonArray *nd = json_array_get_array_element(nodes, k);
        if(!nd || json_array_get_length(nd) != 6)
        {
          _seterr(err, "path node %u must be [x, y, c1x, c1y, c2x, c2y]", k);
          g_list_free_full(form->points, free);
          form->points = NULL;
          dt_masks_free_form(form);
          return FALSE;
        }
        dt_masks_point_path_t *pp = calloc(1, sizeof(*pp));
        pp->corner[0] = (float)json_array_get_double_element(nd, 0);
        pp->corner[1] = (float)json_array_get_double_element(nd, 1);
        pp->ctrl1[0] = (float)json_array_get_double_element(nd, 2);
        pp->ctrl1[1] = (float)json_array_get_double_element(nd, 3);
        pp->ctrl2[0] = (float)json_array_get_double_element(nd, 4);
        pp->ctrl2[1] = (float)json_array_get_double_element(nd, 5);
        const float ksc = conv ? _frame_len_scale(TRUE, pp->corner) : 1.0f;
        if(conv)
        {
          _frame_pt(TRUE, pp->corner);
          _frame_pt(TRUE, pp->ctrl1);
          _frame_pt(TRUE, pp->ctrl2);
        }
        pp->border[0] = pp->border[1] = border * ksc;
        pp->state = DT_MASKS_POINT_STATE_USER;
        form->points = g_list_append(form->points, pp);
      }
    }
    else if(type && (!strcmp(type, "luminance") || !strcmp(type, "color")))
    {
      form = _range_form(s, !strcmp(type, "color"), mod->blend_params->blend_cst, err);
      if(!form)
      {
        g_list_free(built);
        g_list_free(subtract);
        return FALSE;
      }
    }
    else if(type && !strcmp(type, "raster"))
    {
      // a precise selection (from `segment`): the matte named here, through an "external raster masks" instance
      const char *file = _matte_name(s);
      char *full = file ? dt_matte_path(file) : NULL;
      const gboolean there = full && g_file_test(full, G_FILE_TEST_EXISTS);
      g_free(full);
      dt_iop_module_t *source = there ? _matte_instance(dev, file) : NULL;
      if(!source) { _seterr(err, "mask shape %u: the matte is not in this library", i); return FALSE; }
      dt_masks_point_raster_t *rp = calloc(1, sizeof(*rp));
      g_strlcpy(rp->source, "rasterfile", sizeof(rp->source));
      rp->instance = source->multi_priority;
      rp->id = BLEND_RASTER_ID;
      form = dt_masks_create(DT_MASKS_RASTER);
      form->points = g_list_append(NULL, rp);
    }
    else
    {
      _seterr(err, "mask shape %u: type must be 'gradient', 'ellipse', 'brush', 'path', 'raster', 'luminance' or 'color'", i);
      return FALSE;
    }
    dt_masks_assign_unique_name(dev, form);
    dev->forms = g_list_append(dev->forms, form);
    // "op": "subtract" takes this shape away from what was drawn before it (erasing with a brush), "intersect" keeps
    // of it only what this shape covers too
    const char *op = json_object_has_member(s, "op") ? json_object_get_string_member(s, "op") : NULL;
    const int kind = !op ? 0 : !strcmp(op, "subtract") ? 1 : !strcmp(op, "intersect") ? 2 : 0;
    built = g_list_append(built, form);
    subtract = g_list_append(subtract, GINT_TO_POINTER(kind));
    any_sub |= kind != 0;
  }
  // "strengthen": strokes that overlap add up (each pass makes the mask stronger); otherwise the strongest one counts
  const gboolean strengthen = json_object_has_member(mask, "strengthen") && json_object_get_boolean_member(mask, "strengthen");
  const dt_masks_state_t add_op = strengthen ? DT_MASKS_STATE_FLEXI_SUM : 0;
  if(!any_sub)
  {
    for(GList *l = built; l; l = g_list_next(l)) dt_masks_group_insert_point(dev, mod, l->data);
    dt_masks_point_group_t *mk = dt_masks_group_marker(grp);
    if(mk) mk->state = (mk->state & ~DT_MASKS_STATE_FLEXI_OP) | add_op;
  }
  else
  {
    // drawn in order: a run of added shapes, then a run of subtracted or intersected ones, and so on. Each run is a group that folds
    // everything before it (a group holding the earlier result) with its own shapes: "difference" keeps the first member
    // less the others. The mask's own group holds the last of them
    dt_masks_form_t *acc = NULL;
    int runs = 0, changes = 0;
    for(GList *q = subtract; q && g_list_next(q); q = g_list_next(q))
      changes += GPOINTER_TO_INT(q->data) != GPOINTER_TO_INT(g_list_next(q)->data);
    const gboolean flat = changes + 2 > DT_MASKS_NESTING_MAX;
    if(flat) acc = _flat_mask(dev, built, subtract, add_op);
    GList *sl = subtract;
    for(GList *l = flat ? NULL : built; l;)
    {
      const int kind = GPOINTER_TO_INT(sl->data);
      // nothing to take away from yet; a first shape to intersect with is simply the first shape
      if(!acc && kind == 1) { l = g_list_next(l); sl = g_list_next(sl); continue; }
      dt_masks_form_t *g = dt_masks_create(DT_MASKS_GROUP);
      if(!g) break;
      g_snprintf(g->name, sizeof(g->name), "group #%d", ++runs);
      g->points = g_list_append(NULL, dt_masks_marker_new(dev->forms, g,
                                                       kind == 1 ? DT_MASKS_STATE_FLEXI_DIFFERENCE
                                                       : kind == 2 && acc ? DT_MASKS_STATE_FLEXI_PRODUCT : add_op));
      dev->forms = g_list_append(dev->forms, g);
      if(acc) _group_add(g, acc, TRUE);
      const gboolean first = !acc;
      while(l && (GPOINTER_TO_INT(sl->data) == kind || (first && GPOINTER_TO_INT(sl->data) == 0)))
      {
        _group_add(g, l->data, FALSE);
        l = g_list_next(l);
        sl = g_list_next(sl);
      }
      acc = g;
    }
    if(!acc)
    {
      _seterr(err, "the mask only subtracts: paint something to take away from first");
      g_list_free(built);
      g_list_free(subtract);
      return FALSE;
    }
    _group_add(grp, acc, TRUE);
  }
  g_list_free(built);
  g_list_free(subtract);
  (void)grp;
  dt_develop_blend_params_t *bp = mod->blend_params;
  bp->mask_mode = DEVELOP_MASK_ENABLED | DEVELOP_MASK_FLEXI;
  bp->opacity = (float)CLAMP(_num(mask, "opacity", 100.0), 0.0, 100.0);
  // "feather" 0..1 softens the edge of the whole mask: a blur of up to _FEATHER_MAX of the photo's long edge
  bp->blur_radius = (float)CLAMP(_num(mask, "feather", 0.0), 0.0, 1.0) * _feather_px(dev);
  if(json_object_has_member(mask, "invert") && json_object_get_boolean_member(mask, "invert"))
    bp->mask_combine |= DEVELOP_COMBINE_MASKS_POS;
  else
    bp->mask_combine &= ~DEVELOP_COMBINE_MASKS_POS;
  // the _ext variant: the plain one only records history when a darkroom GUI is attached
  dt_dev_add_masks_history_item_ext(dev, mod, TRUE, TRUE);
  return TRUE;
}

// apply one stack entry to a module instance in dev and snapshot it to history
// rgbcurve's node table sits at the start of its parameters: curve_nodes[3][20] of {x, y}, then the node
// count and the interpolation type for each of the three channels (src/iop/rgbcurve.c:63)
typedef struct { float x, y; } _curve_node_t;
typedef struct
{
  _curve_node_t nodes[3][20];
  int num_nodes[3];
  int type[3];
  int autoscale;   // 0 linked: channel 0 is applied to R, G and B; 1 independent: channels 0, 1, 2 are R, G, B
} _rgbcurve_head_t;

// entry "curve": {channel: 0..2, nodes: [[x, y], ...], type: cubic|catmull|monotone, mode: linked|independent}, or
// an array of those. x must rise strictly within 0..1, with 2 to 20 nodes, because the module's spline code assumes it.
// "mode" sets how the three channels are read (see _rgbcurve_head_t::autoscale)
static gboolean _apply_curve(const char *op, uint8_t *blob, size_t size, JsonObject *curve, char **err)
{
  if(g_strcmp0(op, "rgbcurve") || size < sizeof(_rgbcurve_head_t))
  {
    _seterr(err, "'curve' is only supported for rgbcurve");
    return FALSE;
  }
  _rgbcurve_head_t *h = (_rgbcurve_head_t *)blob;
  const int ch = json_object_has_member(curve, "channel") ? (int)json_object_get_int_member(curve, "channel") : 0;
  JsonArray *nodes = json_object_has_member(curve, "nodes") ? json_object_get_array_member(curve, "nodes") : NULL;
  if(ch < 0 || ch > 2 || !nodes)
  {
    _seterr(err, "'curve' needs channel 0..2 and nodes");
    return FALSE;
  }
  const guint n = json_array_get_length(nodes);
  if(n < 2 || n > 20)
  {
    _seterr(err, "a curve needs 2 to 20 nodes, got %u", n);
    return FALSE;
  }
  _curve_node_t tmp[20];
  for(guint i = 0; i < n; i++)
  {
    JsonArray *p = json_array_get_array_element(nodes, i);
    if(!p || json_array_get_length(p) != 2)
    {
      _seterr(err, "curve node %u must be [x, y]", i);
      return FALSE;
    }
    tmp[i].x = (float)json_array_get_double_element(p, 0);
    tmp[i].y = (float)json_array_get_double_element(p, 1);
    if(tmp[i].x < 0.f || tmp[i].x > 1.f || tmp[i].y < 0.f || tmp[i].y > 1.f || (i && tmp[i].x <= tmp[i - 1].x))
    {
      _seterr(err, "curve node %u is outside 0..1 or not to the right of the one before", i);
      return FALSE;
    }
  }
  if(json_object_has_member(curve, "mode"))
  {
    const char *m = json_object_get_string_member(curve, "mode");
    if(!g_strcmp0(m, "linked")) h->autoscale = 0;
    else if(!g_strcmp0(m, "independent")) h->autoscale = 1;
    else { _seterr(err, "curve mode must be linked or independent"); return FALSE; }
  }
  memset(h->nodes[ch], 0, sizeof(h->nodes[ch]));
  memcpy(h->nodes[ch], tmp, n * sizeof(_curve_node_t));
  h->num_nodes[ch] = (int)n;
  if(json_object_has_member(curve, "type"))
  {
    const char *t = json_object_get_string_member(curve, "type");
    // curve_tools.h: CUBIC_SPLINE 0, CATMULL_ROM 1, MONOTONE_HERMITE 2
    if(!g_strcmp0(t, "cubic")) h->type[ch] = 0;
    else if(!g_strcmp0(t, "catmull")) h->type[ch] = 1;
    else if(!g_strcmp0(t, "monotone")) h->type[ch] = 2;
    else { _seterr(err, "curve type must be cubic, catmull or monotone"); return FALSE; }
  }
  return TRUE;
}


// retouch (spot removal and healing): the first part of its parameters is the table of forms, one circle per spot
// (src/iop/retouch.c:74, :99). The mirror below must match it; the size is checked against the module's own
typedef struct
{
  int formid, scale, algorithm, blur_type;
  float blur_radius;
  int fill_mode;
  float fill_color[3];
  float fill_brightness;
  int distort_mode;
} _rt_form_t;
#define _RT_FORMS 300

// entry "spots": [{target:[x,y], source:[x,y], radius, feather, algo: clone|heal|blur|fill, blur_radius, color:[r,g,b]}]
// coordinates are fractions of the image, radius a fraction of its shorter side. Replaces the instance's earlier spots
static gboolean _apply_spots(dt_develop_t *dev, dt_iop_module_t *mod, JsonArray *spots, char **err)
{
  const guint n = json_array_get_length(spots);
  if(n < 1 || n > _RT_FORMS) { _seterr(err, "'spots' needs 1 to %d spots", _RT_FORMS); return FALSE; }
  if(g_strcmp0(mod->op, "retouch") || (size_t)mod->params_size < _RT_FORMS * sizeof(_rt_form_t))
  {
    _seterr(err, "'spots' is only supported for retouch");
    return FALSE;
  }
  _rt_form_t *rt = (_rt_form_t *)mod->params;
  memset(rt, 0, _RT_FORMS * sizeof(_rt_form_t));
  _clear_module_mask(dev, mod);
  // the spots are the module's own list of shapes, apart from its blend mask: without this each save kept the old ones
  _clear_mask_group(dev, mod->blend_params->mask_id);
  mod->blend_params->mask_id = NO_MASKID;
  dt_masks_module_group_create(dev, mod);
  const gboolean conv = _frame_for(dev);   // spots arrive in the picture's frame, see _frame_t
  for(guint i = 0; i < n; i++)
  {
    JsonObject *s = json_array_get_object_element(spots, i);
    if(!s) { _seterr(err, "spot %u must be an object", i); return FALSE; }
    const char *algo = json_object_has_member(s, "algo") ? json_object_get_string_member(s, "algo") : "heal";
    int a;
    if(!g_strcmp0(algo, "clone")) a = 1;
    else if(!g_strcmp0(algo, "heal")) a = 2;
    else if(!g_strcmp0(algo, "blur")) a = 3;
    else if(!g_strcmp0(algo, "fill")) a = 4;
    else { _seterr(err, "spot %u: algo must be clone, heal, blur or fill", i); return FALSE; }
    dt_masks_point_circle_t *c = calloc(1, sizeof(*c));
    float source[2] = { 0, 0 };
    if(!_pair(s, "target", c->center, err) || ((a == 1 || a == 2) && !_pair(s, "source", source, err)))
    {
      free(c);
      return FALSE;
    }
    c->radius = CLAMP((float)_num(s, "radius", 0.03), 0.002f, 0.5f);
    c->border = CLAMP((float)_num(s, "feather", 0.02), 0.0f, 0.5f);
    if(conv)
    {
      const float k = _frame_len_scale(TRUE, c->center);
      c->radius = CLAMP(c->radius * k, 0.002f, 0.5f);
      c->border = CLAMP(c->border * k, 0.0f, 0.5f);
      _frame_pt(TRUE, c->center);
      if(a == 1 || a == 2) _frame_pt(TRUE, source);
    }
    dt_masks_form_t *form = dt_masks_create(DT_MASKS_CIRCLE | ((a == 1 || a == 2) ? DT_MASKS_CLONE : DT_MASKS_NON_CLONE));
    form->points = g_list_append(NULL, c);
    form->source[0] = source[0];
    form->source[1] = source[1];
    dt_masks_assign_unique_name(dev, form);
    dev->forms = g_list_append(dev->forms, form);
    dt_masks_group_insert_point(dev, mod, form);
    rt[i].formid = form->formid;
    rt[i].scale = 0;
    rt[i].algorithm = a;
    rt[i].distort_mode = 2;
    rt[i].blur_type = 0;
    rt[i].blur_radius = (float)CLAMP(_num(s, "blur_radius", 10.0), 0.1, 200.0);
    if(json_object_has_member(s, "color"))
    {
      JsonArray *col = json_object_get_array_member(s, "color");
      if(col && json_array_get_length(col) == 3)
      {
        rt[i].fill_mode = 1;
        for(int k = 0; k < 3; k++) rt[i].fill_color[k] = (float)json_array_get_double_element(col, k);
      }
    }
  }
  dt_dev_add_masks_history_item_ext(dev, mod, TRUE, TRUE);
  return TRUE;
}

static gpointer _ashift_symbol(const char *name);

static void _ashift_fill_frame(const dt_iop_module_t *mod, uint8_t *blob, JsonObject *fields, const dt_image_t *img)
{
  const float *v = mod->so->get_p(blob, "lensshift_v"), *h = mod->so->get_p(blob, "lensshift_h");
  const float *rotation = mod->so->get_p(blob, "rotation");
  float *cl = mod->so->get_p(blob, "cl"), *cr = mod->so->get_p(blob, "cr");
  float *ct = mod->so->get_p(blob, "ct"), *cb = mod->so->get_p(blob, "cb");
  void (*largest)(int, int, float, float, float, float *) = _ashift_symbol("lighthouse_ashift_crop");
  if(!v || !h || !rotation || !cl || !cr || !ct || !cb || !largest) return;
  const gboolean bent = *v != 0.0f || *h != 0.0f;
  // straightening alone is trimmed by the crop module; only take back a crop this made
  if(!bent && !json_object_has_member(fields, "lensshift_v") && !json_object_has_member(fields, "lensshift_h")) return;
  float crop[4] = { 0.0f, 1.0f, 0.0f, 1.0f };
  if(bent)
    largest(img->p_width > 0 ? img->p_width : img->width, img->p_height > 0 ? img->p_height : img->height,
            *rotation, *v, *h, crop);
  *cl = crop[0];
  *cr = crop[1];
  *ct = crop[2];
  *cb = crop[3];
}

static gboolean _apply_entry(dt_develop_t *dev, JsonObject *entry, char **err)
{
  const char *op = json_object_has_member(entry, "operation")
                     ? json_object_get_string_member(entry, "operation") : NULL;
  if(!op) { _seterr(err, "stack entry missing 'operation'"); return FALSE; }
  const int multi_priority = json_object_has_member(entry, "multi_priority")
                     ? (int)json_object_get_int_member(entry, "multi_priority") : 0;
  gboolean enabled = json_object_has_member(entry, "enabled")
                     ? json_object_get_boolean_member(entry, "enabled") : TRUE;

  dt_iop_module_t *mod = dt_iop_get_module_by_op_priority(dev->iop, op, multi_priority);
  if(!mod && multi_priority > 0 && json_object_has_member(entry, "create")
     && json_object_get_boolean_member(entry, "create"))
  {
    // a local adjustment is its own instance of the module: add instances until the asked-for one exists
    dt_iop_module_t *base = dt_iop_get_module_by_op_priority(dev->iop, op, 0);
    for(int guard = 0; base && !mod && guard < 16; guard++)
    {
      dt_iop_module_t *added = dt_dev_module_duplicate(dev, base);
      if(!added) break;
      if(added->multi_priority == multi_priority) mod = added;
    }
  }
  if(!mod)
  {
    _seterr(err, "module '%s' (priority %d) not found in pipe", op, multi_priority);
    return FALSE;
  }

  // a duplicated instance has no parameters yet (all zeros), and a local adjustment states every setting it owns,
  // so it starts from the module's defaults. This also repairs instances saved before with the rest zeroed
  if(multi_priority > 0 && json_object_has_member(entry, "create") && json_object_get_boolean_member(entry, "create")
     && json_object_has_member(entry, "mask"))
  {
    dt_iop_reload_defaults(mod);
    memcpy(mod->params, mod->default_params, mod->params_size);
  }

  // relative placement: a raw iop_order is an opaque number a caller has no
  // way to choose sensibly
  if(json_object_has_member(entry, "before") && json_object_has_member(entry, "after"))
  {
    _seterr(err, "'%s': give 'before' or 'after', not both", op);
    return FALSE;
  }

  for(int pass = 0; pass < 2; pass++)
  {
    const char *key = pass ? "after" : "before";
    if(!json_object_has_member(entry, key)) continue;

    const char *target_op = json_object_get_string_member(entry, key);
    if(!target_op)
    {
      _seterr(err, "'%s' must name a module", key);
      return FALSE;
    }
    dt_iop_module_t *target =
      dt_iop_get_module_by_op_priority(dev->iop, target_op, -1);
    if(!target)
    {
      _seterr(err, "cannot place '%s' %s '%s': no such module in the pipe",
              op, key, target_op);
      return FALSE;
    }

    // imageop.c:1025 gates the same moves: without this, fences and iop_order
    // rules are bypassed and the illegal order is written as a custom one
    const gboolean allowed = pass
      ? dt_ioppr_check_can_move_after_iop(dev->iop, mod, target)
      : dt_ioppr_check_can_move_before_iop(dev->iop, mod, target);
    if(!allowed)
    {
      _seterr(err, "pipeline rules forbid placing '%s' %s '%s'",
              op, key, target_op);
      return FALSE;
    }

    const gboolean moved = pass
      ? dt_ioppr_move_iop_after(dev, mod, target)
      : dt_ioppr_move_iop_before(dev, mod, target);
    if(!moved)
    {
      _seterr(err, "pipeline refuses to place '%s' %s '%s'", op, key, target_op);
      return FALSE;
    }
  }

  size_t size = 0;
  uint8_t *blob = NULL;
  if(json_object_has_member(entry, "blob_hex"))
  {
    blob = _hex_to_bytes(json_object_get_string_member(entry, "blob_hex"), &size);
    if(!blob) { _seterr(err, "invalid blob_hex for '%s'", op); return FALSE; }
  }
  else
  {
    JsonObject *fields = NULL;
    if(json_object_has_member(entry, "params"))
    {
      JsonNode *fn = json_object_get_member(entry, "params");
      if(JSON_NODE_HOLDS_OBJECT(fn)) fields = json_node_get_object(fn);
    }
    if(!mod->so->have_introspection)
    {
      _seterr(err, "module '%s' has no introspection for 'params'", op);
      return FALSE;
    }
    // the clients' temperature slider, in terms of the picture as shot (see _rel_to_abs_temperature)
    if(fields && !g_strcmp0(op, "channelmixerrgb") && json_object_has_member(fields, "rel_temperature"))
    {
      const double rel = json_object_get_double_member(fields, "rel_temperature");
      json_object_remove_member(fields, "rel_temperature");
      json_object_set_double_member(fields, "temperature",
                                    _rel_to_abs_temperature(rel > 0.0 ? rel : REL_TEMPERATURE_NEUTRAL,
                                                            mod->multi_priority > 0 ? PIPE_WHITE_CCT
                                                                                    : _as_shot_cct(&dev->image_storage)));
    }
    if(fields && !g_strcmp0(op, "channelmixerrgb") && json_object_has_member(fields, "rel_tint"))
    {
      const double tint = CLAMP(json_object_get_double_member(fields, "rel_tint"), -TINT_LIMIT, TINT_LIMIT);
      json_object_remove_member(fields, "rel_tint");
      if(fabs(tint) > 0.005)
      {
        const float *now = mod->so->get_p(mod->params, "temperature");
        const float t = json_object_has_member(fields, "temperature")
          ? json_object_get_double_member(fields, "temperature") : (now ? *now : 5003.f);
        float x = 0.f, y = 0.f;
        _tinted_white(t, tint, &x, &y);
        json_object_set_string_member(fields, "illuminant", "DT_ILLUMINANT_CUSTOM");
        json_object_set_double_member(fields, "temperature", t);
        json_object_set_double_member(fields, "x", x);
        json_object_set_double_member(fields, "y", y);
      }
    }
    // exposure is given relative to the picture's own default (see _default_exposure)
    if(fields && !g_strcmp0(op, "exposure") && json_object_has_member(fields, "exposure"))
      json_object_set_double_member(fields, "exposure",
                                    json_object_get_double_member(fields, "exposure")
                                    + _default_exposure(&dev->image_storage, mod->multi_priority));
    JsonObject *turned = NULL;
    if(fields && !g_strcmp0(op, "ashift"))
    {
      const dt_iop_module_t *flip = dt_iop_get_module_by_op_priority(dev->iop, "flip", 0);
      const int *o = flip && flip->enabled ? flip->so->get_p(flip->params, "orientation") : NULL;
      if(_turned_sideways(o ? *o : -1, dev->image_storage.orientation))
      {
        turned = json_object_new();
        GList *names = json_object_get_members(fields);
        for(const GList *l = names; l; l = g_list_next(l))
        {
          const char *k = l->data;
          json_object_set_member(turned, !strcmp(k, "lensshift_v") ? "lensshift_h"
                                         : !strcmp(k, "lensshift_h") ? "lensshift_v" : k,
                                 json_node_copy(json_object_get_member(fields, k)));
        }
        g_list_free(names);
        fields = turned;
      }
    }
    // the live block, so setting one field layers onto the image's current
    // values instead of resetting the rest to defaults
    const void *defaults = (mod->params_size == (int32_t)mod->so->get_introspection()->size)
      ? mod->params : NULL;
    blob = _seed_and_apply(mod->so, defaults, fields, &size, err);
    if(!blob)
    {
      if(turned) json_object_unref(turned);
      return FALSE;
    }
    // as the desktop module does whenever its sliders move: crop away the empty corners perspective leaves
    if(!g_strcmp0(op, "ashift") && fields) _ashift_fill_frame(mod, blob, fields, &dev->image_storage);
    if(turned) json_object_unref(turned);
  }

  if(json_object_has_member(entry, "curve"))
  {
    JsonNode *cn = json_object_get_member(entry, "curve");
    if(!JSON_NODE_HOLDS_OBJECT(cn) && !JSON_NODE_HOLDS_ARRAY(cn))
    {
      _seterr(err, "'curve' for '%s' must be an object or an array of objects", op);
      g_free(blob);
      return FALSE;
    }
    const guint ncurves = JSON_NODE_HOLDS_ARRAY(cn) ? json_array_get_length(json_node_get_array(cn)) : 1;
    for(guint ci = 0; ci < ncurves && size == (size_t)mod->params_size; ci++)
    {
      JsonNode *one = JSON_NODE_HOLDS_ARRAY(cn) ? json_array_get_element(json_node_get_array(cn), ci) : cn;
      if(!JSON_NODE_HOLDS_OBJECT(one) || !_apply_curve(op, blob, size, json_node_get_object(one), err))
      {
        if(err && !*err) _seterr(err, "each 'curve' must be an object");
        g_free(blob);
        return FALSE;
      }
    }
  }
  if(size != (size_t)mod->params_size)
  {
    _seterr(err, "blob size %zu != module '%s' params size %d",
            size, op, mod->params_size);
    g_free(blob);
    return FALSE;
  }
  memcpy(mod->params, blob, size);
  g_free(blob);
  // a client's slider put back at neutral switches its module off. A raw file starts with exposure (the lift) and color
  // calibration (as-shot white balance) on goes back to its defaults and stays on: switching it off would be a change
  if(!enabled && mod->multi_priority == 0 && dt_image_is_rawprepare_supported(&dev->image_storage)
     && (!g_strcmp0(op, "exposure") || !g_strcmp0(op, "channelmixerrgb"))
     && !json_object_has_member(entry, "params") && !json_object_has_member(entry, "blob_hex")
     && !json_object_has_member(entry, "mask") && !json_object_has_member(entry, "spots"))
  {
    memcpy(mod->params, mod->default_params, mod->params_size);
    enabled = TRUE;
  }
  mod->enabled = enabled;
  if(json_object_has_member(entry, "mask"))
  {
    JsonNode *mn = json_object_get_member(entry, "mask");
    if(!JSON_NODE_HOLDS_OBJECT(mn)) { _seterr(err, "'mask' for '%s' must be an object", op); return FALSE; }
    if(!_apply_mask(dev, mod, json_node_get_object(mn), err)) return FALSE;
  }
  if(json_object_has_member(entry, "spots"))
  {
    JsonArray *sp = json_object_get_array_member(entry, "spots");
    if(!sp) { _seterr(err, "'spots' for '%s' must be an array", op); return FALSE; }
    if(!_apply_spots(dev, mod, sp, err)) return FALSE;
  }
  dt_dev_add_history_item_ext(dev, mod, enabled, TRUE);
  return TRUE;
}

// in-memory 8-bit RGB export "format" module; we render through this instead of
// dt_imageio_preview() because that helper builds its surface via a GUI-only
// cairo wrapper (dereferences darktable.gui->ppd) and crashes headless
typedef struct
{
  dt_imageio_module_data_t head;
  int bpp;
  uint8_t *buf;
  uint32_t width, height;
} _mcp_fmt_t;

static int _mcp_write(dt_imageio_module_data_t *data, const char *filename,
                      const void *in,
                      const dt_colorspaces_color_profile_type_t over_type,
                      const char *over_filename, void *exif, const int exif_len,
                      const dt_imgid_t imgid, const int num, const int total,
                      dt_dev_pixelpipe_t *pipe, const gboolean export_masks)
{
  _mcp_fmt_t *d = (_mcp_fmt_t *)data;
  if(!in) return 1;

  // the export writes the real size into data before calling us; sizing this
  // from the requested box breaks once a dimension is left unconstrained
  const size_t bytes = sizeof(uint32_t) * (size_t)data->width * data->height;
  g_free(d->buf);
  d->buf = g_try_malloc(bytes);
  if(!d->buf) return 1;

  memcpy(d->buf, in, bytes);
  d->width = data->width;
  d->height = data->height;
  return 0;
}
static int _mcp_bpp(dt_imageio_module_data_t *d)
{
  return 8;
}
static int _mcp_levels(dt_imageio_module_data_t *d)
{
  return IMAGEIO_RGB | IMAGEIO_INT8;
}
static const char *_mcp_mime(dt_imageio_module_data_t *d)
{
  return "memory";
}
static void _free_cb(void *p) { g_free(p); }

// render the committed history of `imgid` to a plain cairo RGB24 surface that
// owns its pixel buffer (freed when the surface is destroyed)
// what the preview being drawn is for: sRGB (darktable's "display" space here), Display P3 tagged so that the system
// converts it to the screen, or a screen's own ICC profile converted to after drawing in a space that covers it
static dt_colorspaces_color_profile_type_t _screen_space = DT_COLORSPACE_DISPLAY;
static const char *_screen_file = NULL;
static gboolean _screen_tag = FALSE;

void dt_bridge_preview_set_screen(const char *screen)
{
  _screen_space = DT_COLORSPACE_DISPLAY;
  _screen_file = NULL;
  _screen_tag = FALSE;
  if(!screen || !*screen) return;
  if(!strcmp(screen, "p3"))
  {
    _screen_space = DT_COLORSPACE_DISPLAY_P3;
    _screen_tag = TRUE;
    return;
  }
  const int space = mcp_screen_space(screen);
  if(!space) return;      // a profile that cannot be read: the picture stays sRGB
  _screen_space = space == 2 ? DT_COLORSPACE_ADOBERGB : DT_COLORSPACE_DISPLAY_P3;
  _screen_file = screen;
}

static cairo_surface_t *_render_to_surface(dt_imgid_t imgid, int w, int h,
                                           int history_end, char **err)
{
  // max_width/max_height is a bounding box and 0 means "no limit", so
  // defaulting an unset dimension would cap the one actually asked for
  if(w < 0) w = 0;
  if(h < 0) h = 0;
  if(w == 0 && h == 0)
  {
    w = 1024;
    h = 1024;
  }

  dt_imageio_module_format_t fmt;
  memset(&fmt, 0, sizeof(fmt));
  fmt.mime = _mcp_mime;
  fmt.levels = _mcp_levels;
  fmt.bpp = _mcp_bpp;
  fmt.write_image = _mcp_write;

  _mcp_fmt_t dat;
  memset(&dat, 0, sizeof(dat));
  dat.head.max_width = w;
  dat.head.max_height = h;
  dat.head.width = w;
  dat.head.height = h;
  dat.head.style_append = TRUE;
  dat.bpp = 8;
  dat.buf = NULL; // allocated by _mcp_write once the real size is known

  // NB: dt_imageio_export_with_flags returns FALSE on success
  const gboolean failed = dt_imageio_export_with_flags(
      imgid, "memory", &fmt, (dt_imageio_module_data_t *)&dat,
      TRUE, TRUE, FALSE /*hq*/, TRUE /*upscale*/, FALSE /*is_scaling*/, 1.0,
      FALSE /*thumbnail*/, NULL /*filter*/, FALSE /*copy_meta*/, FALSE /*export_masks*/,
      _screen_space, NULL, DT_INTENT_LAST, NULL, NULL,
      1, 1, NULL /*metadata*/, history_end);

  if(failed || dat.width == 0 || dat.height == 0)
  {
    g_free(dat.buf);
    _seterr(err, "render failed (invalid image or pipeline)");
    return NULL;
  }

  const int stride = cairo_format_stride_for_width(CAIRO_FORMAT_RGB24, dat.width);
  cairo_surface_t *surf =
    cairo_image_surface_create_for_data(dat.buf, CAIRO_FORMAT_RGB24, dat.width,
                                        dat.height, stride);
  if(cairo_surface_status(surf) != CAIRO_STATUS_SUCCESS)
  {
    cairo_surface_destroy(surf);
    g_free(dat.buf);
    _seterr(err, "cairo surface creation failed");
    return NULL;
  }
  static const cairo_user_data_key_t key;
  cairo_surface_set_user_data(surf, &key, dat.buf, _free_cb);
  return surf;
}

// ---------------------------------------------------------------------------
// a history without repeats
//
// a client saves its whole stack, so every save wrote each module again, and a mask again with new shape ids; and each
// step keeps a copy of every shape there is. A photo with a few masks grew by thousands of rows in some minutes, all
// read back for each preview. So a step that changes nothing is left out, and a step keeps the shapes in use only
// ---------------------------------------------------------------------------

static dt_masks_form_t *_form_in(GList *forms, const dt_mask_id_t id)
{
  for(GList *l = forms; l; l = g_list_next(l))
    if(((dt_masks_form_t *)l->data)->formid == id) return l->data;
  return NULL;
}

// whether shape `b` is drawn exactly like shape `a`, ids and names aside. `ids` gets b's id -> a's id for all of it
static gboolean _same_shape(GList *a_forms, const dt_mask_id_t a_id, GList *b_forms, const dt_mask_id_t b_id,
                            GHashTable *ids, const int depth)
{
  const dt_masks_form_t *a = _form_in(a_forms, a_id), *b = _form_in(b_forms, b_id);
  if(!a || !b || depth > DT_MASKS_NESTING_MAX || a->type != b->type || a->version != b->version
     || a->functions != b->functions || memcmp(a->source, b->source, sizeof(a->source))
     || g_list_length(a->points) != g_list_length(b->points))
    return FALSE;
  const gboolean group = (a->type & DT_MASKS_GROUP) != 0;
  if(!group && !a->functions) return FALSE;
  for(GList *p = a->points, *q = b->points; p && q; p = g_list_next(p), q = g_list_next(q))
  {
    if(!group)
    {
      if(memcmp(p->data, q->data, a->functions->point_struct_size)) return FALSE;
      continue;
    }
    dt_masks_point_group_t x = *(dt_masks_point_group_t *)p->data, y = *(dt_masks_point_group_t *)q->data;
    if(!dt_masks_point_is_marker(&x) && !dt_masks_point_is_marker(&y)
       && !_same_shape(a_forms, x.formid, b_forms, y.formid, ids, depth + 1))
      return FALSE;
    x.formid = y.formid = x.parentid = y.parentid = 0;
    if(memcmp(&x, &y, sizeof(x))) return FALSE;
  }
  g_hash_table_insert(ids, GINT_TO_POINTER(b_id), GINT_TO_POINTER(a_id));
  return TRUE;
}

static dt_mask_id_t _new_id(GHashTable *ids, const dt_mask_id_t id)
{
  gpointer to = NULL;
  return g_hash_table_lookup_extended(ids, GINT_TO_POINTER(id), NULL, &to) ? GPOINTER_TO_INT(to) : id;
}

// a retouch step names its shapes in its parameters too
static gboolean _has_spots(const dt_dev_history_item_t *h)
{
  return !g_strcmp0(h->op_name, "retouch") && (size_t)h->module->params_size >= _RT_FORMS * sizeof(_rt_form_t);
}

static void _renumber_step(dt_dev_history_item_t *h, GHashTable *ids)
{
  h->blend_params->mask_id = _new_id(ids, h->blend_params->mask_id);
  h->blend_params->blend_mask_id = _new_id(ids, h->blend_params->blend_mask_id);
  if(_has_spots(h))
    for(int i = 0; i < _RT_FORMS; i++)
    {
      _rt_form_t *rt = (_rt_form_t *)h->params + i;
      rt->formid = _new_id(ids, rt->formid);
    }
  for(GList *l = h->forms; l; l = g_list_next(l))
  {
    dt_masks_form_t *form = l->data;
    form->formid = _new_id(ids, form->formid);
    if(!(form->type & DT_MASKS_GROUP)) continue;
    for(GList *p = form->points; p; p = g_list_next(p))
    {
      dt_masks_point_group_t *pt = p->data;
      pt->formid = _new_id(ids, pt->formid);
      pt->parentid = _new_id(ids, pt->parentid);
    }
  }
}

// whether step `b` leaves its module as step `a` did. `ids` gets b's shape ids -> a's when it does
static gboolean _same_step(const dt_dev_history_item_t *a, GList *a_forms, const dt_dev_history_item_t *b,
                           GList *b_forms, GHashTable *ids)
{
  if(a->enabled != b->enabled || a->iop_order != b->iop_order || strcmp(a->multi_name, b->multi_name)
     || a->multi_name_hand_edited != b->multi_name_hand_edited)
    return FALSE;
  dt_develop_blend_params_t x = *a->blend_params, y = *b->blend_params;
  const dt_mask_id_t a_id[2] = { x.mask_id, x.blend_mask_id }, b_id[2] = { y.mask_id, y.blend_mask_id };
  x.mask_id = y.mask_id = x.blend_mask_id = y.blend_mask_id = 0;
  if(memcmp(&x, &y, sizeof(x))) return FALSE;
  for(int k = 0; k < 2; k++)
  {
    if(dt_is_valid_maskid(a_id[k]) != dt_is_valid_maskid(b_id[k])) return FALSE;
    if(dt_is_valid_maskid(a_id[k]) && !_same_shape(a_forms, a_id[k], b_forms, b_id[k], ids, 0)) return FALSE;
  }
  const int size = b->module->params_size;
  if(!_has_spots(b)) return size == 0 || !memcmp(a->params, b->params, size);
  uint8_t *params = g_malloc(size);
  memcpy(params, b->params, size);
  for(int i = 0; i < _RT_FORMS; i++)
  {
    _rt_form_t *rt = (_rt_form_t *)params + i;
    rt->formid = _new_id(ids, rt->formid);
  }
  const gboolean same = !memcmp(a->params, params, size);
  g_free(params);
  return same;
}

static void _keep_shape(GList *forms, const dt_mask_id_t id, GHashTable *used, const int depth)
{
  if(depth > DT_MASKS_NESTING_MAX || !dt_is_valid_maskid(id) || g_hash_table_contains(used, GINT_TO_POINTER(id))) return;
  const dt_masks_form_t *form = _form_in(forms, id);
  if(!form) return;
  g_hash_table_add(used, GINT_TO_POINTER(id));
  if(!(form->type & DT_MASKS_GROUP)) return;
  for(GList *p = form->points; p; p = g_list_next(p))
  {
    const dt_masks_point_group_t *pt = p->data;
    if(!dt_masks_point_is_marker(pt)) _keep_shape(forms, pt->formid, used, depth + 1);
  }
}

// leave out the steps from number `first` on that change nothing, and the shapes no module uses at a step. The steps
// before `first` stay, with their numbers. Does nothing to a history made with darktable's mask manager, which keeps shapes
// that belong to no module. Returns how many steps and shapes went
static int _history_tidy(dt_develop_t *dev, const int first)
{
  const int steps = (int)g_list_length(dev->history);
  if(dev->history_end < steps) return 0;   // the person went back to an earlier step: the later ones are kept
  dev->history_end = steps;                // more than there are: an engine ended during a save left that behind
  for(GList *l = dev->history; l; l = g_list_next(l))
  {
    const dt_dev_history_item_t *h = l->data;
    if(!h->module || !h->params || !h->blend_params || !g_strcmp0(h->op_name, "mask_manager")) return 0;
  }
  GHashTable *last = g_hash_table_new(g_direct_hash, g_direct_equal);   // module -> its latest step
  GHashTable *ids = g_hash_table_new(g_direct_hash, g_direct_equal);
  GList *forms = NULL;   // the shapes in force, owned by the step that brought them
  int gone = 0, num = 0;
  for(GList *l = dev->history; l; num++)
  {
    GList *next = g_list_next(l);
    dt_dev_history_item_t *h = l->data;
    if(num >= first)
    {
      _renumber_step(h, ids);
      const dt_dev_history_item_t *before = g_hash_table_lookup(last, h->module);
      GHashTable *step_ids = g_hash_table_new(g_direct_hash, g_direct_equal);
      if(before && _same_step(before, forms, h, h->forms ? h->forms : forms, step_ids))
      {
        GHashTableIter it;
        gpointer from, to;
        g_hash_table_iter_init(&it, step_ids);
        while(g_hash_table_iter_next(&it, &from, &to))
          if(from != to) g_hash_table_insert(ids, from, to);
        g_hash_table_destroy(step_ids);
        dt_dev_free_history_item(h);
        dev->history = g_list_delete_link(dev->history, l);
        dev->history_end--;
        gone++;
        l = next;
        continue;
      }
      g_hash_table_destroy(step_ids);
    }
    g_hash_table_insert(last, h->module, h);
    // the step just before may have been changed in place by the save: its shapes are looked at too
    if(h->forms && num >= first - 1)
    {
      GHashTable *used = g_hash_table_new(g_direct_hash, g_direct_equal);
      GHashTableIter it;
      gpointer step;
      g_hash_table_iter_init(&it, last);
      while(g_hash_table_iter_next(&it, NULL, &step))
      {
        const dt_dev_history_item_t *of = step;
        _keep_shape(h->forms, of->blend_params->mask_id, used, 0);
        _keep_shape(h->forms, of->blend_params->blend_mask_id, used, 0);
        if(_has_spots(of))
          for(int i = 0; i < _RT_FORMS; i++) _keep_shape(h->forms, ((_rt_form_t *)of->params)[i].formid, used, 0);
      }
      for(GList *f = h->forms; f;)
      {
        GList *after = g_list_next(f);
        dt_masks_form_t *form = f->data;
        // taken out of the set once seen: a second shape of that id is a copy that was renumbered
        if(!g_hash_table_remove(used, GINT_TO_POINTER(form->formid)) && h->forms->next)
        {
          h->forms = g_list_delete_link(h->forms, f);
          dt_masks_free_form(form);
          gone++;
        }
        f = after;
      }
      g_hash_table_destroy(used);
    }
    if(h->forms) forms = h->forms;
    l = next;
  }
  g_hash_table_destroy(last);
  g_hash_table_destroy(ids);
  return gone;
}

// photos edited before saves left out what did not change: put their history right once, when it is first read
#define _BLOATED_ROWS 1500
static void _history_repair(const dt_imgid_t imgid)
{
  if(_read_only) return;
  sqlite3_stmt *st = NULL;
  int rows = 0;
  if(sqlite3_prepare_v2(dt_database_get(darktable.db), "SELECT COUNT(*) FROM main.masks_history WHERE imgid = ?1", -1,
                        &st, NULL) != SQLITE_OK) return;
  sqlite3_bind_int(st, 1, imgid);
  if(sqlite3_step(st) == SQLITE_ROW) rows = sqlite3_column_int(st, 0);
  sqlite3_finalize(st);
  if(rows < _BLOATED_ROWS) return;
  dt_develop_t dev;
  dt_dev_init(&dev, FALSE);
  dt_dev_load_image(&dev, imgid);
  // a row that could not be read is not in dev: writing would lose it
  int saved = -1;
  if(sqlite3_prepare_v2(dt_database_get(darktable.db), "SELECT COUNT(*) FROM main.history WHERE imgid = ?1", -1, &st,
                        NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    if(sqlite3_step(st) == SQLITE_ROW) saved = sqlite3_column_int(st, 0);
    sqlite3_finalize(st);
  }
  if(saved == (int)g_list_length(dev.history) && _history_tidy(&dev, 0) > 0)
  {
    dt_database_start_transaction(darktable.db);
    dt_dev_write_history_ext(&dev, imgid);
    dt_database_release_transaction(darktable.db);
  }
  dt_dev_cleanup(&dev);
}

static void _history_key(const dt_imgid_t imgid, char *out, const size_t n);
static void _live_adopt(const dt_imgid_t src, const char *pre_key, JsonArray *stack, const int history_end);

// commit the requested edits to the image's history. the stack goes to the
// image itself, not a throwaway copy, so it persists
static gchar *_edits_mark(const dt_imgid_t imgid);

static gboolean _commit_stack(dt_imgid_t work, JsonArray *stack,
                              gboolean disable_tone_mappers, int *history_end,
                              gboolean scratch, char **err)
{
  const guint n_stack = stack ? json_array_get_length(stack) : 0;
  const gboolean has_edits = disable_tone_mappers || n_stack > 0;
  char pre_key[160];
  pre_key[0] = '\0';
  if(!scratch) _history_key(work, pre_key, sizeof(pre_key));
  const int asked_end = *history_end;

  if(has_edits)
  {
    // a scratch row is removed again before the request returns, so editing it
    // changes nothing the caller could keep and needs no read-only refusal
    if(_read_only && !scratch)
    {
      _seterr(err, "server is --read-only: applying a stack would modify image %d",
              work);
      return FALSE;
    }

    gchar *before = scratch ? NULL : _edits_mark(work);
    dt_develop_t dev;
    dt_dev_init(&dev, FALSE);
    dt_dev_load_image(&dev, work);

    // dt_dev_load_image() reads the history but does not replay it into module
    // params (the darkroom does that at develop.c:1702), so without this a
    // stack layers onto stale values. truncating here also keeps the stack
    if(*history_end != -1)
    {
      // a value past the end would be written to images.history_end and the
      // sidecar as-is, and read back unclamped
      const int n_items = (int)g_list_length(dev.history);
      dt_dev_pop_history_items_ext(&dev, MIN(*history_end, n_items));
      *history_end = -1;
    }
    else
      dt_dev_pop_history_items_ext(&dev, dev.history_end);

    if(disable_tone_mappers)
    {
      // the display transforms plugins/darkroom/workflow chooses between
      // (modulegroups.c:1938), plus basecurve for the display-referred one
      const char *tms[] = { "sigmoid", "filmicrgb", "agx", "spektrafilm",
                            "basecurve", NULL };
      for(int i = 0; tms[i]; i++)
      {
        dt_iop_module_t *m = dt_iop_get_module_by_op_priority(dev.iop, tms[i], 0);
        if(m && m->enabled)
        {
          m->enabled = FALSE;
          dt_dev_add_history_item_ext(&dev, m, FALSE, TRUE);
        }
      }
    }

    const int first_new = dev.history_end;

    // entries without a mask first: a mask is converted with the crop, rotation and straightening in place
    for(guint pass = 0; pass < 2; pass++)
      for(guint i = (_frame_close(), 0); i < n_stack; i++)
      {
        JsonNode *en = json_array_get_element(stack, i);
        if(JSON_NODE_HOLDS_OBJECT(en) && _entry_has_mask(json_node_get_object(en)) != (pass == 1)) continue;
        if(!JSON_NODE_HOLDS_OBJECT(en)
           || !_apply_entry(&dev, json_node_get_object(en), err))
        {
          if(JSON_NODE_HOLDS_OBJECT(en) == FALSE)
            _seterr(err, "stack[%u] is not an object", i);
          _frame_close();
          dt_dev_cleanup(&dev);
          g_free(before);
          return FALSE;
        }
      }
    _frame_close();

    _history_tidy(&dev, first_new);
    dt_database_start_transaction(darktable.db);
    dt_dev_write_history_ext(&dev, work);
    dt_database_release_transaction(darktable.db);
    dt_dev_cleanup(&dev);

    // direct rather than dt_image_synch_xmp(), whose queue is drained by a
    // background job that a request-scoped server outlives
    if(!scratch)
    {
      // what "sort by last edited" goes by; a save that changes nothing is not an edit
      gchar *after = _edits_mark(work);
      if(g_strcmp0(before, after)) dt_image_cache_set_change_timestamp(work);
      g_free(after);
      g_free(before);
      dt_image_write_sidecar_file(work);
      _live_adopt(work, pre_key, stack, asked_end);
    }
  }
  return TRUE;
}

// import/resolve, develop, render, and undo a scratch import afterwards
static cairo_surface_t *_render_surface(const char *path, int imgid_in, int width,
                                        int height, JsonArray *stack,
                                        gboolean disable_tone_mappers, int history_end,
                                        char **err)
{
  // -1 is the only "whole history" value; anything else negative would be
  // stored verbatim by dt_dev_pop_history_items_ext() and then persisted
  if(history_end < -1)
  {
    _seterr(err, "history_end must be -1 (all) or >= 0");
    return NULL;
  }

  dt_mcp_scratch_t sc = { FALSE, NO_FILMID, NULL, { NULL, FALSE } };
  const dt_imgid_t work = _resolve_input(path, imgid_in, &sc, err);
  if(!dt_is_valid_imgid(work)) return NULL;

  // a scratch row is dropped whole, so only an image the caller keeps needs
  // holding. the two never mute the sidecar at the same time
  dt_mcp_pristine_t pr;
  _pristine_hold(sc.active ? NO_IMGID : work, &pr);

  cairo_surface_t *surf = NULL;
  if(_commit_stack(work, stack, disable_tone_mappers, &history_end, sc.active, err))
    surf = _render_to_surface(work, width, height, history_end, err);

  _pristine_release(&pr);
  if(sc.active) _drop_scratch(&sc);
  return surf;
}

// save a stack onto an image: the first half of a render, without the rendering. A client saves a slider move
// a moment after it stops, and the render that used to carry the save took the engine 1.7 s on a 45 megapixel photo
// (it decodes the whole image) while the next drag waited behind it
gboolean dt_bridge_commit_edit(int imgid_in, void *stack_jsonarray, char **err)
{
  if(imgid_in <= 0) { _seterr(err, "commit_edit: imgid is required"); return FALSE; }
  if(!_require_image(imgid_in, "commit_edit", err)) return FALSE;
  const dt_image_t *img = dt_image_cache_get(imgid_in, 'r');
  const gboolean developed = img && (img->flags & DT_IMAGE_AUTO_PRESETS_APPLIED);
  if(img) dt_image_cache_read_release(img);
  if(!developed)
  {
    // the first render of an image applies its automatic modules and marks it so; saving alone leaves that mark
    // unset, and the picture saved then differs from what a render saves. So the once-only cost stays with the first
    // save (a client that has already made the photo's view or thumbnail has paid it)
    cairo_surface_t *surf = _render_surface(NULL, imgid_in, 64, 64, (JsonArray *)stack_jsonarray, FALSE, -1, err);
    if(!surf) return FALSE;
    cairo_surface_destroy(surf);
    return TRUE;
  }
  dt_mcp_scratch_t sc = { FALSE, NO_FILMID, NULL, { NULL, FALSE } };
  const dt_imgid_t work = _resolve_input(NULL, imgid_in, &sc, err);
  if(!dt_is_valid_imgid(work)) return FALSE;
  dt_mcp_pristine_t pr;
  _pristine_hold(sc.active ? NO_IMGID : work, &pr);
  int history_end = -1;
  const gboolean ok = _commit_stack(work, (JsonArray *)stack_jsonarray, FALSE, &history_end, sc.active, err);
  _pristine_release(&pr);
  if(sc.active) _drop_scratch(&sc);
  return ok;
}

static cairo_status_t _png_writer(void *closure, const unsigned char *data,
                                  unsigned int length)
{
  g_byte_array_append((GByteArray *)closure, data, length);
  return CAIRO_STATUS_SUCCESS;
}

static gboolean _encode_jpeg(cairo_surface_t *surf, const int quality, uint8_t **out, size_t *out_len);

// a PNG of a whole large photo takes seconds to compress
static gboolean _render_jpeg = FALSE;
void dt_bridge_render_set_jpeg(const gboolean on) { _render_jpeg = on; }

gboolean dt_bridge_render_png(const char *path, int imgid_in, int width, int height,
                              void *stack_jsonarray, gboolean disable_tone_mappers,
                              int history_end, uint8_t **png_out, size_t *png_len,
                              char **err)
{
  cairo_surface_t *surf = _render_surface(path, imgid_in, width, height,
                                          (JsonArray *)stack_jsonarray,
                                          disable_tone_mappers,
                                          history_end, err);
  gboolean ok = FALSE;
  if(surf && _render_jpeg)
  {
    ok = _encode_jpeg(surf, 97, png_out, png_len);
    if(!ok) _seterr(err, "JPEG encoding failed");
    cairo_surface_destroy(surf);
  }
  else if(surf)
  {
    GByteArray *buf = g_byte_array_new();
    if(cairo_surface_write_to_png_stream(surf, _png_writer, buf) == CAIRO_STATUS_SUCCESS)
    {
      *png_len = buf->len;
      *png_out = g_byte_array_free(buf, FALSE); // hand raw bytes to caller
      ok = TRUE;
    }
    else { g_byte_array_free(buf, TRUE); _seterr(err, "PNG encoding failed"); }
    cairo_surface_destroy(surf);
  }
  return ok;
}

// a cairo RGB24 surface (B, G, R, unused per pixel on little-endian) as a JPEG in memory
static gboolean _encode_jpeg(cairo_surface_t *surf, const int quality, uint8_t **out, size_t *out_len)
{
  cairo_surface_flush(surf);
  const int w = cairo_image_surface_get_width(surf);
  const int h = cairo_image_surface_get_height(surf);
  const int stride = cairo_image_surface_get_stride(surf);
  const unsigned char *data = cairo_image_surface_get_data(surf);
  if(!data || w <= 0 || h <= 0) return FALSE;

  struct jpeg_compress_struct cinfo;
  struct jpeg_error_mgr jerr;
  cinfo.err = jpeg_std_error(&jerr);
  jpeg_create_compress(&cinfo);
  unsigned char *mem = NULL;
  unsigned long mem_len = 0;
  jpeg_mem_dest(&cinfo, &mem, &mem_len);
  cinfo.image_width = w;
  cinfo.image_height = h;
  cinfo.input_components = 3;
  cinfo.in_color_space = JCS_RGB;
  jpeg_set_defaults(&cinfo);
  jpeg_set_quality(&cinfo, quality, TRUE);
  // the default halves the colors' resolution (4:2:0), which softens fine colored detail and edges; a picture asked
  // for at high quality keeps every color sample
  if(quality >= 95)
    for(int c = 0; c < 3; c++) cinfo.comp_info[c].h_samp_factor = cinfo.comp_info[c].v_samp_factor = 1;
  jpeg_start_compress(&cinfo, TRUE);
  if(_screen_tag)
  {
    const dt_colorspaces_color_profile_t *p3 = dt_colorspaces_get_profile(DT_COLORSPACE_DISPLAY_P3, "",
                                                                          DT_PROFILE_DIRECTION_ANY);
    cmsUInt32Number icc_len = 0;
    if(p3 && cmsSaveProfileToMem(p3->profile, NULL, &icc_len))
    {
      JOCTET *icc = g_malloc(icc_len);
      if(cmsSaveProfileToMem(p3->profile, icc, &icc_len)) jpeg_write_icc_profile(&cinfo, icc, icc_len);
      g_free(icc);
    }
  }
  unsigned char *row = g_malloc((size_t)w * 3);
  while(cinfo.next_scanline < cinfo.image_height)
  {
    const uint32_t *px = (const uint32_t *)(data + (size_t)cinfo.next_scanline * stride);
    for(int x = 0; x < w; x++)
    {
      row[3 * x] = (px[x] >> 16) & 0xff;
      row[3 * x + 1] = (px[x] >> 8) & 0xff;
      row[3 * x + 2] = px[x] & 0xff;
    }
    JSAMPROW rp = row;
    jpeg_write_scanlines(&cinfo, &rp, 1);
  }
  g_free(row);
  jpeg_finish_compress(&cinfo);
  jpeg_destroy_compress(&cinfo);
  // the library allocated with malloc; hand over a glib copy so the caller frees it like the PNG bytes
  *out = g_malloc(mem_len);
  memcpy(*out, mem, mem_len);
  *out_len = mem_len;
  free(mem);
  return TRUE;
}

// the original of a photo as the library names it, or NULL when there is no such photo; the caller frees it.
// only the database is asked
static char *_original_path(const int imgid)
{
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_stmt *st = NULL;
  char *path = NULL;
  if(db && sqlite3_prepare_v2(db, "SELECT f.folder, i.filename FROM main.images i JOIN main.film_rolls f"
                                  " ON f.id = i.film_id WHERE i.id = ?1", -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    if(sqlite3_step(st) == SQLITE_ROW)
      path = g_build_filename((const char *)sqlite3_column_text(st, 0), (const char *)sqlite3_column_text(st, 1), NULL);
    sqlite3_finalize(st);
  }
  return path;
}

// whether a whole copy of the photo is kept on this computer; darktable reads it when the original is away
static gboolean _kept_here(const int imgid)
{
  char path[PATH_MAX] = { 0 };
  gboolean from_cache = TRUE;
  dt_image_full_path(imgid, path, sizeof(path), &from_cache);
  return from_cache;
}

char *dt_bridge_offline_copies_json(void *imgids_jsonarray, const gboolean keep, char **err)
{
  JsonArray *ids = imgids_jsonarray;
  if(_read_only || !ids || !json_array_get_length(ids))
  {
    _seterr(err, _read_only ? "server is --read-only: cannot keep copies" : "offline_copies: need 'imgids'");
    return NULL;
  }
  int done = 0, failed = 0;
  for(guint i = 0; i < json_array_get_length(ids); i++)
  {
    const dt_imgid_t imgid = json_array_get_int_element(ids, i);
    // a share that does not answer would hang the copy
    char *path = _original_path(imgid);
    const gboolean there = path && mcp_reach_path(path) == MCP_REACH_OK;
    g_free(path);
    // TRUE from darktable means it could not
    const gboolean ok = keep ? there && !dt_image_local_copy_set(imgid) : there && !dt_image_local_copy_reset(imgid);
    if(ok) done++; else failed++;
  }
  return g_strdup_printf("{\"done\":%d,\"failed\":%d}", done, failed);
}

gboolean dt_bridge_original_readable(const int imgid, char **err)
{
  if(_kept_here(imgid)) return TRUE;
  char *path = _original_path(imgid);
  if(!path) return TRUE;  // no such photo: the tool says so in its own words
  const mcp_reach_t state = mcp_reach_path(path);
  if(state != MCP_REACH_OK && err)
  {
    char *why = mcp_reach_message(state, path);
    _seterr(err, "%s", why);
    g_free(why);
  }
  g_free(path);
  return state == MCP_REACH_OK;
}

static gboolean _image_away(const dt_imgid_t imgid)
{
  return !dt_bridge_original_readable(imgid, NULL);
}

void dt_bridge_watch_originals(void)
{
  dt_image_original_away = _image_away;
}

// g_file_test() for a folder, without hanging on a share that does not answer
static gboolean _folder_there(const char *folder)
{
  return mcp_reach_path(folder) == MCP_REACH_OK && g_file_test(folder, G_FILE_TEST_IS_DIR);
}

// a thumbnail made earlier, of whatever size is nearest, for a photo whose original cannot be read now
static gboolean _thumbnail_kept(const int imgid, const int size, uint8_t **png, size_t *len)
{
  char cachedir[PATH_MAX] = { 0 };
  dt_loc_get_user_cache_dir(cachedir, sizeof(cachedir));
  char *folder = g_build_filename(cachedir, "thumbnails", NULL);
  char *prefix = g_strdup_printf("%d-", imgid);
  char *best = NULL;
  int best_off = G_MAXINT;
  gint64 best_time = 0;
  GDir *dir = g_dir_open(folder, 0, NULL);
  const char *name;
  while(dir && (name = g_dir_read_name(dir)))
  {
    if(!g_str_has_prefix(name, prefix) || !g_str_has_suffix(name, "-c.png")) continue;
    const int off = abs(atoi(name + strlen(prefix)) - size);
    char *file = g_build_filename(folder, name, NULL);
    GStatBuf st;
    const gint64 when = g_stat(file, &st) ? 0 : (gint64)st.st_mtime;
    if(off < best_off || (off == best_off && when > best_time))
    {
      g_free(best);
      best = file;
      best_off = off;
      best_time = when;
    }
    else
      g_free(file);
  }
  if(dir) g_dir_close(dir);
  gchar *data = NULL;
  gsize n = 0;
  const gboolean ok = best && g_file_get_contents(best, &data, &n, NULL) && n > 0;
  if(ok)
  {
    *png = (uint8_t *)data;
    *len = n;
  }
  else
    g_free(data);
  g_free(best);
  g_free(prefix);
  g_free(folder);
  return ok;
}

// cache file for an image at a size; the name carries a checksum of the
// decoded history, so editing the image makes the old file unreachable. the
// stored history hash is not used: a stack render does not refresh it
// the time the photo's file was last written. a file changed by another program (edited in an image editor) has
// its decoded pixels dropped, so that what is drawn next is what is in the file now
static gint64 _file_revision(const int imgid)
{
  static GMutex lock;
  static GHashTable *seen = NULL;
  char path[PATH_MAX] = { 0 };
  gboolean from_cache = FALSE;
  dt_image_full_path(imgid, path, sizeof(path), &from_cache);
  GStatBuf st;
  if(g_stat(path, &st)) return 0;
  const gint64 now = (gint64)st.st_mtime;
  g_mutex_lock(&lock);
  if(!seen) seen = g_hash_table_new_full(g_direct_hash, g_direct_equal, NULL, g_free);
  gint64 *was = g_hash_table_lookup(seen, GINT_TO_POINTER(imgid));
  const gboolean changed = was && *was != now;
  if(!was)
  {
    was = g_new(gint64, 1);
    g_hash_table_insert(seen, GINT_TO_POINTER(imgid), was);
  }
  *was = now;
  g_mutex_unlock(&lock);
  if(changed)
  {
    // remove() only drops the small sizes: the decoded file itself has to go too
    dt_mipmap_cache_remove((dt_imgid_t)imgid);
    dt_mipmap_cache_evict_at_size((dt_imgid_t)imgid, DT_MIPMAP_F);
    dt_mipmap_cache_evict_at_size((dt_imgid_t)imgid, DT_MIPMAP_FULL);
  }
  return now;
}

static char *_thumbnail_cache_file(int imgid, int size)
{
  char *err = NULL;
  _history_as_stored = TRUE;
  char *history = dt_bridge_get_history_json(imgid, &err);
  _history_as_stored = FALSE;
  g_free(err);
  // a merged picture redone under the same id has the same history and a new file: its revision is part of the key
  int rev = 0;
  {
    sqlite3 *db = dt_database_get(darktable.db);
    sqlite3_stmt *rs = NULL;
    if(db && sqlite3_prepare_v2(db, "SELECT rev FROM main.lighthouse_merges WHERE result_id = ?1", -1, &rs, NULL) == SQLITE_OK)
    {
      sqlite3_bind_int(rs, 1, imgid);
      if(sqlite3_step(rs) == SQLITE_ROW) rev = sqlite3_column_int(rs, 0);
      sqlite3_finalize(rs);
    }
  }
  char *keyed = g_strdup_printf("%s#%d#%" G_GINT64_FORMAT, history ? history : "", rev, _file_revision(imgid));
  char *sum = g_compute_checksum_for_string(G_CHECKSUM_SHA1, keyed, -1);
  g_free(keyed);
  g_free(history);

  char cachedir[PATH_MAX] = { 0 };
  dt_loc_get_user_cache_dir(cachedir, sizeof(cachedir));
  char *dir = g_build_filename(cachedir, "thumbnails", NULL);
  g_mkdir_with_parents(dir, 0755);
  // "-c" marks files written after the red/blue fix to the mipmap thumbnails; older ones are never read again
  char *name = g_strdup_printf("%d-%d-%s-c.png", imgid, size, sum);
  char *file = g_build_filename(dir, name, NULL);
  g_free(name);
  g_free(sum);
  g_free(dir);
  return file;
}

// an exact area-average downscale of an R,G,B,x picture to w x h R,G,B (the average of the source pixels each
// destination pixel covers, with fractional weights at the edges), two separable passes. it is what a thumbnail
// wants: no aliasing, and it replaced cairo's CAIRO_FILTER_BEST, which cost about 19 ms for a 256 px thumbnail
static uint8_t *_area_downscale_rgbx(const uint8_t *src, const int sw, const int sh, const int dw, const int dh)
{
  float *tmp = g_try_malloc((size_t)dw * sh * 3 * sizeof(float));
  uint8_t *dst = g_try_malloc((size_t)dw * dh * 3);
  if(!tmp || !dst) { g_free(tmp); g_free(dst); return NULL; }
  const double sx = (double)sw / dw, sy = (double)sh / dh;
  // horizontal: sw -> dw for each source row
  for(int y = 0; y < sh; y++)
  {
    const uint8_t *row = src + (size_t)y * sw * 4;
    float *o = tmp + (size_t)y * dw * 3;
    for(int x = 0; x < dw; x++)
    {
      const double a = x * sx, b = (x + 1) * sx;
      const int i0 = (int)a, i1 = MIN(sw - 1, (int)ceil(b) - 1);
      float r = 0, g = 0, bl = 0, wsum = 0;
      for(int i = i0; i <= i1; i++)
      {
        const float wgt = (float)(MIN(b, i + 1.0) - MAX(a, (double)i));
        r += wgt * row[4 * i];
        g += wgt * row[4 * i + 1];
        bl += wgt * row[4 * i + 2];
        wsum += wgt;
      }
      const float inv = wsum > 0 ? 1.0f / wsum : 0.0f;
      o[3 * x] = r * inv;
      o[3 * x + 1] = g * inv;
      o[3 * x + 2] = bl * inv;
    }
  }
  // vertical: sh -> dh
  for(int y = 0; y < dh; y++)
  {
    const double a = y * sy, b = (y + 1) * sy;
    const int j0 = (int)a, j1 = MIN(sh - 1, (int)ceil(b) - 1);
    float wsum = 0;
    for(int j = j0; j <= j1; j++) wsum += (float)(MIN(b, j + 1.0) - MAX(a, (double)j));
    const float inv = wsum > 0 ? 1.0f / wsum : 0.0f;
    uint8_t *o = dst + (size_t)y * dw * 3;
    for(int x = 0; x < dw * 3; x++)
    {
      float v = 0;
      for(int j = j0; j <= j1; j++)
        v += (float)(MIN(b, j + 1.0) - MAX(a, (double)j)) * tmp[(size_t)j * dw * 3 + x];
      o[x] = (uint8_t)CLAMP((int)(v * inv + 0.5f), 0, 255);
    }
  }
  g_free(tmp);
  return dst;
}

static void _png_write_cb(png_structp png, png_bytep data, png_size_t length)
{
  g_byte_array_append((GByteArray *)png_get_io_ptr(png), data, length);
}

static void _png_flush_cb(png_structp png) {}

// an 8-bit RGB PNG at a fast compression level: a thumbnail is written once and read many times, but the
// default zlib level cost about 9 ms of a cold thumbnail for a few percent of file size
static gboolean _write_png_rgb_fast(const uint8_t *rgb, const int w, const int h, uint8_t **png_out, size_t *png_len)
{
  png_structp png = png_create_write_struct(PNG_LIBPNG_VER_STRING, NULL, NULL, NULL);
  png_infop info = png ? png_create_info_struct(png) : NULL;
  if(!png || !info) { if(png) png_destroy_write_struct(&png, NULL); return FALSE; }
  GByteArray *buf = g_byte_array_new();
  if(setjmp(png_jmpbuf(png)))
  {
    png_destroy_write_struct(&png, &info);
    g_byte_array_free(buf, TRUE);
    return FALSE;
  }
  png_set_write_fn(png, buf, _png_write_cb, _png_flush_cb);
  png_set_IHDR(png, info, w, h, 8, PNG_COLOR_TYPE_RGB, PNG_INTERLACE_NONE, PNG_COMPRESSION_TYPE_DEFAULT,
               PNG_FILTER_TYPE_DEFAULT);
  png_set_compression_level(png, 1);
  png_set_filter(png, PNG_FILTER_TYPE_BASE, PNG_FILTER_SUB);
  png_write_info(png, info);
  for(int y = 0; y < h; y++) png_write_row(png, (png_bytep)(rgb + (size_t)y * w * 3));
  png_write_end(png, NULL);
  png_destroy_write_struct(&png, &info);
  *png_len = buf->len;
  *png_out = g_byte_array_free(buf, FALSE);
  return TRUE;
}

// a picture nobody has developed yet needs no pipeline for its thumbnail:
// darktable's own mipmap cache holds one, and for a raw file it comes from the
// embedded preview instead of a full demosaic. it is not used once the image
// has a history, so a thumbnail always matches what the editor shows
static gboolean _thumbnail_from_mipmap(int imgid, int size, gboolean even_if_developed, uint8_t **png_out, size_t *png_len)
{
  // an id that is not in the library gets a cache entry with nothing behind it, and the blocking mipmap read below then waits for ever
  if(!dt_is_valid_imgid((dt_imgid_t)imgid) || !_image_exists((dt_imgid_t)imgid)) return FALSE;
  const dt_image_t *img = dt_image_cache_get(imgid, 'r');
  if(!img) return FALSE;
  const gboolean developed = (img->flags & DT_IMAGE_AUTO_PRESETS_APPLIED) != 0;
  dt_image_cache_read_release(img);
  if(developed && !even_if_developed) return FALSE;

  dt_mipmap_buffer_t mip;
  dt_mipmap_cache_get(&mip, imgid, dt_mipmap_cache_get_matching_size(size, size), DT_MIPMAP_BLOCKING, 'r');
  gboolean ok = FALSE;
  if(mip.buf && mip.width > 0 && mip.height > 0)
  {
    const double scale = MIN(1.0, (double)size / MAX(mip.width, mip.height));
    const int w = MAX(1, (int)(mip.width * scale + 0.5)), h = MAX(1, (int)(mip.height * scale + 0.5));
    // the mipmap holds R,G,B,x bytes, the order a PNG wants, so there is no red/blue swap to do
    uint8_t *rgb = _area_downscale_rgbx(mip.buf, mip.width, mip.height, w, h);
    if(rgb)
    {
      ok = _write_png_rgb_fast(rgb, w, h, png_out, png_len);
      g_free(rgb);
    }
  }
  dt_mipmap_cache_release(&mip);
  return ok;
}

// the picture a photo opens with while its real render is made: the preview the camera stored in the file, at up to 2048
// pixels, as saved by the camera (no edits). it reads a few hundred KB instead of decoding the whole raw, so it is there at
// once even for a big raw on a network share. darktable's mipmap cache keeps it, on disk too
gboolean dt_bridge_quick_look_png(int imgid, int size, uint8_t **png_out, size_t *png_len, char **err)
{
  if(!_require_image(imgid, "thumbnail", err) || !dt_bridge_original_readable(imgid, err)) return FALSE;
  if(!_thumbnail_from_mipmap(imgid, CLAMP(size, 64, 2048), TRUE, png_out, png_len))
  {
    _seterr(err, "no stored preview for this photo");
    return FALSE;
  }
  return TRUE;
}

static GMutex _pipe_mutex;
static __thread gboolean _pool_thread = FALSE;
static volatile gint _pool_busy = 0, _pool_dirty = 0;

void dt_bridge_pipe_lock(void) { g_mutex_lock(&_pipe_mutex); }
void dt_bridge_pipe_unlock(void) { g_mutex_unlock(&_pipe_mutex); }
void dt_bridge_mark_pool_thread(void) { _pool_thread = TRUE; }
gboolean dt_bridge_pool_busy(void) { return g_atomic_int_get(&_pool_busy) > 0; }
gboolean dt_bridge_pool_take_dirty(void) { return g_atomic_int_compare_and_exchange(&_pool_dirty, 1, 0); }

gboolean dt_bridge_thumbnail_png(int imgid, int size, uint8_t **png_out,
                                 size_t *png_len, gboolean *cached, char **err)
{
  if(imgid <= 0) { _seterr(err, "thumbnail: imgid is required"); return FALSE; }
  if(size < 16) size = 16;
  if(size > 1024) size = 1024;

  // the original cannot be read: the thumbnail made while it could is still the photo, and nothing is rendered
  // (a failed render would be remembered and shown after the share is back)
  char *why = NULL;
  if(!dt_bridge_original_readable(imgid, &why))
  {
    if(_thumbnail_kept(imgid, size, png_out, png_len))
    {
      g_free(why);
      *cached = TRUE;
      return TRUE;
    }
    if(err) *err = why;
    else g_free(why);
    return FALSE;
  }

  char *file = _thumbnail_cache_file(imgid, size);
  gchar *data = NULL;
  gsize len = 0;
  if(g_file_get_contents(file, &data, &len, NULL) && len > 0)
  {
    g_free(file);
    *png_out = (uint8_t *)data;
    *png_len = len;
    *cached = TRUE;
    return TRUE;
  }
  g_free(data);
  g_free(file);

  *cached = FALSE;
  if(!_thumbnail_from_mipmap(imgid, size, FALSE, png_out, png_len))
  {
    // a worker takes the pipeline lock the request thread holds for every other tool
    const gboolean pooled = _pool_thread;
    if(pooled)
    {
      g_atomic_int_inc(&_pool_busy);
      dt_bridge_pipe_lock();
    }
    const gboolean ok = dt_bridge_render_png(NULL, imgid, size, size, NULL, FALSE, -1, png_out, png_len, err);
    if(pooled)
    {
      dt_bridge_pipe_unlock();
      g_atomic_int_set(&_pool_dirty, 1);
      g_atomic_int_dec_and_test(&_pool_busy);
    }
    if(!ok) return FALSE;
  }
  // the first render of an undeveloped image writes its auto-applied history,
  // so the key is derived again after rendering
  file = _thumbnail_cache_file(imgid, size);
  // a failed cache write only costs speed, so it is not an error
  g_file_set_contents(file, (const gchar *)*png_out, *png_len, NULL);
  g_free(file);
  return TRUE;
}

// make the thumbnail if it is not made yet, without reading one that is: for building the whole library's
gboolean dt_bridge_thumbnail_build(int imgid, int size, gboolean *cached, char **err)
{
  if(imgid <= 0) { _seterr(err, "thumbnail: imgid is required"); return FALSE; }
  size = CLAMP(size, 16, 1024);
  if(!dt_bridge_original_readable(imgid, err)) return FALSE;
  char *file = _thumbnail_cache_file(imgid, size);
  GStatBuf st;
  *cached = g_stat(file, &st) == 0 && st.st_size > 0;
  g_free(file);
  if(*cached) return TRUE;
  uint8_t *png = NULL;
  size_t len = 0;
  const gboolean ok = dt_bridge_thumbnail_png(imgid, size, &png, &len, cached, err);
  g_free(png);
  return ok;
}

// the picture a viewer shows when a photo is opened or flipped to: the photo as saved, screen sized, as a JPEG kept
// on disk under the same history checksum as the thumbnails, so an edit makes the old file unreachable. it goes
// through the plain render path, never the preview's scratch duplicate, so asking for a neighbour in the background
// does not cost the photo being edited its kept pipeline
gboolean dt_bridge_view_jpeg(int imgid, int size, uint8_t **out, size_t *len, gboolean *cached, char **err)
{
  if(imgid <= 0) { _seterr(err, "view: imgid is required"); return FALSE; }
  if(size < 64) size = 64;
  if(size > 3600) size = 3600;
  if(!dt_bridge_original_readable(imgid, err)) return FALSE;

  char *base = _thumbnail_cache_file(imgid, size);
  char *file = g_strdup_printf("%.*sq.v.jpg", (int)(strlen(base) - 3), base);   // ".png" becomes ".v.jpg"
  g_free(base);
  gchar *data = NULL;
  gsize n = 0;
  if(g_file_get_contents(file, &data, &n, NULL) && n > 0)
  {
    g_free(file);
    *out = (uint8_t *)data;
    *len = n;
    *cached = TRUE;
    return TRUE;
  }
  g_free(data);
  g_free(file);

  *cached = FALSE;
  cairo_surface_t *surf = _render_surface(NULL, imgid, size, size, NULL, FALSE, -1, err);
  if(!surf) return FALSE;
  const gboolean ok = _encode_jpeg(surf, 98, out, len);
  cairo_surface_destroy(surf);
  if(!ok) { _seterr(err, "JPEG encoding failed"); return FALSE; }
  // an undeveloped image gets its auto-applied history on the first render, so the key is derived again
  base = _thumbnail_cache_file(imgid, size);
  file = g_strdup_printf("%.*sq.v.jpg", (int)(strlen(base) - 3), base);
  g_free(base);
  g_file_set_contents(file, (const gchar *)*out, *len, NULL);   // a failed write only costs speed
  g_free(file);
  return TRUE;
}

// a preview must leave no trace in what a client can see, so the stack goes
// onto a duplicate row, never onto the image. rendering the duplicate decodes
// the full-size image into darktable's mipmap cache, which is keyed by image
// id and costs about 120 ms for a 10 MP JPEG; a fresh duplicate every call
// would pay that every time. so one duplicate is kept across a burst of
// previews of the same image, and dropped by the first request that is not a
// preview, at shutdown, and (after a crash) by the sweep at the next start
#define PREVIEW_SCRATCH_TAG "darktable|lighthouse|preview-scratch"

static struct { dt_imgid_t src, dup; } _scratch = { NO_IMGID, NO_IMGID };

static void _remove_image_row(dt_imgid_t imgid)
{
  // main.module_order has no foreign key (see _drop_scratch), so it is
  // cleared by hand; everything else goes with the row
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_stmt *st = NULL;
  if(db && sqlite3_prepare_v2(db, "DELETE FROM main.module_order WHERE imgid = ?1",
                              -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    sqlite3_step(st);
    sqlite3_finalize(st);
  }
  dt_image_remove(imgid);
}


// ---- a pipeline kept between previews ------------------------------------
// every preview used to build its pipeline from scratch (about 150 ms before a single module ran, far
// more on a large raw file). While a slider moves the same image is previewed again and again with
// only a few parameters changed, so the pipe, the decoded image and the pipe's cache of each module's
// output stay alive: a new preview then only runs the modules from the changed one onwards.
typedef struct _live_t
{
  gboolean ready;
  dt_imgid_t src;           // the picture it shows
  dt_imgid_t dup;           // the scratch image the pipe was made for
  char key[160];            // the source's edits when it was made; a change means starting over
  dt_develop_t dev;
  dt_dev_pixelpipe_t pipe;
  dt_mipmap_buffer_t buf;
  int base_end;             // the history length the stack is applied on top of
  int n_modules;            // the modules the pipe has nodes for
  gboolean synched;         // every module has been committed since the pipe was made: later previews commit only
                            // the ones their stack touches
  GList *touched;           // the modules the last preview's stack touched
  char instances[256];      // the extra module instances (local adjustments) the stack asked for, see _instances_of
  GList *placed;            // _live_place_t: where each of those sits in the pipe
  dt_colorspaces_color_profile_type_t space;    // what the kept pipe draws in
} _live_t;

// an extra instance that is not in the saved history loses its place in the pipe whenever the history is rewound, so
// the kept pipe remembers it
typedef struct _live_place_t
{
  dt_iop_module_t *module;
  int iop_order;
} _live_place_t;
static _live_t _live;

// a render of the kept pipe that is running, by the size it renders at (0 when none), so the thread that reads
// requests can stop a big one when a smaller one for the same picture arrives; and whether the last one was stopped
static gint _live_render_size = 0;
static gint _live_stopped = 0;
static gboolean _preview_was_cancelled = FALSE;

// the size of the preview being made now (0 when none) and whether a smaller request has arrived since it started:
// that request waits behind this one, so the rest of this one is wasted work
static gint _preview_job_size = 0;
static gint _preview_abandon = 0;

// called from the thread that reads requests when a preview of `newsize` arrives. A render of the kept pipe that
// is far bigger (the full-size picture that follows a slider coming to rest, when the slider is grabbed again) is
// asked to stop at the next module, and whatever stage it is in, the picture is not converted or encoded afterwards.
// darktable ignores a stop once the pipe is past the colour output, which is most of a big render, hence the second
// way. The pipe is a static and a render in flight owns it until it clears its size, so this only touches live memory
void dt_bridge_preview_interrupt(const int newsize)
{
  const int job = g_atomic_int_get(&_preview_job_size);
  if(job <= 0 || newsize <= 0 || job * 2 < newsize * 3) return;
  g_atomic_int_set(&_preview_abandon, 1);
  if(g_atomic_int_get(&_live_render_size) > 0)
    dt_dev_pixelpipe_set_shutdown(&_live.pipe, DT_DEV_PIXELPIPE_STOP_NODES);
}

gboolean dt_bridge_preview_cancelled(void)
{
  const gboolean c = _preview_was_cancelled;
  _preview_was_cancelled = FALSE;
  return c;
}

static void _live_drop(void)
{
  if(!_live.ready) return;
  dt_dev_pixelpipe_cleanup(&_live.pipe);
  dt_dev_cleanup(&_live.dev);
  dt_mipmap_cache_release(&_live.buf);
  g_list_free(_live.touched);
  g_list_free_full(_live.placed, g_free);
  memset(&_live, 0, sizeof(_live));
}

// the source image's edits as one string: the history's hash, its length and the position of its end
static void _history_key(const dt_imgid_t imgid, char *out, const size_t n)
{
  out[0] = '\0';
  sqlite3_stmt *stmt;
  if(sqlite3_prepare_v2(dt_database_get(darktable.db),
                              "SELECT (SELECT COUNT(*) FROM main.history WHERE imgid = ?1),"
                              "       IFNULL((SELECT hex(current_hash) FROM main.history_hash WHERE imgid = ?1), ''),"
                              "       IFNULL((SELECT history_end FROM main.images WHERE id = ?1), -1)",
                              -1, &stmt, NULL) != SQLITE_OK) return;
  sqlite3_bind_int(stmt, 1, imgid);
  if(sqlite3_step(stmt) == SQLITE_ROW)
    g_snprintf(out, n, "%d|%s|%d", sqlite3_column_int(stmt, 0),
               (const char *)sqlite3_column_text(stmt, 1), sqlite3_column_int(stmt, 2));
  sqlite3_finalize(stmt);
}

// the extra instances a stack needs, as one string in a fixed order: a pipe is only reused for the same set
static gint _by_name(gconstpointer a, gconstpointer b) { return strcmp(a, b); }

static void _instances_of(JsonArray *stack, char *out, const size_t len)
{
  GList *names = NULL;
  const guint n = stack ? json_array_get_length(stack) : 0;
  for(guint i = 0; i < n; i++)
  {
    JsonNode *en = json_array_get_element(stack, i);
    if(!JSON_NODE_HOLDS_OBJECT(en)) continue;
    JsonObject *o = json_node_get_object(en);
    JsonObject *mask = json_object_has_member(o, "mask") ? json_object_get_object_member(o, "mask") : NULL;
    JsonArray *shapes = mask && json_object_has_member(mask, "shapes") ? json_object_get_array_member(mask, "shapes") : NULL;
    for(guint k = 0; shapes && k < json_array_get_length(shapes); k++)
    {
      const char *file = _matte_name(json_array_get_object_element(shapes, k));
      if(!file) continue;
      char *name = g_strdup_printf("%.16s;", file);
      if(g_list_find_custom(names, name, _by_name)) g_free(name);
      else names = g_list_insert_sorted(names, name, _by_name);
    }
    const int mp = json_object_has_member(o, "multi_priority") ? (int)json_object_get_int_member(o, "multi_priority") : 0;
    if(mp == 0 || !json_object_has_member(o, "operation")) continue;
    char *name = g_strdup_printf("%s:%d;", json_object_get_string_member(o, "operation"), mp);
    if(g_list_find_custom(names, name, _by_name)) g_free(name);
    else names = g_list_insert_sorted(names, name, _by_name);
  }
  out[0] = '\0';
  for(GList *l = names; l; l = g_list_next(l)) g_strlcat(out, l->data, len);
  g_list_free_full(names, g_free);
}

// make the instances a stack asks for before the pipe gets its nodes, and note where they sit
static void _live_add_instances(JsonArray *stack)
{
  dt_develop_t *dev = &_live.dev;
  g_list_free_full(_live.placed, g_free);
  _live.placed = NULL;
  _instances_of(stack, _live.instances, sizeof(_live.instances));
  const guint n = stack ? json_array_get_length(stack) : 0;
  for(guint i = 0; i < n; i++)
  {
    JsonNode *en = json_array_get_element(stack, i);
    if(!JSON_NODE_HOLDS_OBJECT(en)) continue;
    JsonObject *o = json_node_get_object(en);
    JsonObject *mask = json_object_has_member(o, "mask") ? json_object_get_object_member(o, "mask") : NULL;
    JsonArray *shapes = mask && json_object_has_member(mask, "shapes") ? json_object_get_array_member(mask, "shapes") : NULL;
    for(guint k = 0; shapes && k < json_array_get_length(shapes); k++)
    {
      const char *file = _matte_name(json_array_get_object_element(shapes, k));
      if(file) _matte_instance(dev, file);
    }
    const int mp = json_object_has_member(o, "multi_priority") ? (int)json_object_get_int_member(o, "multi_priority") : 0;
    if(mp <= 0 || !json_object_has_member(o, "operation")) continue;
    const char *op = json_object_get_string_member(o, "operation");
    dt_iop_module_t *mod = dt_iop_get_module_by_op_priority(dev->iop, op, mp);
    if(!mod && json_object_has_member(o, "create") && json_object_get_boolean_member(o, "create"))
    {
      dt_iop_module_t *base = dt_iop_get_module_by_op_priority(dev->iop, op, 0);
      for(int guard = 0; base && !mod && guard < 16; guard++)
      {
        dt_iop_module_t *added = dt_dev_module_duplicate(dev, base);
        if(!added) break;
        if(added->multi_priority == mp) mod = added;
      }
    }
  }
  for(GList *l = dev->iop; l; l = g_list_next(l))
  {
    dt_iop_module_t *mod = l->data;
    if(mod->multi_priority == 0 || mod->iop_order == INT_MAX) continue;
    _live_place_t *at = g_new(_live_place_t, 1);
    at->module = mod;
    at->iop_order = mod->iop_order;
    _live.placed = g_list_prepend(_live.placed, at);
  }
}

// rewind the kept pipe's history to the saved edits, leaving every module where the pipe has its node
static void _live_rewind(void)
{
  dt_develop_t *dev = &_live.dev;
  dt_dev_pop_history_items_ext(dev, _live.base_end);
  gboolean moved = FALSE;
  for(GList *l = _live.placed; l; l = g_list_next(l))
  {
    const _live_place_t *at = l->data;
    if(at->module->iop_order != INT_MAX) continue;
    at->module->iop_order = at->iop_order;
    at->module->enabled = FALSE;
    moved = TRUE;
  }
  if(moved) dt_ioppr_resync_modules_order(dev);
}

// a stack that moves modules changes the pipe's shape, so it takes the slow way
static gboolean _stack_is_simple(JsonArray *stack)
{
  const guint n = stack ? json_array_get_length(stack) : 0;
  for(guint i = 0; i < n; i++)
  {
    JsonNode *en = json_array_get_element(stack, i);
    if(!JSON_NODE_HOLDS_OBJECT(en)) return FALSE;
    JsonObject *o = json_node_get_object(en);
    if(json_object_has_member(o, "before") || json_object_has_member(o, "after")) return FALSE;
  }
  return TRUE;
}

static gboolean _live_build(const dt_imgid_t src, const dt_imgid_t dup, const char *key, JsonArray *stack)
{
  _live_drop();
  dt_dev_init(&_live.dev, FALSE);
  dt_dev_load_image(&_live.dev, dup);
  dt_dev_pop_history_items_ext(&_live.dev, _live.dev.history_end);
  _live.base_end = _live.dev.history_end;
  _live_add_instances(stack);
  dt_mipmap_cache_get(&_live.buf, dup, DT_MIPMAP_FULL, DT_MIPMAP_BLOCKING, 'r');
  if(!_live.buf.buf || !_live.buf.width || !_live.buf.height)
  {
    dt_mipmap_cache_release(&_live.buf);
    dt_dev_cleanup(&_live.dev);
    memset(&_live, 0, sizeof(_live));
    return FALSE;
  }
  if(!dt_dev_pixelpipe_init(&_live.pipe))
  {
    dt_mipmap_cache_release(&_live.buf);
    dt_dev_cleanup(&_live.dev);
    memset(&_live, 0, sizeof(_live));
    return FALSE;
  }
  // the same kind of pipe a one-off preview used: an export one, so the pictures do not change
  _live.pipe.type = DT_DEV_PIXELPIPE_EXPORT;
  _live.pipe.levels = IMAGEIO_RGB | IMAGEIO_INT8;
  dt_dev_pixelpipe_set_icc(&_live.pipe, _screen_space, NULL, DT_INTENT_LAST);
  _live.space = _screen_space;
  dt_dev_pixelpipe_set_input(&_live.pipe, &_live.dev, (float *)_live.buf.buf,
                             _live.buf.width, _live.buf.height, _live.buf.iscale);
  dt_dev_pixelpipe_create_nodes(&_live.pipe, &_live.dev);
  dt_dev_pixelpipe_synch_all(&_live.pipe, &_live.dev);
  _live.n_modules = (int)g_list_length(_live.dev.iop);
  _live.src = src;
  _live.dup = dup;
  g_strlcpy(_live.key, key, sizeof(_live.key));
  _live.ready = TRUE;
  return TRUE;
}

// a shape gets a new id each time a stack is applied, and the ids are part of what the pipe compares: with a mask in the
// stack every preview drew everything from that mask on again. So a mask of the live pipe has ids made of its module and
// the shape's place in it. The shape itself is compared too, so one that was changed is drawn anew
#define _LIVE_ID_BASE 0x10000000   // far below the ids shapes are created with, which start from the time
#define _LIVE_ID_SHAPES 4096

static void _live_collect(GList *forms, const dt_mask_id_t id, GArray *order, const int depth)
{
  if(depth > DT_MASKS_NESTING_MAX || !dt_is_valid_maskid(id)) return;
  for(guint i = 0; i < order->len; i++)
    if(g_array_index(order, dt_mask_id_t, i) == id) return;
  const dt_masks_form_t *form = _form_in(forms, id);
  if(!form) return;
  g_array_append_val(order, id);
  if(!(form->type & DT_MASKS_GROUP)) return;
  for(GList *p = form->points; p; p = g_list_next(p))
  {
    const dt_masks_point_group_t *pt = p->data;
    if(!dt_masks_point_is_marker(pt)) _live_collect(forms, pt->formid, order, depth + 1);
  }
}

// `modules`: the ones the stack set. `from`: the number of the first history step it added
static void _live_steady_ids(dt_develop_t *dev, GList *modules, const int from)
{
  GHashTable *ids = g_hash_table_new(g_direct_hash, g_direct_equal);
  GHashTable *taken = g_hash_table_new(g_direct_hash, g_direct_equal);
  for(GList *l = modules; l; l = g_list_next(l))
  {
    const dt_iop_module_t *mod = l->data;
    const int kind = g_list_index(darktable.iop, mod->so);
    if(kind < 0 || kind > 1000 || mod->multi_priority < 0 || mod->multi_priority > 63) continue;
    GArray *order = g_array_new(FALSE, FALSE, sizeof(dt_mask_id_t));
    _live_collect(dev->forms, mod->blend_params->mask_id, order, 0);
    _live_collect(dev->forms, mod->blend_params->blend_mask_id, order, 0);
    for(guint i = 0; i < order->len && order->len <= _LIVE_ID_SHAPES; i++)
    {
      const dt_mask_id_t to = _LIVE_ID_BASE + (kind * 64 + mod->multi_priority) * _LIVE_ID_SHAPES + (int)i;
      g_hash_table_insert(ids, GINT_TO_POINTER(g_array_index(order, dt_mask_id_t, i)), GINT_TO_POINTER(to));
      g_hash_table_add(taken, GINT_TO_POINTER(to));
    }
    g_array_free(order, TRUE);
  }
  if(g_hash_table_size(ids))
  {
    // the shapes in force, the modules and the steps that were added all name the same ids
    dt_dev_history_item_t now = { 0 };
    int num = 0;
    for(GList *l = dev->history; ; l = g_list_next(l), num++)
    {
      if(l && num < from) continue;
      GList **forms = l ? &((dt_dev_history_item_t *)l->data)->forms : &dev->forms;
      // a leftover of an earlier stack that has an id about to be given out
      for(GList *f = *forms; f;)
      {
        GList *next = g_list_next(f);
        dt_masks_form_t *form = f->data;
        if(g_hash_table_contains(taken, GINT_TO_POINTER(form->formid))
           && !g_hash_table_contains(ids, GINT_TO_POINTER(form->formid)))
        {
          *forms = g_list_delete_link(*forms, f);
          dt_masks_free_form(form);
        }
        f = next;
      }
      if(!l) break;
      _renumber_step(l->data, ids);
    }
    for(GList *l = modules; l; l = g_list_next(l))
    {
      dt_iop_module_t *mod = l->data;
      now.module = mod;
      now.params = mod->params;
      now.blend_params = mod->blend_params;
      g_strlcpy(now.op_name, mod->op, sizeof(now.op_name));
      now.forms = l == modules ? dev->forms : NULL;
      _renumber_step(&now, ids);
    }
  }
  g_hash_table_destroy(ids);
  g_hash_table_destroy(taken);
}

// the modules a stack sets
static GList *_stack_modules(dt_develop_t *dev, JsonArray *stack)
{
  GList *out = NULL;
  const guint n = stack ? json_array_get_length(stack) : 0;
  for(guint i = 0; i < n; i++)
  {
    JsonObject *entry = json_node_get_object(json_array_get_element(stack, i));
    const char *op = json_object_has_member(entry, "operation") ? json_object_get_string_member(entry, "operation") : NULL;
    const int mp = json_object_has_member(entry, "multi_priority") ? (int)json_object_get_int_member(entry, "multi_priority") : 0;
    dt_iop_module_t *m = op ? dt_iop_get_module_by_op_priority(dev->iop, op, mp) : NULL;
    if(m && !g_list_find(out, m)) out = g_list_prepend(out, m);
  }
  return out;
}

// a preview of the live pipe at `size` px on the long edge, or NULL (then the caller takes the slow way)
static double _region[4];
static gboolean _region_on = FALSE;
static int _place[6];

void dt_bridge_preview_set_region(const double *xywh)
{
  _region_on = xywh != NULL;
  if(!xywh) return;
  _region[0] = CLAMP(xywh[0], 0.0, 1.0);
  _region[1] = CLAMP(xywh[1], 0.0, 1.0);
  _region[2] = CLAMP(xywh[2], 0.0, 1.0 - _region[0]);
  _region[3] = CLAMP(xywh[3], 0.0, 1.0 - _region[1]);
}

void dt_bridge_preview_get_place(int place[6]) { memcpy(place, _place, sizeof(_place)); }

static int _photo_w = 0, _photo_h = 0;

void dt_bridge_preview_get_photo_size(int *w, int *h)
{
  *w = _photo_w;
  *h = _photo_h;
}

// the pixels of a w x h picture that are asked for, and note where they lie
static void _region_place(const int w, const int h, int *x, int *y, int *rw, int *rh)
{
  *x = *y = 0;
  *rw = w;
  *rh = h;
  if(_region_on)
  {
    *x = CLAMP((int)floor(_region[0] * w), 0, w - 1);
    *y = CLAMP((int)floor(_region[1] * h), 0, h - 1);
    *rw = CLAMP((int)ceil((_region[0] + _region[2]) * w) - *x, 1, w - *x);
    *rh = CLAMP((int)ceil((_region[1] + _region[3]) * h) - *y, 1, h - *y);
  }
  const int p[6] = { *x, *y, *rw, *rh, w, h };
  memcpy(_place, p, sizeof(_place));
}

static cairo_surface_t *_live_render(const int size, JsonArray *stack, char **err)
{
  dt_develop_t *dev = &_live.dev;
  dt_dev_pixelpipe_t *pipe = &_live.pipe;

  // back to the edits the image started with, then the stack on top of them, in memory only
  _live_rewind();
  const guint n_stack = stack ? json_array_get_length(stack) : 0;
  for(guint pass = 0; pass < 2; pass++)   // masks last: they are converted with the geometry in place
  {
    _frame_close();
    for(guint i = 0; i < n_stack; i++)
    {
      JsonObject *entry = json_node_get_object(json_array_get_element(stack, i));
      if(_entry_has_mask(entry) != (pass == 1)) continue;
      // sealed: a change to the module that ends the saved history starts an item of its own. Merged into that
      // item it would rewrite the picture's own edits, and every later preview would start from the rewrite
      dt_dev_history_seal(dev, TRUE);
      const gboolean applied = _apply_entry(dev, entry, err);
      dt_dev_history_seal(dev, FALSE);
      if(!applied) { _frame_close(); return NULL; }
    }
  }
  _frame_close();
  if((int)g_list_length(dev->iop) != _live.n_modules) return NULL;   // a module appeared: not the quick kind of stack

  // the modules this stack touches, and the ones the last stack touched (they are back to the saved edits now)
  GList *now = _stack_modules(dev, stack);
  _live_steady_ids(dev, now, _live.base_end);
  if(_live.synched && !g_getenv("LIGHTHOUSE_FULL_SYNCH"))
  {
    GList *both = g_list_copy(now);
    for(GList *l = _live.touched; l; l = g_list_next(l))
      if(!g_list_find(both, l->data)) both = g_list_prepend(both, l->data);
    dt_dev_pixelpipe_synch_modules(pipe, dev, both);
    g_list_free(both);
  }
  else
  {
    dt_dev_pixelpipe_synch_all(pipe, dev);
    _live.synched = TRUE;
  }
  g_list_free(_live.touched);
  _live.touched = now;
  dt_dev_pixelpipe_get_dimensions(pipe, dev, pipe->iwidth, pipe->iheight,
                                  &pipe->processed_width, &pipe->processed_height);
  if(pipe->processed_width < 1 || pipe->processed_height < 1) return NULL;
  _photo_w = pipe->processed_width;
  _photo_h = pipe->processed_height;

  // the memory a stage needs is that of the part that is drawn
  const double part = _region_on ? fmax(_region[2] * _region[3], 1e-4) : 1.0;
  const double planesize = sizeof(float) * 4 * pipe->processed_width * pipe->processed_height * part;
  const double max_possible = fmin(100.0, fmax(1.0, (double)dt_get_available_pipe_mem(pipe) / (1.0 + 2.5 * planesize)));
  const double sx = fmin((double)size / pipe->processed_width, max_possible);
  const double sy = fmin((double)size / pipe->processed_height, max_possible);
  double scale = fmin(sx, sy);
  // a caller knows the size of the file's frame, which is a few pixels off what the raw's borders and the lens leave:
  // drawn at 0.998 every pixel would be resampled and soft, and 100% is where sharpness is judged
  // enlarging is left to the caller too: a rotated photo has fewer pixels than its file, and blown up it only costs time
  if(_region_on && scale > 0.98 && max_possible >= 1.0) scale = 1.0;
  const int full_w = floor(scale * pipe->processed_width);
  const int full_h = floor(scale * pipe->processed_height);
  if(full_w < 1 || full_h < 1) return NULL;
  int x0, y0, w, h;
  _region_place(full_w, full_h, &x0, &y0, &w, &h);

  // below full size the pipe scales right after the demosaic, so the in-pipe final scaling stays off
  dt_dev_pixelpipe_iop_t *finalscale = NULL;
  if(scale <= 1.0)
  {
    for(const GList *nodes = g_list_last(pipe->nodes); nodes; nodes = g_list_previous(nodes))
    {
      dt_dev_pixelpipe_iop_t *node = nodes->data;
      if(dt_iop_module_is_finalscale(node->module)) { finalscale = node; break; }
    }
  }
  if(finalscale) finalscale->enabled = FALSE;
  // haze removal measures the whole picture: a small whole one first, when it is not known what it finds
  if(_region_on)
    for(GList *l = pipe->nodes; l; l = g_list_next(l))
    {
      dt_dev_pixelpipe_iop_t *node = l->data;
      if(!node->enabled || !dt_iop_module_is(node->module, "hazeremoval")
         || dt_dev_pixelpipe_ambient_get(node, NULL)) continue;
      const double small = fmin(scale, 1600.0 / MAX(pipe->processed_width, pipe->processed_height));
      dt_atomic_set_int(&pipe->shutdown, DT_DEV_PIXELPIPE_PROCESSING);
      dt_dev_pixelpipe_process_no_gamma(pipe, dev, 0, 0, MAX(1, (int)floor(small * pipe->processed_width)),
                                        MAX(1, (int)floor(small * pipe->processed_height)), small);
      break;
    }
  // no stop request left over from before this render, then let the reader thread see that one is running
  dt_atomic_set_int(&pipe->shutdown, DT_DEV_PIXELPIPE_PROCESSING);
  g_atomic_int_set(&_live_render_size, size);
  const gboolean failed = dt_dev_pixelpipe_process_no_gamma(pipe, dev, x0, y0, w, h, scale);
  g_atomic_int_set(&_live_render_size, 0);
  if(finalscale) finalscale->enabled = TRUE;
  if((failed && dt_atomic_get_int(&pipe->shutdown) == DT_DEV_PIXELPIPE_STOP_NODES)
     || (!failed && g_atomic_int_get(&_preview_abandon)))
  {
    // stopped because a newer request is waiting: not a failure, and not a reason to start over the slow way
    dt_atomic_set_int(&pipe->shutdown, DT_DEV_PIXELPIPE_PROCESSING);
    g_atomic_int_set(&_live_stopped, 1);
    return NULL;
  }
  if(failed || !pipe->backbuf) return NULL;

  uint8_t *buf8 = g_try_malloc((size_t)4 * w * h);
  if(!buf8) return NULL;
  const float *const in = (const float *)pipe->backbuf;
  DT_OMP_FOR()
  for(int y = 0; y < h; y++)
    dt_display_to_8bit_pixels(in + (size_t)4 * w * y, buf8 + (size_t)4 * w * y, w, TRUE);

  const int stride = cairo_format_stride_for_width(CAIRO_FORMAT_RGB24, w);
  cairo_surface_t *surf = cairo_image_surface_create_for_data(buf8, CAIRO_FORMAT_RGB24, w, h, stride);
  if(cairo_surface_status(surf) != CAIRO_STATUS_SUCCESS)
  {
    cairo_surface_destroy(surf);
    g_free(buf8);
    return NULL;
  }
  static const cairo_user_data_key_t key;
  cairo_surface_set_user_data(surf, &key, buf8, _free_cb);
  return surf;
}

// the picture's saved edits changed (a slider move was saved, a preset applied): read them again but keep the pipe,
// whose cache still holds what was computed from the decoded image, so the next preview is not a start from nothing
static gboolean _live_rebase(const char *key, JsonArray *stack)
{
  dt_dev_pixelpipe_cleanup_nodes(&_live.pipe);
  dt_dev_cleanup(&_live.dev);
  dt_dev_init(&_live.dev, FALSE);
  dt_dev_load_image(&_live.dev, _live.dup);
  dt_dev_pop_history_items_ext(&_live.dev, _live.dev.history_end);
  _live.base_end = _live.dev.history_end;
  _live_add_instances(stack);
  dt_dev_pixelpipe_set_input(&_live.pipe, &_live.dev, (float *)_live.buf.buf,
                             _live.buf.width, _live.buf.height, _live.buf.iscale);
  dt_dev_pixelpipe_create_nodes(&_live.pipe, &_live.dev);
  dt_dev_pixelpipe_synch_all(&_live.pipe, &_live.dev);
  _live.n_modules = (int)g_list_length(_live.dev.iop);
  g_strlcpy(_live.key, key, sizeof(_live.key));
  _live.synched = FALSE;     // the modules were just committed, but from the new baseline: commit them all once more
  g_list_free(_live.touched);
  _live.touched = NULL;
  return TRUE;
}

// the picture's edits were just saved from a stack. The pipe kept for it already shows exactly that, so it takes the
// same stack as its new starting point: the next slider move then finds it warm, where re-reading the saved edits
// would cost a pipe with an empty cache (a second or more on a large photo)
static void _live_adopt(const dt_imgid_t src, const char *pre_key, JsonArray *stack, const int history_end)
{
  if(!_live.ready || _live.src != src) return;
  if(g_getenv("LIGHTHOUSE_TIMING"))
  {
    FILE *f = g_fopen(g_getenv("LIGHTHOUSE_TIMING"), "a");
    if(f)
    {
      fprintf(f, "adopt: end=%d pre='%s' live='%s' simple=%d\n", history_end, pre_key, _live.key, _stack_is_simple(stack));
      fclose(f);
    }
  }
  if(history_end != -1 || strcmp(pre_key, _live.key) != 0 || !_stack_is_simple(stack)) return;   // read again at the next preview

  char instances[sizeof(_live.instances)];
  _instances_of(stack, instances, sizeof(instances));
  if(strcmp(instances, _live.instances)) return;
  dt_develop_t *dev = &_live.dev;
  _live_rewind();
  char *err = NULL;
  gboolean ok = TRUE;
  const guint n = stack ? json_array_get_length(stack) : 0;
  for(guint pass = 0; pass < 2 && ok; pass++)
  {
    _frame_close();
    for(guint i = 0; i < n && ok; i++)
    {
      JsonObject *entry = json_node_get_object(json_array_get_element(stack, i));
      if(_entry_has_mask(entry) != (pass == 1)) continue;
      dt_dev_history_seal(dev, TRUE);
      ok = _apply_entry(dev, entry, &err);
      dt_dev_history_seal(dev, FALSE);
    }
  }
  _frame_close();
  g_free(err);
  if(!ok || (int)g_list_length(dev->iop) != _live.n_modules) { _live_drop(); return; }
  GList *set = _stack_modules(dev, stack);
  _live_steady_ids(dev, set, _live.base_end);
  g_list_free(set);
  _live.base_end = dev->history_end;
  _history_key(src, _live.key, sizeof(_live.key));
  _live.synched = FALSE;     // the saved edits are the new baseline: commit every module once from it
  g_list_free(_live.touched);
  _live.touched = NULL;
}

void dt_bridge_preview_release(void)
{
  _live_drop();
  if(!dt_is_valid_imgid(_scratch.dup)) return;
  dt_mcp_xmp_mute_t mute = { NULL, FALSE };
  _xmp_mute(&mute);
  _remove_image_row(_scratch.dup);
  _xmp_unmute(&mute);
  _scratch.src = _scratch.dup = NO_IMGID;
  dt_mipmap_cache_set_twins(NO_IMGID, NO_IMGID);
}

void dt_bridge_preview_sweep(void)
{
  const uint32_t tagid = dt_tag_get_tag_id_by_name(PREVIEW_SCRATCH_TAG);
  if(!tagid) return;
  dt_mcp_xmp_mute_t mute = { NULL, FALSE };
  _xmp_mute(&mute);
  GList *rows = dt_tag_get_images(tagid);
  for(GList *i = rows; i; i = g_list_next(i)) _remove_image_row(GPOINTER_TO_INT(i->data));
  g_list_free(rows);
  _xmp_unmute(&mute);
}

// the quality of the next preview's JPEG; the engine serves one request at a time, so a setter before the call is enough
static int _preview_jpeg_quality = 90;
void dt_bridge_preview_set_jpeg_quality(int q) { _preview_jpeg_quality = CLAMP(q, 1, 100); }

// draw the next preview as its fine detail alone, so sensor dust stands out
static gboolean _preview_dust = FALSE;
void dt_bridge_preview_set_dust(const gboolean on) { _preview_dust = on; }

// a style to try on the next preview; the caller keeps the string until then
static const char *_preview_style = NULL;
void dt_bridge_preview_set_style(const char *name) { _preview_style = name; }
gboolean dt_bridge_style_exists(const char *name) { return dt_styles_exists(name); }

// white where a pixel differs from its surroundings, black where the picture is even
static void _dust_view(cairo_surface_t *surf)
{
  cairo_surface_flush(surf);
  uint8_t *data = cairo_image_surface_get_data(surf);
  const int w = cairo_image_surface_get_width(surf), h = cairo_image_surface_get_height(surf);
  const int stride = cairo_image_surface_get_stride(surf);
  // a part of a picture is looked at as the whole one would be
  const int r = MAX((_region_on ? MAX(_place[4], _place[5]) : MAX(w, h)) / 200, 2);
  // sum[y][x] is the total gray above and left of (x, y); 8192^2 * 255 needs 64 bits
  uint64_t *sum = g_try_new0(uint64_t, (size_t)(w + 1) * (h + 1));
  if(!sum) return;
  for(int y = 0; y < h; y++)
  {
    uint64_t row = 0;
    for(int x = 0; x < w; x++)
    {
      const uint8_t *p = data + (size_t)y * stride + 4 * x;
      row += (p[0] + 2 * p[1] + p[2]) / 4;
      sum[(size_t)(y + 1) * (w + 1) + x + 1] = sum[(size_t)y * (w + 1) + x + 1] + row;
    }
  }
  for(int y = 0; y < h; y++)
  {
    const size_t y0 = MAX(y - r, 0), y1 = MIN(y + r + 1, h);
    for(int x = 0; x < w; x++)
    {
      const size_t x0 = MAX(x - r, 0), x1 = MIN(x + r + 1, w);
      const uint64_t total = sum[y1 * (w + 1) + x1] - sum[y0 * (w + 1) + x1]
                             - sum[y1 * (w + 1) + x0] + sum[y0 * (w + 1) + x0];
      uint8_t *p = data + (size_t)y * stride + 4 * x;
      const int gray = (p[0] + 2 * p[1] + p[2]) / 4;
      const int mean = (int)(total / ((x1 - x0) * (y1 - y0)));
      p[0] = p[1] = p[2] = MIN(abs(gray - mean) * 12, 255);
    }
  }
  g_free(sum);
  cairo_surface_mark_dirty(surf);
}

// measure the next preview's tilt in place of encoding it
static gboolean _preview_level = FALSE;
static double _preview_tilt = NAN;

// soft proofing of the next previews: the profile, or NULL for none
static const char *_proof_profile = NULL;
static gboolean _proof_relative = FALSE, _proof_warn = FALSE;

void dt_bridge_preview_set_proof(const char *profile, gboolean relative, gboolean warn)
{
  _proof_profile = profile;
  _proof_relative = relative;
  _proof_warn = warn;
}

// likewise: keep the next preview's picture, as floats, for the perspective fit
static gboolean _preview_keep = FALSE;
static float *_kept = NULL;
static int _kept_width = 0, _kept_height = 0;

static void _keep_picture(cairo_surface_t *surf)
{
  cairo_surface_flush(surf);
  const uint8_t *data = cairo_image_surface_get_data(surf);
  const int w = cairo_image_surface_get_width(surf), h = cairo_image_surface_get_height(surf);
  const int stride = cairo_image_surface_get_stride(surf);
  dt_free_align(_kept);
  _kept = dt_alloc_align_float((size_t)4 * w * h);
  if(!_kept) return;
  _kept_width = w;
  _kept_height = h;
  for(int y = 0; y < h; y++)
    for(int x = 0; x < w; x++)
    {
      const uint8_t *p = data + (size_t)y * stride + 4 * x;
      float *out = _kept + 4 * ((size_t)y * w + x);
      out[0] = p[2] / 255.0f;       // cairo holds blue, green, red
      out[1] = p[1] / 255.0f;
      out[2] = p[0] / 255.0f;
      out[3] = 1.0f;
    }
}

#define LEVEL_SPAN 10.0      // degrees either way that count as meant to be level or upright
#define LEVEL_BINS 201       // one per tenth of a degree

// how far the picture's near-level and near-upright edges are turned, in degrees (positive: the right end of a level
// line sits lower), or NAN when too few edges agree to say
static double _tilt_of(cairo_surface_t *surf)
{
  cairo_surface_flush(surf);
  const uint8_t *data = cairo_image_surface_get_data(surf);
  const int w = cairo_image_surface_get_width(surf), h = cairo_image_surface_get_height(surf);
  const int stride = cairo_image_surface_get_stride(surf);
  if(w < 16 || h < 16) return NAN;
  float *gray = g_try_new(float, (size_t)w * h), *soft = g_try_new(float, (size_t)w * h);
  if(!gray || !soft)
  {
    g_free(gray);
    g_free(soft);
    return NAN;
  }
  for(int y = 0; y < h; y++)
    for(int x = 0; x < w; x++)
    {
      const uint8_t *p = data + (size_t)y * stride + 4 * x;
      gray[(size_t)y * w + x] = (p[0] + 2 * p[1] + p[2]) / 4.0f;
    }
  memcpy(soft, gray, sizeof(float) * w * h);
  // 3x3 blurs, so the stair steps of a slanted edge do not read as level and upright pieces. One leaves a 7 degree
  // tilt read as 6.4; seven bring every tilt within a tenth of a degree
  for(int pass = 0; pass < 7; pass++)
  {
    DT_OMP_FOR()
    for(int y = 1; y < h - 1; y++)
      for(int x = 1; x < w - 1; x++)
      {
        const float *p = gray + (size_t)y * w + x;
        soft[(size_t)y * w + x] = (4 * p[0] + 2 * (p[-1] + p[1] + p[-w] + p[w])
                                   + p[-w - 1] + p[-w + 1] + p[w - 1] + p[w + 1]) / 16.0f;
      }
    float *const was = gray;
    gray = soft;
    soft = was;
  }
  // the last pass is in gray now
  float *const last = gray;
  gray = soft;
  soft = last;
  double hist[LEVEL_BINS] = { 0 }, all = 0.0;
  for(int y = 2; y < h - 2; y++)
    for(int x = 2; x < w - 2; x++)
    {
      const float *p = soft + (size_t)y * w + x;
      // Scharr: its direction is much closer to the true one than Sobel's
      const float gx = 3 * (p[-w + 1] - p[-w - 1]) + 10 * (p[1] - p[-1]) + 3 * (p[w + 1] - p[w - 1]);
      const float gy = 3 * (p[w - 1] - p[-w - 1]) + 10 * (p[w] - p[-w]) + 3 * (p[w + 1] - p[-w + 1]);
      const double power = (double)gx * gx + (double)gy * gy;
      if(power < 200.0 * 200.0) continue;      // flat areas and noise
      all += power;
      // the edge runs across the gradient; fold level and upright together
      double turn = atan2(gy, gx) * 180.0 / G_PI;
      turn -= 90.0 * floor((turn + 45.0) / 90.0);
      if(fabs(turn) <= LEVEL_SPAN) hist[(int)lround((turn + LEVEL_SPAN) * (LEVEL_BINS - 1) / (2 * LEVEL_SPAN))] += power;
    }
  g_free(gray);
  g_free(soft);
  int best = -1;
  double best_sum = 0.0;
  for(int i = 0; i < LEVEL_BINS; i++)
  {
    double sum = 0.0;
    for(int k = MAX(i - 7, 0); k <= MIN(i + 7, LEVEL_BINS - 1); k++) sum += hist[k] * (8 - abs(k - i));
    if(sum > best_sum) best_sum = sum, best = i;
  }
  if(best < 0) return NAN;
  double near = 0.0, moment = 0.0;
  for(int k = MAX(best - 7, 0); k <= MIN(best + 7, LEVEL_BINS - 1); k++) near += hist[k], moment += hist[k] * k;
  // edges in every direction put about a sixtieth of their strength into any 1.5 degrees
  if(near < 0.05 * all) return NAN;
  return moment / near * (2 * LEVEL_SPAN) / (LEVEL_BINS - 1) - LEVEL_SPAN;
}

static gboolean _preview_png(int imgid, int size, void *stack_jsonarray, gboolean jpeg,
                             uint8_t **png_out, size_t *png_len, char **err);

char *dt_bridge_detect_level_json(int imgid, void *stack_jsonarray, char **err)
{
  uint8_t *png = NULL;
  size_t len = 0;
  _preview_level = TRUE;
  _preview_tilt = NAN;
  const gboolean ok = dt_bridge_preview_png(imgid, 1200, stack_jsonarray, TRUE, &png, &len, err);
  _preview_level = FALSE;
  g_free(png);
  if(!ok) return NULL;
  if(isnan(_preview_tilt)) return g_strdup("{\"found\":false}");
  char deg[G_ASCII_DTOSTR_BUF_SIZE];
  g_ascii_formatd(deg, sizeof(deg), "%.2f", _preview_tilt);
  return g_strdup_printf("{\"found\":true,\"tilt\":%s}", deg);
}

// one of the two functions ashift.c offers beside the module interface
static gpointer _ashift_symbol(const char *name)
{
  const dt_iop_module_so_t *so = NULL;
  for(const GList *l = darktable.iop; l; l = g_list_next(l))
    if(!strcmp(((dt_iop_module_so_t *)l->data)->op, "ashift")) so = l->data;
  gpointer fn = NULL;
  if(so && so->module) g_module_symbol(so->module, name, &fn);
  return fn;
}

char *dt_bridge_auto_perspective_json(int imgid, void *stack_jsonarray, gboolean full, char **err)
{
  if(!_require_image(imgid, "auto_perspective", err)) return NULL;
  gboolean (*fit)(float *, int, int, gboolean, float *, float *, float *) = _ashift_symbol("lighthouse_ashift_fit");
  if(!fit) { _seterr(err, "auto_perspective: the geometry module is not available"); return NULL; }

  // the module works on the picture as the sensor holds it, so it is measured that way: no turning, and
  // none of the framing or correction that is being replaced
  // a picture turned on its side has its verticals lying along the sensor's rows
  const gboolean sideways = _sideways(imgid);
  JsonNode *copy = json_node_new(JSON_NODE_ARRAY);
  JsonArray *stack = json_array_new();
  JsonArray *given = (JsonArray *)stack_jsonarray;
  for(guint i = 0; given && i < json_array_get_length(given); i++)
    json_array_add_element(stack, json_node_copy(json_array_get_element(given, i)));
  static const char *const flat[] = {
    "{\"operation\":\"flip\",\"enabled\":false}",
    "{\"operation\":\"crop\",\"params\":{\"cx\":0,\"cy\":0,\"cw\":1,\"ch\":1}}",
    "{\"operation\":\"ashift\",\"params\":{\"rotation\":0,\"lensshift_v\":0,\"lensshift_h\":0}}" };
  for(int i = 0; i < 3; i++)
    json_array_add_element(stack, json_from_string(flat[i], NULL));
  json_node_take_array(copy, stack);

  uint8_t *png = NULL;
  size_t len = 0;
  _preview_keep = TRUE;
  const gboolean ok = dt_bridge_preview_png(imgid, 1200, stack, TRUE, &png, &len, err);
  _preview_keep = FALSE;
  g_free(png);
  json_node_unref(copy);
  float rotation = 0.0f, v = 0.0f, h = 0.0f;
  const gboolean found = ok && _kept && fit(_kept, _kept_width, _kept_height, full || sideways, &rotation, &v, &h);
  dt_free_align(_kept);
  _kept = NULL;
  if(!ok) return NULL;
  if(!found) return g_strdup("{\"found\":false}");
  if(sideways)
  {
    const float along = v;
    v = h;
    h = full ? along : 0.0f;
  }

  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "found"); json_builder_add_boolean_value(b, TRUE);
  json_builder_set_member_name(b, "rotation"); json_builder_add_double_value(b, rotation);
  json_builder_set_member_name(b, "lensshift_v"); json_builder_add_double_value(b, v);
  json_builder_set_member_name(b, "lensshift_h"); json_builder_add_double_value(b, h);
  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

char *dt_bridge_find_dust_json(int imgid, void *stack_jsonarray, char **err)
{
  uint8_t *png = NULL;
  size_t len = 0;
  _preview_keep = TRUE;
  const gboolean ok = dt_bridge_preview_png(imgid, 2000, stack_jsonarray, TRUE, &png, &len, err);
  _preview_keep = FALSE;
  g_free(png);
  if(!ok) return NULL;
  mcp_dust_spot_t spots[60];
  const int n = _kept ? mcp_dust_find(_kept, _kept_width, _kept_height, spots, G_N_ELEMENTS(spots)) : 0;
  dt_free_align(_kept);
  _kept = NULL;

  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  for(int i = 0; i < n; i++)
  {
    json_builder_begin_object(b);
    const float pairs[2][2] = { { spots[i].x, spots[i].y }, { spots[i].source_x, spots[i].source_y } };
    for(int k = 0; k < 2; k++)
    {
      json_builder_set_member_name(b, k ? "source" : "target");
      json_builder_begin_array(b);
      json_builder_add_double_value(b, pairs[k][0]);
      json_builder_add_double_value(b, pairs[k][1]);
      json_builder_end_array(b);
    }
    json_builder_set_member_name(b, "radius");
    json_builder_add_double_value(b, spots[i].radius);
    json_builder_end_object(b);
  }
  json_builder_end_array(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

gboolean dt_bridge_jpeg(void *cairo_surface, int quality, uint8_t **out, size_t *out_len)
{
  return _encode_jpeg(cairo_surface, quality, out, out_len);
}

// the picture as edited, 4 floats a pixel (display values), its long edge at most `size`; NULL with `err` set
float *dt_bridge_render_rgba(int imgid, int size, int *width, int *height, char **err)
{
  uint8_t *png = NULL;
  size_t len = 0;
  _preview_keep = TRUE;
  const gboolean ok = dt_bridge_preview_png(imgid, size, NULL, TRUE, &png, &len, err);
  _preview_keep = FALSE;
  g_free(png);
  float *out = ok ? _kept : NULL;
  *width = _kept_width;
  *height = _kept_height;
  if(!ok) dt_free_align(_kept);
  _kept = NULL;
  return out;
}

// the first load of a photo gives it its automatic modules, and what it loads with is not yet what every later load has.
// A preview made of a copy of such a photo was brighter or darker than the export, and a mask counted twice in the next
static void _develop_first(const dt_imgid_t imgid)
{
  const dt_image_t *img = dt_image_cache_get(imgid, 'r');
  const gboolean fresh = img && !(img->flags & DT_IMAGE_AUTO_PRESETS_APPLIED);
  if(img) dt_image_cache_read_release(img);
  if(!fresh) return;
  dt_develop_t dev;
  dt_dev_init(&dev, FALSE);
  dt_dev_load_image(&dev, imgid);
  dt_dev_cleanup(&dev);
}

gboolean dt_bridge_preview_png(int imgid, int size, void *stack_jsonarray, gboolean jpeg,
                               uint8_t **png_out, size_t *png_len, char **err)
{
  if(!_require_image(imgid, "preview", err)) return FALSE;
  dt_mcp_pristine_t pr;
  _pristine_hold(imgid, &pr);
  _develop_first(imgid);
  _preview_was_cancelled = FALSE;
  _photo_w = _photo_h = 0;
  g_atomic_int_set(&_preview_abandon, 0);
  // a part in view costs what a whole picture of its own size does
  g_atomic_int_set(&_preview_job_size, MAX((int)(_region_on ? size * fmax(_region[2], _region[3]) : size), 1));
  const gboolean ok = _preview_png(imgid, size, stack_jsonarray, jpeg, png_out, png_len, err);
  g_atomic_int_set(&_preview_job_size, 0);
  _pristine_release(&pr);
  if(!ok && g_atomic_int_get(&_preview_abandon) && g_atomic_int_get(&_live_stopped))
  {
    g_atomic_int_set(&_live_stopped, 0);
    _preview_was_cancelled = TRUE;
  }
  return ok;
}

// the asked-for part of a picture that was drawn whole
static cairo_surface_t *_cut_region(cairo_surface_t *surf)
{
  int x, y, w, h;
  _region_place(cairo_image_surface_get_width(surf), cairo_image_surface_get_height(surf), &x, &y, &w, &h);
  if(!_region_on) return surf;
  cairo_surface_t *part = cairo_image_surface_create(CAIRO_FORMAT_RGB24, w, h);
  if(cairo_surface_status(part) != CAIRO_STATUS_SUCCESS)
  {
    cairo_surface_destroy(part);
    cairo_surface_destroy(surf);
    return NULL;
  }
  cairo_surface_flush(surf);
  const uint8_t *in = cairo_image_surface_get_data(surf);
  uint8_t *out = cairo_image_surface_get_data(part);
  const size_t is = cairo_image_surface_get_stride(surf), os = cairo_image_surface_get_stride(part);
  for(int r = 0; r < h; r++) memcpy(out + os * r, in + is * (y + r) + (size_t)4 * x, (size_t)4 * w);
  cairo_surface_mark_dirty(part);
  cairo_surface_destroy(surf);
  return part;
}

static gboolean _preview_png(int imgid, int size, void *stack_jsonarray, gboolean jpeg,
                             uint8_t **png_out, size_t *png_len, char **err)
{
  if(imgid <= 0) { _seterr(err, "preview: imgid is required"); return FALSE; }
  if(size < 64) size = 64;
  if(size > 8192 && !_region_on) size = 8192; // a client at 100% zoom asks for the photo's own pixel size

  dt_mcp_xmp_mute_t mute = { NULL, FALSE };
  _xmp_mute(&mute);

  if(_scratch.src != imgid) dt_bridge_preview_release();
  if(!dt_is_valid_imgid(_scratch.dup))
  {
    const dt_imgid_t dup = dt_image_duplicate(imgid);
    if(!dt_is_valid_imgid(dup))
    {
      _xmp_unmute(&mute);
      _seterr(err, "preview: image %d not found", imgid);
      return FALSE;
    }
    guint tagid = 0;
    if(dt_tag_new(PREVIEW_SCRATCH_TAG, &tagid)) dt_tag_attach(tagid, dup, FALSE, FALSE);
    _scratch.src = imgid;
    _scratch.dup = dup;
    dt_mipmap_cache_set_twins(imgid, dup);
  }
  // start from the source's current edits every time: the user may have
  // changed them (a commit) since the last preview, and the previous stack
  // must not carry over
  const gint64 t0 = g_get_monotonic_time();
  char key[160];
  _history_key(imgid, key, sizeof(key));
  // sizes a slider is moved at, and stacks that only change values, use the pipe kept from the last preview
  const char *how = "kept";
  const gboolean quick = !_preview_style && (size <= 3600 || _region_on) && !g_getenv("LIGHTHOUSE_NO_LIVE") && _stack_is_simple((JsonArray *)stack_jsonarray);
  char instances[sizeof(_live.instances)];
  _instances_of((JsonArray *)stack_jsonarray, instances, sizeof(instances));
  const gboolean same_shape = _live.ready && !strcmp(instances, _live.instances) && _live.space == _screen_space;
  if(!quick || !same_shape || _live.dup != _scratch.dup || strcmp(key, _live.key) != 0)
  {
    const gboolean keep_pipe = quick && _live.ready && _live.dup == _scratch.dup && _live.space == _screen_space;
    if(!keep_pipe) _live_drop();
    dt_history_copy_and_paste_on_image(imgid, _scratch.dup, FALSE, NULL, TRUE, TRUE, FALSE);
    if(keep_pipe) { _live_rebase(key, (JsonArray *)stack_jsonarray); how = "rebase"; }
    else if(quick) { _live_build(imgid, _scratch.dup, key, (JsonArray *)stack_jsonarray); how = "build"; }
  }
  const gint64 t1 = g_get_monotonic_time();

  int history_end = -1;
  cairo_surface_t *surf = NULL;
  gint64 t2 = t1;
  if(quick && _live.ready)
  {
    surf = _live_render(size, (JsonArray *)stack_jsonarray, err);
    if(!surf && g_atomic_int_get(&_live_stopped))
    {
      _xmp_unmute(&mute);
      return FALSE;       // dt_bridge_preview_png reports it as cancelled
    }
    if(!surf)
    {
      how = "FELL BACK";
      // the slow way, from the source's edits again
      _live_drop();
      dt_history_copy_and_paste_on_image(imgid, _scratch.dup, FALSE, NULL, TRUE, TRUE, FALSE);
      if(err && *err) { g_free(*err); *err = NULL; }
    }
  }
  if(_preview_style) dt_styles_apply_to_image(_preview_style, FALSE, FALSE, _scratch.dup);
  if(!surf && _commit_stack(_scratch.dup, (JsonArray *)stack_jsonarray, FALSE, &history_end, TRUE, err))
  {
    t2 = g_get_monotonic_time();
    surf = _render_to_surface(_scratch.dup, size, size, -1, err);
    if(surf) surf = _cut_region(surf);
  }
  const gint64 t3 = g_get_monotonic_time();
  _xmp_unmute(&mute);

  if(!surf) return FALSE;
  if(g_atomic_int_get(&_preview_abandon))
  {
    // a smaller request is waiting behind this one: skip the encoding
    cairo_surface_destroy(surf);
    g_atomic_int_set(&_live_stopped, 1);
    return FALSE;
  }
  if(_preview_level) _preview_tilt = _tilt_of(surf);
  if(_preview_keep) _keep_picture(surf);
  if(_proof_profile)
  {
    cairo_surface_flush(surf);
    if(!mcp_proof_apply(cairo_image_surface_get_data(surf), cairo_image_surface_get_width(surf),
                        cairo_image_surface_get_height(surf), cairo_image_surface_get_stride(surf),
                        _proof_profile, _proof_relative, _proof_warn, err))
    {
      cairo_surface_destroy(surf);
      return FALSE;
    }
    cairo_surface_mark_dirty(surf);
  }
  if(_preview_dust) _dust_view(surf);
  if(_screen_file)
  {
    cairo_surface_flush(surf);
    const dt_colorspaces_color_profile_t *from = dt_colorspaces_get_profile(_screen_space, "", DT_PROFILE_DIRECTION_ANY);
    if(from)
      mcp_screen_apply(cairo_image_surface_get_data(surf), cairo_image_surface_get_width(surf),
                       cairo_image_surface_get_height(surf), cairo_image_surface_get_stride(surf), from->profile,
                       _screen_file);
    cairo_surface_mark_dirty(surf);
  }
  gboolean ok = FALSE;
  if(jpeg)
  {
    // a PNG of a 1600 px preview takes about 0.6 s to compress, six times the render; a JPEG takes a few ms
    ok = _encode_jpeg(surf, _preview_jpeg_quality, png_out, png_len);
    if(!ok) _seterr(err, "JPEG encoding failed");
  }
  else
  {
    GByteArray *buf = g_byte_array_new();
    if(cairo_surface_write_to_png_stream(surf, _png_writer, buf) == CAIRO_STATUS_SUCCESS)
    {
      *png_len = buf->len;
      *png_out = g_byte_array_free(buf, FALSE);
      ok = TRUE;
    }
    else
    {
      g_byte_array_free(buf, TRUE);
      _seterr(err, "PNG encoding failed");
    }
  }
  const char *timing = g_getenv("LIGHTHOUSE_TIMING");
  if(timing)
  {
    // a file to append to, so the numbers do not mix with the engine's own messages
    FILE *f = g_fopen(timing, "a");
    if(f)
    {
      fprintf(f, "preview %d [%s]: copy history %.0f ms, stack %.0f ms, render %.0f ms, encode %.0f ms\n", size, how, (t1 - t0) / 1000.0,
              (t2 - t1) / 1000.0, (t3 - t2) / 1000.0, (g_get_monotonic_time() - t3) / 1000.0);
      fclose(f);
    }
  }
  cairo_surface_destroy(surf);
  return ok;
}

// sRGB code value (0..1) to linear light and back
static double _srgb_to_lin(const double v) { return v <= 0.04045 ? v / 12.92 : pow((v + 0.055) / 1.055, 2.4); }
static double _lin_to_srgb(const double l)
{
  const double c = l < 0 ? 0 : (l > 1 ? 1 : l);
  return c <= 0.0031308 ? c * 12.92 : 1.055 * pow(c, 1.0 / 2.4) - 0.055;
}

// what Auto looks at in a small render: the tones, and what a heavy hand would ruin
typedef struct _auto_look_t
{
  guint64 hist[256];
  guint64 total;
  double clip_hi, clip_lo;   // share of pixels at white, at black
  double corners;            // brightness of the four corners against the middle
  double smooth;             // share of pixels like their neighbours: sky, fog, a plain wall
} _auto_look_t;

static void _auto_look(cairo_surface_t *surf, _auto_look_t *l)
{
  memset(l, 0, sizeof(*l));
  cairo_surface_flush(surf);
  const int w = cairo_image_surface_get_width(surf);
  const int h = cairo_image_surface_get_height(surf);
  const int stride = cairo_image_surface_get_stride(surf);
  const unsigned char *data = cairo_image_surface_get_data(surf);
  if(w < 8 || h < 8) return;
  uint8_t *above = g_malloc0(w);
  double corner = 0, middle = 0;
  guint64 n_corner = 0, n_middle = 0, n_smooth = 0, n_hi = 0, n_lo = 0;
  for(int y = 0; y < h; y++)
  {
    const uint32_t *row = (const uint32_t *)(data + (size_t)y * stride);
    int left = 0;
    for(int x = 0; x < w; x++)
    {
      const uint32_t px = row[x];
      const int r = (px >> 16) & 0xff, g = (px >> 8) & 0xff, b = px & 0xff;
      const int v = (int)(0.2126 * r + 0.7152 * g + 0.0722 * b + 0.5);
      l->hist[v]++;
      l->total++;
      if(MAX(r, MAX(g, b)) >= 253) n_hi++;
      if(v <= 4) n_lo++;
      if(x && y && abs(v - left) <= 2 && abs(v - above[x]) <= 2) n_smooth++;
      left = v;
      above[x] = v;
      const gboolean side = x < w / 6 || x >= w - w / 6, end = y < h / 6 || y >= h - h / 6;
      if(side && end) { corner += v; n_corner++; }
      else if(x >= w / 3 && x < w - w / 3 && y >= h / 3 && y < h - h / 3) { middle += v; n_middle++; }
    }
  }
  g_free(above);
  l->clip_hi = (double)n_hi / l->total;
  l->clip_lo = (double)n_lo / l->total;
  l->smooth = (double)n_smooth / l->total;
  l->corners = (corner / MAX(n_corner, 1)) / MAX(middle / MAX(n_middle, 1), 1.0);
}

typedef struct _auto_values_t
{
  double ev, contrast, highlights, shadows, whites, blacks;
} _auto_values_t;

// the stack the clients' sliders make of these values (their table of fields and factors), for Auto to try them out
static JsonArray *_auto_stack(const _auto_values_t *v)
{
  GString *s = g_string_new("[");
  char a[G_ASCII_DTOSTR_BUF_SIZE], b[G_ASCII_DTOSTR_BUF_SIZE];
#define NUM(buf, x) g_ascii_dtostr(buf, sizeof(buf), (x))
  if(v->ev != 0 || v->blacks != 0)
    g_string_append_printf(s, "{\"operation\":\"exposure\",\"params\":{\"exposure\":%s,\"black\":%s}},",
                           NUM(a, v->ev), NUM(b, v->blacks * -0.001));
  if(v->contrast != 0)
    g_string_append_printf(s, "{\"operation\":\"colorbalancergb\",\"params\":{\"contrast\":%s}},", NUM(a, v->contrast * 0.01));
  if(v->highlights != 0 || v->shadows != 0)
    g_string_append_printf(s, "{\"operation\":\"shadhi\",\"params\":{\"highlights\":%s,\"shadows\":%s}},",
                           NUM(a, v->highlights), NUM(b, v->shadows));
  if(v->whites != 0)
    g_string_append_printf(s, "{\"operation\":\"toneequal\",\"params\":{\"whites\":%s,\"smoothing\":0.6}},",
                           NUM(a, v->whites * 0.02));
#undef NUM
  if(s->len > 1) g_string_truncate(s, s->len - 1);
  g_string_append_c(s, ']');
  JsonParser *parser = json_parser_new();
  JsonArray *out = NULL;
  if(json_parser_load_from_data(parser, s->str, -1, NULL))
    out = json_array_ref(json_node_get_array(json_parser_get_root(parser)));
  g_object_unref(parser);
  g_string_free(s, TRUE);
  return out;
}

// a copy without a history still has the mark of a developed photo. Without the mark the automatic modules are applied
// afresh, as on import: a raw file is darker and has a color cast when they are missing
static void _as_imported(const dt_imgid_t dup)
{
  dt_image_t *img = dt_image_cache_get(dup, 'w');
  if(!img) return;
  img->flags &= ~DT_IMAGE_AUTO_PRESETS_APPLIED;
  dt_image_cache_write_release(img, DT_IMAGE_CACHE_RELAXED);
}

// the picture as imported with `stack` on top, drawn on the scratch copy `dup`: a render with a stack saves what it
// draws, so the photo itself is never the one Auto tries things on
static cairo_surface_t *_auto_render(const dt_imgid_t dup, const int size, JsonArray *stack, char **err)
{
  dt_history_delete_on_image_ext(dup, FALSE, FALSE);
  _as_imported(dup);
  int history_end = -1;
  if(!_commit_stack(dup, stack, FALSE, &history_end, TRUE, err)) return NULL;
  return _render_to_surface(dup, size, size, history_end, err);
}

static char *_auto_judge(const dt_imgid_t dup, char **err);

// recommended values for the basic tone sliders of a photo, from how its unedited picture is spread between black and white.
// the numbers are in the clients' slider units (exposure in EV, the rest -100..100). Judged on the picture as imported
// (on a copy without its edits), so asking again gives the same answer whatever has been done to the photo since.
// It is deliberately gentle, and it tries its own answer: stretching a sky from black to white turns the lens's slight
// falloff into a heavy vignette, and a picture pushed into clipping looks worse than it did
static char *_auto_judge(const dt_imgid_t dup, char **err)
{
  cairo_surface_t *surf = _auto_render(dup, 512, NULL, err);
  if(!surf) return NULL;
  _auto_look_t base;
  _auto_look(surf, &base);
  cairo_surface_destroy(surf);
  const guint64 *hist = base.hist;
  const guint64 total = base.total;
  if(!total) { _seterr(err, "auto_settings: empty picture"); return NULL; }

  // where the darkest 0.5 %, the middle and the brightest 0.5 % of the pixels are, as 0..1 code values
  double lo = 0, mid = 0, hi = 1;
  {
    guint64 acc = 0;
    gboolean a = FALSE, b = FALSE, c = FALSE;
    for(int v = 0; v < 256; v++)
    {
      acc += hist[v];
      if(!a && acc * 200 >= total) { lo = v / 255.0; a = TRUE; }
      if(!b && acc * 2 >= total) { mid = v / 255.0; b = TRUE; }
      if(!c && acc * 200 >= total * 199) { hi = v / 255.0; c = TRUE; }
    }
  }

  // exposure: bring the middle toward a mid-grey, partly (a dark scene stays darker than a bright one), and never so far
  // that the brightest part would run past white
  double ev = 0;
  {
    const double want = _srgb_to_lin(0.45), have = _srgb_to_lin(fmax(mid, 0.02));
    ev = 0.55 * log2(want / have);
    const double head = log2(1.0 / fmax(_srgb_to_lin(hi), 0.01));
    if(ev > head) ev = head;
    // a picture that already reaches white is not darkened for its middle's sake
    if(hi > 0.88) ev = fmax(ev, log2(_srgb_to_lin(0.88) / _srgb_to_lin(hi)));
    ev = fmax(-0.7, fmin(1.2, ev));      // darkening a bright picture is rarely what was wanted
    if(fabs(ev) < 0.1) ev = 0;
  }
  const double gain = pow(2.0, ev);

  // the same picture after that exposure, as code values
  const double lo2 = _lin_to_srgb(_srgb_to_lin(lo) * gain), hi2 = _lin_to_srgb(_srgb_to_lin(hi) * gain);
  double dark = 0, bright = 0;
  for(int v = 0; v < 256; v++)
  {
    const double e = _lin_to_srgb(_srgb_to_lin(v / 255.0) * gain);
    if(e < 0.16) dark += hist[v];
    if(e > 0.92) bright += hist[v];
  }
  dark /= (double)total;
  bright /= (double)total;

  _auto_values_t v = { .ev = ev };
  if(hi2 < 0.9) v.whites = fmin(25.0, (0.92 - hi2) * 150.0);
  else if(bright > 0.02) v.whites = -fmin(30.0, bright * 300.0);
  if(lo2 > 0.08) v.blacks = -fmin(20.0, (lo2 - 0.06) * 200.0);        // a negative Blacks deepens the black point
  v.shadows = fmin(40.0, dark * 80.0);
  v.highlights = -fmin(45.0, bright * 450.0);
  const double spread = hi2 - lo2;
  if(spread < 0.75) v.contrast = fmin(15.0, (0.8 - spread) * 60.0);

  // a night or other low-key scene is meant to be dark
  if(mid < 0.18)
  {
    v.ev = fmin(v.ev, 0.7);
    v.contrast = 0;
    v.whites = fmin(v.whites, 15.0);
    v.shadows = fmin(v.shadows, 20.0);
  }
  // the smoother the scene, the less it wants to be stretched: a sky or fog is soft because it is soft
  const double stretch = 1.0 - fmax(0.0, fmin(1.0, (base.smooth - 0.5) / 0.35));
  v.ev *= 0.35 + 0.65 * stretch;       // a bright sky is meant to be bright, a dusk one dim
  v.contrast *= stretch;
  if(v.whites > 0) v.whites *= stretch;
  v.blacks *= stretch;

  // a picture that is already well exposed and spread is left alone (small nudges are not worth changing the photo):
  // the middle is close to where Auto would put it, it spans most of black to white, and little of it is clipped
  if(fabs(v.ev) < 0.3 && spread >= 0.72 && lo2 <= 0.15 && hi2 >= 0.85 && bright < 0.03 && dark < 0.45)
    memset(&v, 0, sizeof(v));

  // try it, and hold back while it clips, or darkens the corners of a smooth scene
  for(int pass = 0; pass < 5; pass++)
  {
    if(v.ev == 0 && v.contrast == 0 && v.highlights == 0 && v.shadows == 0 && v.whites == 0 && v.blacks == 0) break;
    JsonArray *stack = _auto_stack(&v);
    cairo_surface_t *tried = stack ? _auto_render(dup, 384, stack, err) : NULL;
    if(stack) json_array_unref(stack);
    if(!tried) return NULL;
    _auto_look_t now;
    _auto_look(tried, &now);
    cairo_surface_destroy(tried);
    const gboolean hot = now.clip_hi > base.clip_hi + 0.01;
    const gboolean crushed = now.clip_lo > base.clip_lo + 0.015;
    const gboolean ringed = base.smooth > 0.5 && now.corners < base.corners * 0.95;
    if(!hot && !crushed && !ringed) break;
    const gboolean last = pass >= 3;
    if(hot)
    {
      if(v.ev > 0) v.ev *= last ? 0 : 0.6;
      v.whites = v.whites > 0 ? (last ? 0 : v.whites * 0.4) : v.whites;
      v.contrast *= last ? 0 : 0.5;
    }
    if(crushed)
    {
      if(v.ev < 0) v.ev *= last ? 0 : 0.6;
      v.blacks *= last ? 0 : 0.4;
      v.contrast *= last ? 0 : 0.5;
    }
    if(ringed)
    {
      v.whites *= last ? 0 : 0.4;
      v.blacks *= last ? 0 : 0.4;
      v.contrast *= last ? 0 : 0.4;
      if(last) v.ev = v.highlights = v.shadows = 0;
    }
  }
  if(fabs(v.ev) < 0.1) v.ev = 0;
  const gboolean good = fabs(v.ev) < 0.1 && fabs(v.contrast) < 0.5 && fabs(v.highlights) < 0.5 && fabs(v.shadows) < 0.5
                        && fabs(v.whites) < 0.5 && fabs(v.blacks) < 0.5;

  JsonBuilder *jb = json_builder_new();
  json_builder_begin_object(jb);
  json_builder_set_member_name(jb, "good");
  json_builder_add_boolean_value(jb, good);
  json_builder_set_member_name(jb, "values");
  json_builder_begin_object(jb);
#define PUT(k, v) do { json_builder_set_member_name(jb, k); json_builder_add_double_value(jb, round((v) * 100.0) / 100.0); } while(0)
  PUT("exposure.exposure", v.ev);
  PUT("colorbalancergb.contrast", round(v.contrast));
  PUT("shadhi.highlights", round(v.highlights));
  PUT("shadhi.shadows", round(v.shadows));
  PUT("toneequal.whites", round(v.whites));
  PUT("exposure.black", round(v.blacks));
#undef PUT
  json_builder_end_object(jb);
  json_builder_set_member_name(jb, "analysis");
  json_builder_begin_object(jb);
  json_builder_set_member_name(jb, "median");
  json_builder_add_double_value(jb, mid);
  json_builder_set_member_name(jb, "black");
  json_builder_add_double_value(jb, lo);
  json_builder_set_member_name(jb, "white");
  json_builder_add_double_value(jb, hi);
  json_builder_end_object(jb);
  json_builder_end_object(jb);
  JsonGenerator *gen = json_generator_new();
  JsonNode *root = json_builder_get_root(jb);
  json_generator_set_root(gen, root);
  char *out = json_generator_to_data(gen, NULL);
  json_node_free(root);
  g_object_unref(gen);
  g_object_unref(jb);
  return out;
}

char *dt_bridge_auto_settings_json(const int imgid, char **err)
{
  if(imgid <= 0) { _seterr(err, "auto_settings: imgid is required"); return NULL; }
  if(!_require_image(imgid, "auto_settings", err)) return NULL;
  dt_mcp_xmp_mute_t mute = { NULL, FALSE };
  _xmp_mute(&mute);
  char *out = NULL;
  const dt_imgid_t dup = dt_image_duplicate(imgid);
  if(dt_is_valid_imgid(dup))
  {
    // tagged like the preview's scratch copy, so one left by a crash is swept up
    guint tagid = 0;
    if(dt_tag_new(PREVIEW_SCRATCH_TAG, &tagid)) dt_tag_attach(tagid, dup, FALSE, FALSE);
    out = _auto_judge(dup, err);
    _remove_image_row(dup);
  }
  else
    _seterr(err, "auto_settings: could not copy image %d", imgid);
  _xmp_unmute(&mute);
  return out;
}

char *dt_bridge_image_stats_json(const char *path, int imgid_in, int width, int height,
                                 void *stack_jsonarray, gboolean disable_tone_mappers,
                                 int history_end, char **err)
{
  // stats only need a small render, but substituting the default per dimension
  // would cap whichever one the caller did ask for
  const gboolean unsized = width <= 0 && height <= 0;
  cairo_surface_t *surf = _render_surface(path, imgid_in,
                                          unsized ? 512 : width,
                                          unsized ? 512 : height,
                                          (JsonArray *)stack_jsonarray,
                                          disable_tone_mappers, history_end, err);
  if(!surf) return NULL;

  cairo_surface_flush(surf);
  const int w = cairo_image_surface_get_width(surf);
  const int h = cairo_image_surface_get_height(surf);
  const int stride = cairo_image_surface_get_stride(surf);
  const unsigned char *data = cairo_image_surface_get_data(surf);

  // per-channel 256-bin histograms (surface is 32bpp, native BGRA/RGB24)
  guint64 hist[3][256];
  memset(hist, 0, sizeof(hist));
  guint64 total = 0;
  for(int y = 0; y < h; y++)
  {
    const uint32_t *row = (const uint32_t *)(data + (size_t)y * stride);
    for(int x = 0; x < w; x++)
    {
      const uint32_t px = row[x];
      const int r = (px >> 16) & 0xff, g = (px >> 8) & 0xff, b = px & 0xff;
      hist[0][r]++; hist[1][g]++; hist[2][b]++;
      total++;
    }
  }

  static const char *chan[3] = { "r", "g", "b" };
  JsonBuilder *jb = json_builder_new();
  json_builder_begin_object(jb);
  json_builder_set_member_name(jb, "width");
  json_builder_add_int_value(jb, w);
  json_builder_set_member_name(jb, "height");
  json_builder_add_int_value(jb, h);
  json_builder_set_member_name(jb, "channels");
  json_builder_begin_object(jb);
  for(int c = 0; c < 3; c++)
  {
    int minv = 255, maxv = 0;
    guint64 sum = 0;
    int p1 = 0, p50 = 0, p99 = 0;
    const guint64 t1 = total / 100, t50 = total / 2, t99 = (total * 99) / 100;
    guint64 acc = 0;
    gboolean g1 = FALSE, g50 = FALSE, g99 = FALSE;
    for(int v = 0; v < 256; v++)
    {
      const guint64 n = hist[c][v];
      if(n)
      {
        if(v < minv) minv = v;
        if(v > maxv) maxv = v;
        sum += (guint64)v * n;
      }
      acc += n;
      if(!g1 && acc >= t1)   { p1 = v;  g1 = TRUE; }
      if(!g50 && acc >= t50) { p50 = v; g50 = TRUE; }
      if(!g99 && acc >= t99) { p99 = v; g99 = TRUE; }
    }
    json_builder_set_member_name(jb, chan[c]);
    json_builder_begin_object(jb);
    json_builder_set_member_name(jb, "min");
    json_builder_add_int_value(jb, total ? minv : 0);
    json_builder_set_member_name(jb, "max");
    json_builder_add_int_value(jb, maxv);
    json_builder_set_member_name(jb, "mean");
    json_builder_add_double_value(jb, total ? (double)sum / total : 0.0);
    json_builder_set_member_name(jb, "p1");
    json_builder_add_int_value(jb, p1);
    json_builder_set_member_name(jb, "p50");
    json_builder_add_int_value(jb, p50);
    json_builder_set_member_name(jb, "p99");
    json_builder_add_int_value(jb, p99);
    json_builder_set_member_name(jb, "clip_lo");
    json_builder_add_int_value(jb, (gint64)hist[c][0]);
    json_builder_set_member_name(jb, "clip_hi");
    json_builder_add_int_value(jb, (gint64)hist[c][255]);
    json_builder_end_object(jb);
  }
  json_builder_end_object(jb);
  json_builder_end_object(jb);

  char *out = _builder_to_string(jb);
  g_object_unref(jb);
  cairo_surface_destroy(surf);
  return out;
}

// ---------------------------------------------------------------------------
// library (catalog) tools
// ---------------------------------------------------------------------------

static int _cmp_strp(const void *a, const void *b);

// videos are kept and played, never developed: they stay out of the photo database, and only the folders that hold
// them are remembered, for those without a single photo
static gboolean _is_video(const char *name)
{
  static const char *const ends[] = { ".mp4", ".mov", ".m4v", ".avi", ".mkv", ".mts", ".m2ts", ".3gp", ".webm", ".mpg" };
  const char *dot = strrchr(name, '.');
  for(size_t i = 0; dot && i < G_N_ELEMENTS(ends); i++)
    if(!g_ascii_strcasecmp(dot, ends[i])) return TRUE;
  return FALSE;
}

static void _collect_videos(const char *folder, gboolean recursive, GPtrArray *out)
{
  GDir *d = g_dir_open(folder, 0, NULL);
  if(!d) return;
  const char *name;
  while((name = g_dir_read_name(d)))
  {
    gchar *full = g_build_filename(folder, name, NULL);
    if(recursive && g_file_test(full, G_FILE_TEST_IS_DIR) && !g_file_test(full, G_FILE_TEST_IS_SYMLINK))
      _collect_videos(full, TRUE, out);
    // names starting with ._ are the shadow files a Mac leaves on cards
    else if(_is_video(name) && !g_str_has_prefix(name, "._") && g_file_test(full, G_FILE_TEST_IS_REGULAR))
    {
      g_ptr_array_add(out, full);
      continue;
    }
    g_free(full);
  }
  g_dir_close(d);
}

static sqlite3 *_video_folders(void)
{
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_exec(db, "CREATE TABLE IF NOT EXISTS main.lighthouse_video_folders (folder TEXT PRIMARY KEY)", NULL, NULL, NULL);
  return db;
}

static void _remember_videos(const char *path)
{
  sqlite3 *db = _video_folders();
  sqlite3_stmt *st = NULL;
  gchar *dir = g_path_get_dirname(path);
  if(sqlite3_prepare_v2(db, "INSERT OR IGNORE INTO main.lighthouse_video_folders VALUES (?1)", -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_text(st, 1, dir, -1, SQLITE_TRANSIENT);
    sqlite3_step(st);
    sqlite3_finalize(st);
  }
  g_free(dir);
}

char *dt_bridge_list_videos_json(void)
{
  sqlite3 *db = _video_folders();
  sqlite3_stmt *st = NULL;
  GPtrArray *files = g_ptr_array_new_with_free_func(g_free);
  if(sqlite3_prepare_v2(db, "SELECT folder FROM main.film_rolls UNION SELECT folder FROM main.lighthouse_video_folders",
                        -1, &st, NULL) == SQLITE_OK)
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      const char *folder = (const char *)sqlite3_column_text(st, 0);
      if(folder && _folder_there(folder)) _collect_videos(folder, FALSE, files);
    }
  sqlite3_finalize(st);
  g_ptr_array_sort(files, (GCompareFunc)_cmp_strp);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  for(guint i = 0; i < files->len; i++)
  {
    const char *path = g_ptr_array_index(files, i);
    GStatBuf info;
    if(g_stat(path, &info)) continue;
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "path");
    json_builder_add_string_value(b, path);
    json_builder_set_member_name(b, "size");
    json_builder_add_int_value(b, info.st_size);
    json_builder_set_member_name(b, "modified");
    json_builder_add_int_value(b, info.st_mtime);
    json_builder_end_object(b);
  }
  json_builder_end_array(b);
  g_ptr_array_free(files, TRUE);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// a walked folder is filtered by dt_supported_image(), so sidecars are skipped
// quietly; an explicitly named path is always attempted, so its failure reports
static void _collect_folder(const char *folder, gboolean recursive, GPtrArray *out)
{
  GDir *d = g_dir_open(folder, 0, NULL);
  if(!d) return;
  const char *name;
  while((name = g_dir_read_name(d)))
  {
    gchar *full = g_build_filename(folder, name, NULL);
    if(g_file_test(full, G_FILE_TEST_IS_DIR))
    {
      // a symlinked directory can point at an ancestor, and the walk would
      // then never terminate
      if(recursive && !g_file_test(full, G_FILE_TEST_IS_SYMLINK) && strcmp(name, DT_MATTE_DIR))
        _collect_folder(full, TRUE, out);
      g_free(full);
    }
    else if(dt_supported_image(name) && g_file_test(full, G_FILE_TEST_IS_REGULAR))
      g_ptr_array_add(out, full);  // owned by the array; a pipe, a device or a broken link named like a photo is not a photo
    else
      g_free(full);  // sidecars and everything else darktable cannot read
  }
  g_dir_close(d);
}

// reading files ahead of the import, to hide the network's delay
#define IMPORT_READERS 4
#define IMPORT_AHEAD 24          // files the readers may be in front of the import
#define IMPORT_READ_BYTES (1 << 20)   // the start of a file is what the import reads: the metadata and embedded preview

typedef struct _Prefetch
{
  GPtrArray *files;
  gint next;               // the next file for a reader to take
  gint done;               // the file the import is at
} _Prefetch;

static gpointer _prefetch_worker(gpointer data)
{
  _Prefetch *pf = data;
  char *buf = g_malloc(IMPORT_READ_BYTES);
  for(;;)
  {
    const gint i = g_atomic_int_add(&pf->next, 1);
    if(i >= (gint)pf->files->len) break;
    while(i > g_atomic_int_get(&pf->done) + IMPORT_AHEAD && g_atomic_int_get(&pf->next) < (gint)pf->files->len)
      g_usleep(2000);
    const char *path = g_ptr_array_index(pf->files, i);
#ifndef _WIN32
    // not fopen(): a named pipe named like a photo makes a blocking open wait for ever, and the import waits for this thread
    const int fd = open(path, O_RDONLY | O_NONBLOCK);
    if(fd >= 0)
    {
      struct stat st;
      if(fstat(fd, &st) == 0 && S_ISREG(st.st_mode))
      {
        // the cache keeps what is read, and nothing here uses it
        const ssize_t got = read(fd, buf, IMPORT_READ_BYTES);
        (void)got;
      }
      close(fd);
    }
#else
    FILE *f = g_fopen(path, "rb");
    if(f)
    {
      const size_t got = fread(buf, 1, IMPORT_READ_BYTES, f);
      (void)got;
      fclose(f);
    }
#endif
  }
  g_free(buf);
  return NULL;
}

char *dt_bridge_import_images_json(void *paths_jsonarray, const char *folder,
                                   gboolean recursive, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot import into the library");
    return NULL;
  }

  JsonArray *paths = (JsonArray *)paths_jsonarray;
  const guint n_paths = paths ? json_array_get_length(paths) : 0;
  if(!n_paths && !(folder && *folder))
  {
    _seterr(err, "import_images: need 'paths' or 'folder'");
    return NULL;
  }

  GPtrArray *files = g_ptr_array_new_with_free_func(g_free);
  for(guint i = 0; i < n_paths; i++)
  {
    const char *p = json_array_get_string_element(paths, i);
    if(p) g_ptr_array_add(files, g_strdup(p));
  }
  if(folder && *folder)
  {
    if(!_folder_there(folder))
    {
      _seterr(err, "import_images: '%s' is not a directory", folder);
      g_ptr_array_free(files, TRUE);
      return NULL;
    }
    _collect_folder(folder, recursive, files);
  }

  // The files are read one after another, each waiting for the network. Other threads read them a little ahead, so by
  // the time the import wants a file's first part it is already in the system's cache.
  _Prefetch pf = { .files = files, .next = 0, .done = 0 };
  GThread *workers[IMPORT_READERS] = { 0 };
  const gboolean remote = files->len > 8;
  if(remote)
    for(int i = 0; i < IMPORT_READERS; i++) workers[i] = g_thread_new("import-read", _prefetch_worker, &pf);

  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  int n_new = 0, n_have = 0, n_fail = 0;
  gint64 last_note = 0;
  gchar *scan_dir = NULL;

  json_builder_set_member_name(b, "images");
  json_builder_begin_array(b);
  for(guint i = 0; i < files->len; i++)
  {
    const char *path = g_ptr_array_index(files, i);
    g_atomic_int_set(&pf.done, (int)i);              // the readers stay this far ahead of it, no further
    const gint64 now = g_get_monotonic_time();
    if(files->len > 1 && (now - last_note > 200000 || i + 1 == files->len))
    {
      last_note = now;
      mcp_jsonrpc_notify_progress("import_images", "", (double)i / files->len);
    }
    gchar *pnorm = _canonical_path(path);
    const char *filed = pnorm ? pnorm : path;
    if(files->len > 8)
    {
      // one listing of the folder serves the sidecar lookup of every photo in it (see dt_image_duplicates_scan())
      gchar *dir = g_path_get_dirname(filed);
      if(g_strcmp0(dir, scan_dir)) { dt_image_duplicates_scan(dir); g_free(scan_dir); scan_dir = dir; }
      else g_free(dir);
    }
    const dt_imgid_t have = dt_image_get_id_full_path(filed);
    dt_imgid_t id = have;
    const char *status = "already";
    char *ierr = NULL;

    if(!dt_is_valid_imgid(have))
    {
      // the import is authoritative: a path that only matches once normalized
      // would otherwise be reported as newly imported
      gboolean created = FALSE;
      id = _import_file_impl(filed, pnorm != NULL, NULL, &created, NULL, &ierr);
      status = !dt_is_valid_imgid(id) ? "failed" : created ? "imported" : "already";
    }

    json_builder_begin_object(b);
    // the canonical string, not the request's: without it a caller cannot tell
    // which catalog entry their path resolved to
    json_builder_set_member_name(b, "path");
    json_builder_add_string_value(b, filed);
    if(g_strcmp0(filed, path))
    {
      json_builder_set_member_name(b, "requested");
      json_builder_add_string_value(b, path);
    }
    json_builder_set_member_name(b, "status");
    json_builder_add_string_value(b, status);
    if(dt_is_valid_imgid(id))
    {
      json_builder_set_member_name(b, "imgid");
      json_builder_add_int_value(b, id);
    }
    else if(ierr)
    {
      json_builder_set_member_name(b, "error");
      json_builder_add_string_value(b, ierr);
    }
    json_builder_end_object(b);

    if(!g_strcmp0(status, "imported")) n_new++;
    else if(!g_strcmp0(status, "already")) n_have++;
    else n_fail++;
    g_free(ierr);
    g_free(pnorm);
  }
  json_builder_end_array(b);
  dt_image_duplicates_scan(NULL);
  g_free(scan_dir);
  g_atomic_int_set(&pf.next, (int)files->len);       // the readers have nothing more to do
  for(int i = 0; i < IMPORT_READERS; i++)
    if(workers[i]) g_thread_join(workers[i]);

  json_builder_set_member_name(b, "imported");
  json_builder_add_int_value(b, n_new);
  json_builder_set_member_name(b, "already");
  json_builder_add_int_value(b, n_have);
  json_builder_set_member_name(b, "failed");
  json_builder_add_int_value(b, n_fail);
  json_builder_end_object(b);

  g_ptr_array_free(files, TRUE);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}


static gint _strcmp_ptr(gconstpointer a, gconstpointer b)
{
  return g_strcmp0(*(gchar *const *)a, *(gchar *const *)b);
}

// a consistent copy of the library database in <dir of the library>/backups, newest kept
// `keep` of; skipped when the newest backup is younger than `if_older_than_hours` (0 always copies)
char *dt_bridge_backup_library_json(double if_older_than_hours, int keep, char **err)
{
  sqlite3 *db = dt_database_get(darktable.db);
  const gchar *dbpath = dt_database_get_path(darktable.db);
  if(!db || !dbpath || !*dbpath || !strcmp(dbpath, ":memory:"))
  {
    _seterr(err, "backup_library: the library is not a file");
    return NULL;
  }
  if(keep < 1) keep = 10;
  gchar *parent = g_path_get_dirname(dbpath);
  gchar *dir = g_build_filename(parent, "backups", NULL);
  g_free(parent);
  g_mkdir_with_parents(dir, 0700);

  // existing backups, oldest first (the names sort by time)
  GPtrArray *names = g_ptr_array_new_with_free_func(g_free);
  GDir *d = g_dir_open(dir, 0, NULL);
  const gchar *n;
  while(d && (n = g_dir_read_name(d)))
    if(g_str_has_prefix(n, "library-") && g_str_has_suffix(n, ".db")) g_ptr_array_add(names, g_strdup(n));
  if(d) g_dir_close(d);
  g_ptr_array_sort(names, (GCompareFunc)_strcmp_ptr);

  gboolean made = FALSE;
  gchar *target = NULL;
  if(if_older_than_hours > 0.0 && names->len > 0)
  {
    gchar *newest = g_build_filename(dir, g_ptr_array_index(names, names->len - 1), NULL);
    GStatBuf sb;
    if(!g_stat(newest, &sb) && difftime(time(NULL), sb.st_mtime) < if_older_than_hours * 3600.0)
      target = g_strdup(newest);
    g_free(newest);
  }
  if(!target)
  {
    GDateTime *now = g_date_time_new_now_local();
    gchar *stamp = g_date_time_format(now, "%Y%m%d-%H%M%S");
    g_date_time_unref(now);
    gchar *file = g_strdup_printf("library-%s.db", stamp);
    target = g_build_filename(dir, file, NULL);
    g_free(file);
    g_free(stamp);
    sqlite3 *dest = NULL;
    gboolean ok = sqlite3_open(target, &dest) == SQLITE_OK;
    if(ok)
    {
      sqlite3_backup *bk = sqlite3_backup_init(dest, "main", db, "main");
      ok = bk && sqlite3_backup_step(bk, -1) == SQLITE_DONE;
      if(bk) sqlite3_backup_finish(bk);
    }
    sqlite3_close(dest);
    if(!ok)
    {
      g_unlink(target);
      _seterr(err, "backup_library: could not write %s", target);
      g_free(target);
      g_free(dir);
      g_ptr_array_free(names, TRUE);
      return NULL;
    }
    made = TRUE;
    g_ptr_array_add(names, g_path_get_basename(target));
  }
  // drop the oldest beyond `keep`
  while(names->len > (guint)keep)
  {
    gchar *old = g_build_filename(dir, g_ptr_array_index(names, 0), NULL);
    g_unlink(old);
    g_free(old);
    g_ptr_array_remove_index(names, 0);
  }
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "path");
  json_builder_add_string_value(b, target);
  json_builder_set_member_name(b, "made");
  json_builder_add_boolean_value(b, made);
  json_builder_set_member_name(b, "kept");
  json_builder_add_int_value(b, names->len);
  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  g_free(target);
  g_free(dir);
  g_ptr_array_free(names, TRUE);
  return out;
}

// the backups folder's snapshots, newest first, and the library file they would replace
char *dt_bridge_list_library_backups_json(void)
{
  const gchar *dbpath = dt_database_get_path(darktable.db);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "library");
  json_builder_add_string_value(b, dbpath ? dbpath : "");
  json_builder_set_member_name(b, "backups");
  json_builder_begin_array(b);
  if(dbpath && *dbpath && strcmp(dbpath, ":memory:"))
  {
    gchar *parent = g_path_get_dirname(dbpath);
    gchar *dir = g_build_filename(parent, "backups", NULL);
    GPtrArray *names = g_ptr_array_new_with_free_func(g_free);
    GDir *d = g_dir_open(dir, 0, NULL);
    const gchar *n;
    while(d && (n = g_dir_read_name(d)))
      if(g_str_has_prefix(n, "library-") && g_str_has_suffix(n, ".db")) g_ptr_array_add(names, g_strdup(n));
    if(d) g_dir_close(d);
    g_ptr_array_sort(names, (GCompareFunc)_strcmp_ptr);
    for(int i = (int)names->len - 1; i >= 0; i--)
    {
      gchar *full = g_build_filename(dir, g_ptr_array_index(names, i), NULL);
      GStatBuf sb;
      if(!g_stat(full, &sb))
      {
        json_builder_begin_object(b);
        json_builder_set_member_name(b, "path");
        json_builder_add_string_value(b, full);
        json_builder_set_member_name(b, "bytes");
        json_builder_add_int_value(b, (gint64)sb.st_size);
        json_builder_set_member_name(b, "modified");
        json_builder_add_int_value(b, (gint64)sb.st_mtime);
        json_builder_end_object(b);
      }
      g_free(full);
    }
    g_ptr_array_free(names, TRUE);
    g_free(dir);
    g_free(parent);
  }
  json_builder_end_array(b);
  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// a new version (virtual copy) of a photo: the same file with its own, empty edit history
char *dt_bridge_duplicate_image_json(int imgid, gboolean copy_edits, char **err)
{
  if(imgid <= 0) { _seterr(err, "duplicate_image: imgid is required"); return NULL; }
  dt_mcp_xmp_mute_t mute = { NULL, FALSE };
  _xmp_mute(&mute);
  const dt_imgid_t dup = dt_image_duplicate(imgid);
  if(copy_edits && dt_is_valid_imgid(dup))
    dt_history_copy_and_paste_on_image(imgid, dup, FALSE, NULL, TRUE, TRUE, FALSE);
  else if(dt_is_valid_imgid(dup))
    _as_imported(dup);
  _xmp_unmute(&mute);
  if(!dt_is_valid_imgid(dup))
  {
    _seterr(err, "duplicate_image: image %d not found", imgid);
    return NULL;
  }
  const dt_image_t *img = dt_image_cache_get(dup, 'r');
  const int version = img ? img->version : 1;
  if(img) dt_image_cache_read_release(img);
  return g_strdup_printf("{\"imgid\":%d,\"version\":%d}", (int)dup, version);
}

static GList *_imgids_from_json(JsonArray *arr, char **err);

// whether a photo that is staying in the library is another version of the same file
static gboolean _file_shared(const dt_imgid_t imgid, const GList *going)
{
  sqlite3_stmt *stmt;
  gboolean shared = FALSE;
  DT_DEBUG_SQLITE3_PREPARE_V2(dt_database_get(darktable.db),
                              "SELECT o.id FROM main.images AS o, main.images AS i"
                              " WHERE i.id = ?1 AND o.id != i.id AND o.film_id = i.film_id AND o.filename = i.filename",
                              -1, &stmt, NULL);
  DT_DEBUG_SQLITE3_BIND_INT(stmt, 1, imgid);
  while(!shared && sqlite3_step(stmt) == SQLITE_ROW)
    shared = !g_list_find((GList *)going, GINT_TO_POINTER(sqlite3_column_int(stmt, 0)));
  sqlite3_finalize(stmt);
  return shared;
}

// to the system's trash, never deleted outright: a place with no trash (some network shares) is an error
static gboolean _trash(const char *path, gchar **why)
{
  GFile *f = g_file_new_for_path(path);
  GError *e = NULL;
  const gboolean ok = !g_file_query_exists(f, NULL) || g_file_trash(f, NULL, &e);
  if(!ok && why) *why = g_strdup(e ? e->message : "cannot move to the trash");
  g_clear_error(&e);
  g_object_unref(f);
  return ok;
}

char *dt_bridge_remove_images_json(JsonArray *ids, gboolean trash, char **err)
{
  GList *imgs = _imgids_from_json(ids, err);
  if(!imgs) return NULL;
  JsonArray *removed = json_array_new(), *failed = json_array_new();
  // files first, all of them, so that one that cannot go keeps every version of itself in the library
  GHashTable *stays = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);   // path -> why
  for(const GList *l = imgs; trash && l; l = g_list_next(l))
  {
    const dt_imgid_t id = GPOINTER_TO_INT(l->data);
    char path[PATH_MAX] = { 0 };
    gboolean from_cache = FALSE;
    dt_image_full_path(id, path, sizeof(path), &from_cache);
    if(g_hash_table_contains(stays, path)) continue;
    gchar *why = NULL;
    // a file that cannot be seen is most often on a drive or share that is away, not one already gone
    if(!g_file_test(path, G_FILE_TEST_EXISTS))
      why = g_strdup("the file cannot be found; if its drive or share is connected, use Remove from library");
    // the file itself only goes when no version of it stays in the library
    else if(!_file_shared(id, imgs))
      _trash(path, &why);
    if(why) g_hash_table_insert(stays, g_strdup(path), why);
  }
  for(const GList *l = imgs; l; l = g_list_next(l))
  {
    const dt_imgid_t id = GPOINTER_TO_INT(l->data);
    char path[PATH_MAX] = { 0 };
    gboolean from_cache = FALSE;
    dt_image_full_path(id, path, sizeof(path), &from_cache);
    if(trash)
    {
      const char *why = g_hash_table_lookup(stays, path);
      if(why)
      {
        JsonObject *o = json_object_new();
        json_object_set_int_member(o, "imgid", id);
        json_object_set_string_member(o, "error", why);
        json_array_add_object_element(failed, o);
        continue;
      }
      // the sidecar is this version's own
      char xmp[PATH_MAX] = { 0 };
      g_strlcpy(xmp, path, sizeof(xmp));
      dt_image_path_append_version(id, xmp, sizeof(xmp));
      g_strlcat(xmp, ".xmp", sizeof(xmp));
      _trash(xmp, NULL);
    }
    dt_image_remove(id);
    json_array_add_int_element(removed, id);
  }
  g_hash_table_destroy(stays);
  g_list_free(imgs);
  dt_film_remove_empty();
  JsonObject *o = json_object_new();
  json_object_set_array_member(o, "removed", removed);
  json_object_set_array_member(o, "failed", failed);
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, o);
  char *out = json_to_string(n, FALSE);
  json_node_unref(n);
  return out;
}

static gint _cmp_strp(gconstpointer a, gconstpointer b)
{
  return g_strcmp0(*(const char *const *)a, *(const char *const *)b);
}

// expand {name} {ext} {seq} {date} {year} {month} {day} in an ingest rename pattern; the date is the
// file's modification time, which is the shooting time for files straight off a card
static gchar *_ingest_name(const char *pattern, const char *src, int seq)
{
  gchar *base = g_path_get_basename(src);
  const char *dot = strrchr(base, '.');
  gchar *stem = dot ? g_strndup(base, dot - base) : g_strdup(base);
  gchar *ext = g_ascii_strdown(dot ? dot + 1 : "", -1);
  GStatBuf st;
  time_t t = 0;
  if(!g_stat(src, &st)) t = st.st_mtime;
  struct tm tmv;
  localtime_r(&t, &tmv);
  gchar *seqs = g_strdup_printf("%04d", seq);
  gchar *year = g_strdup_printf("%04d", tmv.tm_year + 1900);
  gchar *mon = g_strdup_printf("%02d", tmv.tm_mon + 1);
  gchar *day = g_strdup_printf("%02d", tmv.tm_mday);
  gchar *date = g_strdup_printf("%s-%s-%s", year, mon, day);
  const char *keys[] = { "{name}", "{ext}", "{seq}", "{date}", "{year}", "{month}", "{day}" };
  const char *vals[] = { stem, ext, seqs, date, year, mon, day };
  GString *out = g_string_new(NULL);
  for(const char *p = pattern; *p;)
  {
    gboolean hit = FALSE;
    for(int k = 0; k < 7 && !hit; k++)
    {
      const size_t n = strlen(keys[k]);
      if(!strncmp(p, keys[k], n)) { g_string_append(out, vals[k]); p += n; hit = TRUE; }
    }
    if(!hit) g_string_append_c(out, *p++);
  }
  // without the extension the copy cannot be imported: a pattern that leaves it off gets it anyway
  if(dot)
  {
    gchar *lower = g_ascii_strdown(out->str, -1), *want = g_strconcat(".", ext, NULL);
    if(!g_str_has_suffix(lower, want)) g_string_append(out, dot);
    g_free(lower);
    g_free(want);
  }
  g_free(base); g_free(stem); g_free(ext); g_free(seqs); g_free(year); g_free(mon); g_free(day); g_free(date);
  return g_string_free(out, FALSE);
}

// whether two files hold the same bytes
static gboolean _same_bytes(const char *a, const char *b)
{
  GMappedFile *ma = g_mapped_file_new(a, FALSE, NULL), *mb = g_mapped_file_new(b, FALSE, NULL);
  const gboolean same = ma && mb && g_mapped_file_get_length(ma) == g_mapped_file_get_length(mb)
                        && (!g_mapped_file_get_length(ma)
                            || !memcmp(g_mapped_file_get_contents(ma), g_mapped_file_get_contents(mb), g_mapped_file_get_length(ma)));
  if(ma) g_mapped_file_unref(ma);
  if(mb) g_mapped_file_unref(mb);
  return same;
}

// the name `src` gets in `dest`: the wanted one if nothing is there or it is this very file (the card read again),
// else the next of name_2, name_3 ... that is. two cameras, or a card numbered afresh, repeat names, and a photo
// skipped for that would be lost when the card is wiped
static gchar *_ingest_free_name(const char *src, const char *dest, const char *name)
{
  const char *dot = strrchr(name, '.'), *slash = strrchr(name, '/');
  if(dot && slash && dot < slash) dot = NULL;
  const int stem = dot ? (int)(dot - name) : (int)strlen(name);
  gchar *tried = g_strdup(name);
  for(int n = 2;; n++)
  {
    gchar *to = g_build_filename(dest, tried, NULL);
    const gboolean taken = g_file_test(to, G_FILE_TEST_EXISTS) && !_same_bytes(src, to);
    g_free(to);
    if(!taken) return tried;
    g_free(tried);
    tried = g_strdup_printf("%.*s_%d%s", stem, name, n, name + stem);
  }
}

// copy `src` to <dest>/<name>, keeping the modification time; an existing file is left alone
static gchar *_ingest_copy(const char *src, const char *dest, const char *name, gboolean *copied, char **err)
{
  gchar *to = g_build_filename(dest, name, NULL);
  *copied = FALSE;
  if(g_file_test(to, G_FILE_TEST_EXISTS)) return to;
  gchar *dir = g_path_get_dirname(to);
  g_mkdir_with_parents(dir, 0755);
  g_free(dir);
  GFile *a = g_file_new_for_path(src), *b = g_file_new_for_path(to);
  GError *e = NULL;
  if(g_file_copy(a, b, G_FILE_COPY_NONE, NULL, NULL, NULL, &e))
  {
    *copied = TRUE;
    GStatBuf st;
    if(!g_stat(src, &st))
    {
      struct utimbuf u = { st.st_atime, st.st_mtime };
      utime(to, &u);
    }
  }
  else
  {
    _seterr(err, "ingest_images: copying %s: %s", src, e->message);
    g_error_free(e);
    g_free(to);
    to = NULL;
  }
  g_object_unref(a);
  g_object_unref(b);
  return to;
}

// the same shot imported before, from another card or folder: a photo in the library with this file name, taken
// at the same moment. for a file that does not say when it was taken, the time it was last written stands for that
static gboolean _already_in_library(const char *path)
{
  dt_image_t probe;
  dt_image_init(&probe);
  if(dt_exif_read(&probe, path) || probe.exif_datetime_taken == 0) return FALSE;
  sqlite3_stmt *st = NULL;
  gboolean found = FALSE;
  if(sqlite3_prepare_v2(dt_database_get(darktable.db),
                        "SELECT 1 FROM main.images WHERE filename = ?1 AND datetime_taken = ?2 LIMIT 1",
                        -1, &st, NULL) == SQLITE_OK)
  {
    gchar *name = g_path_get_basename(path);
    sqlite3_bind_text(st, 1, name, -1, SQLITE_TRANSIENT);
    sqlite3_bind_int64(st, 2, probe.exif_datetime_taken);
    found = sqlite3_step(st) == SQLITE_ROW;
    sqlite3_finalize(st);
    g_free(name);
  }
  return found;
}

char *dt_bridge_source_files_json(const char *folder, const gboolean recursive, char **err)
{
  if(!folder || !*folder || !_folder_there(folder))
  {
    _seterr(err, "source_files: 'folder' must be a folder that can be read");
    return NULL;
  }
  GPtrArray *files = g_ptr_array_new_with_free_func(g_free);
  _collect_folder(folder, recursive, files);
  g_ptr_array_sort(files, (GCompareFunc)_cmp_strp);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  for(guint i = 0; i < files->len; i++)
  {
    const char *path = g_ptr_array_index(files, i);
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "path");
    json_builder_add_string_value(b, path);
    json_builder_set_member_name(b, "in_library");
    json_builder_add_boolean_value(b, _already_in_library(path));
    json_builder_end_object(b);
  }
  json_builder_end_array(b);
  g_ptr_array_free(files, TRUE);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// one look at a watched folder: photos that have finished arriving are added to the library. what was
// dealt with is remembered until the engine stops, so a photo removed from the library stays removed
char *dt_bridge_watch_folder_json(const char *folder, char **err)
{
  static GHashTable *seen = NULL;     // path -> size at the last look, or -1 once dealt with
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot import");
    return NULL;
  }
  if(folder && *folder && g_path_is_absolute(folder) && mcp_reach_path(folder) == MCP_REACH_OFFLINE)
  {
    char *why = mcp_reach_message(MCP_REACH_OFFLINE, folder);
    _seterr(err, "%s", why);
    g_free(why);
    return NULL;
  }
  if(!folder || !*folder || !g_path_is_absolute(folder) || !_folder_there(folder))
  {
    _seterr(err, "watch_folder: 'folder' must be the full path of a folder that can be read");
    return NULL;
  }
  if(!seen) seen = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
  GPtrArray *files = g_ptr_array_new_with_free_func(g_free);
  _collect_folder(folder, FALSE, files);
  g_ptr_array_sort(files, (GCompareFunc)_cmp_strp);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "imported");
  json_builder_begin_array(b);
  int waiting = 0;
  const gint64 now = g_get_real_time() / G_USEC_PER_SEC;
  for(guint i = 0; i < files->len; i++)
  {
    const char *path = g_ptr_array_index(files, i);
    const gint64 *was = g_hash_table_lookup(seen, path);
    if(was && *was < 0) continue;
    GStatBuf st;
    if(g_stat(path, &st)) continue;
    gint64 size = st.st_size;
    // still being written: it grew since the last look, or was touched a moment ago
    if(size > 0 && now - (gint64)st.st_mtime >= 3 && (!was || *was == size))
    {
      if(!_already_in_library(path))
      {
        char *why = NULL;
        const dt_imgid_t id = _import_file(path, NULL, NULL, NULL, &why);
        g_free(why);
        if(dt_is_valid_imgid(id)) json_builder_add_int_value(b, id);
      }
      size = -1;
    }
    else
      waiting++;
    gint64 *keep = g_new(gint64, 1);
    *keep = size;
    g_hash_table_insert(seen, g_strdup(path), keep);
  }
  json_builder_end_array(b);
  json_builder_set_member_name(b, "waiting");
  json_builder_add_int_value(b, waiting);
  json_builder_end_object(b);
  g_ptr_array_free(files, TRUE);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// the small picture a camera puts in its file, upright and no longer than `size`: what there is to show before import
gboolean dt_bridge_source_thumbnail(const char *path, int size, uint8_t **out, size_t *out_len, char **err)
{
  uint8_t *rgba = NULL;
  int32_t w = 0, h = 0;
  dt_colorspaces_color_profile_type_t space;
  const mcp_reach_t state = mcp_reach_path(path);
  if(state != MCP_REACH_OK)
  {
    char *why = mcp_reach_message(state, path);
    _seterr(err, "%s", why);
    g_free(why);
    return FALSE;
  }
  if(dt_imageio_large_thumbnail(path, &rgba, &w, &h, &space))
  {
    // a JPEG without one is its own small picture
    gchar *data = NULL;
    gsize len = 0;
    dt_imageio_jpeg_t jpg;
    if(g_file_get_contents(path, &data, &len, NULL) && len > 3 && (uint8_t)data[0] == 0xff && (uint8_t)data[1] == 0xd8
       && !dt_imageio_jpeg_decompress_header(data, len, &jpg))
    {
      dt_imageio_jpeg_set_scale_for(&jpg, CLAMP(size, 32, 1024), CLAMP(size, 32, 1024));
      rgba = dt_alloc_align_uint8((size_t)4 * jpg.width * jpg.height);
      if(rgba && !dt_imageio_jpeg_decompress(&jpg, rgba))
        w = jpg.width, h = jpg.height;
      else
      {
        dt_free_align(rgba);
        rgba = NULL;
      }
    }
    g_free(data);
  }
  if(!rgba || w < 1 || h < 1)
  {
    dt_free_align(rgba);
    _seterr(err, "source_thumbnail: the file has no picture to show");
    return FALSE;
  }
  dt_image_t probe;
  dt_image_init(&probe);
  const gboolean turned = !dt_exif_read(&probe, path);
  const dt_image_orientation_t how = turned && probe.orientation > ORIENTATION_NONE ? probe.orientation : ORIENTATION_NONE;
  // RGBA to cairo's native order
  for(size_t i = 0; i < (size_t)w * h; i++)
  {
    const uint8_t r = rgba[4 * i];
    rgba[4 * i] = rgba[4 * i + 2];
    rgba[4 * i + 2] = r;
  }
  cairo_surface_t *full = cairo_image_surface_create_for_data(rgba, CAIRO_FORMAT_RGB24, w, h, 4 * w);
  const double scale = MIN(1.0, (double)CLAMP(size, 32, 1024) / MAX(w, h));
  const int sw = MAX((int)(w * scale), 1), sh = MAX((int)(h * scale), 1);
  const gboolean swap = how & ORIENTATION_SWAP_XY;
  cairo_surface_t *small = cairo_image_surface_create(CAIRO_FORMAT_RGB24, swap ? sh : sw, swap ? sw : sh);
  cairo_t *cr = cairo_create(small);
  // the orientation flags work on the stored picture: flip its axes, then swap them
  cairo_matrix_t m;
  cairo_matrix_init(&m, swap ? 0 : 1, swap ? 1 : 0, swap ? 1 : 0, swap ? 0 : 1, 0, 0);
  cairo_transform(cr, &m);
  cairo_translate(cr, how & ORIENTATION_FLIP_X ? sw : 0, how & ORIENTATION_FLIP_Y ? sh : 0);
  cairo_scale(cr, how & ORIENTATION_FLIP_X ? -scale : scale, how & ORIENTATION_FLIP_Y ? -scale : scale);
  cairo_set_source_surface(cr, full, 0, 0);
  cairo_paint(cr);
  cairo_destroy(cr);
  cairo_surface_destroy(full);
  dt_free_align(rgba);
  const gboolean ok = _encode_jpeg(small, 80, out, out_len);
  cairo_surface_destroy(small);
  if(!ok) _seterr(err, "source_thumbnail: JPEG encoding failed");
  return ok;
}

static int _cmp_double(const void *a, const void *b)
{
  const double x = *(const double *)a, y = *(const double *)b;
  return (x > y) - (x < y);
}

// how much fine detail the sharpest parts of a picture hold: the variance of its Laplacian per tile, and a high
// percentile of those, so a sharp subject counts even in front of a soft background. negative when it cannot be read
static double _sharpness_of(const char *path)
{
  uint8_t *rgba = NULL;
  int32_t w = 0, h = 0;
  dt_colorspaces_color_profile_type_t space;
  gchar *data = NULL;
  gsize len = 0;
  dt_imageio_jpeg_t jpg;
  // a JPEG is measured whole: the preview inside it is too small to tell sharp from soft
  if(g_file_get_contents(path, &data, &len, NULL) && len > 3 && (uint8_t)data[0] == 0xff && (uint8_t)data[1] == 0xd8
     && !dt_imageio_jpeg_decompress_header(data, len, &jpg))
  {
    rgba = dt_alloc_align_uint8((size_t)4 * jpg.width * jpg.height);
    if(rgba && !dt_imageio_jpeg_decompress(&jpg, rgba))
      w = jpg.width, h = jpg.height;
    else
    {
      dt_free_align(rgba);
      rgba = NULL;
    }
  }
  g_free(data);
  if(!rgba && dt_imageio_large_thumbnail(path, &rgba, &w, &h, &space)) return -1.0;
  if(!rgba || w < 32 || h < 32)
  {
    dt_free_align(rgba);
    return -1.0;
  }
  // every picture at the same size, so files of different resolutions compare
  cairo_surface_t *full = cairo_image_surface_create_for_data(rgba, CAIRO_FORMAT_RGB24, w, h, 4 * w);
  const double scale = MIN(1.0, 1024.0 / MAX(w, h));
  const int sw = MAX((int)(w * scale), 16), sh = MAX((int)(h * scale), 16);
  cairo_surface_t *small = cairo_image_surface_create(CAIRO_FORMAT_RGB24, sw, sh);
  cairo_t *cr = cairo_create(small);
  cairo_scale(cr, scale, scale);
  cairo_set_source_surface(cr, full, 0, 0);
  cairo_paint(cr);
  cairo_destroy(cr);
  cairo_surface_destroy(full);
  dt_free_align(rgba);
  cairo_surface_flush(small);
  const uint8_t *px = cairo_image_surface_get_data(small);
  const int stride = cairo_image_surface_get_stride(small);
  // the middle byte is green, which carries most of the brightness
#define G_AT(x, y) ((int)px[(size_t)(y) * stride + (x) * 4 + 1])
  enum { GRID = 8 };
  double tiles[GRID * GRID];
  int n = 0;
  for(int ty = 0; ty < GRID; ty++)
    for(int tx = 0; tx < GRID; tx++)
    {
      const int x0 = MAX(sw * tx / GRID, 1), x1 = MIN(sw * (tx + 1) / GRID, sw - 1);
      const int y0 = MAX(sh * ty / GRID, 1), y1 = MIN(sh * (ty + 1) / GRID, sh - 1);
      double sum = 0, squares = 0;
      size_t count = 0;
      for(int y = y0; y < y1; y++)
        for(int x = x0; x < x1; x++)
        {
          const int l = 4 * G_AT(x, y) - G_AT(x - 1, y) - G_AT(x + 1, y) - G_AT(x, y - 1) - G_AT(x, y + 1);
          sum += l;
          squares += (double)l * l;
          count++;
        }
      if(count) tiles[n++] = squares / count - (sum / count) * (sum / count);
    }
#undef G_AT
  cairo_surface_destroy(small);
  if(!n) return -1.0;
  qsort(tiles, n, sizeof(double), _cmp_double);
  return tiles[(n - 1) * 9 / 10];
}

char *dt_bridge_sharpness_json(void *imgids_jsonarray, char **err)
{
  static GHashTable *known = NULL;      // imgid -> score: a file's picture does not change while the engine runs
  if(!known) known = g_hash_table_new_full(g_direct_hash, g_direct_equal, NULL, g_free);
  JsonArray *ids = (JsonArray *)imgids_jsonarray;
  if(!ids || !json_array_get_length(ids))
  {
    _seterr(err, "score_sharpness: need 'imgids'");
    return NULL;
  }
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  for(guint i = 0; i < json_array_get_length(ids); i++)
  {
    const dt_imgid_t id = json_array_get_int_element(ids, i);
    double *score = g_hash_table_lookup(known, GINT_TO_POINTER(id));
    if(!score)
    {
      char path[PATH_MAX] = { 0 };
      gboolean from_cache = FALSE;
      dt_image_full_path(id, path, sizeof(path), &from_cache);
      const double found = *path ? _sharpness_of(path) : -1.0;
      score = g_malloc(sizeof(double));
      *score = found;
      // a file that could not be read may be back later, so only a measurement is kept
      if(found >= 0) g_hash_table_insert(known, GINT_TO_POINTER(id), score);
    }
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "imgid");
    json_builder_add_int_value(b, id);
    json_builder_set_member_name(b, "sharpness");
    json_builder_add_double_value(b, *score);
    json_builder_end_object(b);
    if(*score < 0) g_free(score);
  }
  json_builder_end_array(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// the names in a folder, read once however many photos ask
static GHashTable *_names_in(GHashTable *listings, const char *dir)
{
  GHashTable *names = g_hash_table_lookup(listings, dir);
  if(names) return names;
  names = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
  GDir *d = g_dir_open(dir, 0, NULL);
  const char *name;
  while(d && (name = g_dir_read_name(d))) g_hash_table_add(names, g_strdup(name));
  if(d) g_dir_close(d);
  g_hash_table_insert(listings, g_strdup(dir), names);
  return names;
}

// what belongs beside `src` goes beside its copy `to`, under the copy's name: its sidecars (photo.ext.xmp, Adobe's
// photo.xmp, photo_01.ext.xmp of a virtual copy) and the masks of its folder. TRUE when all of them arrived; `taken`
// gets the sidecars' paths, for a move to remove
static gboolean _ingest_sidecars(const char *src, const char *to, GHashTable *listings, GPtrArray *taken)
{
  gchar *dir = g_path_get_dirname(src), *todir = g_path_get_dirname(to);
  gchar *base = g_path_get_basename(src), *tobase = g_path_get_basename(to);
  const char *dot = strrchr(base, '.'), *todot = strrchr(tobase, '.');
  gchar *stem = dot ? g_strndup(base, dot - base) : g_strdup(base);
  gchar *tostem = todot ? g_strndup(tobase, todot - tobase) : g_strdup(tobase);
  GHashTable *names = _names_in(listings, dir);
  gboolean ok = TRUE;
  for(int n = -1; n < 100; n++)
  {
    gchar *name = n < 0 ? g_strconcat(stem, ".xmp", NULL)
                : n == 0 ? g_strconcat(base, ".xmp", NULL)
                : g_strdup_printf("%s_%02d%s.xmp", stem, n, dot ? dot : "");
    if(g_hash_table_contains(names, name))
    {
      gchar *toname = n < 0 ? g_strconcat(tostem, ".xmp", NULL)
                    : n == 0 ? g_strconcat(tobase, ".xmp", NULL)
                    : g_strdup_printf("%s_%02d%s.xmp", tostem, n, todot ? todot : "");
      gchar *from = g_build_filename(dir, name, NULL), *there = g_build_filename(todir, toname, NULL);
      if(_copy_if_absent(from, there))
        g_ptr_array_add(taken, g_strdup(from));
      else
        ok = FALSE;
      g_free(from);
      g_free(there);
      g_free(toname);
    }
    g_free(name);
  }
  if(g_hash_table_contains(names, DT_MATTE_DIR))
  {
    gchar *mattes = g_build_filename(dir, DT_MATTE_DIR, NULL);
    GHashTableIter it;
    gpointer key;
    g_hash_table_iter_init(&it, _names_in(listings, mattes));
    while(g_hash_table_iter_next(&it, &key, NULL))
    {
      gchar *from = g_build_filename(mattes, key, NULL), *there = g_build_filename(todir, DT_MATTE_DIR, key, NULL);
      _copy_if_absent(from, there);
      g_free(from);
      g_free(there);
    }
    g_free(mattes);
  }
  g_free(dir); g_free(todir); g_free(base); g_free(tobase); g_free(stem); g_free(tostem);
  return ok;
}

// for a move: remove an original, and its sidecars already copied, once the copy is certain
static gboolean _remove_original(const char *src, const char *to, const GPtrArray *sidecars)
{
  if(!_same_bytes(src, to)) return FALSE;
  if(g_unlink(src)) return FALSE;
  for(guint i = 0; i < sidecars->len; i++) g_unlink(g_ptr_array_index(sidecars, i));
  return TRUE;
}

char *dt_bridge_ingest_images_json(const char *folder, void *paths_jsonarray, gboolean recursive,
                                   const char *destination, const char *pattern, const char *backup,
                                   const char *style, void *keywords_jsonarray, gboolean move, char **err)
{
  if(_read_only) { _seterr(err, "server is --read-only: cannot ingest"); return NULL; }
  JsonArray *paths = (JsonArray *)paths_jsonarray;
  if(!(folder && *folder) && !(paths && json_array_get_length(paths)))
  { _seterr(err, "ingest_images: need 'folder' or 'paths'"); return NULL; }
  if(!destination || !*destination) { _seterr(err, "ingest_images: need 'destination'"); return NULL; }
  if(!pattern || !*pattern) pattern = "{name}.{ext}";
  if(g_strstr_len(pattern, -1, "..") || g_path_is_absolute(pattern))
  { _seterr(err, "ingest_images: the rename pattern must stay inside the destination"); return NULL; }

  GPtrArray *files = g_ptr_array_new_with_free_func(g_free);
  if(paths)
    for(guint i = 0; i < json_array_get_length(paths); i++)
    {
      const char *p = json_array_get_string_element(paths, i);
      if(p) g_ptr_array_add(files, g_strdup(p));
    }
  if(folder && *folder)
  {
    if(!_folder_there(folder))
    { _seterr(err, "ingest_images: '%s' is not a directory", folder); g_ptr_array_free(files, TRUE); return NULL; }
    _collect_folder(folder, recursive, files);
  }
  // card order is capture order: sort so {seq} follows the files, not the directory listing
  g_ptr_array_sort(files, (GCompareFunc)_cmp_strp);
  // the card's videos come along when the whole folder is taken; they are copied, not imported
  const guint n_photos = files->len;
  if(folder && *folder) _collect_videos(folder, recursive, files);

  JsonArray *copies = json_array_new();
  int n_copied = 0, n_have = 0, n_backup = 0, n_known = 0, n_moved = 0, n_videos = 0;
  // originals a move may remove: only those this run made the copy of, which cannot then be the same file
  GPtrArray *from = g_ptr_array_new_with_free_func(g_free), *made = g_ptr_array_new_with_free_func(g_free);
  GPtrArray *beside = g_ptr_array_new_with_free_func((GDestroyNotify)g_ptr_array_unref);     // each one's sidecars
  GHashTable *listings = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, (GDestroyNotify)g_hash_table_destroy);
  for(guint i = 0; i < files->len; i++)
  {
    const char *src = g_ptr_array_index(files, i);
    gchar *wanted = _ingest_name(pattern, src, (int)i + 1);
    gchar *name = _ingest_free_name(src, destination, wanted);
    g_free(wanted);
    gchar *target = g_build_filename(destination, name, NULL);
    // a file already at the destination is the same card being read again: that is counted below
    const gboolean video = i >= n_photos;
    const gboolean known = !video && !g_file_test(target, G_FILE_TEST_EXISTS) && _already_in_library(src);
    g_free(target);
    if(known)
    {
      n_known++;
      g_free(name);
      continue;
    }
    gboolean copied = FALSE;
    gchar *to = _ingest_copy(src, destination, name, &copied, err);
    if(!to) { g_free(name); json_array_unref(copies); g_ptr_array_free(files, TRUE); g_ptr_array_free(from, TRUE); g_ptr_array_free(made, TRUE); return NULL; }
    if(copied) n_copied++; else n_have++;
    if(backup && *backup)
    {
      gboolean bc = FALSE;
      // the second copy may hold other files than the first, so it finds its own free name
      gchar *bname = _ingest_free_name(src, backup, name);
      gchar *bt = _ingest_copy(src, backup, bname, &bc, err);
      g_free(bname);
      if(!bt) { g_free(to); g_free(name); json_array_unref(copies); g_ptr_array_free(files, TRUE); g_ptr_array_free(from, TRUE); g_ptr_array_free(made, TRUE); return NULL; }
      if(bc) n_backup++;
      if(!video)
      {
        GPtrArray *unused = g_ptr_array_new_with_free_func(g_free);
        _ingest_sidecars(src, bt, listings, unused);
        g_ptr_array_unref(unused);
      }
      g_free(bt);
    }
    GPtrArray *taken = g_ptr_array_new_with_free_func(g_free);
    const gboolean whole = video || _ingest_sidecars(src, to, listings, taken);
    // an original whose sidecar did not arrive stays
    if(move && copied && whole)
    {
      g_ptr_array_add(from, g_strdup(src));
      g_ptr_array_add(made, g_strdup(to));
      g_ptr_array_add(beside, g_ptr_array_ref(taken));
    }
    if(video)
    {
      _remember_videos(to);
      n_videos++;
    }
    else
      json_array_add_string_element(copies, to);
    g_ptr_array_unref(taken);
    g_free(to);
    g_free(name);
  }
  g_ptr_array_free(files, TRUE);

  // everything known already, or only videos: there is nothing to import, which is not a failure
  char *imported = json_array_get_length(copies) || (!n_known && !n_videos)
    ? dt_bridge_import_images_json(copies, NULL, FALSE, err)
    : g_strdup("{\"imported\":0,\"images\":[]}");
  json_array_unref(copies);
  if(imported)
  {
    // the copies that did not import keep their originals
    GHashTable *bad = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
    JsonParser *told = json_parser_new();
    if(json_parser_load_from_data(told, imported, -1, NULL))
    {
      JsonObject *o = json_node_get_object(json_parser_get_root(told));
      JsonArray *imgs = json_object_has_member(o, "images") ? json_object_get_array_member(o, "images") : NULL;
      for(guint i = 0; imgs && i < json_array_get_length(imgs); i++)
      {
        JsonObject *e = json_array_get_object_element(imgs, i);
        if(g_strcmp0(json_object_get_string_member(e, "status"), "failed")) continue;
        const char *member = json_object_has_member(e, "requested") ? "requested" : "path";
        g_hash_table_add(bad, g_strdup(json_object_get_string_member(e, member)));
      }
    }
    g_object_unref(told);
    for(guint i = 0; i < from->len; i++)
      if(!g_hash_table_contains(bad, g_ptr_array_index(made, i))
         && _remove_original(g_ptr_array_index(from, i), g_ptr_array_index(made, i), g_ptr_array_index(beside, i)))
        n_moved++;
    g_hash_table_destroy(bad);
  }
  g_ptr_array_free(from, TRUE);
  g_ptr_array_free(made, TRUE);
  g_ptr_array_free(beside, TRUE);
  g_hash_table_destroy(listings);
  if(!imported) return NULL;

  JsonParser *parser = json_parser_new();
  JsonObject *res = NULL;
  JsonArray *ids = json_array_new();
  if(json_parser_load_from_data(parser, imported, -1, NULL))
  {
    res = json_node_get_object(json_parser_get_root(parser));
    JsonArray *imgs = res ? json_object_get_array_member(res, "images") : NULL;
    for(guint i = 0; imgs && i < json_array_get_length(imgs); i++)
    {
      JsonObject *o = json_array_get_object_element(imgs, i);
      if(o && json_object_has_member(o, "imgid") && !g_strcmp0(json_object_get_string_member(o, "status"), "imported"))
        json_array_add_int_element(ids, json_object_get_int_member(o, "imgid"));
    }
  }

  // develop preset and keywords go on the newly imported photos only
  gboolean styled = FALSE;
  int n_tagged = 0;
  if(style && *style && json_array_get_length(ids))
  {
    if(!dt_bridge_apply_style(style, 0, FALSE, ids, err))
    { json_array_unref(ids); g_object_unref(parser); g_free(imported); return NULL; }
    styled = TRUE;
  }
  JsonArray *kw = (JsonArray *)keywords_jsonarray;
  for(guint k = 0; kw && k < json_array_get_length(kw); k++)
  {
    const char *word = json_array_get_string_element(kw, k);
    guint tagid = 0;
    if(!word || !*word || !dt_tag_new(word, &tagid)) continue;
    for(guint i = 0; i < json_array_get_length(ids); i++)
      if(dt_tag_attach(tagid, (dt_imgid_t)json_array_get_int_element(ids, i), FALSE, FALSE)) n_tagged++;
  }

  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "copied"); json_builder_add_int_value(b, n_copied);
  json_builder_set_member_name(b, "videos"); json_builder_add_int_value(b, n_videos);
  json_builder_set_member_name(b, "already_in_destination"); json_builder_add_int_value(b, n_have);
  json_builder_set_member_name(b, "backed_up"); json_builder_add_int_value(b, n_backup);
  json_builder_set_member_name(b, "already_in_library"); json_builder_add_int_value(b, n_known);
  if(move)
  {
    json_builder_set_member_name(b, "moved"); json_builder_add_int_value(b, n_moved);
  }
  json_builder_set_member_name(b, "style_applied"); json_builder_add_boolean_value(b, styled);
  json_builder_set_member_name(b, "tags_attached"); json_builder_add_int_value(b, n_tagged);
  json_builder_set_member_name(b, "import");
  json_builder_add_value(b, json_node_copy(json_parser_get_root(parser)));
  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  json_array_unref(ids);
  g_object_unref(parser);
  g_free(imported);
  return out;
}

char *dt_bridge_list_tags_json(void)
{
  sqlite3 *db = dt_database_get(darktable.db);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  sqlite3_stmt *st = NULL;
  const char *q = "SELECT t.name, COUNT(ti.imgid) FROM data.tags t"
                  " LEFT JOIN main.tagged_images ti ON ti.tagid = t.id"
                  // the flag is stored as a tag, but the apps show it as the flag, not as a keyword
                  " WHERE t.name NOT LIKE 'darktable|%' AND t.name != 'Lighthouse|Flagged' GROUP BY t.id ORDER BY t.name";
  if(db && sqlite3_prepare_v2(db, q, -1, &st, NULL) == SQLITE_OK)
  {
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      json_builder_begin_object(b);
      json_builder_set_member_name(b, "name");
      json_builder_add_string_value(b, (const char *)sqlite3_column_text(st, 0));
      json_builder_set_member_name(b, "count");
      json_builder_add_int_value(b, sqlite3_column_int(st, 1));
      json_builder_end_object(b);
    }
  }
  if(st) sqlite3_finalize(st);
  json_builder_end_array(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// attach (or detach) tags; a name with '|' is a hierarchy, and the parents need no tags of their own
char *dt_bridge_tag_images_json(void *imgids_jsonarray, void *tags_jsonarray, gboolean remove, char **err)
{
  if(_read_only) { _seterr(err, "server is --read-only: cannot tag images"); return NULL; }
  JsonArray *tags = (JsonArray *)tags_jsonarray;
  if(!tags || !json_array_get_length(tags)) { _seterr(err, "tag_images: need 'tags'"); return NULL; }
  GList *ids = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!ids) return NULL;
  int changed = 0;
  dt_database_start_transaction(darktable.db);
  for(guint k = 0; k < json_array_get_length(tags); k++)
  {
    const char *name = json_array_get_string_element(tags, k);
    if(!name || !*name) continue;
    guint tagid = 0;
    if(remove)
    {
      if(!dt_tag_exists(name, &tagid)) continue;
      for(GList *l = ids; l; l = g_list_next(l))
      {
        const dt_imgid_t id = GPOINTER_TO_INT(l->data);
        if(dt_is_tag_attached(tagid, id)) { dt_tag_detach(tagid, id, FALSE, FALSE); changed++; }
      }
    }
    else
    {
      if(!dt_tag_new(name, &tagid)) continue;
      for(GList *l = ids; l; l = g_list_next(l))
      {
        const dt_imgid_t id = GPOINTER_TO_INT(l->data);
        if(!dt_is_tag_attached(tagid, id) && dt_tag_attach(tagid, id, FALSE, FALSE)) changed++;
      }
    }
  }
  dt_database_release_transaction(darktable.db);
  g_list_free(ids);
  return g_strdup_printf("{\"changed\":%d}", changed);
}

char *dt_bridge_change_tag_json(const char *name, const char *to, char **err)
{
  if(_read_only) { _seterr(err, "server is --read-only: cannot change keywords"); return NULL; }
  if(!name || !*name || g_str_has_prefix(name, "darktable|") || g_str_has_prefix(name, "Lighthouse|")
     || (to && (g_str_has_prefix(to, "darktable|") || g_str_has_prefix(to, "Lighthouse|"))))
  {
    _seterr(err, "change_tag: 'name' must be a keyword or collection of yours");
    return NULL;
  }
  // the tag and everything below it in its hierarchy
  GList *ids = NULL, *names = NULL, *images = NULL;
  sqlite3_stmt *stmt;
  DT_DEBUG_SQLITE3_PREPARE_V2(dt_database_get(darktable.db),
                              "SELECT id, name FROM data.tags WHERE name = ?1 OR substr(name, 1, length(?1) + 1) = ?1 || '|'",
                              -1, &stmt, NULL);
  DT_DEBUG_SQLITE3_BIND_TEXT(stmt, 1, name, -1, SQLITE_TRANSIENT);
  while(sqlite3_step(stmt) == SQLITE_ROW)
  {
    ids = g_list_append(ids, GINT_TO_POINTER(sqlite3_column_int(stmt, 0)));
    names = g_list_append(names, g_strdup((const char *)sqlite3_column_text(stmt, 1)));
  }
  sqlite3_finalize(stmt);
  if(!ids) { _seterr(err, "change_tag: there is no such keyword"); return NULL; }

  int n = 0;
  for(GList *t = ids, *u = names; t; t = g_list_next(t), u = g_list_next(u))
  {
    const guint tagid = GPOINTER_TO_INT(t->data);
    GList *tagged = NULL;
    DT_DEBUG_SQLITE3_PREPARE_V2(dt_database_get(darktable.db),
                                "SELECT imgid FROM main.tagged_images WHERE tagid = ?1", -1, &stmt, NULL);
    DT_DEBUG_SQLITE3_BIND_INT(stmt, 1, tagid);
    while(sqlite3_step(stmt) == SQLITE_ROW) tagged = g_list_prepend(tagged, GINT_TO_POINTER(sqlite3_column_int(stmt, 0)));
    sqlite3_finalize(stmt);

    if(to && *to)
    {
      gchar *renamed = g_strconcat(to, (const char *)u->data + strlen(name), NULL);
      guint other = 0;
      if(!dt_tag_exists(renamed, &other))
        dt_tag_rename(tagid, renamed);
      else if(other != tagid)
      {
        // the new name is taken: the two become one
        for(GList *l = tagged; l; l = g_list_next(l))
          if(!dt_is_tag_attached(other, GPOINTER_TO_INT(l->data)))
            dt_tag_attach(other, GPOINTER_TO_INT(l->data), FALSE, FALSE);
        dt_tag_remove(tagid, TRUE);
      }
      g_free(renamed);
    }
    else
      dt_tag_remove(tagid, TRUE);
    images = g_list_concat(images, tagged);
    n++;
  }
  // the sidecars carry keywords; write each photo's once
  GHashTable *done = g_hash_table_new(NULL, NULL);
  for(const GList *l = images; l; l = g_list_next(l))
    if(g_hash_table_add(done, l->data)) dt_image_write_sidecar_file(GPOINTER_TO_INT(l->data));
  g_hash_table_destroy(done);
  g_list_free(images);
  g_list_free(ids);
  g_list_free_full(names, g_free);
  return g_strdup_printf("{\"changed\":%d}", n);
}

// the descriptive fields a photographer types, and the names the tools give them
static const struct { const char *name, *key; } _info_fields[] = {
  { "title", "Xmp.dc.title" }, { "caption", "Xmp.dc.description" },
  { "creator", "Xmp.dc.creator" }, { "copyright", "Xmp.dc.rights" },
};

// keywords are the tags a person made: not darktable's own, the pick flag or collections
static GList *_keywords_of(const dt_imgid_t id)
{
  GList *out = NULL;
  sqlite3_stmt *stmt;
  DT_DEBUG_SQLITE3_PREPARE_V2(dt_database_get(darktable.db),
                              "SELECT t.name FROM data.tags AS t, main.tagged_images AS i"
                              " WHERE i.tagid = t.id AND i.imgid = ?1"
                              " AND t.name NOT LIKE 'darktable|%' AND t.name NOT LIKE 'Lighthouse|%'"
                              " AND t.name NOT LIKE 'Collections|%' ORDER BY t.name",
                              -1, &stmt, NULL);
  DT_DEBUG_SQLITE3_BIND_INT(stmt, 1, id);
  while(sqlite3_step(stmt) == SQLITE_ROW)
    out = g_list_prepend(out, g_strdup((const char *)sqlite3_column_text(stmt, 0)));
  sqlite3_finalize(stmt);
  return g_list_reverse(out);
}

static gchar *_field_of(const dt_imgid_t id, const char *key)
{
  GList *values = dt_metadata_get_lock(id, key, NULL);
  gchar *out = g_strdup(values && values->data ? (const char *)values->data : "");
  g_list_free_full(values, g_free);
  return out;
}

char *dt_bridge_get_info_json(void *imgids_jsonarray, char **err)
{
  GList *ids = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!ids) return NULL;
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  // what all the photos share; a field that differs between them is listed as mixed
  GPtrArray *mixed = g_ptr_array_new();
  for(size_t f = 0; f < G_N_ELEMENTS(_info_fields); f++)
  {
    gchar *first = _field_of(GPOINTER_TO_INT(ids->data), _info_fields[f].key);
    gboolean same = TRUE;
    for(const GList *l = g_list_next(ids); l && same; l = g_list_next(l))
    {
      gchar *other = _field_of(GPOINTER_TO_INT(l->data), _info_fields[f].key);
      same = !strcmp(first, other);
      g_free(other);
    }
    json_builder_set_member_name(b, _info_fields[f].name);
    json_builder_add_string_value(b, same ? first : "");
    if(!same) g_ptr_array_add(mixed, (gpointer)_info_fields[f].name);
    g_free(first);
  }
  GList *common = _keywords_of(GPOINTER_TO_INT(ids->data));
  for(const GList *l = g_list_next(ids); l && common; l = g_list_next(l))
  {
    GList *theirs = _keywords_of(GPOINTER_TO_INT(l->data));
    for(GList *k = common; k;)
    {
      GList *next = g_list_next(k);
      if(!g_list_find_custom(theirs, k->data, (GCompareFunc)strcmp))
      {
        g_free(k->data);
        common = g_list_delete_link(common, k);
      }
      k = next;
    }
    g_list_free_full(theirs, g_free);
  }
  json_builder_set_member_name(b, "keywords");
  json_builder_begin_array(b);
  for(const GList *k = common; k; k = g_list_next(k)) json_builder_add_string_value(b, k->data);
  json_builder_end_array(b);
  json_builder_set_member_name(b, "mixed");
  json_builder_begin_array(b);
  for(guint i = 0; i < mixed->len; i++) json_builder_add_string_value(b, g_ptr_array_index(mixed, i));
  json_builder_end_array(b);
  json_builder_end_object(b);
  g_list_free_full(common, g_free);
  g_ptr_array_free(mixed, TRUE);
  g_list_free(ids);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

char *dt_bridge_set_info_json(void *imgids_jsonarray, void *args_jsonobject, char **err)
{
  if(_read_only) { _seterr(err, "server is --read-only: cannot set information"); return NULL; }
  JsonObject *args = (JsonObject *)args_jsonobject;
  GList *ids = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!ids) return NULL;
  dt_database_start_transaction(darktable.db);
  for(const GList *l = ids; l; l = g_list_next(l))
    for(size_t f = 0; f < G_N_ELEMENTS(_info_fields); f++)
      if(json_object_has_member(args, _info_fields[f].name))
      {
        const char *value = json_object_get_string_member(args, _info_fields[f].name);
        dt_metadata_set(GPOINTER_TO_INT(l->data), _info_fields[f].key, value ? value : "", FALSE);
      }
  dt_database_release_transaction(darktable.db);
  for(const GList *l = ids; l; l = g_list_next(l))
    dt_image_write_sidecar_file(GPOINTER_TO_INT(l->data));
  const guint n = g_list_length(ids);
  g_list_free(ids);
  return g_strdup_printf("{\"changed\":%u}", n);
}

// which photos the library lists but the disk no longer has, and whether the database itself is sound
char *dt_bridge_check_library_json(gboolean deep)
{
  sqlite3 *db = dt_database_get(darktable.db);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);

  int total = 0;
  json_builder_set_member_name(b, "missing");
  json_builder_begin_array(b);
  sqlite3_stmt *st = NULL;
  const char *q = "SELECT i.id, f.id, f.folder, i.filename FROM main.images i"
                  " JOIN main.film_rolls f ON f.id = i.film_id ORDER BY f.folder, i.filename";
  if(db && sqlite3_prepare_v2(db, q, -1, &st, NULL) == SQLITE_OK)
  {
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      total++;
      const char *folder = (const char *)sqlite3_column_text(st, 2);
      const char *name = (const char *)sqlite3_column_text(st, 3);
      gchar *path = g_build_filename(folder ? folder : "", name ? name : "", NULL);
      const mcp_reach_t state = mcp_reach_path(path);
      if(state != MCP_REACH_OK)
      {
        json_builder_begin_object(b);
        // its share or drive is away, which is not the same as a file that is gone
        if(state == MCP_REACH_OFFLINE)
        {
          json_builder_set_member_name(b, "offline");
          json_builder_add_boolean_value(b, TRUE);
        }
        json_builder_set_member_name(b, "imgid");
        json_builder_add_int_value(b, sqlite3_column_int(st, 0));
        json_builder_set_member_name(b, "film_roll");
        json_builder_add_int_value(b, sqlite3_column_int(st, 1));
        json_builder_set_member_name(b, "path");
        json_builder_add_string_value(b, path);
        json_builder_end_object(b);
      }
      g_free(path);
    }
    sqlite3_finalize(st);
  }
  json_builder_end_array(b);
  json_builder_set_member_name(b, "images");
  json_builder_add_int_value(b, total);

  gchar *verdict = g_strdup("unknown");
  if(db && sqlite3_prepare_v2(db, deep ? "PRAGMA main.integrity_check" : "PRAGMA main.quick_check", -1, &st, NULL) == SQLITE_OK)
  {
    if(sqlite3_step(st) == SQLITE_ROW)
    {
      g_free(verdict);
      verdict = g_strdup((const char *)sqlite3_column_text(st, 0));
    }
    sqlite3_finalize(st);
  }
  json_builder_set_member_name(b, "database");
  json_builder_add_string_value(b, verdict);
  g_free(verdict);

  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// point a film roll at the folder its photos moved to; refuses unless that folder
// holds at least one of the roll's files, so a typo cannot orphan the whole roll

// -- what Lighthouse keeps in the project's library besides darktable's own tables ------------------------------------
// created when first needed, so a library made by an older version is only added to, never changed
void dt_bridge_lh_tables(void)
{
  sqlite3 *db = dt_database_get(darktable.db);
  if(!db) return;
  sqlite3_exec(db,
    "CREATE TABLE IF NOT EXISTS main.lighthouse_roll_info ("
    "  film_id INTEGER PRIMARY KEY, name TEXT, internal INTEGER NOT NULL DEFAULT 0);"
    "CREATE TABLE IF NOT EXISTS main.lighthouse_merges ("
    "  result_id INTEGER PRIMARY KEY, mode TEXT NOT NULL, settings TEXT NOT NULL DEFAULT '{}',"
    "  hide_sources INTEGER NOT NULL DEFAULT 0, rev INTEGER NOT NULL DEFAULT 0);"
    "CREATE TABLE IF NOT EXISTS main.lighthouse_stacks (imgid INTEGER PRIMARY KEY, top INTEGER NOT NULL);"
    "CREATE TABLE IF NOT EXISTS main.lighthouse_merge_sources ("
    "  result_id INTEGER NOT NULL, pos INTEGER NOT NULL, source_id INTEGER NOT NULL,"
    "  PRIMARY KEY (result_id, pos));"
    "CREATE TABLE IF NOT EXISTS main.lighthouse_pending_edits ("
    "  seq INTEGER PRIMARY KEY AUTOINCREMENT, imgid INTEGER NOT NULL, stack TEXT NOT NULL);"
    // a removed folder's id is given to the next one imported, which must not take over its name or its being part of
    // the project; a trigger covers every way a folder goes, the classic editor's included
    "CREATE TRIGGER IF NOT EXISTS main.lighthouse_roll_gone AFTER DELETE ON film_rolls"
    "  BEGIN DELETE FROM lighthouse_roll_info WHERE film_id = old.id; END;"
    "DELETE FROM main.lighthouse_roll_info WHERE film_id NOT IN (SELECT id FROM main.film_rolls);",
    NULL, NULL, NULL);
}

static void _stack_sql(sqlite3 *db, const char *sql, const int a, const int b);

// an edit of a photo whose original cannot be read is kept in the library and applied when it can be, so that the
// last slider moved as a share dropped is not lost
gboolean dt_bridge_commit_later(const int imgid, const char *stack, char **err)
{
  dt_bridge_lh_tables();
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_stmt *st = NULL;
  gboolean ok = FALSE;
  if(!_read_only && db && imgid > 0 && stack
     && sqlite3_prepare_v2(db, "INSERT INTO main.lighthouse_pending_edits (imgid, stack) VALUES (?1, ?2)", -1, &st, NULL)
          == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    sqlite3_bind_text(st, 2, stack, -1, SQLITE_TRANSIENT);
    ok = sqlite3_step(st) == SQLITE_DONE;
    sqlite3_finalize(st);
  }
  if(!ok) _seterr(err, "commit_edit: the edit could not be kept for later");
  return ok;
}

// apply, in the order they were made, the kept edits of photos that can be read again
void dt_bridge_apply_pending(void)
{
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_stmt *st = NULL;
  // fails quietly, and costs nothing, in a library that never had one
  if(_read_only || !db
     || sqlite3_prepare_v2(db, "SELECT seq, imgid, stack FROM main.lighthouse_pending_edits ORDER BY seq", -1, &st, NULL)
          != SQLITE_OK)
    return;
  GArray *seqs = g_array_new(FALSE, FALSE, sizeof(int));
  GArray *ids = g_array_new(FALSE, FALSE, sizeof(int));
  GPtrArray *stacks = g_ptr_array_new_with_free_func(g_free);
  while(sqlite3_step(st) == SQLITE_ROW)
  {
    const int seq = sqlite3_column_int(st, 0), imgid = sqlite3_column_int(st, 1);
    g_array_append_val(seqs, seq);
    g_array_append_val(ids, imgid);
    g_ptr_array_add(stacks, g_strdup((const char *)sqlite3_column_text(st, 2)));
  }
  sqlite3_finalize(st);
  for(guint i = 0; i < seqs->len; i++)
  {
    const int imgid = g_array_index(ids, int, i);
    if(!dt_bridge_original_readable(imgid, NULL)) continue;
    JsonParser *parser = json_parser_new();
    char *err = NULL;
    if(json_parser_load_from_data(parser, g_ptr_array_index(stacks, i), -1, NULL)
       && JSON_NODE_HOLDS_ARRAY(json_parser_get_root(parser))
       && !dt_bridge_commit_edit(imgid, json_node_get_array(json_parser_get_root(parser)), &err))
      fprintf(stderr, "lighthouse-engine: a kept edit of photo %d was not applied: %s\n", imgid, err ? err : "?");
    g_free(err);
    g_object_unref(parser);
    // tried once: an edit that cannot be applied is not tried forever
    _stack_sql(db, "DELETE FROM main.lighthouse_pending_edits WHERE seq = ?1", g_array_index(seqs, int, i), 0);
  }
  g_ptr_array_unref(stacks);
  g_array_unref(ids);
  g_array_unref(seqs);
}

// run a statement that takes one or two image ids
static void _stack_sql(sqlite3 *db, const char *sql, const int a, const int b)
{
  sqlite3_stmt *st = NULL;
  if(sqlite3_prepare_v2(db, sql, -1, &st, NULL) != SQLITE_OK) return;
  sqlite3_bind_int(st, 1, a);
  if(sqlite3_bind_parameter_count(st) > 1) sqlite3_bind_int(st, 2, b);
  sqlite3_step(st);
  sqlite3_finalize(st);
}

// put `id` under `top`; a stack `id` was on top of comes along
static void _stack_put(sqlite3 *db, const int id, const int top)
{
  _stack_sql(db, "UPDATE main.lighthouse_stacks SET top = ?2 WHERE top = ?1", id, top);
  _stack_sql(db, "INSERT OR REPLACE INTO main.lighthouse_stacks (imgid, top) VALUES (?1, ?2)", id, top);
}

char *dt_bridge_stack_images_json(void *ids_jsonarray, const gboolean remove, const double burst_seconds, char **err)
{
  JsonArray *ids = ids_jsonarray;
  const int n = ids ? json_array_get_length(ids) : 0;
  sqlite3 *db = dt_database_get(darktable.db);
  if(n < 1 || !db) { _seterr(err, "stack_images: imgids is required"); return NULL; }
  dt_bridge_lh_tables();
  int made = 0;
  if(remove)
  {
    // taking any photo out takes its whole stack apart
    for(int i = 0; i < n; i++)
    {
      const int id = json_array_get_int_element(ids, i);
      _stack_sql(db, "DELETE FROM main.lighthouse_stacks WHERE top IN"
                     " (SELECT top FROM main.lighthouse_stacks WHERE imgid = ?1)", id, 0);
    }
  }
  else if(burst_seconds > 0)
  {
    // shots among the given ones, in the order taken, each within the gap of the one before it
    GString *q = g_string_new("SELECT id, datetime_taken FROM main.images WHERE datetime_taken > 0"
                              " AND id NOT IN (SELECT imgid FROM main.lighthouse_stacks) AND id IN (0");
    for(int i = 0; i < n; i++) g_string_append_printf(q, ",%d", (int)json_array_get_int_element(ids, i));
    g_string_append(q, ") ORDER BY datetime_taken, id");
    sqlite3_stmt *st = NULL;
    if(sqlite3_prepare_v2(db, q->str, -1, &st, NULL) == SQLITE_OK)
    {
      int top = 0, members = 0;
      gint64 last = 0;
      while(sqlite3_step(st) == SQLITE_ROW)
      {
        const int id = sqlite3_column_int(st, 0);
        const gint64 taken = sqlite3_column_int64(st, 1);
        if(top && taken - last <= (gint64)(burst_seconds * G_TIME_SPAN_SECOND))
        {
          if(members == 1) { _stack_put(db, top, top); made++; }
          _stack_put(db, id, top);
          members++;
        }
        else
        {
          top = id;
          members = 1;
        }
        last = taken;
      }
      sqlite3_finalize(st);
    }
    g_string_free(q, TRUE);
  }
  else
  {
    if(n < 2) { _seterr(err, "stack_images: give at least two photos"); return NULL; }
    const int top = json_array_get_int_element(ids, 0);
    _stack_sql(db, "DELETE FROM main.lighthouse_stacks WHERE imgid = ?1", top, 0);
    for(int i = 0; i < n; i++) _stack_put(db, json_array_get_int_element(ids, i), top);
    made = 1;
  }
  return g_strdup_printf("{\"ok\":true,\"stacks\":%d}", made);
}

// the folder merged pictures are kept in: inside the project, so they travel with it and nothing is written beside the
// photos
char *dt_bridge_merged_dir(void)
{
  char cfg[PATH_MAX] = { 0 };
  dt_loc_get_user_config_dir(cfg, sizeof(cfg));
  char *dir = g_build_filename(cfg, "merged", NULL);
  g_mkdir_with_parents(dir, 0755);
  return dir;
}

// whether a stored folder is a project's "merged" one, wherever the project was then and on whichever system
static gboolean _is_merged_folder(const char *folder)
{
  if(!folder) return FALSE;
  size_t n = strlen(folder);
  while(n && (folder[n - 1] == '/' || folder[n - 1] == '\\')) n--;
  return n > 7 && !strncmp(folder + n - 6, "merged", 6) && (folder[n - 7] == '/' || folder[n - 7] == '\\');
}

// a library opened on another computer: the folder of the pictures kept inside the project moves with the project
void dt_bridge_project_fixup(void)
{
  sqlite3 *db = dt_database_get(darktable.db);
  if(!db || _read_only) return;
  dt_bridge_lh_tables();
  sqlite3_stmt *st = NULL;
  char *dir = NULL;
  if(sqlite3_prepare_v2(db, "SELECT r.film_id, f.folder FROM main.lighthouse_roll_info r"
                            " JOIN main.film_rolls f ON f.id = r.film_id WHERE r.internal = 1", -1, &st, NULL) == SQLITE_OK)
  {
    GList *ids = NULL, *stray = NULL;
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      const int id = sqlite3_column_int(st, 0);
      if(_is_merged_folder((const char *)sqlite3_column_text(st, 1))) ids = g_list_prepend(ids, GINT_TO_POINTER(id));
      else stray = g_list_prepend(stray, GINT_TO_POINTER(id));
    }
    sqlite3_finalize(st);
    // marked by the id reuse above in an older version, and since pointed back at its own folder: leave it there
    for(GList *i = stray; i; i = g_list_next(i))
      _stack_sql(db, "UPDATE main.lighthouse_roll_info SET internal = 0,"
                     " name = CASE WHEN name IN ('Merged photos', 'Denoised photos', 'Merged and denoised photos')"
                     " THEN NULL ELSE name END WHERE film_id = ?1", GPOINTER_TO_INT(i->data), 0);
    g_list_free(stray);
    for(GList *i = ids; i; i = g_list_next(i))
    {
      if(!dir) dir = dt_bridge_merged_dir();
      sqlite3_stmt *u = NULL;
      if(sqlite3_prepare_v2(db, "UPDATE main.film_rolls SET folder = ?1 WHERE id = ?2 AND folder != ?1", -1, &u, NULL) == SQLITE_OK)
      {
        sqlite3_bind_text(u, 1, dir, -1, SQLITE_TRANSIENT);
        sqlite3_bind_int(u, 2, GPOINTER_TO_INT(i->data));
        sqlite3_step(u);
        sqlite3_finalize(u);
      }
    }
    g_list_free(ids);
  }
  g_free(dir);
}

// the last `levels` parts of a folder path, split at either kind of separator so a project made on Windows reads as well on
// Linux as one made here
static char *_roll_default_name(const char *folder)
{
  if(!folder || !*folder) return g_strdup("");
  gchar **parts = g_strsplit_set(folder, "/\\", -1);
  GPtrArray *keep = g_ptr_array_new();
  for(int i = 0; parts[i]; i++)
    if(*parts[i]) g_ptr_array_add(keep, parts[i]);
  int levels = dt_conf_get_int("show_folder_levels");
  if(levels < 1) levels = 1;
  GString *o = g_string_new(NULL);
  for(guint i = keep->len > (guint)levels ? keep->len - levels : 0; i < keep->len; i++)
  {
    if(o->len) g_string_append_c(o, '/');
    g_string_append(o, (const char *)g_ptr_array_index(keep, i));
  }
  g_ptr_array_free(keep, TRUE);
  g_strfreev(parts);
  return g_string_free(o, FALSE);
}

char *dt_bridge_rename_film_roll_json(int film_roll, const char *name, char **err)
{
  sqlite3 *db = dt_database_get(darktable.db);
  if(!db || film_roll <= 0) { _seterr(err, "rename_film_roll: film_roll is required"); return NULL; }
  if(_read_only) { _seterr(err, "server is --read-only: cannot rename a film roll"); return NULL; }
  dt_bridge_lh_tables();
  sqlite3_stmt *st = NULL;
  sqlite3_prepare_v2(db, "SELECT 1 FROM main.film_rolls WHERE id = ?1", -1, &st, NULL);
  sqlite3_bind_int(st, 1, film_roll);
  const gboolean there = sqlite3_step(st) == SQLITE_ROW;
  sqlite3_finalize(st);
  if(!there) { _seterr(err, "rename_film_roll: no film roll %d", film_roll); return NULL; }
  gchar *clean = name ? g_strstrip(g_strdup(name)) : g_strdup("");
  sqlite3_prepare_v2(db,
    "INSERT INTO main.lighthouse_roll_info (film_id, name) VALUES (?1, ?2)"
    " ON CONFLICT(film_id) DO UPDATE SET name = excluded.name", -1, &st, NULL);
  sqlite3_bind_int(st, 1, film_roll);
  if(*clean) sqlite3_bind_text(st, 2, clean, -1, SQLITE_TRANSIENT); else sqlite3_bind_null(st, 2);
  sqlite3_step(st);
  sqlite3_finalize(st);
  g_free(clean);
  return g_strdup("{\"ok\":true}");
}

// how many of the roll's files are in `dir`; `files` is how many it has
static int _roll_files_in(const int film_roll, const char *dir, int *files)
{
  sqlite3_stmt *st = NULL;
  int found = 0;
  *files = 0;
  sqlite3_prepare_v2(dt_database_get(darktable.db), "SELECT filename FROM main.images WHERE film_id = ?1", -1, &st, NULL);
  sqlite3_bind_int(st, 1, film_roll);
  while(sqlite3_step(st) == SQLITE_ROW)
  {
    (*files)++;
    gchar *p = g_build_filename(dir, (const char *)sqlite3_column_text(st, 0), NULL);
    if(g_file_test(p, G_FILE_TEST_EXISTS)) found++;
    g_free(p);
  }
  sqlite3_finalize(st);
  return found;
}

static gboolean _set_roll_folder(const int film_roll, const char *dir)
{
  sqlite3_stmt *st = NULL;
  sqlite3_prepare_v2(dt_database_get(darktable.db), "UPDATE main.film_rolls SET folder = ?1 WHERE id = ?2", -1, &st, NULL);
  sqlite3_bind_text(st, 1, dir, -1, SQLITE_TRANSIENT);
  sqlite3_bind_int(st, 2, film_roll);
  const gboolean ok = sqlite3_step(st) == SQLITE_DONE;
  sqlite3_finalize(st);
  return ok;
}

// whether any of a roll's first few photos can be read: one deleted file does not make a folder missing
static mcp_reach_t _roll_state(const int film_roll, const char *folder)
{
  sqlite3_stmt *st = NULL;
  mcp_reach_t state = MCP_REACH_OK;
  sqlite3_prepare_v2(dt_database_get(darktable.db), "SELECT filename FROM main.images WHERE film_id = ?1 LIMIT 3", -1, &st, NULL);
  sqlite3_bind_int(st, 1, film_roll);
  while(sqlite3_step(st) == SQLITE_ROW)
  {
    gchar *p = g_build_filename(folder, (const char *)sqlite3_column_text(st, 0), NULL);
    state = mcp_reach_path(p);
    g_free(p);
    if(state != MCP_REACH_MISSING) break;
  }
  sqlite3_finalize(st);
  return state;
}

// the length of `path` without its last name; the separators of any system count, as a project travels
static size_t _without_last(const char *path, size_t n)
{
  while(n && path[n - 1] != '/' && path[n - 1] != '\\') n--;
  return n ? n - 1 : 0;
}

// after one folder was found again, move the others that were beside or below it the same way: a share remapped to
// another drive or mount point is then found in one step. only folders that cannot be read now and whose photos are
// at the new place are touched. adds their film roll ids to `rb`
static void _relink_alike(JsonBuilder *rb, const int done, const char *was, const char *now)
{
  // strip the names both end with: what is left is what changed
  size_t a = strlen(was), b = strlen(now);
  while(a && b)
  {
    const size_t a2 = _without_last(was, a), b2 = _without_last(now, b);
    if(!a2 || !b2 || a - a2 != b - b2 || strncmp(was + a2 + 1, now + b2 + 1, a - a2 - 1)) break;
    a = a2;
    b = b2;
  }
  sqlite3_stmt *st = NULL;
  sqlite3_prepare_v2(dt_database_get(darktable.db), "SELECT id, folder FROM main.film_rolls WHERE id != ?1", -1, &st, NULL);
  sqlite3_bind_int(st, 1, done);
  GArray *ids = g_array_new(FALSE, FALSE, sizeof(int));
  GPtrArray *dirs = g_ptr_array_new_with_free_func(g_free);
  while(sqlite3_step(st) == SQLITE_ROW)
  {
    const int id = sqlite3_column_int(st, 0);
    const char *old = (const char *)sqlite3_column_text(st, 1);
    if(!old || strncmp(old, was, a) || (old[a] && old[a] != '/' && old[a] != '\\')) continue;
    gchar *rest = g_strdup(old + a);
    g_strdelimit(rest, "/\\", G_DIR_SEPARATOR);
    gchar *head = g_strndup(now, b);
    g_array_append_val(ids, id);
    g_ptr_array_add(dirs, g_strconcat(head, rest, NULL));
    g_ptr_array_add(dirs, g_strdup(old));
    g_free(head);
    g_free(rest);
  }
  sqlite3_finalize(st);
  json_builder_set_member_name(rb, "also");
  json_builder_begin_array(rb);
  for(guint i = 0; i < ids->len; i++)
  {
    const int id = g_array_index(ids, int, i);
    const char *to = g_ptr_array_index(dirs, 2 * i), *from = g_ptr_array_index(dirs, 2 * i + 1);
    int files = 0;
    if(_roll_state(id, from) != MCP_REACH_OK && _folder_there(to) && _roll_files_in(id, to, &files) > 0
       && _set_roll_folder(id, to))
      json_builder_add_int_value(rb, id);
  }
  json_builder_end_array(rb);
  g_ptr_array_unref(dirs);
  g_array_unref(ids);
}

// whether `path` is somewhere below the folder `dir`; either system's separator, as a project travels
static gboolean _inside(const char *path, const char *dir)
{
  const size_t n = strlen(dir);
  return n && !strncmp(path, dir, n) && (path[n] == '/' || path[n] == '\\');
}

// the folder of a roll that may be changed on the disk, or NULL with the reason
static gchar *_folder_to_change(const int film_roll, const char *what, char **err)
{
  sqlite3 *db = dt_database_get(darktable.db);
  if(!db || film_roll <= 0) { _seterr(err, "%s: film_roll is required", what); return NULL; }
  if(_read_only) { _seterr(err, "server is --read-only: cannot change folders"); return NULL; }
  dt_bridge_lh_tables();
  sqlite3_stmt *st = NULL;
  gchar *folder = NULL;
  gboolean internal = FALSE;
  sqlite3_prepare_v2(db, "SELECT f.folder, COALESCE(r.internal, 0) FROM main.film_rolls f"
                         " LEFT JOIN main.lighthouse_roll_info r ON r.film_id = f.id WHERE f.id = ?1", -1, &st, NULL);
  sqlite3_bind_int(st, 1, film_roll);
  if(sqlite3_step(st) == SQLITE_ROW)
  {
    folder = g_strdup((const char *)sqlite3_column_text(st, 0));
    internal = sqlite3_column_int(st, 1);
  }
  sqlite3_finalize(st);
  const mcp_reach_t state = folder ? mcp_reach_path(folder) : MCP_REACH_OK;
  if(!folder) _seterr(err, "%s: no folder %d", what, film_roll);
  else if(internal) _seterr(err, "%s: this folder is kept inside the project", what);
  else if(state != MCP_REACH_OK)
  {
    gchar *why = mcp_reach_message(state, folder);
    _seterr(err, "%s: %s", what, why);
    g_free(why);
  }
  else return folder;
  g_free(folder);
  return NULL;
}

char *dt_bridge_rename_folder_json(int film_roll, const char *name, char **err)
{
  gchar *folder = _folder_to_change(film_roll, "rename_folder", err);
  if(!folder) return NULL;
  gchar *clean = g_strstrip(g_strdup(name ? name : ""));
  if(!*clean || strpbrk(clean, "/\\") || !strcmp(clean, ".") || !strcmp(clean, ".."))
  {
    _seterr(err, "rename_folder: a folder name cannot be empty or contain slashes");
    g_free(clean); g_free(folder);
    return NULL;
  }
  gchar *parent = g_path_get_dirname(folder);
  gchar *to = g_build_filename(parent, clean, NULL);
  g_free(parent);
  g_free(clean);
  char *out = NULL;
  if(!strcmp(to, folder))
    out = g_strdup("{\"ok\":true}");
  else if(g_file_test(to, G_FILE_TEST_EXISTS))
    _seterr(err, "rename_folder: %s is already there", to);
  else if(g_rename(folder, to))
    _seterr(err, "rename_folder: %s", g_strerror(errno));
  else
  {
    // this folder, and every listed folder below it
    sqlite3 *db = dt_database_get(darktable.db);
    sqlite3_stmt *st = NULL;
    GArray *ids = g_array_new(FALSE, FALSE, sizeof(int));
    GPtrArray *dirs = g_ptr_array_new_with_free_func(g_free);
    sqlite3_prepare_v2(db, "SELECT id, folder FROM main.film_rolls", -1, &st, NULL);
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      const int id = sqlite3_column_int(st, 0);
      const char *f = (const char *)sqlite3_column_text(st, 1);
      if(!f || (id != film_roll && !_inside(f, folder))) continue;
      g_array_append_val(ids, id);
      g_ptr_array_add(dirs, g_strconcat(to, f + strlen(folder), NULL));
    }
    sqlite3_finalize(st);
    for(guint i = 0; i < ids->len; i++)
      _set_roll_folder(g_array_index(ids, int, i), g_ptr_array_index(dirs, i));
    g_array_unref(ids);
    g_ptr_array_unref(dirs);
    // the folder has the new name now, so a name given to the listing alone would only hide it
    sqlite3_prepare_v2(db, "UPDATE main.lighthouse_roll_info SET name = NULL WHERE film_id = ?1", -1, &st, NULL);
    sqlite3_bind_int(st, 1, film_roll);
    sqlite3_step(st);
    sqlite3_finalize(st);
    out = g_strdup("{\"ok\":true}");
  }
  g_free(to);
  g_free(folder);
  return out;
}

char *dt_bridge_delete_folder_json(int film_roll, char **err)
{
  gchar *folder = _folder_to_change(film_roll, "delete_folder", err);
  if(!folder) return NULL;
  JsonArray *ids = json_array_new();
  sqlite3_stmt *st = NULL;
  sqlite3_prepare_v2(dt_database_get(darktable.db), "SELECT id FROM main.images WHERE film_id = ?1", -1, &st, NULL);
  sqlite3_bind_int(st, 1, film_roll);
  while(sqlite3_step(st) == SQLITE_ROW) json_array_add_int_element(ids, sqlite3_column_int(st, 0));
  sqlite3_finalize(st);
  char *out = json_array_get_length(ids) ? dt_bridge_remove_images_json(ids, TRUE, err)
                                         : g_strdup("{\"removed\":[],\"failed\":[]}");
  json_array_unref(ids);
  // only an empty directory can be removed: anything the library does not know about stays, and so does the folder
  if(out) g_rmdir(folder);
  g_free(folder);
  return out;
}

char *dt_bridge_folder_status_json(void)
{
  sqlite3 *db = dt_database_get(darktable.db);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  static GHashTable *fine = NULL;  // "roll folder" -> when it last answered
  if(!fine) fine = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
  GHashTable *asked = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
  GHashTable *troubled = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
  sqlite3_stmt *st = NULL;
  if(db && sqlite3_prepare_v2(db, "SELECT f.id, f.folder, COUNT(i.id) FROM main.film_rolls f JOIN main.images i"
                                  " ON i.film_id = f.id GROUP BY f.id ORDER BY f.folder", -1, &st, NULL) == SQLITE_OK)
  {
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      const int id = sqlite3_column_int(st, 0);
      const char *folder = (const char *)sqlite3_column_text(st, 1);
      // every share is asked on every call; the other folders of one that is fine only once a minute, so that a
      // library of hundreds of folders on a share can be polled
      char *share = mcp_reach_share(folder ? folder : "");
      const gboolean first = !g_hash_table_contains(asked, share);
      char *key = g_strdup_printf("%d %s", id, folder ? folder : "");
      const gint64 *seen = g_hash_table_lookup(fine, key);
      mcp_reach_t state = MCP_REACH_OK;
      if(first || g_hash_table_contains(troubled, share) || !seen || g_get_monotonic_time() - *seen > 60 * G_TIME_SPAN_SECOND)
      {
        state = _roll_state(id, folder ? folder : "");
        if(state == MCP_REACH_OK)
        {
          gint64 *now = g_new(gint64, 1);
          *now = g_get_monotonic_time();
          g_hash_table_replace(fine, g_strdup(key), now);
        }
        else
        {
          g_hash_table_remove(fine, key);
          g_hash_table_add(troubled, g_strdup(share));
        }
      }
      g_hash_table_add(asked, share);
      g_free(key);
      json_builder_begin_object(b);
      json_builder_set_member_name(b, "film_roll");
      json_builder_add_int_value(b, id);
      json_builder_set_member_name(b, "folder");
      json_builder_add_string_value(b, folder ? folder : "");
      json_builder_set_member_name(b, "images");
      json_builder_add_int_value(b, sqlite3_column_int(st, 2));
      json_builder_set_member_name(b, "state");
      json_builder_add_string_value(b, state == MCP_REACH_OK ? "ok" : state == MCP_REACH_MISSING ? "missing" : "offline");
      json_builder_end_object(b);
    }
    sqlite3_finalize(st);
  }
  g_hash_table_unref(asked);
  g_hash_table_unref(troubled);
  json_builder_end_array(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

char *dt_bridge_relink_film_roll_json(int film_roll, const char *folder, char **err)
{
  sqlite3 *db = dt_database_get(darktable.db);
  if(!db || film_roll <= 0 || !folder || !*folder)
  {
    _seterr(err, "relink_film_roll: film_roll and folder are required");
    return NULL;
  }
  gchar *dir = g_strdup(folder);
  for(size_t n = strlen(dir); n > 1 && dir[n - 1] == G_DIR_SEPARATOR; n--) dir[n - 1] = '\0';
  if(!_folder_there(dir))
  {
    _seterr(err, "relink_film_roll: '%s' is not a folder", dir);
    g_free(dir);
    return NULL;
  }
  int files = 0;
  const int found = _roll_files_in(film_roll, dir, &files);
  if(files == 0 || found == 0)
  {
    _seterr(err, "relink_film_roll: none of the roll's %d photo(s) are in '%s'", files, dir);
    g_free(dir);
    return NULL;
  }
  sqlite3_stmt *st = NULL;
  gchar *was = NULL;
  if(sqlite3_prepare_v2(db, "SELECT folder FROM main.film_rolls WHERE id = ?1", -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, film_roll);
    if(sqlite3_step(st) == SQLITE_ROW) was = g_strdup((const char *)sqlite3_column_text(st, 0));
    sqlite3_finalize(st);
  }
  const gboolean ok = was && _set_roll_folder(film_roll, dir);
  if(!ok)
  {
    _seterr(err, "relink_film_roll: no film roll %d", film_roll);
    g_free(was);
    g_free(dir);
    return NULL;
  }
  JsonBuilder *rb = json_builder_new();
  json_builder_begin_object(rb);
  json_builder_set_member_name(rb, "film_roll");
  json_builder_add_int_value(rb, film_roll);
  json_builder_set_member_name(rb, "folder");
  json_builder_add_string_value(rb, dir);
  json_builder_set_member_name(rb, "found");
  json_builder_add_int_value(rb, found);
  json_builder_set_member_name(rb, "images");
  json_builder_add_int_value(rb, files);
  _relink_alike(rb, film_roll, was, dir);
  g_free(was);
  json_builder_end_object(rb);
  char *out = _builder_to_string(rb);
  g_object_unref(rb);
  g_free(dir);
  return out;
}

// one row per imported directory: what list_images can filter on
char *dt_bridge_list_film_rolls_json(void)
{
  sqlite3 *db = dt_database_get(darktable.db);
  if(db) dt_bridge_lh_tables();
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);

  sqlite3_stmt *st = NULL;
  const char *q =
    "SELECT f.id, f.folder, COUNT(i.id), r.name, COALESCE(r.internal, 0)"
    "  FROM main.film_rolls f LEFT JOIN main.images i ON i.film_id = f.id"
    "  LEFT JOIN main.lighthouse_roll_info r ON r.film_id = f.id"
    " GROUP BY f.id, f.folder ORDER BY f.folder";
  if(db && sqlite3_prepare_v2(db, q, -1, &st, NULL) == SQLITE_OK)
  {
    GPtrArray *above = g_ptr_array_new_with_free_func(g_free);
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      json_builder_begin_object(b);
      json_builder_set_member_name(b, "film_roll");
      json_builder_add_int_value(b, sqlite3_column_int(st, 0));
      const char *fold = (const char *)sqlite3_column_text(st, 1);
      const char *custom = (const char *)sqlite3_column_text(st, 3);
      // the name the user gave it, else the last show_folder_levels parts of the folder
      char *shown = custom && *custom ? g_strdup(custom) : _roll_default_name(fold);
      json_builder_set_member_name(b, "name");
      json_builder_add_string_value(b, shown);
      g_free(shown);
      if(custom && *custom)
      {
        json_builder_set_member_name(b, "renamed");
        json_builder_add_boolean_value(b, TRUE);
      }
      if(sqlite3_column_int(st, 4))
      {
        json_builder_set_member_name(b, "in_project");      // kept inside the project, not beside any photos
        json_builder_add_boolean_value(b, TRUE);
      }
      json_builder_set_member_name(b, "folder");
      json_builder_add_string_value(b, fold);
      json_builder_set_member_name(b, "images");
      json_builder_add_int_value(b, sqlite3_column_int(st, 2));
      // how many of the listed folders this one is inside, for the sidebar to indent it by
      int depth = 0;
      for(guint i = 0; fold && i < above->len; i++)
        if(_inside(fold, g_ptr_array_index(above, i))) depth++;
      if(depth)
      {
        json_builder_set_member_name(b, "depth");
        json_builder_add_int_value(b, depth);
      }
      if(fold) g_ptr_array_add(above, g_strdup(fold));
      json_builder_end_object(b);
    }
    g_ptr_array_unref(above);
    sqlite3_finalize(st);
  }

  json_builder_end_array(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// escape the LIKE metacharacters in a caller-supplied substring
static gchar *_sql_like_escape(const char *in)
{
  GString *o = g_string_new(NULL);
  for(const char *p = in; p && *p; p++)
  {
    if(*p == '%' || *p == '_' || *p == '\\') g_string_append_c(o, '\\');
    g_string_append_c(o, *p);
  }
  return g_string_free(o, FALSE);
}

char *dt_bridge_list_images_json(int limit, const char *folder, int rating,
                                 const char *color, gboolean rejected_only,
                                 int film_roll, const char *tag, gboolean include_hidden, char **err)
{
  sqlite3 *db = dt_database_get(darktable.db);
  dt_bridge_lh_tables();
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);

  // flags carries the star rating in its low 3 bits and DT_IMAGE_REJECTED (8)
  // separately, so a rejected image still holds whatever stars it had
  GString *q = g_string_new(
    "SELECT i.id, f.folder, i.filename, i.flags & 7, i.flags & 8,"
    "       (SELECT group_concat(c.color) FROM main.color_labels c WHERE c.imgid = i.id),"
    "       i.version,"
    // the flag is a tag, so it travels with the XMP sidecar and a Lightroom pick can be written as one
    "       EXISTS (SELECT 1 FROM main.tagged_images ti JOIN data.tags t ON t.id = ti.tagid"
    "                WHERE ti.imgid = i.id AND t.name = 'Lighthouse|Flagged'),"
    "       i.datetime_taken,"
    // edited: the history differs from both the bare and the automatically applied one (darktable's own "altered")
    "       i.history_end > 0 AND EXISTS (SELECT 1 FROM main.history_hash h WHERE h.imgid = i.id"
    "                AND h.current_hash IS NOT NULL"
    "                AND (h.basic_hash IS NULL OR h.current_hash != h.basic_hash)"
    "                AND (h.auto_hash IS NULL OR h.current_hash != h.auto_hash)),"
    "       i.change_timestamp,"
    "       (SELECT COALESCE(NULLIF(c.alias, ''), TRIM(c.maker || ' ' || c.model)) FROM main.cameras c WHERE c.id = i.camera_id),"
    "       (SELECT l.name FROM main.lens l WHERE l.id = i.lens_id),"
    "       (SELECT s.top FROM main.lighthouse_stacks s WHERE s.imgid = i.id)"
    "  FROM main.images i JOIN main.film_rolls f ON i.film_id = f.id"
    " WHERE 1=1");

  if(folder && *folder)     g_string_append(q, " AND f.folder LIKE ?1 ESCAPE '\\'");
  if(film_roll > 0)         g_string_append(q, " AND f.id = ?4");
  if(rating >= 0)           g_string_append(q, " AND (i.flags & 7) >= ?2");
  if(rejected_only)         g_string_append(q, " AND (i.flags & 8) != 0");
  if(color && *color)
    g_string_append(q, " AND EXISTS (SELECT 1 FROM main.color_labels c"
                       "              WHERE c.imgid = i.id AND c.color = ?3)");
  // a tag matches itself and everything below it in its hierarchy ("Lightroom" finds "Lightroom|Trips")
  if(tag && *tag)
    g_string_append(q, " AND EXISTS (SELECT 1 FROM main.tagged_images ti JOIN data.tags t ON t.id = ti.tagid"
                       "              WHERE ti.imgid = i.id AND (t.name = ?5 OR substr(t.name, 1, length(?5) + 1) = ?5 || '|'))");
  // the sources of a merge made with "hide the sources" stay in the project but are left out of the list
  if(!include_hidden)
    // only while the result is there: once it is removed its sources are the only way to those photos
    g_string_append(q, " AND i.id NOT IN (SELECT s.source_id FROM main.lighthouse_merge_sources s"
                       "   JOIN main.lighthouse_merges m ON m.result_id = s.result_id WHERE m.hide_sources = 1"
                       "   AND m.result_id IN (SELECT id FROM main.images))");
  g_string_append(q, " ORDER BY i.id");

  int color_idx = -1;
  for(int i = 0; color && dt_colorlabels_name[i]; i++)
    if(!g_ascii_strcasecmp(color, dt_colorlabels_name[i])) { color_idx = i; break; }
  // an unmatched name would bind -1 and return an empty list, which reads as
  // "no images carry that label" rather than "that is not a label"
  if(color && *color && color_idx < 0)
  {
    _seterr(err, "color must be one of red, yellow, green, blue, purple");
    g_string_free(q, TRUE);
    g_object_unref(b);
    return NULL;
  }

  sqlite3_stmt *st = NULL;
  if(db && sqlite3_prepare_v2(db, q->str, -1, &st, NULL) == SQLITE_OK)
  {
    if(folder && *folder)
    {
      // '_' and '%' would otherwise act as wildcards inside the caller's string
      gchar *esc = _sql_like_escape(folder);
      gchar *like = g_strdup_printf("%%%s%%", esc);
      sqlite3_bind_text(st, 1, like, -1, SQLITE_TRANSIENT);
      g_free(like);
      g_free(esc);
    }
    if(rating >= 0) sqlite3_bind_int(st, 2, rating);
    if(color && *color) sqlite3_bind_int(st, 3, color_idx);
    if(film_roll > 0) sqlite3_bind_int(st, 4, film_roll);
    if(tag && *tag) sqlite3_bind_text(st, 5, tag, -1, SQLITE_TRANSIENT);

    int n = 0;
    while(sqlite3_step(st) == SQLITE_ROW && (limit <= 0 || n < limit))
    {
      const int id = sqlite3_column_int(st, 0);
      const char *fold = (const char *)sqlite3_column_text(st, 1);
      const char *fn = (const char *)sqlite3_column_text(st, 2);
      const int stars = sqlite3_column_int(st, 3);
      const int rej = sqlite3_column_int(st, 4);
      const char *labels = (const char *)sqlite3_column_text(st, 5);

      gchar *path = g_build_filename(fold ? fold : "", fn ? fn : "", NULL);
      json_builder_begin_object(b);
      json_builder_set_member_name(b, "imgid");
      json_builder_add_int_value(b, id);
      json_builder_set_member_name(b, "path");
      json_builder_add_string_value(b, path);
      json_builder_set_member_name(b, "rating");
      json_builder_add_int_value(b, stars);
      // 0 is the photo itself; a duplicate (virtual copy) of it has a higher version
      if(sqlite3_column_int(st, 6) > 0)
      {
        json_builder_set_member_name(b, "version");
        json_builder_add_int_value(b, sqlite3_column_int(st, 6));
      }
      if(sqlite3_column_int(st, 7))
      {
        json_builder_set_member_name(b, "flagged");
        json_builder_add_boolean_value(b, TRUE);
      }
      if(sqlite3_column_int(st, 13) > 0)
      {
        json_builder_set_member_name(b, "stack");
        json_builder_add_int_value(b, sqlite3_column_int(st, 13));
      }
      // when the photo was taken, in microseconds: only for ordering, absent when the file says nothing
      if(sqlite3_column_int64(st, 8) > 0)
      {
        json_builder_set_member_name(b, "taken");
        json_builder_add_int_value(b, sqlite3_column_int64(st, 8));
        // the month, "2026-12", for the library's date filter
        char when[DT_DATETIME_LENGTH] = { 0 };
        if(dt_datetime_gtimespan_to_exif(when, sizeof(when), sqlite3_column_int64(st, 8)) && strlen(when) > 7)
        {
          char month[8] = { when[0], when[1], when[2], when[3], '-', when[5], when[6], 0 };
          json_builder_set_member_name(b, "month");
          json_builder_add_string_value(b, month);
        }
      }
      for(int c = 11; c <= 12; c++)
      {
        const char *v = (const char *)sqlite3_column_text(st, c);
        if(!v || !v[0]) continue;
        json_builder_set_member_name(b, c == 11 ? "camera" : "lens");
        json_builder_add_string_value(b, v);
      }
      if(sqlite3_column_int(st, 9))
      {
        json_builder_set_member_name(b, "edited");
        json_builder_add_boolean_value(b, TRUE);
        // when it was last changed, for ordering by the latest edit
        if(sqlite3_column_int64(st, 10) > 0)
        {
          json_builder_set_member_name(b, "changed");
          json_builder_add_int_value(b, sqlite3_column_int64(st, 10));
        }
      }
      if(rej)
      {
        json_builder_set_member_name(b, "rejected");
        json_builder_add_boolean_value(b, TRUE);
      }
      if(labels && *labels)
      {
        json_builder_set_member_name(b, "color_labels");
        json_builder_begin_array(b);
        gchar **parts = g_strsplit(labels, ",", -1);
        for(int i = 0; parts[i]; i++)
        {
          const int c = atoi(parts[i]);
          json_builder_add_string_value(
            b, (c >= 0 && c < DT_COLORLABELS_LAST) ? dt_colorlabels_name[c] : "?");
        }
        g_strfreev(parts);
        json_builder_end_array(b);
      }
      json_builder_end_object(b);
      g_free(path);
      n++;
    }
    sqlite3_finalize(st);
  }
  g_string_free(q, TRUE);

  json_builder_end_array(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}


// the same scale from the library's record of the photo, for a history step that is not loaded
static float _feather_px_for(sqlite3 *db, const int imgid)
{
  int w = 0, h = 0;
  sqlite3_stmt *st = NULL;
  if(sqlite3_prepare_v2(db, "SELECT width, height FROM main.images WHERE id = ?1", -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    if(sqlite3_step(st) == SQLITE_ROW) { w = sqlite3_column_int(st, 0); h = sqlite3_column_int(st, 1); }
  }
  sqlite3_finalize(st);
  return _FEATHER_MAX * (float)MAX(MAX(w, h), 1000);
}

typedef struct { int id, type, count; GBytes *pts; } _hrow_t;

static const _hrow_t *_hrow(const GArray *rows, const int id)
{
  for(guint i = 0; i < rows->len; i++)
    if(g_array_index(rows, _hrow_t, i).id == id) return &g_array_index(rows, _hrow_t, i);
  return NULL;
}

// the members of a group without its marker, whose state goes to `state`
static GArray *_hrow_members(const _hrow_t *r, int *state)
{
  GArray *out = g_array_new(FALSE, FALSE, sizeof(dt_masks_point_group_t));
  gsize len = 0;
  const dt_masks_point_group_t *p = g_bytes_get_data(r->pts, &len);
  const int n = (int)MIN((gsize)r->count, len / sizeof(dt_masks_point_group_t));
  for(int k = 0; k < n; k++)
    if(dt_masks_point_is_marker(p + k))
      *state |= p[k].state;
    else
      g_array_append_val(out, p[k]);
  return out;
}

// the shapes of a mask that _flat_mask() wrote, in the order they were drawn: what a run has taken away and the next
// run has not came between the two. FALSE when group `r` is not such a mask
static gboolean _collect_flat(const GArray *rows, const _hrow_t *r, GArray *members, GArray *subs, gboolean *sum)
{
  int state = 0;
  GArray *parts = _hrow_members(r, &state);
  // only the first member of any other group is a group
  const _hrow_t *second = parts->len > 1 ? _hrow(rows, g_array_index(parts, dt_masks_point_group_t, 1).formid) : NULL;
  const gboolean flat = second && (second->type & DT_MASKS_GROUP);
  if(flat && (state & DT_MASKS_STATE_FLEXI_SUM)) *sum = TRUE;
  for(guint i = 0; flat && i < parts->len; i++)
  {
    guint later = 0;
    if(i + 1 < parts->len)
    {
      const _hrow_t *next = _hrow(rows, g_array_index(parts, dt_masks_point_group_t, i + 1).formid);
      int unused = 0;
      GArray *m = next ? _hrow_members(next, &unused) : NULL;
      if(m) { later = m->len ? m->len - 1 : 0; g_array_free(m, TRUE); }
    }
    const _hrow_t *part = _hrow(rows, g_array_index(parts, dt_masks_point_group_t, i).formid);
    if(!part) continue;
    int how = 0;
    GArray *m = _hrow_members(part, &how);
    const _hrow_t *run = m->len ? _hrow(rows, g_array_index(m, dt_masks_point_group_t, 0).formid) : NULL;
    if(run)
    {
      int unused = 0;
      GArray *added = _hrow_members(run, &unused);
      for(guint k = 0; k < added->len; k++)
      {
        const int id = g_array_index(added, dt_masks_point_group_t, k).formid, none = 0;
        g_array_append_val(members, id);
        g_array_append_val(subs, none);
      }
      g_array_free(added, TRUE);
    }
    for(guint k = 1; k + later < m->len; k++)
    {
      const dt_masks_point_group_t *pt = &g_array_index(m, dt_masks_point_group_t, k);
      const int id = pt->formid;
      const int kind = (how & DT_MASKS_STATE_FLEXI_PRODUCT) && !(pt->state & DT_MASKS_STATE_INVERSE) ? 2 : 1;
      g_array_append_val(members, id);
      g_array_append_val(subs, kind);
    }
    g_array_free(m, TRUE);
  }
  g_array_free(parts, TRUE);
  return flat;
}

// the shapes under group `gid` in the order they were drawn, nested groups followed down. `sub` is set for a shape the
// mask subtracts: a member after the first of a "difference" group. `*sum` is set when a group adds its members up
// (the mask is strengthened where strokes overlap)
static void _collect_shapes(const GArray *rows, const int gid, const int sub, GArray *members, GArray *subs,
                            gboolean *sum, const int depth)
{
  if(depth > DT_MASKS_NESTING_MAX + 1) return;
  for(guint i = 0; i < rows->len; i++)
  {
    const _hrow_t *r = &g_array_index(rows, _hrow_t, i);
    if(r->id != gid || !(r->type & DT_MASKS_GROUP)) continue;
    if(_collect_flat(rows, r, members, subs, sum)) return;
    gsize len = 0;
    const char *p = g_bytes_get_data(r->pts, &len);
    const int n = (int)MIN((gsize)r->count, len / sizeof(dt_masks_point_group_t));
    int how = 0;   // what this group does to its members after the first: 1 subtract, 2 intersect
    for(int k = 0; k < n; k++)
    {
      const dt_masks_point_group_t *pt = (const dt_masks_point_group_t *)(p + k * sizeof(dt_masks_point_group_t));
      if(!dt_masks_point_is_marker(pt)) continue;
      if(pt->state & DT_MASKS_STATE_FLEXI_SUM) *sum = TRUE;
      if(pt->state & DT_MASKS_STATE_FLEXI_DIFFERENCE) how = 1;
      if(pt->state & DT_MASKS_STATE_FLEXI_PRODUCT) how = 2;
    }
    int nth = 0;
    for(int k = 0; k < n; k++)
    {
      const dt_masks_point_group_t *pt = (const dt_masks_point_group_t *)(p + k * sizeof(dt_masks_point_group_t));
      if(dt_masks_point_is_marker(pt)) continue;
      const int s = sub ? sub : nth > 0 ? how : 0;
      nth++;
      const _hrow_t *child = NULL;
      for(guint j = 0; j < rows->len && !child; j++)
        if(g_array_index(rows, _hrow_t, j).id == (int)pt->formid) child = &g_array_index(rows, _hrow_t, j);
      if(child && (child->type & DT_MASKS_GROUP))
        _collect_shapes(rows, child->id, s, members, subs, sum, depth + 1);
      else
      {
        const int id = (int)pt->formid, sv = s;
        g_array_append_val(members, id);
        g_array_append_val(subs, sv);
      }
    }
    return;
  }
}

// the matte file that instance `mp` of the raster file module read as of history step `num`
static void _history_matte(sqlite3 *db, const int imgid, const int num, const int mp, char *out, const size_t len)
{
  out[0] = '\0';
  sqlite3_stmt *st = NULL;
  const char *q = "SELECT op_params FROM main.history WHERE imgid = ?1 AND num <= ?2 AND multi_priority = ?3"
                  " AND operation = 'rasterfile' ORDER BY num DESC LIMIT 1";
  if(sqlite3_prepare_v2(db, q, -1, &st, NULL) != SQLITE_OK) return;
  sqlite3_bind_int(st, 1, imgid);
  sqlite3_bind_int(st, 2, num);
  sqlite3_bind_int(st, 3, mp);
  // the parameters start with the mode, then the folder and the file name (src/iop/rasterfile.c)
  const size_t at = sizeof(int) + 2048;
  if(sqlite3_step(st) == SQLITE_ROW && (size_t)sqlite3_column_bytes(st, 0) >= at + 2048)
    g_strlcpy(out, (const char *)sqlite3_column_blob(st, 0) + at, len);
  sqlite3_finalize(st);
}

// the drawn mask of a history step, as the shapes a stack entry's "mask" takes: the module's group from
// its blend parameters, then each member shape from the step's saved forms. Only gradient and ellipse
// shapes are described, which are the ones this API writes
static void _history_mask_json(sqlite3 *db, const int imgid, const int num, const void *bp_blob,
                               const int bp_len, JsonBuilder *b)
{
  if(!bp_blob || (size_t)bp_len != sizeof(dt_develop_blend_params_t)) return;
  const dt_develop_blend_params_t *bp = bp_blob;
  if(!(bp->mask_mode & DEVELOP_MASK_FLEXI)) return;
  const dt_mask_id_t gid = bp->mask_id;
  if(!dt_is_valid_maskid(gid)) return;

  sqlite3_stmt *st = NULL;
  const char *q = "SELECT formid, form, points, points_count FROM main.masks_history WHERE imgid = ?1 AND num = ?2";
  if(sqlite3_prepare_v2(db, q, -1, &st, NULL) != SQLITE_OK) return;
  sqlite3_bind_int(st, 1, imgid);
  sqlite3_bind_int(st, 2, num);
  GArray *members = g_array_new(FALSE, FALSE, sizeof(int));
  GArray *subs = g_array_new(FALSE, FALSE, sizeof(int));
  gboolean strengthen = FALSE;
  GArray *rows = g_array_new(FALSE, FALSE, sizeof(_hrow_t));
  while(sqlite3_step(st) == SQLITE_ROW)
  {
    _hrow_t r = { sqlite3_column_int(st, 0), sqlite3_column_int(st, 1), sqlite3_column_int(st, 3),
                 g_bytes_new(sqlite3_column_blob(st, 2), sqlite3_column_bytes(st, 2)) };
    g_array_append_val(rows, r);
  }
  sqlite3_finalize(st);
  _collect_shapes(rows, (int)gid, 0, members, subs, &strengthen, 0);
  gboolean opened = FALSE;
  const gboolean conv = members->len && _frame_for_image(imgid);   // shapes leave in the picture's frame, see _frame_t
  for(guint m = 0; m < members->len; m++)
    for(guint i = 0; i < rows->len; i++)
    {
      _hrow_t *r = &g_array_index(rows, _hrow_t, i);
      if(r->id != g_array_index(members, int, m)) continue;
      gsize len = 0;
      const void *p = g_bytes_get_data(r->pts, &len);
      const gboolean grad = (r->type & DT_MASKS_GRADIENT) && len >= sizeof(dt_masks_point_gradient_t);
      const gboolean ell = (r->type & DT_MASKS_ELLIPSE) && len >= sizeof(dt_masks_point_ellipse_t);
      const gboolean brush = (r->type & DT_MASKS_BRUSH) && len >= sizeof(dt_masks_point_brush_t);
      const gboolean path = (r->type & DT_MASKS_PATH) && len >= sizeof(dt_masks_point_path_t);
      char matte[256] = "";
      if((r->type & DT_MASKS_RASTER) && len >= sizeof(dt_masks_point_raster_t))
        _history_matte(db, imgid, num, ((const dt_masks_point_raster_t *)p)->instance, matte, sizeof(matte));
      const gboolean range = (r->type & DT_MASKS_PARAMETRIC) && len >= sizeof(dt_masks_point_parametric_t);
      if(!grad && !ell && !brush && !path && !range && !matte[0]) continue;
      if(!opened)
      {
        json_builder_set_member_name(b, "mask");
        json_builder_begin_object(b);
        json_builder_set_member_name(b, "opacity");
        json_builder_add_double_value(b, bp->opacity);
        json_builder_set_member_name(b, "invert");
        json_builder_add_boolean_value(b, (bp->mask_combine & DEVELOP_COMBINE_MASKS_POS) != 0);
        json_builder_set_member_name(b, "feather");
        json_builder_add_double_value(b, CLAMP(bp->blur_radius / _feather_px_for(db, imgid), 0.0f, 1.0f));
        if(strengthen)
        {
          json_builder_set_member_name(b, "strengthen");
          json_builder_add_boolean_value(b, TRUE);
        }
        json_builder_set_member_name(b, "shapes");
        json_builder_begin_array(b);
        opened = TRUE;
      }
      json_builder_begin_object(b);
      json_builder_set_member_name(b, "type");
      if(range)
      {
        const dt_masks_point_parametric_t *held = p;
        const float *kept = held->blendif_parameters + 4 * _RANGE_KEPT;
        const gboolean color = held->channel != 0;
        json_builder_add_string_value(b, color ? "color" : "luminance");
        if(color)
        {
          json_builder_set_member_name(b, "hue");
          json_builder_add_double_value(b, kept[0]);
          json_builder_set_member_name(b, "width");
          json_builder_add_double_value(b, kept[1]);
        }
        else
        {
          json_builder_set_member_name(b, "range");
          json_builder_begin_array(b);
          json_builder_add_double_value(b, kept[0]);
          json_builder_add_double_value(b, kept[1]);
          json_builder_end_array(b);
        }
        json_builder_set_member_name(b, "feather");
        json_builder_add_double_value(b, kept[2]);
      }
      else if(matte[0])
      {
        json_builder_add_string_value(b, "raster");
        json_builder_set_member_name(b, "matte");
        json_builder_add_string_value(b, matte);
      }
      else if(grad)
      {
        dt_masks_point_gradient_t gv = *(const dt_masks_point_gradient_t *)p;
        if(conv) _frame_gradient(FALSE, gv.anchor, &gv.rotation);
        const dt_masks_point_gradient_t *g = &gv;
        json_builder_add_string_value(b, "gradient");
        json_builder_set_member_name(b, "anchor");
        json_builder_begin_array(b);
        json_builder_add_double_value(b, g->anchor[0]);
        json_builder_add_double_value(b, g->anchor[1]);
        json_builder_end_array(b);
        json_builder_set_member_name(b, "rotation");
        json_builder_add_double_value(b, g->rotation);
        json_builder_set_member_name(b, "compression");
        json_builder_add_double_value(b, g->compression);
        json_builder_set_member_name(b, "curvature");
        json_builder_add_double_value(b, g->curvature);
      }
      else if(path)
      {
        const dt_masks_point_path_t *pp = p;
        const int cnt = (int)(len / sizeof(dt_masks_point_path_t));
        json_builder_add_string_value(b, "path");
        json_builder_set_member_name(b, "nodes");
        json_builder_begin_array(b);
        for(int k = 0; k < cnt; k++)
        {
          float n6[6] = { pp[k].corner[0], pp[k].corner[1], pp[k].ctrl1[0], pp[k].ctrl1[1],
                          pp[k].ctrl2[0], pp[k].ctrl2[1] };
          if(conv) for(int qi = 0; qi < 6; qi += 2) _frame_pt(FALSE, n6 + qi);
          json_builder_begin_array(b);
          for(int qi = 0; qi < 6; qi++) json_builder_add_double_value(b, n6[qi]);
          json_builder_end_array(b);
        }
        json_builder_end_array(b);
        json_builder_set_member_name(b, "border");
        json_builder_add_double_value(b, conv ? pp->border[0] * _frame_len_scale(FALSE, pp->corner) : pp->border[0]);
      }
      else if(brush)
      {
        const dt_masks_point_brush_t *br = p;
        const int cnt = (int)(len / sizeof(dt_masks_point_brush_t));
        json_builder_add_string_value(b, "brush");
        json_builder_set_member_name(b, "points");
        json_builder_begin_array(b);
        for(int k = 0; k < cnt; k++)
        {
          float xy[2] = { br[k].corner[0], br[k].corner[1] };
          if(conv) _frame_pt(FALSE, xy);
          json_builder_begin_array(b);
          json_builder_add_double_value(b, xy[0]);
          json_builder_add_double_value(b, xy[1]);
          json_builder_end_array(b);
        }
        json_builder_end_array(b);
        json_builder_set_member_name(b, "size");
        json_builder_add_double_value(b, conv ? br->border[0] * _frame_len_scale(FALSE, br->corner) : br->border[0]);
        json_builder_set_member_name(b, "hardness");
        json_builder_add_double_value(b, br->hardness);
        json_builder_set_member_name(b, "density");
        json_builder_add_double_value(b, br->density);
      }
      else
      {
        dt_masks_point_ellipse_t ev = *(const dt_masks_point_ellipse_t *)p;
        if(conv) _frame_ellipse(FALSE, ev.center, ev.radius, &ev.rotation, &ev.border);
        const dt_masks_point_ellipse_t *e = &ev;
        json_builder_add_string_value(b, "ellipse");
        json_builder_set_member_name(b, "center");
        json_builder_begin_array(b);
        json_builder_add_double_value(b, e->center[0]);
        json_builder_add_double_value(b, e->center[1]);
        json_builder_end_array(b);
        json_builder_set_member_name(b, "radius");
        json_builder_begin_array(b);
        json_builder_add_double_value(b, e->radius[0]);
        json_builder_add_double_value(b, e->radius[1]);
        json_builder_end_array(b);
        json_builder_set_member_name(b, "rotation");
        json_builder_add_double_value(b, e->rotation);
        json_builder_set_member_name(b, "border");
        json_builder_add_double_value(b, e->border);
      }
      if(g_array_index(subs, int, m))
      {
        json_builder_set_member_name(b, "op");
        json_builder_add_string_value(b, g_array_index(subs, int, m) == 2 ? "intersect" : "subtract");
      }
      json_builder_end_object(b);
    }
  if(opened)
  {
    json_builder_end_array(b);
    json_builder_end_object(b);
  }
  for(guint i = 0; i < rows->len; i++) g_bytes_unref(g_array_index(rows, _hrow_t, i).pts);
  g_array_free(rows, TRUE);
  g_array_free(members, TRUE);
  g_array_free(subs, TRUE);
}


// the spots of a retouch step, in the shape an entry's "spots" takes: each form listed in the parameters' table, with
// its circle and clone source read from the step's saved forms
static void _history_spots_json(sqlite3 *db, const int imgid, const int num, const void *blob, const int blen,
                                JsonBuilder *b)
{
  if(!blob || (size_t)blen < _RT_FORMS * sizeof(_rt_form_t)) return;
  const _rt_form_t *rt = blob;
  gboolean opened = FALSE;
  for(int i = 0; i < _RT_FORMS; i++)
  {
    if(rt[i].algorithm < 1 || rt[i].algorithm > 4 || !dt_is_valid_maskid(rt[i].formid)) continue;
    sqlite3_stmt *st = NULL;
    const char *q = "SELECT form, points, source FROM main.masks_history WHERE imgid = ?1 AND num = ?2 AND formid = ?3";
    if(sqlite3_prepare_v2(db, q, -1, &st, NULL) != SQLITE_OK) continue;
    sqlite3_bind_int(st, 1, imgid);
    sqlite3_bind_int(st, 2, num);
    sqlite3_bind_int(st, 3, rt[i].formid);
    if(sqlite3_step(st) == SQLITE_ROW && (sqlite3_column_int(st, 0) & DT_MASKS_CIRCLE)
       && (size_t)sqlite3_column_bytes(st, 1) >= sizeof(dt_masks_point_circle_t))
    {
      const dt_masks_point_circle_t *c = sqlite3_column_blob(st, 1);
      const int slen = sqlite3_column_bytes(st, 2);
      const float *src = slen >= (int)(2 * sizeof(float)) ? sqlite3_column_blob(st, 2) : NULL;
      // the picture's frame, see _frame_t
      float ctr[2] = { c->center[0], c->center[1] }, srcv[2] = { src ? src[0] : 0.0f, src ? src[1] : 0.0f };
      float spot_radius = c->radius, spot_border = c->border;
      if(_frame_for_image(imgid))
      {
        const float k = _frame_len_scale(FALSE, ctr);
        spot_radius *= k;
        spot_border *= k;
        _frame_pt(FALSE, ctr);
        if(src) _frame_pt(FALSE, srcv);
      }
      if(!opened)
      {
        json_builder_set_member_name(b, "spots");
        json_builder_begin_array(b);
        opened = TRUE;
      }
      static const char *names[] = { "", "clone", "heal", "blur", "fill" };
      json_builder_begin_object(b);
      json_builder_set_member_name(b, "algo");
      json_builder_add_string_value(b, names[rt[i].algorithm]);
      json_builder_set_member_name(b, "target");
      json_builder_begin_array(b);
      json_builder_add_double_value(b, ctr[0]);
      json_builder_add_double_value(b, ctr[1]);
      json_builder_end_array(b);
      if(src && (rt[i].algorithm == 1 || rt[i].algorithm == 2))
      {
        json_builder_set_member_name(b, "source");
        json_builder_begin_array(b);
        json_builder_add_double_value(b, srcv[0]);
        json_builder_add_double_value(b, srcv[1]);
        json_builder_end_array(b);
      }
      json_builder_set_member_name(b, "radius");
      json_builder_add_double_value(b, spot_radius);
      json_builder_set_member_name(b, "feather");
      json_builder_add_double_value(b, spot_border);
      if(rt[i].algorithm == 3)
      {
        json_builder_set_member_name(b, "blur_radius");
        json_builder_add_double_value(b, rt[i].blur_radius);
      }
      json_builder_end_object(b);
    }
    sqlite3_finalize(st);
  }
  if(opened) json_builder_end_array(b);
}

// the matte as it lies on the picture as edited now (cropped, turned), for a client to draw over its view: red, as
// solid as the selection is there, or with `edge` only the line around it
gboolean dt_bridge_matte_preview_png(const int imgid, const char *file, int size, const gboolean invert,
                                     const gboolean edge, uint8_t **png_out, size_t *png_len, char **err)
{
  if(!_require_image(imgid, "matte_preview", err)) return FALSE;
  if(!file || !file[0] || file[0] == '.' || strchr(file, '/') || strchr(file, '\\'))
  {
    _seterr(err, "matte_preview: give the matte's name");
    return FALSE;
  }
  char *path = dt_matte_path(file);
  cairo_surface_t *in = cairo_image_surface_create_from_png(path);
  g_free(path);
  if(cairo_surface_status(in) != CAIRO_STATUS_SUCCESS)
  {
    cairo_surface_destroy(in);
    _seterr(err, "matte_preview: the matte is not in this library");
    return FALSE;
  }
  const int iw = cairo_image_surface_get_width(in), ih = cairo_image_surface_get_height(in);
  size = CLAMP(size, 64, 2048);
  const gboolean conv = _frame_for_image(imgid);
  const float vw = _frame.vw > 0 ? _frame.vw : iw, vh = _frame.vh > 0 ? _frame.vh : ih;
  const int w = vw >= vh ? size : MAX(1, (int)(size * vw / vh)), h = vw >= vh ? MAX(1, (int)(size * vh / vw)) : size;
  // where each point of a coarse grid on the view lies on the matte, and straight lines between
  enum { GRID = 48 };
  float grid[GRID + 1][GRID + 1][2];
  for(int j = 0; j <= GRID; j++)
    for(int i = 0; i <= GRID; i++)
    {
      float xy[2] = { (float)i / GRID, (float)j / GRID };
      if(conv) _frame_pt_matte(TRUE, xy);
      grid[j][i][0] = xy[0];
      grid[j][i][1] = xy[1];
    }
  cairo_surface_flush(in);
  const unsigned char *src = cairo_image_surface_get_data(in);
  const int sstride = cairo_image_surface_get_stride(in);
  uint8_t *value = g_try_malloc((size_t)w * h);
  if(!value)
  {
    cairo_surface_destroy(in);
    _seterr(err, "matte_preview: out of memory");
    return FALSE;
  }
  for(int y = 0; y < h; y++)
    for(int x = 0; x < w; x++)
    {
      const float gx = (x + 0.5f) / w * GRID, gy = (y + 0.5f) / h * GRID;
      const int i = MIN((int)gx, GRID - 1), j = MIN((int)gy, GRID - 1);
      const float ax = gx - i, ay = gy - j;
      float at[2];
      for(int c = 0; c < 2; c++)
        at[c] = (1 - ay) * ((1 - ax) * grid[j][i][c] + ax * grid[j][i + 1][c])
                + ay * ((1 - ax) * grid[j + 1][i][c] + ax * grid[j + 1][i + 1][c]);
      const int sx = (int)(at[0] * iw), sy = (int)(at[1] * ih);
      const uint32_t v = sx >= 0 && sy >= 0 && sx < iw && sy < ih ? ((const uint32_t *)(src + (size_t)sy * sstride))[sx] : 0;
      const gboolean inside = sx >= 0 && sy >= 0 && sx < iw && sy < ih;
      value[(size_t)y * w + x] = inside ? (invert ? 255 - (v & 0xff) : v & 0xff) : 0;
    }
  cairo_surface_t *out = cairo_image_surface_create(CAIRO_FORMAT_ARGB32, w, h);
  const int dstride = cairo_image_surface_get_stride(out);
  cairo_surface_flush(out);
  unsigned char *dst = cairo_image_surface_get_data(out);
  for(int y = 0; y < h; y++)
    for(int x = 0; x < w; x++)
    {
      uint32_t a = value[(size_t)y * w + x];
      if(edge)
      {
        // on the line: inside the selection with something outside it two pixels away
        const gboolean on = a > 127
                            && ((x >= 2 && value[(size_t)y * w + x - 2] <= 127) || (x + 2 < w && value[(size_t)y * w + x + 2] <= 127)
                                || (y >= 2 && value[(size_t)(y - 2) * w + x] <= 127)
                                || (y + 2 < h && value[(size_t)(y + 2) * w + x] <= 127));
        a = on ? 255 : 0;
      }
      ((uint32_t *)(dst + (size_t)y * dstride))[x] = a << 24 | a << 16 | (a / 5) << 8 | a / 5;     // premultiplied red
    }
  g_free(value);
  cairo_surface_mark_dirty(out);
  GByteArray *buf = g_byte_array_new();
  const gboolean ok = cairo_surface_write_to_png_stream(out, _png_writer, buf) == CAIRO_STATUS_SUCCESS;
  cairo_surface_destroy(out);
  cairo_surface_destroy(in);
  if(!ok) { g_byte_array_free(buf, TRUE); _seterr(err, "PNG encoding failed"); return FALSE; }
  *png_len = buf->len;
  *png_out = g_byte_array_free(buf, FALSE);
  return TRUE;
}

// a point given on the view, as fractions of the photo a matte covers
void dt_bridge_view_to_fill(const int imgid, float *xy, const int n)
{
  _frame_close();      // what was kept of the photo may be from before the last edit
  if(!_frame_for_image(imgid)) return;
  dt_iop_module_t *fill = dt_iop_get_module_by_op_priority(_frame.dev->iop, "lighthousefill", -1);
  dt_dev_pixelpipe_iop_t *piece = fill ? dt_dev_distort_get_iop_pipe(_frame.dev, &_frame.pipe, fill) : NULL;
  if(!piece || piece->buf_in.width < 1 || piece->buf_in.height < 1) return;
  for(int i = 0; i < n; i++)
  {
    float q[2] = { xy[2 * i] * _frame.vw, xy[2 * i + 1] * _frame.vh };
    if(dt_dev_distort_backtransform_plus(_frame.dev, &_frame.pipe, fill->iop_order, DT_DEV_TRANSFORM_DIR_FORW_EXCL, q, 1)
       && isfinite(q[0]) && isfinite(q[1]))
    {
      xy[2 * i] = q[0] / piece->buf_in.width;
      xy[2 * i + 1] = q[1] / piece->buf_in.height;
    }
  }
}

gboolean dt_bridge_view_aspect(const int imgid, double *aspect)
{
  if(!_require_image(imgid, "remove", NULL)) return FALSE;
  _frame_close();
  if(_frame_for_image(imgid) && _frame.vh > 0)
    *aspect = (double)_frame.vw / _frame.vh;
  else
  {
    const dt_image_t *img = dt_image_cache_get(imgid, 'r');
    if(!img) return FALSE;
    const gboolean turned = dt_image_orientation(img) & ORIENTATION_SWAP_XY;
    *aspect = img->height > 0 ? (double)(turned ? img->height : img->width) / (turned ? img->width : img->height) : 1.0;
    dt_image_cache_read_release(img);
  }
  return TRUE;
}

char *dt_bridge_fill_file(const int imgid)
{
  dt_iop_module_so_t *so = dt_iop_get_module_so("lighthousefill");
  sqlite3_stmt *st = NULL;
  char *file = NULL;
  if(so && so->have_introspection && so->get_p
     && sqlite3_prepare_v2(dt_database_get(darktable.db),
                           "SELECT h.op_params, h.enabled FROM main.history AS h, main.images AS i"
                           " WHERE i.id = ?1 AND h.imgid = i.id AND h.num < i.history_end"
                           " AND h.operation = 'lighthousefill' ORDER BY h.num DESC LIMIT 1", -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    if(sqlite3_step(st) == SQLITE_ROW && sqlite3_column_int(st, 1))
    {
      const void *params = sqlite3_column_blob(st, 0);
      const char *name = params ? so->get_p(params, "file") : NULL;
      if(name && *name) file = g_strndup(name, 63);
    }
    sqlite3_finalize(st);
  }
  return file;
}

gboolean dt_bridge_set_fill(const int imgid, const char *file, char **err)
{
  if(_read_only) { _seterr(err, "server is --read-only: cannot change photo %d", imgid); return FALSE; }
  dt_develop_t dev;
  dt_dev_init(&dev, FALSE);
  dt_dev_load_image(&dev, imgid);
  dt_dev_pop_history_items_ext(&dev, dev.history_end);
  dt_iop_module_t *mod = dt_iop_get_module_by_op_priority(dev.iop, "lighthousefill", 0);
  char *name = mod ? mod->get_p(mod->params, "file") : NULL;
  if(!name)
  {
    dt_dev_cleanup(&dev);
    _seterr(err, "the AI remove module is not available");
    return FALSE;
  }
  memset(mod->params, 0, mod->params_size);
  g_strlcpy(name, file, 64);
  mod->enabled = TRUE;
  const int first_new = dev.history_end;
  dt_dev_add_history_item_ext(&dev, mod, TRUE, TRUE);
  _history_tidy(&dev, first_new);
  dt_database_start_transaction(darktable.db);
  dt_dev_write_history_ext(&dev, imgid);
  dt_database_release_transaction(darktable.db);
  dt_dev_cleanup(&dev);
  dt_image_cache_set_change_timestamp(imgid);
  dt_image_write_sidecar_file(imgid);
  dt_mipmap_cache_remove(imgid);
  return TRUE;
}

void dt_bridge_view_to_matte(const int imgid, double *x, double *y)
{
  if(!_frame_for_image(imgid)) return;
  float xy[2] = { (float)*x, (float)*y };
  _frame_pt_matte(TRUE, xy);
  *x = xy[0];
  *y = xy[1];
}

void dt_bridge_matte_to_view(const int imgid, double *x, double *y)
{
  if(!_frame_for_image(imgid)) return;
  float xy[2] = { (float)*x, (float)*y };
  _frame_pt_matte(FALSE, xy);
  *x = xy[0];
  *y = xy[1];
}

char *dt_bridge_get_history_json(int imgid, char **err)
{
  // an empty array would otherwise read as "this image has no edits"
  if(!_require_image(imgid, "get_history", err)) return NULL;
  _history_repair((dt_imgid_t)imgid);

  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_stmt *st = NULL;
  const char *q = "SELECT num, operation, op_params, module, enabled, multi_priority, multi_name, blendop_params"
                  " FROM main.history WHERE imgid = ?1"
                  "   AND num < IFNULL((SELECT history_end FROM main.images WHERE id = ?1), 2147483647)"
                  " ORDER BY num";
  if(!db || sqlite3_prepare_v2(db, q, -1, &st, NULL) != SQLITE_OK)
  {
    _seterr(err, "could not query history");
    return NULL;
  }
  sqlite3_bind_int(st, 1, imgid);

  // where each module runs; the history's own `num` is the order edits were
  // made, a different thing entirely
  GList *order_list = dt_ioppr_get_iop_order_list((dt_imgid_t)imgid, FALSE);

  // the picture's own white, for the temperature as the clients show it
  _slider_ctx_t ctx = { 0.f, 0.f, 0, FALSE };
  ctx.sideways = _sideways((dt_imgid_t)imgid);
  float own_white = 0.f;
  const dt_image_t *imgs = dt_image_cache_get((dt_imgid_t)imgid, 'r');
  if(imgs)
  {
    ctx.as_shot = own_white = _as_shot_cct(imgs);
    ctx.exposure_default = _default_exposure(imgs, 0);
    ctx.valid = TRUE;
    dt_image_cache_read_release(imgs);
  }

  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  while(sqlite3_step(st) == SQLITE_ROW)
  {
    const int num = sqlite3_column_int(st, 0);
    const char *op = (const char *)sqlite3_column_text(st, 1);
    const void *blob = sqlite3_column_blob(st, 2);
    const int blen = sqlite3_column_bytes(st, 2);
    const int version = sqlite3_column_int(st, 3);
    const int enabled = sqlite3_column_int(st, 4);
    const int mp = sqlite3_column_int(st, 5);
    const char *mname = (const char *)sqlite3_column_text(st, 6);

    json_builder_begin_object(b);
    json_builder_set_member_name(b, "num");
    json_builder_add_int_value(b, num);
    json_builder_set_member_name(b, "operation");
    json_builder_add_string_value(b, op ? op : "");
    json_builder_set_member_name(b, "version");
    json_builder_add_int_value(b, version);
    json_builder_set_member_name(b, "enabled");
    json_builder_add_boolean_value(b, enabled != 0);
    json_builder_set_member_name(b, "iop_order");
    json_builder_add_int_value(b, dt_ioppr_get_iop_order(order_list, op ? op : "", mp));
    json_builder_set_member_name(b, "multi_priority");
    json_builder_add_int_value(b, mp);
    if(mname && *mname)
    {
      json_builder_set_member_name(b, "multi_name");
      json_builder_add_string_value(b, mname);
    }

    // decode fields when the stored blob matches the module's current layout
    dt_iop_module_so_t *so = op ? dt_iop_get_module_so(op) : NULL;
    if(so && so->have_introspection && so->get_introspection && so->get_p)
    {
      dt_introspection_t *intro = so->get_introspection();
      if(blob && (size_t)blen == intro->size && version == intro->params_version)
      {
        json_builder_set_member_name(b, "fields");
        ctx.multi_priority = mp;
        ctx.as_shot = mp > 0 ? PIPE_WHITE_CCT : own_white;
        if(_write_fields_object(so, blob, b, &ctx))
        {
          json_builder_set_member_name(b, "partial");
          json_builder_add_boolean_value(b, TRUE);
        }
      }
    }
    if(op && !g_strcmp0(op, "rgbcurve") && blob && (size_t)blen >= sizeof(_rgbcurve_head_t))
    {
      const _rgbcurve_head_t *h = blob;
      json_builder_set_member_name(b, "curves");
      json_builder_begin_array(b);
      for(int ch = 0; ch < 3; ch++)
      {
        if(h->num_nodes[ch] < 2 || h->num_nodes[ch] > 20) continue;
        json_builder_begin_object(b);
        json_builder_set_member_name(b, "channel");
        json_builder_add_int_value(b, ch);
        json_builder_set_member_name(b, "mode");
        json_builder_add_string_value(b, h->autoscale == 1 ? "independent" : "linked");
        json_builder_set_member_name(b, "type");
        json_builder_add_string_value(b, h->type[ch] == 0 ? "cubic" : h->type[ch] == 1 ? "catmull" : "monotone");
        json_builder_set_member_name(b, "nodes");
        json_builder_begin_array(b);
        for(int i = 0; i < h->num_nodes[ch]; i++)
        {
          json_builder_begin_array(b);
          json_builder_add_double_value(b, h->nodes[ch][i].x);
          json_builder_add_double_value(b, h->nodes[ch][i].y);
          json_builder_end_array(b);
        }
        json_builder_end_array(b);
        json_builder_end_object(b);
      }
      json_builder_end_array(b);
    }
    _history_mask_json(db, imgid, num, sqlite3_column_blob(st, 7), sqlite3_column_bytes(st, 7), b);
    if(op && !strcmp(op, "retouch")) _history_spots_json(db, imgid, num, blob, blen, b);
    json_builder_end_object(b);
  }
  sqlite3_finalize(st);
  if(!_history_as_stored) _frame_close();
  dt_ioppr_iop_order_list_free(order_list);
  json_builder_end_array(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// ---------------------------------------------------------------------------
// configuration (read only)
// ---------------------------------------------------------------------------

static const char *_confgen_type_name(const dt_confgen_type_t t)
{
  switch(t)
  {
    case DT_INT:    return "int";
    case DT_INT64:  return "int64";
    case DT_FLOAT:  return "float";
    case DT_BOOL:   return "bool";
    case DT_PATH:   return "path";
    case DT_ENUM:   return "enum";
    case DT_STRING:
    default:        return "string";
  }
}

// one entry: the live value plus whatever darktableconfig.xml.in declares about
// it, so a caller can tell a changed setting from a default and see what a key
// is allowed to hold
static void _conf_entry(JsonBuilder *b, const char *key)
{
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "key");
  json_builder_add_string_value(b, key);

  gchar *val = dt_conf_get_string(key);
  json_builder_set_member_name(b, "value");
  json_builder_add_string_value(b, val ? val : "");
  g_free(val);

  if(dt_confgen_exists(key))
  {
    json_builder_set_member_name(b, "type");
    json_builder_add_string_value(b, _confgen_type_name(dt_confgen_type(key)));

    const char *def = dt_confgen_get(key, DT_DEFAULT);
    if(def)
    {
      json_builder_set_member_name(b, "default");
      json_builder_add_string_value(b, def);
    }
    if(dt_confgen_value_exists(key, DT_MIN))
    {
      json_builder_set_member_name(b, "min");
      json_builder_add_string_value(b, dt_confgen_get(key, DT_MIN));
    }
    if(dt_confgen_value_exists(key, DT_MAX))
    {
      json_builder_set_member_name(b, "max");
      json_builder_add_string_value(b, dt_confgen_get(key, DT_MAX));
    }
    if(dt_confgen_type(key) == DT_ENUM)
    {
      // "[a][b][c]" as stored; split the same way the preferences dialog does
      // (gui/preferences.c), so a value containing ']' fails identically there
      const char *vals = dt_confgen_get(key, DT_VALUES);
      json_builder_set_member_name(b, "values");
      json_builder_begin_array(b);
      while(vals && *vals++ == '[' && *vals)
      {
        const char *end = strchr(vals, ']');
        if(!end) break;
        gchar *item = g_strndup(vals, end - vals);
        json_builder_add_string_value(b, item);
        g_free(item);
        vals = end + 1;
      }
      json_builder_end_array(b);
    }
  }
  json_builder_end_object(b);
}

char *dt_bridge_get_metadata_json(int imgid, char **err)
{
  if(!_require_image(imgid, "get_metadata", err)) return NULL;

  const dt_image_t *img = dt_image_cache_get((dt_imgid_t)imgid, 'r');
  if(!img)
  {
    _seterr(err, "get_metadata: no image %d", imgid);
    return NULL;
  }

  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);

  json_builder_set_member_name(b, "imgid");
  json_builder_add_int_value(b, imgid);
  json_builder_set_member_name(b, "filename");
  json_builder_add_string_value(b, img->filename);

  json_builder_set_member_name(b, "camera");
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "maker");
  json_builder_add_string_value(b, img->exif_maker);
  json_builder_set_member_name(b, "model");
  json_builder_add_string_value(b, img->exif_model);
  json_builder_set_member_name(b, "lens");
  json_builder_add_string_value(b, img->exif_lens);
  json_builder_end_object(b);

  json_builder_set_member_name(b, "exif");
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "iso");
  json_builder_add_double_value(b, img->exif_iso);
  json_builder_set_member_name(b, "exposure");
  json_builder_add_double_value(b, img->exif_exposure);
  json_builder_set_member_name(b, "aperture");
  json_builder_add_double_value(b, img->exif_aperture);
  json_builder_set_member_name(b, "focal_length");
  json_builder_add_double_value(b, img->exif_focal_length);
  json_builder_set_member_name(b, "exposure_bias");
  json_builder_add_double_value(b, img->exif_exposure_bias);
  json_builder_set_member_name(b, "focus_distance");
  json_builder_add_double_value(b, img->exif_focus_distance);
  if(img->exif_datetime_taken)
  {
    char dt[DT_DATETIME_LENGTH] = { 0 };
    if(dt_datetime_gtimespan_to_exif(dt, sizeof(dt), img->exif_datetime_taken))
    {
      json_builder_set_member_name(b, "datetime_taken");
      json_builder_add_string_value(b, dt);
    }
  }
  if(*img->exif_whitebalance)
  {
    json_builder_set_member_name(b, "white_balance");
    json_builder_add_string_value(b, img->exif_whitebalance);
  }
  if(*img->exif_exposure_program)
  {
    json_builder_set_member_name(b, "exposure_program");
    json_builder_add_string_value(b, img->exif_exposure_program);
  }
  if(*img->exif_metering_mode)
  {
    json_builder_set_member_name(b, "metering_mode");
    json_builder_add_string_value(b, img->exif_metering_mode);
  }
  if(*img->exif_flash)
  {
    json_builder_set_member_name(b, "flash");
    json_builder_add_string_value(b, img->exif_flash);
  }
  json_builder_end_object(b);

  // rawprepare fills these on first load, so they are zero until the image has
  // been through the pipe once. omitted rather than reported as zero, which
  // would read as a real black point of 0 and a sensor with no range at all
  if(img->raw_white_point > 0)
  {
    json_builder_set_member_name(b, "raw");
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "black_level");
    json_builder_add_int_value(b, img->raw_black_level);
    json_builder_set_member_name(b, "white_point");
    json_builder_add_int_value(b, img->raw_white_point);
    json_builder_set_member_name(b, "black_level_separate");
    json_builder_begin_array(b);
    for(int i = 0; i < 4; i++)
      json_builder_add_int_value(b, img->raw_black_level_separate[i]);
    json_builder_end_array(b);
    json_builder_end_object(b);
  }

  json_builder_set_member_name(b, "dimensions");
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "width");
  json_builder_add_int_value(b, img->width);
  json_builder_set_member_name(b, "height");
  json_builder_add_int_value(b, img->height);
  json_builder_set_member_name(b, "final_width");
  json_builder_add_int_value(b, img->final_width);
  json_builder_set_member_name(b, "final_height");
  json_builder_add_int_value(b, img->final_height);
  json_builder_end_object(b);

  json_builder_end_object(b);
  dt_image_cache_read_release(img);

  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

char *dt_bridge_get_conf_json(const char *key, char **err)
{
  if(!key || !*key) { _seterr(err, "get_conf: need 'key'"); return NULL; }
  if(!dt_conf_key_exists(key) && !dt_confgen_exists(key))
  {
    _seterr(err, "get_conf: no such key '%s'", key);
    return NULL;
  }
  JsonBuilder *b = json_builder_new();
  _conf_entry(b, key);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

char *dt_bridge_list_conf_json(const char *prefix)
{
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);

  // only the declared keys: darktablerc also holds window geometry and other
  // runtime scribble that tells a caller nothing
  if(darktable.conf && darktable.conf->x_confgen)
  {
    GList *keys = g_hash_table_get_keys(darktable.conf->x_confgen);
    keys = g_list_sort(keys, (GCompareFunc)g_strcmp0);
    for(GList *k = keys; k; k = g_list_next(k))
    {
      const char *name = (const char *)k->data;
      if(prefix && *prefix && !g_str_has_prefix(name, prefix)) continue;
      _conf_entry(b, name);
    }
    g_list_free(keys);
  }

  json_builder_end_array(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

char *dt_bridge_list_styles_json(const char *filter, int limit)
{
  // dt_styles_get_list() wraps the filter in '%...%' and matches name or
  // description (styles.c:1239), so this is a substring search, not a prefix
  GList *styles = dt_styles_get_list(filter ? filter : "");
  const guint total = g_list_length(styles);

  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  // a catalog of several hundred styles runs to tens of kilobytes, so say how
  // many matched: a truncated array is otherwise indistinguishable from a
  // complete one
  json_builder_set_member_name(b, "total");
  json_builder_add_int_value(b, total);
  json_builder_set_member_name(b, "styles");
  json_builder_begin_array(b);
  int n = 0;
  for(GList *s = styles; s; s = g_list_next(s))
  {
    if(limit > 0 && n++ >= limit) break;
    dt_style_t *st = (dt_style_t *)s->data;
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "name");
    json_builder_add_string_value(b, st->name ? st->name : "");
    json_builder_set_member_name(b, "description");
    json_builder_add_string_value(b, st->description ? st->description : "");
    json_builder_end_object(b);
  }
  g_list_free_full(styles, dt_style_free);
  json_builder_end_array(b);
  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// ---------------------------------------------------------------------------
// selection: rating and color labels
// ---------------------------------------------------------------------------

// JSON array of image ids -> GList, rejecting anything the library does not hold
static GList *_imgids_from_json(JsonArray *arr, char **err)
{
  if(!arr || json_array_get_length(arr) == 0)
  {
    _seterr(err, "need a non-empty 'imgids' array");
    return NULL;
  }
  GList *l = NULL;
  const guint n = json_array_get_length(arr);
  for(guint i = 0; i < n; i++)
  {
    const dt_imgid_t id = (dt_imgid_t)json_array_get_int_element(arr, i);
    // must exist, not merely look plausible: the image cache hands back a blank
    // entry for any positive id and leaks its read lock doing so
    if(!dt_is_valid_imgid(id) || !_image_exists(id))
    {
      _seterr(err, "imgids[%u]: no image with imgid %d", i, id);
      g_list_free(l);
      return NULL;
    }
    l = g_list_prepend(l, GINT_TO_POINTER(id));
  }
  return g_list_reverse(l);
}

// write the .xmp sidecar of each photo beside its original, which the engine otherwise never does. the setting that
// switches sidecars off is lifted for the writes and put back
char *dt_bridge_write_sidecars_json(void *imgids_jsonarray, char **err)
{
  GList *l = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!l) return NULL;
  gchar *saved = g_strdup(dt_conf_get_string_const("write_sidecar_files"));
  dt_conf_set_string("write_sidecar_files", "on import");   // always write, edited or not
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "written");
  json_builder_begin_array(b);
  for(GList *i = l; i; i = g_list_next(i))
  {
    const dt_imgid_t id = GPOINTER_TO_INT(i->data);
    char path[PATH_MAX] = { 0 };
    gboolean from_cache = FALSE;
    dt_image_full_path(id, path, sizeof(path), &from_cache);
    if(!g_file_test(path, G_FILE_TEST_EXISTS)) continue;      // the original is not there: nothing to put a sidecar beside
    dt_image_write_sidecar_file(id);
    gchar *xmp = g_strconcat(path, ".xmp", NULL);
    if(g_file_test(xmp, G_FILE_TEST_EXISTS)) json_builder_add_string_value(b, xmp);
    g_free(xmp);
  }
  json_builder_end_array(b);
  json_builder_end_object(b);
  dt_conf_set_string("write_sidecar_files", saved ? saved : "never");
  g_free(saved);
  g_list_free(l);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

char *dt_bridge_copy_with_edits_json(void *imgids_jsonarray, const char *destination, char **err)
{
  if(!destination || !*destination || !g_path_is_absolute(destination))
  {
    _seterr(err, "copy_with_edits: 'destination' must be a full folder path");
    return NULL;
  }
  if(g_mkdir_with_parents(destination, 0755))
  {
    _seterr(err, "copy_with_edits: cannot make the folder '%s'", destination);
    return NULL;
  }
  GList *l = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!l) return NULL;
  // source file -> the name it was given in the folder, so a photo and its virtual copies share one file
  GHashTable *copied = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
  int n_files = 0, n_edits = 0, n_skipped = 0;
  for(GList *i = l; i; i = g_list_next(i))
  {
    const dt_imgid_t id = GPOINTER_TO_INT(i->data);
    char path[PATH_MAX] = { 0 };
    gboolean from_cache = FALSE;
    dt_image_full_path(id, path, sizeof(path), &from_cache);
    if(!g_file_test(path, G_FILE_TEST_IS_REGULAR))
    {
      n_skipped++;
      continue;
    }
    const char *name = g_hash_table_lookup(copied, path);
    if(!name)
    {
      // two shots of the same name from different folders must not overwrite each other, nor anything already there
      gchar *base = g_path_get_basename(path);
      const char *dot = strrchr(base, '.');
      const int stem = dot ? (int)(dot - base) : (int)strlen(base);
      gchar *free_name = g_strdup(base);
      for(int n = 2; ; n++)
      {
        gchar *at = g_build_filename(destination, free_name, NULL);
        const gboolean taken = g_file_test(at, G_FILE_TEST_EXISTS);
        g_free(at);
        if(!taken) break;
        g_free(free_name);
        free_name = g_strdup_printf("%.*s-%d%s", stem, base, n, dot ? dot : "");
      }
      g_free(base);
      gboolean did = FALSE;
      gchar *to = _ingest_copy(path, destination, free_name, &did, err);
      if(!to)
      {
        g_free(free_name);
        g_hash_table_destroy(copied);
        g_list_free(l);
        return NULL;
      }
      g_free(to);
      n_files++;
      g_hash_table_insert(copied, g_strdup(path), free_name);
      name = free_name;
    }
    int version = 0;
    const dt_image_t *img = dt_image_cache_get(id, 'r');
    if(img)
    {
      version = img->version;
      dt_image_cache_read_release(img);
    }
    // the names darktable looks for on import: photo.ext.xmp, and photo_01.ext.xmp for a virtual copy
    gchar *sidecar = NULL;
    const char *dot = strrchr(name, '.');
    if(version > 0 && dot)
      sidecar = g_strdup_printf("%s/%.*s_%02d%s.xmp", destination, (int)(dot - name), name, version, dot);
    else
      sidecar = g_strdup_printf("%s/%s.xmp", destination, name);
    if(!dt_exif_xmp_write(id, sidecar, TRUE)) n_edits++;
    g_free(sidecar);
    GPtrArray *mattes = _mattes_of(id);
    for(guint m = 0; m < mattes->len; m++)
    {
      char *from = dt_matte_path(g_ptr_array_index(mattes, m));
      gchar *to = g_build_filename(destination, DT_MATTE_DIR, g_ptr_array_index(mattes, m), NULL);
      if(g_file_test(from, G_FILE_TEST_IS_REGULAR)) _copy_if_absent(from, to);
      g_free(from);
      g_free(to);
    }
    g_ptr_array_free(mattes, TRUE);
  }
  g_hash_table_destroy(copied);
  g_list_free(l);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "photos");
  json_builder_add_int_value(b, n_files);
  json_builder_set_member_name(b, "edit_files");
  json_builder_add_int_value(b, n_edits);
  json_builder_set_member_name(b, "missing");
  json_builder_add_int_value(b, n_skipped);
  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

gboolean dt_bridge_set_rating(void *imgids_jsonarray, int rating,
                              gboolean reject, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot set a rating");
    return FALSE;
  }
  if(!reject && (rating < 0 || rating > 5))
  {
    _seterr(err, "rating must be 0-5; pass reject:true to reject");
    return FALSE;
  }

  GList *l = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!l) return FALSE;

  // reject is a flag beside the stars, not a rating value: DT_VIEW_REJECT is
  // what _ratings_apply_to_image() tests for, and it leaves the star count alone
  const int target = reject ? DT_VIEW_REJECT : rating;

  // ratings.c:_ratings_apply() toggles reject and one star back off when every
  // image already holds them, a keyboard affordance no API caller asked for.
  // dropping those images makes the call idempotent and stops the test passing
  GList *todo = NULL;
  for(GList *i = l; i; i = g_list_next(i))
    if(dt_ratings_get(GPOINTER_TO_INT(i->data)) != target)
      todo = g_list_prepend(todo, i->data);
  g_list_free(l);

  if(todo)
  {
    // one transaction for the lot: a commit per photo made thousands take seconds
    dt_database_start_transaction(darktable.db);
    dt_ratings_apply_on_list(todo, target, FALSE);
    dt_database_release_transaction(darktable.db);
    for(GList *i = todo; i; i = g_list_next(i))
      dt_image_write_sidecar_file(GPOINTER_TO_INT(i->data));
    g_list_free(todo);
  }
  return TRUE;
}

// the edit `stack` with its white balance replaced by the two slider values
static JsonArray *_stack_with_white_balance(JsonArray *stack, const double temperature, const double tint)
{
  JsonArray *out = json_array_new();
  for(guint i = 0; stack && i < json_array_get_length(stack); i++)
  {
    JsonNode *n = json_array_get_element(stack, i);
    if(JSON_NODE_HOLDS_OBJECT(n)
       && !g_strcmp0(json_object_get_string_member_with_default(json_node_get_object(n), "operation", ""),
                     "channelmixerrgb"))
      continue;
    json_array_add_element(out, json_node_copy(n));
  }
  JsonObject *params = json_object_new();
  json_object_set_string_member(params, "illuminant", "DT_ILLUMINANT_D");
  json_object_set_double_member(params, "rel_temperature", temperature);
  json_object_set_double_member(params, "rel_tint", tint);
  JsonObject *entry = json_object_new();
  json_object_set_string_member(entry, "operation", "channelmixerrgb");
  json_object_set_object_member(entry, "params", params);
  json_array_add_object_element(out, entry);
  return out;
}

// how far from grey the point comes out with these two settings: log(r/g) and log(b/g) of a small patch
static gboolean _cast_at(const int imgid, const double x, const double y, JsonArray *stack, const double temperature,
                         const double tint, double cast[2], char **err)
{
  JsonArray *with = _stack_with_white_balance(stack, temperature, tint);
  uint8_t *png = NULL;
  size_t len = 0;
  const gboolean ok = dt_bridge_preview_png(imgid, 512, with, FALSE, &png, &len, err);
  json_array_unref(with);
  if(!ok) return FALSE;

  png_image image = { 0 };
  image.version = PNG_IMAGE_VERSION;
  uint8_t *pixels = NULL;
  if(png_image_begin_read_from_memory(&image, png, len))
  {
    image.format = PNG_FORMAT_RGB;
    pixels = g_try_malloc(PNG_IMAGE_SIZE(image));
    if(pixels && !png_image_finish_read(&image, NULL, pixels, 0, NULL)) { g_free(pixels); pixels = NULL; }
  }
  g_free(png);
  if(!pixels)
  {
    png_image_free(&image);
    _seterr(err, "could not read the picture");
    return FALSE;
  }

  const int w = image.width, h = image.height;
  const int cx = CLAMP((int)(x * w), 0, w - 1), cy = CLAMP((int)(y * h), 0, h - 1);
  double sum[3] = { 0.0, 0.0, 0.0 };
  int n = 0;
  for(int j = MAX(cy - 3, 0); j <= MIN(cy + 3, h - 1); j++)
    for(int i = MAX(cx - 3, 0); i <= MIN(cx + 3, w - 1); i++, n++)
      for(int c = 0; c < 3; c++)
      {
        const double v = pixels[3 * ((size_t)j * w + i) + c] / 255.0;
        sum[c] += v <= 0.04045 ? v / 12.92 : pow((v + 0.055) / 1.055, 2.4);
      }
  g_free(pixels);
  const double r = sum[0] / n, g = sum[1] / n, b = sum[2] / n;
  if(MAX(r, MAX(g, b)) < 0.01 || MIN(r, MIN(g, b)) > 0.95)
  {
    _seterr(err, "that spot is too dark or blown out: pick something that should be grey or white");
    return FALSE;
  }
  cast[0] = log((r + 1e-4) / (g + 1e-4));
  cast[1] = log((b + 1e-4) / (g + 1e-4));
  return TRUE;
}

char *dt_bridge_pick_white_balance_json(int imgid, double x, double y, void *stack_jsonarray, char **err)
{
  // solve for the two settings: in mired (the even scale of color temperature) and tint, where a step does about the
  // same everywhere. The slopes are measured once and then corrected by each step taken (Broyden)
  JsonArray *stack = (JsonArray *)stack_jsonarray;
  const double base = 1e6 / REL_TEMPERATURE_NEUTRAL;
  const double warmest = 1e6 / 11000.0 - base, coolest = 1e6 / 2000.0 - base;
  double at[2] = { 0.0, 0.0 };      // mired off neutral, tint
  double cast[2], probe[2], slope[2][2];
  const double step[2] = { 25.0, 25.0 };
  if(!_cast_at(imgid, x, y, stack, REL_TEMPERATURE_NEUTRAL, 0.0, cast, err)) return NULL;
  for(int k = 0; k < 2; k++)
  {
    if(!_cast_at(imgid, x, y, stack, 1e6 / (base + (k == 0 ? step[0] : 0.0)), k == 1 ? step[1] : 0.0, probe, err))
      return NULL;
    for(int c = 0; c < 2; c++) slope[c][k] = (probe[c] - cast[c]) / step[k];
  }

  double best[2] = { at[0], at[1] }, best_off = hypot(cast[0], cast[1]);
  for(int round_ = 0; round_ < 6 && best_off > 0.012; round_++)
  {
    const double det = slope[0][0] * slope[1][1] - slope[0][1] * slope[1][0];
    if(fabs(det) < 1e-12) break;
    double next[2] = { at[0] - (slope[1][1] * cast[0] - slope[0][1] * cast[1]) / det,
                       at[1] - (slope[0][0] * cast[1] - slope[1][0] * cast[0]) / det };
    next[0] = CLAMP(next[0], warmest, coolest);
    next[1] = CLAMP(next[1], -TINT_LIMIT, TINT_LIMIT);
    const double move[2] = { next[0] - at[0], next[1] - at[1] };
    const double moved = move[0] * move[0] + move[1] * move[1];
    if(moved < 0.25) break;
    double got[2];
    if(!_cast_at(imgid, x, y, stack, 1e6 / (base + next[0]), next[1], got, err)) return NULL;
    for(int c = 0; c < 2; c++)
    {
      const double miss = got[c] - cast[c] - (slope[c][0] * move[0] + slope[c][1] * move[1]);
      for(int k = 0; k < 2; k++) slope[c][k] += miss * move[k] / moved;
      cast[c] = got[c];
      at[c] = next[c];
    }
    if(hypot(cast[0], cast[1]) < best_off)
    {
      best_off = hypot(cast[0], cast[1]);
      best[0] = at[0];
      best[1] = at[1];
    }
  }
  return g_strdup_printf("{\"rel_temperature\":%d,\"rel_tint\":%d}",
                         (int)(round(1e6 / (base + best[0]) / 50.0) * 50.0), (int)round(best[1]));
}

// a white balance preset (a light's color temperature) as the slider values that give it on this photo
char *dt_bridge_white_balance_preset_json(int imgid, double kelvin, double tint, char **err)
{
  const dt_image_t *img = dt_image_cache_get(imgid, 'r');
  if(!img)
  {
    _seterr(err, "pick_white_balance: no image %d", imgid);
    return NULL;
  }
  const float as_shot = _as_shot_cct(img);
  dt_image_cache_read_release(img);
  // 0 asks for the picture as shot
  double rel = REL_TEMPERATURE_NEUTRAL;
  if(kelvin > 0.0) rel = _abs_to_rel_temperature(CLAMP(kelvin, 2000.0, 25000.0), as_shot);
  return g_strdup_printf("{\"rel_temperature\":%d,\"rel_tint\":%d}", (int)(round(CLAMP(rel, 2000.0, 11000.0) / 50.0) * 50.0),
                         (int)round(kelvin > 0.0 ? CLAMP(tint, -TINT_LIMIT, TINT_LIMIT) : 0.0));
}

// the new file name of a photo, without its folder; NULL when the pattern leaves nothing usable
static gchar *_renamed(const char *pattern, const dt_imgid_t id, const int seq)
{
  const dt_image_t *img = dt_image_cache_get(id, 'r');
  if(!img) return NULL;
  gchar *file = g_strdup(img->filename);
  char taken[DT_DATETIME_LENGTH] = { 0 };
  const gboolean dated = img->exif_datetime_taken
                         && dt_datetime_gtimespan_to_exif(taken, sizeof(taken), img->exif_datetime_taken);
  dt_image_cache_read_release(img);

  const char *dot = strrchr(file, '.');
  gchar *stem = dot ? g_strndup(file, dot - file) : g_strdup(file);
  // "YYYY:MM:DD HH:MM:SS"; a photo without a capture time gets zeros rather than a made-up day
  gchar *year = dated ? g_strndup(taken, 4) : g_strdup("0000");
  gchar *month = dated ? g_strndup(taken + 5, 2) : g_strdup("00");
  gchar *day = dated ? g_strndup(taken + 8, 2) : g_strdup("00");
  gchar *date = g_strdup_printf("%s-%s-%s", year, month, day);
  gchar *number = g_strdup_printf("%04d", seq);
  const char *keys[] = { "{name}", "{seq}", "{date}", "{year}", "{month}", "{day}" };
  const char *vals[] = { stem, number, date, year, month, day };
  GString *out = g_string_new(NULL);
  for(const char *p = pattern; *p;)
  {
    gboolean hit = FALSE;
    for(int k = 0; k < 6 && !hit; k++)
      if(g_str_has_prefix(p, keys[k]))
      {
        g_string_append(out, vals[k]);
        p += strlen(keys[k]);
        hit = TRUE;
      }
    if(!hit) g_string_append_c(out, *p++);
  }
  const gboolean usable = out->len && out->str[0] != '.';
  if(dot) g_string_append(out, dot);      // the format is what it is, whatever the pattern says
  g_free(file); g_free(stem); g_free(year); g_free(month); g_free(day); g_free(date); g_free(number);
  return g_string_free(out, !usable);
}

static char *_ids_reply(const char *key, JsonArray *ids)
{
  JsonObject *o = json_object_new();
  json_object_set_array_member(o, key, ids);
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, o);
  char *out = json_to_string(n, FALSE);
  json_node_unref(n);
  return out;
}

static char *_versions_dir(const int imgid);

char *dt_bridge_rename_images_json(JsonArray *ids, const char *pattern, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot rename");
    return NULL;
  }
  // characters no file name may hold on one of the systems a library moves between
  if(!pattern || !*pattern || strpbrk(pattern, "/\\:*?\"<>|"))
  {
    _seterr(err, "rename_images: the pattern must be a file name without / \\ : * ? \" < > |");
    return NULL;
  }
  GList *imgs = _imgids_from_json(ids, err);
  if(!imgs) return NULL;

  // every name is checked before the first file is touched
  GPtrArray *names = g_ptr_array_new_with_free_func(g_free);
  GHashTable *files = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
  GHashTable *targets = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, NULL);
  int seq = 0;
  gboolean bad = FALSE;
  for(const GList *l = imgs; l && !bad; l = g_list_next(l))
  {
    const dt_imgid_t id = GPOINTER_TO_INT(l->data);
    gchar path[PATH_MAX] = { 0 };
    dt_image_full_path(id, path, sizeof(path), NULL);
    gchar *name = NULL;
    // another version of a file already listed moves with it
    if(!g_hash_table_contains(files, path))
    {
      g_hash_table_add(files, g_strdup(path));
      name = _renamed(pattern, id, ++seq);
      gchar *dir = g_path_get_dirname(path);
      gchar *to = name ? g_build_filename(dir, name, NULL) : NULL;
      gchar *lower = to ? g_utf8_strdown(to, -1) : NULL;
      if(!to || strlen(name) >= DT_MAX_FILENAME_LEN)
        _seterr(err, "rename_images: the pattern gives no usable file name"), bad = TRUE;
      else if(!g_file_test(path, G_FILE_TEST_EXISTS))
        _seterr(err, "rename_images: %s cannot be found", path), bad = TRUE;
      else if(strcmp(path, to) && g_file_test(to, G_FILE_TEST_EXISTS))
        _seterr(err, "rename_images: %s already exists, nothing was renamed", name), bad = TRUE;
      else if(g_hash_table_contains(targets, lower))
        _seterr(err, "rename_images: two photos would both be called %s; add {seq}", name), bad = TRUE;
      else
        g_hash_table_add(targets, g_strdup(lower));
      if(!bad && !strcmp(path, to)) g_clear_pointer(&name, g_free);   // already called that
      g_free(dir);
      g_free(to);
      g_free(lower);
    }
    g_ptr_array_add(names, name);
  }

  // saved versions are kept in a folder named after the photo, for every version of a file
  GArray *vers = g_array_new(FALSE, FALSE, sizeof(int));
  GPtrArray *vdirs = g_ptr_array_new_with_free_func(g_free);
  for(const GList *l = imgs; l && !bad; l = g_list_next(l))
  {
    sqlite3_stmt *st = NULL;
    if(sqlite3_prepare_v2(dt_database_get(darktable.db),
                          "SELECT o.id FROM main.images AS o, main.images AS i"
                          " WHERE i.id = ?1 AND o.film_id = i.film_id AND o.filename = i.filename", -1, &st, NULL) != SQLITE_OK)
      continue;
    sqlite3_bind_int(st, 1, GPOINTER_TO_INT(l->data));
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      const int v = sqlite3_column_int(st, 0);
      char *dir = _versions_dir(v);
      if(dir && g_file_test(dir, G_FILE_TEST_IS_DIR))
      {
        g_array_append_val(vers, v);
        g_ptr_array_add(vdirs, g_steal_pointer(&dir));
      }
      g_free(dir);
    }
    sqlite3_finalize(st);
  }

  JsonArray *renamed = json_array_new();
  int i = 0;
  for(const GList *l = imgs; l && !bad; l = g_list_next(l), i++)
  {
    const dt_imgid_t id = GPOINTER_TO_INT(l->data);
    const char *name = g_ptr_array_index(names, i);
    if(!name) continue;
    const dt_image_t *img = dt_image_cache_get(id, 'r');
    if(!img) continue;
    const dt_filmid_t film = img->film_id;
    dt_image_cache_read_release(img);
    if(dt_image_rename(id, film, name))
      _seterr(err, "rename_images: could not rename to %s after %u photos", name, json_array_get_length(renamed)), bad = TRUE;
    else
      json_array_add_int_element(renamed, id);
  }
  // also after a failure part way: those renamed before it keep their versions
  for(guint v = 0; v < vers->len; v++)
  {
    char *now = _versions_dir(g_array_index(vers, int, v));
    const char *was = g_ptr_array_index(vdirs, v);
    if(now && strcmp(now, was) && g_rename(was, now)) dt_print(DT_DEBUG_ALWAYS, "[lighthouse] could not move %s", was);
    g_free(now);
  }
  g_array_free(vers, TRUE);
  g_ptr_array_free(vdirs, TRUE);
  g_list_free(imgs);
  g_ptr_array_free(names, TRUE);
  g_hash_table_destroy(files);
  g_hash_table_destroy(targets);
  if(bad)
  {
    json_array_unref(renamed);
    return NULL;
  }
  return _ids_reply("renamed", renamed);
}

char *dt_bridge_move_images_json(void *ids, const char *folder, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot move photos");
    return NULL;
  }
  if(!folder || !*folder || !g_path_is_absolute(folder))
  {
    _seterr(err, "move_images: 'folder' must be a full folder path");
    return NULL;
  }
  if(g_mkdir_with_parents(folder, 0755))
  {
    _seterr(err, "move_images: cannot make the folder '%s'", folder);
    return NULL;
  }
  GList *l = _imgids_from_json(ids, err);
  if(!l) return NULL;
  GFile *place = g_file_new_for_path(folder);     // which also tidies "..", doubled and trailing separators
  gchar *target = g_file_get_path(place);
  g_object_unref(place);
  dt_film_t film;
  dt_film_init(&film);  // holds a mutex; dt_film_new() does not set it up
  const dt_filmid_t filmid = dt_film_new(&film, target);
  dt_film_cleanup(&film);
  JsonArray *moved = json_array_new();
  int failed = 0;
  for(GList *i = l; i && dt_is_valid_filmid(filmid); i = g_list_next(i))
  {
    const dt_imgid_t id = GPOINTER_TO_INT(i->data);
    char path[PATH_MAX] = { 0 };
    gboolean from_cache = FALSE;
    dt_image_full_path(id, path, sizeof(path), &from_cache);
    gchar *dir = g_path_get_dirname(path);
    // already there, which a virtual copy is once its photo has been moved
    const gboolean there = !g_strcmp0(dir, target);
    g_free(dir);
    // the engine's move never writes over a file that is already in the folder
    if(!there && (!g_file_test(path, G_FILE_TEST_IS_REGULAR) || dt_image_move(id, filmid)))
      failed++;
    else
      json_array_add_int_element(moved, id);
  }
  g_list_free(l);
  g_free(target);
  if(!dt_is_valid_filmid(filmid))
  {
    json_array_unref(moved);
    _seterr(err, "move_images: could not add the folder '%s' to the library", folder);
    return NULL;
  }
  // forget folders that hold no photo any more. not dt_film_remove_empty(), which deletes the emptied folder from disk
  sqlite3_exec(dt_database_get(darktable.db),
               "DELETE FROM main.film_rolls WHERE id NOT IN (SELECT film_id FROM main.images WHERE film_id IS NOT NULL)",
               NULL, NULL, NULL);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "moved");
  JsonNode *node = json_node_new(JSON_NODE_ARRAY);
  json_node_take_array(node, moved);
  json_builder_add_value(b, node);
  json_builder_set_member_name(b, "failed");
  json_builder_add_int_value(b, failed);
  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

char *dt_bridge_set_capture_time_json(JsonArray *ids, const char *to, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot change capture times");
    return NULL;
  }
  int y, mo, d, h, mi, sec;
  GDateTime *check = to && sscanf(to, "%d-%d-%d %d:%d:%d", &y, &mo, &d, &h, &mi, &sec) == 6
                       ? g_date_time_new_utc(y, mo, d, h, mi, sec) : NULL;
  if(!check || y < 1800)
  {
    if(check) g_date_time_unref(check);
    _seterr(err, "set_capture_time: 'to' must be a date and time like 2024-05-31 14:05:00");
    return NULL;
  }
  g_date_time_unref(check);
  GList *imgs = _imgids_from_json(ids, err);
  if(!imgs) return NULL;

  char exif[DT_DATETIME_LENGTH] = { 0 };
  snprintf(exif, sizeof(exif), "%04d:%02d:%02d %02d:%02d:%02d", y, mo, d, h, mi, sec);
  const GTimeSpan target = dt_datetime_exif_to_gtimespan(exif);
  GTimeSpan shift = 0;
  gboolean have_shift = FALSE;
  JsonArray *changed = json_array_new();
  for(const GList *l = imgs; l; l = g_list_next(l))
  {
    const dt_imgid_t id = GPOINTER_TO_INT(l->data);
    dt_image_t *img = dt_image_cache_get(id, 'w');
    if(!img) continue;
    if(!have_shift && img->exif_datetime_taken)
    {
      shift = target - img->exif_datetime_taken;
      have_shift = TRUE;
    }
    img->exif_datetime_taken = img->exif_datetime_taken ? img->exif_datetime_taken + shift : target;
    dt_image_cache_write_release_info(img, DT_IMAGE_CACHE_SAFE, "set_capture_time");
    json_array_add_int_element(changed, id);
  }
  g_list_free(imgs);
  return _ids_reply("changed", changed);
}

// the crop box of an image as saved, FALSE when it has none
static gboolean _saved_crop(const int imgid, double box[4])
{
  char *err = NULL;
  char *json = dt_bridge_get_history_json(imgid, &err);
  g_free(err);
  if(!json) return FALSE;
  gboolean found = FALSE;
  JsonNode *root = json_from_string(json, NULL);
  g_free(json);
  if(root && JSON_NODE_HOLDS_ARRAY(root))
  {
    JsonArray *h = json_node_get_array(root);
    for(guint i = 0; i < json_array_get_length(h); i++)
    {
      JsonObject *o = json_array_get_object_element(h, i);
      if(g_strcmp0(json_object_get_string_member_with_default(o, "operation", ""), "crop")
         || json_object_get_int_member_with_default(o, "multi_priority", 0) != 0)
        continue;
      JsonObject *f = json_object_has_member(o, "fields") ? json_object_get_object_member(o, "fields") : NULL;
      // the last entry of a module wins
      found = f && json_object_get_boolean_member_with_default(o, "enabled", FALSE);
      if(found)
      {
        box[0] = json_object_get_double_member_with_default(f, "cx", 0.0);
        box[1] = json_object_get_double_member_with_default(f, "cy", 0.0);
        box[2] = json_object_get_double_member_with_default(f, "cw", 1.0);
        box[3] = json_object_get_double_member_with_default(f, "ch", 1.0);
      }
    }
  }
  if(root) json_node_unref(root);
  return found;
}

char *dt_bridge_transform_images_json(JsonArray *ids, const char *op, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot turn photos");
    return NULL;
  }
  const char *ops[] = { "rotate_left", "rotate_right", "flip_horizontal", "flip_vertical", "lens_on", "lens_off" };
  int which = -1;
  for(int i = 0; op && i < 6; i++)
    if(!strcmp(op, ops[i])) which = i;
  if(which < 0)
  {
    _seterr(err, "op must be rotate_left, rotate_right, flip_horizontal, flip_vertical, lens_on or lens_off");
    return NULL;
  }
  GList *imgs = _imgids_from_json(ids, err);
  if(!imgs) return NULL;

  JsonArray *changed = json_array_new(), *failed = json_array_new();
  for(const GList *l = imgs; l; l = g_list_next(l))
  {
    const dt_imgid_t id = GPOINTER_TO_INT(l->data);
    if(which >= 4)
    {
      // the lens module works out the camera and lens from the file by itself
      JsonArray *stack = json_array_new();
      JsonObject *entry = json_object_new();
      json_object_set_string_member(entry, "operation", "lens");
      json_object_set_boolean_member(entry, "enabled", which == 4);
      json_array_add_object_element(stack, entry);
      char *why = NULL;
      if(dt_bridge_commit_edit(id, stack, &why))
        json_array_add_int_element(changed, id);
      else
      {
        JsonObject *f = json_object_new();
        json_object_set_int_member(f, "imgid", id);
        json_object_set_string_member(f, "error", why ? why : "could not change its lens correction");
        json_array_add_object_element(failed, f);
      }
      g_free(why);
      json_array_unref(stack);
      continue;
    }
    // the flags act before the axes are swapped, so what is mirrored on screen depends on the swap
    int o = dt_image_get_orientation(id);
    const int across = (o & ORIENTATION_SWAP_XY) ? ORIENTATION_FLIP_Y : ORIENTATION_FLIP_X;
    const int down = (o & ORIENTATION_SWAP_XY) ? ORIENTATION_FLIP_X : ORIENTATION_FLIP_Y;
    if(which == 0) o = (o ^ across) ^ ORIENTATION_SWAP_XY;
    else if(which == 1) o = (o ^ down) ^ ORIENTATION_SWAP_XY;
    else o ^= (which == 2) ? across : down;

    JsonArray *stack = json_array_new();
    JsonObject *params = json_object_new(), *entry = json_object_new();
    json_object_set_int_member(params, "orientation", o);
    json_object_set_string_member(entry, "operation", "flip");
    json_object_set_object_member(entry, "params", params);
    json_array_add_object_element(stack, entry);

    double b[4];
    if(_saved_crop(id, b))
    {
      const double l0 = b[0], t = b[1], r = b[2], d = b[3];
      const double turned[4][4] = { { t, 1 - r, d, 1 - l0 }, { 1 - d, l0, 1 - t, r },
                                    { 1 - r, t, 1 - l0, d }, { l0, 1 - d, r, 1 - t } };
      JsonObject *cp = json_object_new(), *ce = json_object_new();
      const char *names[4] = { "cx", "cy", "cw", "ch" };
      for(int k = 0; k < 4; k++) json_object_set_double_member(cp, names[k], turned[which][k]);
      json_object_set_string_member(ce, "operation", "crop");
      json_object_set_object_member(ce, "params", cp);
      json_array_add_object_element(stack, ce);
    }

    char *why = NULL;
    if(dt_bridge_commit_edit(id, stack, &why))
      json_array_add_int_element(changed, id);
    else
    {
      JsonObject *f = json_object_new();
      json_object_set_int_member(f, "imgid", id);
      json_object_set_string_member(f, "error", why ? why : "could not turn it");
      json_array_add_object_element(failed, f);
    }
    g_free(why);
    json_array_unref(stack);
  }
  g_list_free(imgs);

  JsonObject *o = json_object_new();
  json_object_set_array_member(o, "changed", changed);
  json_object_set_array_member(o, "failed", failed);
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_take_object(n, o);
  char *out = json_to_string(n, FALSE);
  json_node_unref(n);
  return out;
}

// the photos that have a position, for a map; film_roll 0 means every roll
char *dt_bridge_list_locations_json(int film_roll)
{
  sqlite3 *db = dt_database_get(darktable.db);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  sqlite3_stmt *st = NULL;
  const char *q =
    "SELECT id, filename, latitude, longitude FROM main.images"
    " WHERE latitude IS NOT NULL AND longitude IS NOT NULL AND (?1 = 0 OR film_id = ?1)"
    " ORDER BY id";
  if(db && sqlite3_prepare_v2(db, q, -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, film_roll);
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      json_builder_begin_object(b);
      json_builder_set_member_name(b, "imgid");
      json_builder_add_int_value(b, sqlite3_column_int(st, 0));
      json_builder_set_member_name(b, "filename");
      json_builder_add_string_value(b, (const char *)sqlite3_column_text(st, 1));
      json_builder_set_member_name(b, "latitude");
      json_builder_add_double_value(b, sqlite3_column_double(st, 2));
      json_builder_set_member_name(b, "longitude");
      json_builder_add_double_value(b, sqlite3_column_double(st, 3));
      json_builder_end_object(b);
    }
    sqlite3_finalize(st);
  }
  json_builder_end_array(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

gboolean dt_bridge_set_location(void *imgids_jsonarray, double latitude, double longitude,
                                gboolean clear, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot set a location");
    return FALSE;
  }
  if(!clear && (latitude < -90 || latitude > 90 || longitude < -180 || longitude > 180))
  {
    _seterr(err, "latitude must be -90..90 and longitude -180..180");
    return FALSE;
  }
  GList *l = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!l) return FALSE;
  // darktable stores "no position" as NaN
  dt_image_geoloc_t g = { clear ? NAN : longitude, clear ? NAN : latitude, NAN };
  dt_image_set_locations(l, &g, FALSE);
  for(GList *i = l; i; i = g_list_next(i))
    dt_image_write_sidecar_file(GPOINTER_TO_INT(i->data));
  g_list_free(l);
  return TRUE;
}

// place each photo where the GPS track was at the moment it was taken. a camera clock says local time and a track
// says UTC: the clock is taken to be on this computer's time zone unless `utc_offset` (hours) says otherwise
char *dt_bridge_geotag_gpx_json(void *imgids_jsonarray, const char *gpx_path, const double *utc_offset, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot set a location");
    return NULL;
  }
  struct dt_gpx_t *gpx = dt_gpx_new(gpx_path);
  if(!gpx)
  {
    _seterr(err, "that file is not a GPS track (GPX) Lighthouse can read");
    return NULL;
  }
  GList *l = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!l)
  {
    dt_gpx_destroy(gpx);
    return NULL;
  }
  GTimeZone *tz = NULL;
  if(utc_offset)
  {
    const int minutes = (int)round(CLAMP(*utc_offset, -14.0, 14.0) * 60.0);
    char zone[16];
    snprintf(zone, sizeof(zone), "%c%02d:%02d", minutes < 0 ? '-' : '+', abs(minutes) / 60, abs(minutes) % 60);
    tz = g_time_zone_new(zone);
  }
  else
    tz = g_time_zone_new_local();
  int located = 0, outside = 0;
  for(GList *i = l; i; i = g_list_next(i))
  {
    const dt_imgid_t id = GPOINTER_TO_INT(i->data);
    const dt_image_t *img = dt_image_cache_get(id, 'r');
    if(!img) continue;
    GDateTime *taken = img->exif_datetime_taken ? dt_datetime_img_to_gdatetime(img, tz) : NULL;
    dt_image_cache_read_release(img);
    dt_image_geoloc_t where = { NAN, NAN, NAN };
    if(taken && dt_gpx_get_location(gpx, taken, &where))
    {
      GList *one = g_list_prepend(NULL, GINT_TO_POINTER(id));
      dt_image_set_locations(one, &where, FALSE);
      dt_image_write_sidecar_file(id);
      g_list_free(one);
      located++;
    }
    else
      outside++;
    if(taken) g_date_time_unref(taken);
  }
  g_time_zone_unref(tz);
  g_list_free(l);
  dt_gpx_destroy(gpx);
  return g_strdup_printf("{\"located\":%d,\"outside\":%d}", located, outside);
}

gboolean dt_bridge_set_color_label(void *imgids_jsonarray, const char *color,
                                   gboolean toggle, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot set a color label");
    return FALSE;
  }

  int idx = -1;
  for(int i = 0; color && dt_colorlabels_name[i]; i++)
    if(!g_ascii_strcasecmp(color, dt_colorlabels_name[i])) { idx = i; break; }
  if(idx < 0)
  {
    _seterr(err, "color must be one of red, yellow, green, blue, purple");
    return FALSE;
  }

  GList *l = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!l) return FALSE;

  // the two take the color differently: toggle wants the index and shifts it
  // itself, set wants a ready-made bitmask
  dt_database_start_transaction(darktable.db);
  if(toggle)
    dt_colorlabels_toggle_label_on_list(l, idx, FALSE);
  else
    dt_colorlabels_set_labels(l, 1 << idx, FALSE, FALSE);
  dt_database_release_transaction(darktable.db);

  for(GList *i = l; i; i = g_list_next(i))
    dt_image_write_sidecar_file(GPOINTER_TO_INT(i->data));
  g_list_free(l);
  return TRUE;
}

gboolean dt_bridge_reset_history(int imgid, int *snapshot, int *history_end, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot reset history");
    return FALSE;
  }

  if(!_require_image(imgid, "reset_history", err)) return FALSE;

  // an empty stack takes the no-edits path and renders unchanged, so
  // clearing needs its own verb
  dt_history_snapshot_undo_create((dt_imgid_t)imgid, snapshot, history_end);
  dt_history_delete_on_image((dt_imgid_t)imgid);
  dt_image_write_sidecar_file((dt_imgid_t)imgid);
  return TRUE;
}

char *dt_bridge_keep_history_json(void *imgids_jsonarray, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: there is no change to undo");
    return NULL;
  }
  GList *l = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!l) return NULL;
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  for(GList *i = l; i; i = g_list_next(i))
  {
    int snapshot = 0, history_end = 0;
    dt_history_snapshot_undo_create(GPOINTER_TO_INT(i->data), &snapshot, &history_end);
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "imgid");
    json_builder_add_int_value(b, GPOINTER_TO_INT(i->data));
    json_builder_set_member_name(b, "snapshot");
    json_builder_add_int_value(b, snapshot);
    json_builder_set_member_name(b, "history_end");
    json_builder_add_int_value(b, history_end);
    json_builder_end_object(b);
  }
  json_builder_end_array(b);
  g_list_free(l);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// a checksum of what an image's history develops to now: the last step of each module instance and of each mask shape.
// reads only: darktable's stored history hash is not refreshed by every way of saving, and drives the "edited" filter
static gchar *_edits_mark(const dt_imgid_t imgid)
{
  static const char *const queries[] = {
    "SELECT operation, multi_priority, enabled, op_params, blendop_params, MAX(num) FROM main.history"
    " WHERE imgid = ?1 AND num < (SELECT history_end FROM main.images WHERE id = ?1)"
    " GROUP BY operation, multi_priority ORDER BY operation, multi_priority",
    "SELECT formid, form, points_count, points, source, MAX(num) FROM main.masks_history"
    " WHERE imgid = ?1 AND num < (SELECT history_end FROM main.images WHERE id = ?1)"
    " GROUP BY formid ORDER BY formid" };
  GChecksum *sum = g_checksum_new(G_CHECKSUM_MD5);
  for(int q = 0; q < 2; q++)
  {
    sqlite3_stmt *st = NULL;
    if(sqlite3_prepare_v2(dt_database_get(darktable.db), queries[q], -1, &st, NULL) != SQLITE_OK) continue;
    sqlite3_bind_int(st, 1, imgid);
    while(sqlite3_step(st) == SQLITE_ROW)
      for(int c = 0; c < 5; c++)        // not the step's number, which only says when it was made
      {
        const guchar *data = sqlite3_column_blob(st, c);
        const int len = sqlite3_column_bytes(st, c);
        g_checksum_update(sum, (const guchar *)&len, sizeof(len));
        if(data && len) g_checksum_update(sum, data, len);
      }
    sqlite3_finalize(st);
  }
  gchar *mark = g_strdup(g_checksum_get_string(sum));
  g_checksum_free(sum);
  return mark;
}

char *dt_bridge_history_marks_json(void *imgids_jsonarray, char **err)
{
  GList *l = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!l) return NULL;
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  for(GList *i = l; i; i = g_list_next(i))
  {
    gchar *mark = _edits_mark(GPOINTER_TO_INT(i->data));
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "imgid");
    json_builder_add_int_value(b, GPOINTER_TO_INT(i->data));
    json_builder_set_member_name(b, "mark");
    json_builder_add_string_value(b, mark);
    json_builder_end_object(b);
    g_free(mark);
  }
  json_builder_end_array(b);
  g_list_free(l);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

gboolean dt_bridge_restore_history(int imgid, int snapshot, int history_end, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot restore history");
    return FALSE;
  }
  if(!_require_image(imgid, "reset_history", err)) return FALSE;
  // snapshots live as long as this engine does: without the rows the restore would only delete
  sqlite3_stmt *stmt = NULL;
  gboolean found = FALSE;
  if(sqlite3_prepare_v2(dt_database_get(darktable.db),
                        "SELECT 1 FROM memory.snapshot_history WHERE imgid = ?1 AND id = ?2 LIMIT 1",
                        -1, &stmt, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(stmt, 1, imgid);
    sqlite3_bind_int(stmt, 2, snapshot);
    found = sqlite3_step(stmt) == SQLITE_ROW;
    sqlite3_finalize(stmt);
  }
  // a picture that had no edits has no rows either: there is nothing to put back
  if(!found && history_end > 0)
  {
    _seterr(err, "the edits from before the reset are gone (the engine was restarted)");
    return FALSE;
  }
  if(history_end <= 0) dt_history_delete_on_image((dt_imgid_t)imgid);
  else
  {
    dt_history_snapshot_restore((dt_imgid_t)imgid, (dt_imgid_t)imgid, snapshot, history_end);
    // the reset dropped this mark: without it the next look would apply the automatic modules on top again
    dt_image_t *img = dt_image_cache_get((dt_imgid_t)imgid, 'w');
    if(img)
    {
      img->flags |= DT_IMAGE_AUTO_PRESETS_APPLIED;
      dt_image_cache_write_release(img, DT_IMAGE_CACHE_RELAXED);
    }
  }
  dt_image_write_sidecar_file((dt_imgid_t)imgid);
  return TRUE;
}

// -- edit in another app ------------------------------------------------------
char *dt_bridge_edit_copy_json(int imgid, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot make a copy to edit");
    return NULL;
  }
  if(!_require_image(imgid, "edit_copy", err)) return NULL;
  char from[PATH_MAX] = { 0 };
  gboolean from_cache = FALSE;
  dt_image_full_path(imgid, from, sizeof(from), &from_cache);
  if(!g_file_test(from, G_FILE_TEST_IS_REGULAR))
  {
    _seterr(err, "the original file is not there");
    return NULL;
  }
  char *dir = g_path_get_dirname(from), *leaf = g_path_get_basename(from);
  char *dot = strrchr(leaf, '.');
  if(dot) *dot = '\0';
  char *path = NULL;
  for(int n = 1; !path; n++)
  {
    char *name = n == 1 ? g_strdup_printf("%s-edit.tif", leaf) : g_strdup_printf("%s-edit-%d.tif", leaf, n);
    path = g_build_filename(dir, name, NULL);
    g_free(name);
    if(g_file_test(path, G_FILE_TEST_EXISTS))
    {
      g_free(path);
      path = NULL;
    }
  }
  g_free(dir);
  g_free(leaf);

  const char *depth = "plugins/imageio/format/tiff/bpp";
  const int was = dt_conf_get_int(depth);
  dt_conf_set_int(depth, 16);
  const dt_bridge_export_options_t options = { .color_space = "prophoto", .no_history = TRUE, .sequence = 1 };
  dt_bridge_export_options(&options);
  GPtrArray *written = g_ptr_array_new_with_free_func(g_free), *skipped = g_ptr_array_new_with_free_func(g_free);
  const gboolean ok = dt_bridge_export_images(NULL, imgid, 0, 0, -1, path, NULL, NULL, "tiff", 0, FALSE, TRUE,
                                              written, skipped, err);
  const dt_bridge_export_options_t none = { 0 };
  dt_bridge_export_options(&none);
  dt_conf_set_int(depth, was);
  g_ptr_array_free(written, TRUE);
  g_ptr_array_free(skipped, TRUE);
  if(!ok || !g_file_test(path, G_FILE_TEST_IS_REGULAR))
  {
    if(ok) _seterr(err, "could not write the copy; is the folder read-only?");
    g_free(path);
    return NULL;
  }

  JsonArray *paths = json_array_new();
  json_array_add_string_element(paths, path);
  char *imported = dt_bridge_import_images_json(paths, NULL, FALSE, err);
  json_array_unref(paths);
  if(!imported)
  {
    g_free(path);
    return NULL;
  }
  g_free(imported);
  const dt_imgid_t added = dt_image_get_id_full_path(path);
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "imgid");
  json_builder_add_int_value(b, added);
  json_builder_set_member_name(b, "path");
  json_builder_add_string_value(b, path);
  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  g_free(path);
  return out;
}

// -- match total exposures ----------------------------------------------------

// how bright the camera recorded the scene, in stops: shutter time x ISO / aperture^2. FALSE without all three
static gboolean _recorded_stops(const int imgid, double *stops)
{
  const dt_image_t *img = dt_image_cache_get((dt_imgid_t)imgid, 'r');
  if(!img) return FALSE;
  const double t = img->exif_exposure, n = img->exif_aperture, iso = img->exif_iso;
  dt_image_cache_read_release(img);
  if(!(t > 0.0) || !(n > 0.0) || !(iso > 0.0)) return FALSE;
  *stops = log2(t * iso / (n * n));
  return TRUE;
}

// the Exposure slider as the photo's history has it now
static double _exposure_slider(const int imgid)
{
  char *json = dt_bridge_get_history_json(imgid, NULL);
  double value = 0.0;
  JsonParser *parser = json_parser_new();
  if(json && json_parser_load_from_data(parser, json, -1, NULL) && JSON_NODE_HOLDS_ARRAY(json_parser_get_root(parser)))
  {
    JsonArray *steps = json_node_get_array(json_parser_get_root(parser));
    for(guint i = 0; i < json_array_get_length(steps); i++)
    {
      JsonObject *o = json_array_get_object_element(steps, i);
      if(g_strcmp0(json_object_get_string_member_with_default(o, "operation", ""), "exposure")
         || json_object_get_int_member_with_default(o, "multi_priority", 0) != 0
         || !json_object_has_member(o, "fields"))
        continue;
      value = json_object_get_double_member_with_default(json_object_get_object_member(o, "fields"), "exposure", 0.0);
    }
  }
  g_object_unref(parser);
  g_free(json);
  return value;
}

// set each photo's Exposure so that it comes out as bright as `ref`, going by what the camera recorded
char *dt_bridge_match_exposures_json(int ref, void *imgids_jsonarray, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot change exposures");
    return NULL;
  }
  if(!_require_image(ref, "match_exposures", err)) return NULL;
  double ref_stops = 0.0;
  if(!_recorded_stops(ref, &ref_stops))
  {
    _seterr(err, "the photo to match does not say its shutter speed, aperture and ISO");
    return NULL;
  }
  GList *l = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
  if(!l) return NULL;
  const double target = _exposure_slider(ref) + ref_stops;
  int matched = 0, unknown = 0;
  for(GList *i = l; i; i = g_list_next(i))
  {
    const int id = GPOINTER_TO_INT(i->data);
    if(id == ref) continue;
    double stops = 0.0;
    if(!_recorded_stops(id, &stops))
    {
      unknown++;
      continue;
    }
    JsonObject *params = json_object_new(), *entry = json_object_new();
    json_object_set_double_member(params, "exposure", CLAMP(target - stops, -5.0, 5.0));
    json_object_set_string_member(entry, "operation", "exposure");
    json_object_set_object_member(entry, "params", params);
    JsonArray *stack = json_array_new();
    json_array_add_object_element(stack, entry);
    char *why = NULL;
    if(dt_bridge_commit_edit(id, stack, &why))
      matched++;
    else
      unknown++;
    g_free(why);
    json_array_unref(stack);
  }
  g_list_free(l);
  return g_strdup_printf("{\"matched\":%d,\"skipped\":%d}", matched, unknown);
}

// -- history and saved versions ----------------------------------------------

// plain names for the steps; a module that is not here is plumbing and only shows once it has been changed
static const char *_step_label(const char *op)
{
  static const struct { const char *op, *label; } names[] = {
    { "exposure", "Exposure" }, { "channelmixerrgb", "White balance" }, { "colorbalancergb", "Color and contrast" },
    { "shadhi", "Highlights and shadows" }, { "toneequal", "Whites" }, { "contrastntexture", "Clarity and texture" },
    { "hazeremoval", "Dehaze" }, { "rgbcurve", "Tone curve" }, { "colorequal", "Color mixer" },
    { "vignette", "Vignette" }, { "grain", "Grain" }, { "sharpen", "Sharpening" }, { "nlmeans", "Noise reduction" },
    { "denoiseprofile", "Noise reduction" }, { "crop", "Crop" }, { "clipping", "Crop" }, { "ashift", "Straighten" },
    { "flip", "Rotate and flip" }, { "lens", "Lens correction" }, { "retouch", "Spot removal" },
    { "monochrome", "Black and white" }, { "cacorrectrgb", "Color fringes" }, { "defringe", "Color fringes" },
    { "colorin", NULL }, { "colorout", NULL }, { "gamma", NULL }, { "demosaic", NULL }, { "rawprepare", NULL },
    { "temperature", NULL }, { "highlights", NULL }, { "rawdenoise", NULL }, { "finalscale", NULL },
  };
  for(size_t i = 0; i < G_N_ELEMENTS(names); i++)
    if(!g_strcmp0(op, names[i].op)) return names[i].label;
  return op;
}

static gboolean _step_is_plumbing(const char *op)
{
  return !_step_label(op) || !g_strcmp0(op, "flip");
}

// where the named versions of one photo are kept, as sidecar files. NULL if the photo is not there
static char *_versions_dir(const int imgid)
{
  const dt_image_t *img = dt_image_cache_get((dt_imgid_t)imgid, 'r');
  if(!img) return NULL;
  char config[PATH_MAX] = { 0 };
  dt_loc_get_user_config_dir(config, sizeof(config));
  char *leaf = g_strdup_printf("%d-%s", imgid, img->filename);
  dt_image_cache_read_release(img);
  char *dir = g_build_filename(config, "saved-versions", leaf, NULL);
  g_free(leaf);
  return dir;
}

static char *_version_path(const char *dir, const char *name)
{
  char *safe = g_strstrip(g_strdup(name ? name : ""));
  // what any of the three systems refuses in a file name
  g_strdelimit(safe, "/\\<>:\"|?*", '-');
  char *path = NULL;
  if(*safe && *safe != '.' && strlen(safe) <= 100)
  {
    char *leaf = g_strconcat(safe, ".xmp", NULL);
    path = g_build_filename(dir, leaf, NULL);
    g_free(leaf);
  }
  g_free(safe);
  return path;
}

static gint _version_order(gconstpointer a, gconstpointer b)
{
  return g_utf8_collate(*(const char *const *)a, *(const char *const *)b);
}

char *dt_bridge_list_history_json(int imgid, char **err)
{
  if(!_require_image(imgid, "list_history", err)) return NULL;
  sqlite3 *db = dt_database_get(darktable.db);
  sqlite3_stmt *st = NULL;
  int end = 0;
  if(sqlite3_prepare_v2(db, "SELECT history_end FROM main.images WHERE id = ?1", -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    if(sqlite3_step(st) == SQLITE_ROW) end = sqlite3_column_int(st, 0);
    sqlite3_finalize(st);
  }
  if(sqlite3_prepare_v2(db,
                        "SELECT num, operation, op_params, enabled, multi_priority, blendop_params"
                        " FROM main.history WHERE imgid = ?1 ORDER BY num", -1, &st, NULL) != SQLITE_OK)
  {
    _seterr(err, "could not query history");
    return NULL;
  }
  sqlite3_bind_int(st, 1, imgid);

  // an edit writes every module it holds, changed or not: a step is a row that differs from that module's last one
  GHashTable *last = g_hash_table_new_full(g_str_hash, g_str_equal, g_free, g_free);
  GPtrArray *labels = g_ptr_array_new_with_free_func(g_free);
  GArray *starts = g_array_new(FALSE, FALSE, sizeof(int));
  int rows = 0;
  gboolean blacks_alone = FALSE;    // the last step moved only the black point
  gboolean contrast_last = FALSE;   // the last step was color and contrast
  float brightness = 0.f;
  while(sqlite3_step(st) == SQLITE_ROW)
  {
    const int num = sqlite3_column_int(st, 0);
    const char *op = (const char *)sqlite3_column_text(st, 1);
    const int enabled = sqlite3_column_int(st, 3);
    const int mp = sqlite3_column_int(st, 4);
    GChecksum *sum = g_checksum_new(G_CHECKSUM_SHA1);
    for(int col = 2; col <= 5; col += 3)
    {
      const void *blob = sqlite3_column_blob(st, col);
      if(blob) g_checksum_update(sum, blob, sqlite3_column_bytes(st, col));
    }
    char *state = g_strdup_printf("%d %s", enabled, g_checksum_get_string(sum));
    g_checksum_free(sum);
    char *key = g_strdup_printf("%s %d", op, mp);
    const char *before = g_hash_table_lookup(last, key);
    const gboolean step = before ? strcmp(before, state) != 0 : !_step_is_plumbing(op);
    // the exposure module's parameters open with mode, black and exposure
    gboolean only_black = FALSE;
    if(mp == 0 && !g_strcmp0(op, "exposure") && sqlite3_column_bytes(st, 2) >= 12)
    {
      const float now = ((const float *)sqlite3_column_blob(st, 2))[2];
      only_black = before && fabsf(now - brightness) < 1e-4f;
      brightness = now;
    }
    if(step && _step_label(op) && !(only_black && contrast_last))
    {
      const char *plain = only_black ? "Blacks" : _step_label(op);
      char *label = mp > 0 ? g_strdup_printf("Mask %d: %s", mp, plain) : g_strdup(plain);
      // the contrast slider moves the black point with it: one step, not two
      if(blacks_alone && !g_strcmp0(op, "colorbalancergb") && labels->len)
      {
        g_free(g_ptr_array_index(labels, labels->len - 1));
        g_ptr_array_index(labels, labels->len - 1) = label;
      }
      else
      {
        g_ptr_array_add(labels, label);
        g_array_append_val(starts, num);
      }
      blacks_alone = only_black;
      contrast_last = mp == 0 && !g_strcmp0(op, "colorbalancergb");
    }
    g_hash_table_insert(last, key, state);
    rows = num + 1;
  }
  sqlite3_finalize(st);
  g_hash_table_destroy(last);

  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "steps");
  json_builder_begin_array(b);
  int current = -1;
  for(guint i = 0; i < labels->len; i++)
  {
    // going to a step keeps the unchanged rows that came with it, up to the next one
    const int until = i + 1 < labels->len ? g_array_index(starts, int, i + 1) : rows;
    if(end > g_array_index(starts, int, i)) current = (int)i;
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "name");
    json_builder_add_string_value(b, g_ptr_array_index(labels, i));
    json_builder_set_member_name(b, "end");
    json_builder_add_int_value(b, until);
    json_builder_end_object(b);
  }
  json_builder_end_array(b);
  json_builder_set_member_name(b, "current");
  json_builder_add_int_value(b, current);
  g_ptr_array_free(labels, TRUE);
  g_array_free(starts, TRUE);

  json_builder_set_member_name(b, "versions");
  json_builder_begin_array(b);
  char *dir = _versions_dir(imgid);
  GDir *d = dir ? g_dir_open(dir, 0, NULL) : NULL;
  if(d)
  {
    GPtrArray *names = g_ptr_array_new_with_free_func(g_free);
    const char *leaf;
    while((leaf = g_dir_read_name(d)))
      if(g_str_has_suffix(leaf, ".xmp")) g_ptr_array_add(names, g_strndup(leaf, strlen(leaf) - 4));
    g_dir_close(d);
    g_ptr_array_sort(names, _version_order);
    for(guint i = 0; i < names->len; i++) json_builder_add_string_value(b, g_ptr_array_index(names, i));
    g_ptr_array_free(names, TRUE);
  }
  g_free(dir);
  json_builder_end_array(b);
  json_builder_end_object(b);
  char *out = _builder_to_string(b);
  g_object_unref(b);
  return out;
}

// action: "go" (to a step's `end`), "save", "restore" or "delete" a named version. "go" and "restore" answer with
// the same `snapshot` and `history_end` a reset does, so that reset_history can put back what was there
char *dt_bridge_change_history_json(int imgid, const char *action, int end, const char *name, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot change history");
    return NULL;
  }
  if(!_require_image(imgid, "change_history", err)) return NULL;
  const gboolean go = !g_strcmp0(action, "go");
  char *dir = NULL, *path = NULL, *out = NULL;
  if(!go)
  {
    dir = _versions_dir(imgid);
    path = dir ? _version_path(dir, name) : NULL;
    if(!path)
    {
      _seterr(err, "give the version a name of up to 100 characters that does not start with a dot");
      goto done;
    }
  }
  if(!g_strcmp0(action, "save"))
  {
    if(g_mkdir_with_parents(dir, 0755) || dt_exif_xmp_write((dt_imgid_t)imgid, path, TRUE))
      _seterr(err, "could not save the version");
    else
      out = g_strdup("{\"ok\":true}");
  }
  else if(!g_strcmp0(action, "delete"))
  {
    if(g_unlink(path))
      _seterr(err, "there is no saved version of that name");
    else
      out = g_strdup("{\"ok\":true}");
  }
  else if(go || !g_strcmp0(action, "restore"))
  {
    if(!go && !g_file_test(path, G_FILE_TEST_IS_REGULAR))
    {
      _seterr(err, "there is no saved version of that name");
      goto done;
    }
    int snapshot = 0, was = 0;
    dt_history_snapshot_undo_create((dt_imgid_t)imgid, &snapshot, &was);
    if(go)
    {
      sqlite3_stmt *st = NULL;
      if(sqlite3_prepare_v2(dt_database_get(darktable.db),
                            "UPDATE main.images SET history_end = MAX(0, MIN(?2,"
                            "  (SELECT IFNULL(MAX(num) + 1, 0) FROM main.history WHERE imgid = ?1)))"
                            " WHERE id = ?1", -1, &st, NULL) == SQLITE_OK)
      {
        sqlite3_bind_int(st, 1, imgid);
        sqlite3_bind_int(st, 2, end);
        sqlite3_step(st);
        sqlite3_finalize(st);
      }
      dt_history_hash_write_from_history((dt_imgid_t)imgid, DT_HISTORY_HASH_CURRENT);
      dt_mipmap_cache_remove((dt_imgid_t)imgid);
      dt_image_update_final_size((dt_imgid_t)imgid);
      dt_image_cache_set_change_timestamp((dt_imgid_t)imgid);
    }
    else if(dt_history_load_and_apply((dt_imgid_t)imgid, path, TRUE))
    {
      _seterr(err, "could not read that saved version");
      goto done;
    }
    dt_image_write_sidecar_file((dt_imgid_t)imgid);
    out = g_strdup_printf("{\"ok\":true,\"snapshot\":%d,\"history_end\":%d}", snapshot, was);
  }
  else
    _seterr(err, "action must be go, save, restore or delete");
done:
  g_free(dir);
  g_free(path);
  return out;
}

gboolean dt_bridge_apply_style(const char *name, int imgid, gboolean overwrite,
                               void *imgids_jsonarray, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot apply a style");
    return FALSE;
  }
  if(!name)
  {
    _seterr(err, "apply_style: need 'name'");
    return FALSE;
  }
  // _styles_apply_to_image_ext() just returns for an unknown name, so without
  // this the call reports success having changed nothing
  if(!dt_styles_exists(name))
  {
    _seterr(err, "apply_style: no style named '%s'", name);
    return FALSE;
  }

  // one imgid or a list; dt_styles_apply_to_image is single-image either way,
  // so the loop lives here rather than costing the caller a round trip each
  GList *l = NULL;
  if(imgids_jsonarray && json_array_get_length((JsonArray *)imgids_jsonarray) > 0)
  {
    l = _imgids_from_json((JsonArray *)imgids_jsonarray, err);
    if(!l) return FALSE;
  }
  else if(dt_is_valid_imgid((dt_imgid_t)imgid))
  {
    if(!_require_image(imgid, "apply_style", err)) return FALSE;
    l = g_list_prepend(NULL, GINT_TO_POINTER(imgid));
  }
  else
  {
    _seterr(err, "apply_style: need 'imgid' or a non-empty 'imgids'");
    return FALSE;
  }

  for(GList *i = l; i; i = g_list_next(i))
  {
    const dt_imgid_t id = GPOINTER_TO_INT(i->data);
    dt_styles_apply_to_image(name, FALSE, overwrite, id);
    dt_image_write_sidecar_file(id);
  }
  g_list_free(l);
  return TRUE;
}

gboolean dt_bridge_save_style(const char *name, const char *description,
                              int imgid, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot save a style");
    return FALSE;
  }

  if(!name)
  {
    _seterr(err, "save_style: need 'name'");
    return FALSE;
  }
  if(!_require_image(imgid, "save_style", err)) return FALSE;
  // only what the photo looks like now: the latest step of each module below history_end. left to itself the style
  // would take every step ever made, each repeat as one more instance of its module
  GList *now = NULL;
  sqlite3_stmt *st = NULL;
  if(sqlite3_prepare_v2(dt_database_get(darktable.db),
                        "SELECT MAX(num) FROM main.history WHERE imgid = ?1"
                        " AND num < (SELECT history_end FROM main.images WHERE id = ?1)"
                        " GROUP BY operation, multi_priority", -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    while(sqlite3_step(st) == SQLITE_ROW) now = g_list_prepend(now, GINT_TO_POINTER(sqlite3_column_int(st, 0)));
    sqlite3_finalize(st);
  }
  // an empty filter would mean every step: name one that is not there
  if(!now) now = g_list_prepend(now, GINT_TO_POINTER(G_MAXINT));
  const gboolean made = dt_styles_create_from_image(name, description ? description : "",
                                                    (dt_imgid_t)imgid, now, TRUE);
  g_list_free(now);
  if(!made)
  {
    _seterr(err, "could not create style '%s' (already exists?)", name);
    return FALSE;
  }
  return TRUE;
}

gboolean dt_bridge_import_style(const char *path, char **err)
{
  if(_read_only)
  {
    _seterr(err, "server is --read-only: cannot import a style");
    return FALSE;
  }

  if(!path) { _seterr(err, "import_style: need 'path'"); return FALSE; }

  // dt_styles_import_from_file() is void and logs failures rather than
  // returning them, so without these checks every call answers "ok"
  if(!g_file_test(path, G_FILE_TEST_IS_REGULAR))
  {
    _seterr(err, "import_style: '%s' is not a readable file", path);
    return FALSE;
  }

  GList *before = dt_styles_get_list("");
  const guint n_before = g_list_length(before);
  g_list_free_full(before, dt_style_free);

  dt_styles_import_from_file(path);

  GList *after = dt_styles_get_list("");
  const guint n_after = g_list_length(after);
  g_list_free_full(after, dt_style_free);

  if(n_after == n_before)
  {
    _seterr(err, "import_style: '%s' added no style; malformed, or a style of"
                 " that name already exists", path);
    return FALSE;
  }
  return TRUE;
}

// where darktable itself would put an export when no target is named:
// plugins/imageio/storage/disk/file_directory, defaulting to a
// darktable_exported/ folder beside each source file
static gchar *_default_out_path(dt_imgid_t imgid, int seq, const char *ext)
{
  char full[PATH_MAX] = { 0 };
  gboolean from_cache = FALSE;
  dt_image_full_path(imgid, full, sizeof(full), &from_cache);
  if(!*full) return NULL;

  const char *conf =
    dt_conf_get_string_const("plugins/imageio/storage/disk/file_directory");
  gchar *pattern = g_strdup(conf && *conf
                            ? conf
                            : "$(FILE_FOLDER)/darktable_exported/$(FILE_NAME)");
  dt_variables_params_t *vp = NULL;
  dt_variables_params_init(&vp);
  vp->filename = full;
  vp->jobcode = "export";
  vp->imgid = imgid;
  vp->sequence = seq;
  gchar *base = dt_variables_expand_path(vp, pattern, TRUE);
  dt_variables_params_destroy(vp);
  g_free(pattern);

  if(!base) return NULL;
  gchar *out = g_strconcat(base, ".", ext, NULL);
  g_free(base);
  return out;
}

// darktable's configured conflict policy; split out so the name generation
// below stays a pure function the unit tests can drive
static int _conflict_action(void)
{
  return dt_conf_get_int("plugins/imageio/storage/disk/overwrite");
}

// apply plugins/imageio/storage/disk/overwrite, default a free "_01" name
// rather than clobber (disk.c:451). NULL means no name: *skipped separates the
// policy leaving a file alone from every candidate being taken. the policy is
// about files on disk before the export, so a target `claimed` by this same
// call is never overwritten or skipped, or the batch would lose an image
static gchar *_resolve_conflict(const char *file, const int action,
                                GHashTable *claimed, gboolean *skipped)
{
  *skipped = FALSE;
  const gboolean taken = claimed && g_hash_table_contains(claimed, file);
  if(!taken && !g_file_test(file, G_FILE_TEST_EXISTS)) return g_strdup(file);

  if(!taken)
  {
    if(action == 1 || action == 2) return g_strdup(file);   // overwrite
    if(action == 3) { *skipped = TRUE; return NULL; }       // skip
  }

  // split on the basename: a directory containing a dot would otherwise send
  // the retry into a different, newly created folder
  gchar *bn = g_path_get_basename(file);
  gchar *bdot = g_strrstr(bn, ".");
  const size_t stem_len = bdot ? (size_t)(strlen(file) - strlen(bdot)) : strlen(file);
  gchar *stem = g_strndup(file, stem_len);
  gchar *ext = g_strdup(bdot ? bdot + 1 : "");
  g_free(bn);
  gchar *out = NULL;
  gboolean free_name = FALSE;
  for(int seq = 1; seq < 10000; seq++)
  {
    g_free(out);
    out = *ext ? g_strdup_printf("%s_%.2d.%s", stem, seq, ext)
               : g_strdup_printf("%s_%.2d", stem, seq);
    if(!g_file_test(out, G_FILE_TEST_EXISTS)
       && !(claimed && g_hash_table_contains(claimed, out)))
    {
      free_name = TRUE;
      break;
    }
  }
  g_free(stem);
  g_free(ext);

  // every candidate was taken: returning the last one would overwrite it
  if(!free_name) { g_free(out); return NULL; }
  return out;
}

// the single decision about where one exported image goes:
//   out_path  the caller named the file, used exactly as given
//   out_dir   <out_dir>/<source basename>.<ext>
//   neither   darktable's configured pattern
// the conflict policy applies only to a name we chose, never the caller's.
// *skipped is the path it left alone, NULL otherwise (caller frees)
// the choices of the export being served (the engine handles one request at a time)
static dt_bridge_export_options_t _export_opts = { 0 };
static gchar *_renamed(const char *pattern, const dt_imgid_t id, const int seq);
static gchar *_export_target(dt_imgid_t imgid, int seq, const char *out_path,
                             const char *out_dir, const char *ext,
                             GHashTable *claimed, gchar **skipped, char **err)
{
  *skipped = NULL;
  if(out_path && *out_path) return g_strdup(out_path);

  gchar *candidate = NULL;
  if(out_dir && *out_dir)
  {
    char full[PATH_MAX] = { 0 };
    gboolean from_cache = FALSE;
    dt_image_full_path(imgid, full, sizeof(full), &from_cache);
    gchar *base = g_path_get_basename(full);
    gchar *dot = g_strrstr(base, ".");
    if(dot) *dot = '\0';
    if(_export_opts.name_template && *_export_opts.name_template)
    {
      gchar *renamed = _renamed(_export_opts.name_template, imgid, seq);
      gchar *end = renamed ? g_strrstr(renamed, ".") : NULL;
      if(end) *end = '\0';
      if(renamed && *renamed)
      {
        g_free(base);
        base = renamed;
      }
      else
        g_free(renamed);
    }
    gchar *name = g_strconcat(base, ".", ext, NULL);
    candidate = g_build_filename(out_dir, name, NULL);
    g_free(name);
    g_free(base);
  }
  else
    candidate = _default_out_path(imgid, seq, ext);

  if(!candidate)
  {
    _seterr(err, "export_images: could not work out a target for image %d", imgid);
    return NULL;
  }
  gboolean skip = FALSE;
  gchar *final = _resolve_conflict(candidate, _conflict_action(), claimed, &skip);
  if(skip)
    *skipped = g_strdup(candidate);
  else if(!final)
    _seterr(err, "export_images: no free filename for '%s'", candidate);
  g_free(candidate);
  return final;
}



// create the directory an export is about to be written into
static gboolean _ensure_parent_dir(const char *file, char **err)
{
  gchar *dir = g_path_get_dirname(file);
  const gboolean ok = (g_mkdir_with_parents(dir, 0755) == 0);
  if(!ok) _seterr(err, "export_images: could not create directory '%s'", dir);
  g_free(dir);
  return ok;
}

// write one developed image through a real format module, so every format
// darktable can write is available rather than cairo's PNG alone
// an export for publishing carries nothing about where, when or with what it was taken. set by the export tool
// around its own call, which holds the render lock

void dt_bridge_export_options(const dt_bridge_export_options_t *options)
{
  _export_opts = options ? *options : (dt_bridge_export_options_t){ 0 };
}

// HDR: the pipe hands over linear Rec2020 in which 1 is ordinary white; the format gets it encoded for PQ with that
// white at 203 nits (ITU-R BT.2408), so what is brighter than white stays brighter
#define HDR_WHITE_NITS 203.0f
#define HDR_HEADROOM 4.0     // sigmoid's target white, as a multiple of ordinary white

static int (*_hdr_format_write)(struct dt_imageio_module_data_t *, const char *, const void *,
                                dt_colorspaces_color_profile_type_t, const char *, void *, int, dt_imgid_t, int, int,
                                struct dt_dev_pixelpipe_t *, const gboolean) = NULL;

static float _pq(const float nits)
{
  const float y = powf(CLAMP(nits / 10000.0f, 0.0f, 1.0f), 2610.0f / 16384.0f);
  return powf((3424.0f / 4096.0f + 2413.0f / 128.0f * y) / (1.0f + 2392.0f / 128.0f * y), 2523.0f / 32.0f);
}

static int _hdr_write(struct dt_imageio_module_data_t *data, const char *filename, const void *in,
                      dt_colorspaces_color_profile_type_t over_type, const char *over_filename, void *exif, int exif_len,
                      dt_imgid_t imgid, int num, int total, struct dt_dev_pixelpipe_t *pipe, const gboolean export_masks)
{
  const size_t n = (size_t)4 * data->width * data->height;
  float *out = dt_alloc_align_float(n);
  if(!out) return 1;
  const float *const linear = in;
  DT_OMP_FOR()
  for(size_t k = 0; k < n; k += 4)
  {
    for(int c = 0; c < 3; c++) out[k + c] = _pq(linear[k + c] * HDR_WHITE_NITS);
    out[k + 3] = linear[k + 3];
  }
  const int failed = _hdr_format_write(data, filename, out, DT_COLORSPACE_PQ_REC2020, "", exif, exif_len, imgid, num,
                                       total, pipe, export_masks);
  dt_free_align(out);
  return failed;
}

static int _hdr_bpp(struct dt_imageio_module_data_t *data) { return 32; }

static gboolean _write_export(dt_imgid_t imgid, const char *filename,
                              dt_imageio_module_format_t *fmt, int quality,
                              int width, int height, int history_end,
                              gboolean upscale, gboolean high_quality, char **err)
{
  // format settings live in the module's own conf keys; quality is the one a
  // caller reasonably varies per request, so set it around get_params
  gchar *qkey = NULL;
  int qsaved = 0;
  const gboolean set_q = quality > 0;
  if(set_q)
  {
    qkey = g_strdup_printf("plugins/imageio/format/%s/quality", fmt->plugin_name);
    if(dt_conf_key_exists(qkey))
    {
      qsaved = dt_conf_get_int(qkey);
      dt_conf_set_int(qkey, quality);
    }
    else
    {
      g_free(qkey);
      qkey = NULL;
    }
  }

  // PQ needs more than 8 bits; both writers take their depth from the settings
  int depth_saved = 0;
  const char *depth_key = !_export_opts.hdr ? NULL
                          : !strcmp(fmt->plugin_name, "avif") ? "plugins/imageio/format/avif/bpp"
                                                              : "plugins/imageio/format/jxl/bpp";
  if(depth_key)
  {
    depth_saved = dt_conf_get_int(depth_key);
    dt_conf_set_int(depth_key, !strcmp(fmt->plugin_name, "avif") ? 10 : 16);
  }
  dt_imageio_module_data_t *fdata = fmt->get_params(fmt);
  if(depth_key) dt_conf_set_int(depth_key, depth_saved);
  if(qkey) { dt_conf_set_int(qkey, qsaved); g_free(qkey); }
  if(!fdata)
  {
    _seterr(err, "export_images: '%s' returned no format parameters",
            fmt->plugin_name);
    return FALSE;
  }

  fdata->max_width = width;
  fdata->max_height = height;
  fdata->style[0] = '\0';
  fdata->style_append = TRUE;

  if(!_ensure_parent_dir(filename, err))
  {
    fmt->free_params(fmt, fdata);
    return FALSE;
  }

  // the same output profile settings darktable's own export reads
  // (libs/export.c:417); -1 on either means the image's own choice stands
  dt_colorspaces_color_profile_type_t icc_type =
    dt_conf_get_int("plugins/lighttable/export/icctype");
  const char *space = _export_opts.color_space;
  if(space && *space)
    icc_type = !strcmp(space, "adobe_rgb") ? DT_COLORSPACE_ADOBERGB
             : !strcmp(space, "prophoto") ? DT_COLORSPACE_PROPHOTO_RGB
             : !strcmp(space, "p3") ? DT_COLORSPACE_DISPLAY_P3
             : DT_COLORSPACE_SRGB;
  gchar *icc_filename = dt_conf_get_string("plugins/lighttable/export/iccprofile");
  dt_imageio_module_format_t hdr;
  if(_export_opts.hdr)
  {
    hdr = *fmt;
    _hdr_format_write = fmt->write_image;
    hdr.write_image = _hdr_write;
    hdr.bpp = _hdr_bpp;
    icc_type = DT_COLORSPACE_LIN_REC2020;
  }
  const dt_iop_color_intent_t icc_intent =
    dt_conf_get_int("plugins/lighttable/export/iccintent");

  // what the desktop app's export window starts with: camera, title and caption, place, keywords and edits
  dt_export_metadata_t metadata = { .flags = dt_lib_export_metadata_default_flags(), .list = NULL };

  if(_export_opts.remove_location) metadata.flags &= ~DT_META_GEOTAG;
  // a copy made for another editor must not have the edits applied to it a second time when it is imported
  if(_export_opts.no_history) metadata.flags &= ~DT_META_DT_HISTORY;

  // NB: returns FALSE on success
  const gboolean failed = dt_imageio_export_with_flags(
      imgid, filename, _export_opts.hdr ? &hdr : fmt, fdata,
      _export_opts.strip_metadata /*ignore_exif*/, FALSE /*display_byteorder*/, high_quality, upscale,
      FALSE /*is_scaling*/, 1.0, FALSE /*thumbnail*/, NULL /*filter*/,
      !_export_opts.strip_metadata /*copy_metadata*/, FALSE /*export_masks*/,
      icc_type, icc_filename, icc_intent, NULL, NULL,
      1, 1, &metadata, history_end);

  g_free(icc_filename);
  fmt->free_params(fmt, fdata);
  if(failed) _seterr(err, "export_images: could not write '%s'", filename);
  return !failed;
}

// what output sharpening and the watermark add on top of a photo's own edits
static JsonArray *_export_stack(void)
{
  JsonArray *stack = json_array_new();
  const char *medium = _export_opts.sharpen_for;
  if(medium && *medium)
  {
    const gboolean screen = !strcmp(medium, "screen"), matte = !strcmp(medium, "matte");
    JsonObject *params = json_object_new(), *entry = json_object_new();
    json_object_set_double_member(params, "radius", screen ? 0.8 : matte ? 1.4 : 1.1);
    json_object_set_double_member(params, "amount", screen ? 0.5 : matte ? 1.0 : 0.75);
    json_object_set_double_member(params, "threshold", 0.5);
    json_object_set_string_member(entry, "operation", "sharpen");
    // an instance of its own, so the photo's sharpening stays as it is
    json_object_set_int_member(entry, "multi_priority", 1);
    json_object_set_boolean_member(entry, "create", TRUE);
    json_object_set_object_member(entry, "params", params);
    json_array_add_object_element(stack, entry);
  }
  if(_export_opts.watermark && *_export_opts.watermark)
  {
    JsonObject *params = json_object_new(), *entry = json_object_new();
    json_object_set_string_member(params, "filename", "simple-text.svg");
    json_object_set_string_member(params, "text", _export_opts.watermark);
    json_object_set_string_member(params, "font", "Sans");
    JsonArray *white = json_array_new();
    for(int k = 0; k < 3; k++) json_array_add_double_element(white, 1.0);
    json_object_set_array_member(params, "color", white);
    json_object_set_int_member(params, "alignment", _export_opts.watermark_position);
    // a little in from the edges it is against
    const int column = _export_opts.watermark_position % 3, row = _export_opts.watermark_position / 3;
    json_object_set_double_member(params, "xoffset", column == 0 ? 0.02 : column == 2 ? -0.02 : 0.0);
    json_object_set_double_member(params, "yoffset", row == 0 ? 0.02 : row == 2 ? -0.02 : 0.0);
    json_object_set_double_member(params, "opacity", _export_opts.watermark_opacity);
    json_object_set_double_member(params, "scale", _export_opts.watermark_size);
    json_object_set_string_member(entry, "operation", "watermark");
    json_object_set_object_member(entry, "params", params);
    json_array_add_object_element(stack, entry);
  }
  return stack;
}

// whether the photo's tone mapper is the one whose white can be raised
static gboolean _uses_sigmoid(const dt_imgid_t id)
{
  dt_develop_t dev;
  dt_dev_init(&dev, FALSE);
  dt_dev_load_image(&dev, id);
  dt_dev_pop_history_items_ext(&dev, dev.history_end);
  const dt_iop_module_t *m = dt_iop_get_module_by_op_priority(dev.iop, "sigmoid", 0);
  const gboolean used = m && m->enabled;
  dt_dev_cleanup(&dev);
  return used;
}

// write one photo: from a scratch copy when the export adds to its edits, and at a lower quality until a size limit
// is met
static gboolean _write_export_choices(const dt_imgid_t id, const char *target, dt_imageio_module_format_t *fmt,
                                      int quality, const int width, const int height, const int history_end,
                                      const gboolean upscale, const gboolean high_quality, char **err)
{
  dt_imgid_t from = id;
  int end = history_end;
  dt_mcp_xmp_mute_t mute = { NULL, FALSE };
  JsonArray *stack = _export_stack();
  if(_export_opts.hdr && _uses_sigmoid(id))
  {
    JsonObject *params = json_object_new(), *entry = json_object_new();
    json_object_set_double_member(params, "display_white_target", 100.0 * HDR_HEADROOM);
    json_object_set_string_member(entry, "operation", "sigmoid");
    json_object_set_object_member(entry, "params", params);
    json_array_add_object_element(stack, entry);
  }
  gboolean ok = TRUE;
  if(json_array_get_length(stack))
  {
    _xmp_mute(&mute);
    from = dt_image_duplicate(id);
    ok = dt_is_valid_imgid(from);
    if(ok)
    {
      guint tagid = 0;
      if(dt_tag_new(PREVIEW_SCRATCH_TAG, &tagid)) dt_tag_attach(tagid, from, FALSE, FALSE);
      dt_history_copy_and_paste_on_image(id, from, FALSE, NULL, TRUE, TRUE, FALSE);
      int committed = history_end;
      ok = _commit_stack(from, stack, FALSE, &committed, TRUE, err);
      end = -1;
    }
    else
      _seterr(err, "export_images: could not prepare image %d", id);
  }
  json_array_unref(stack);

  const gint64 limit = (gint64)_export_opts.max_kb * 1024;
  while(ok)
  {
    ok = _write_export(from, target, fmt, quality, width, height, end, upscale, high_quality, err);
    GStatBuf st;
    if(!ok || limit <= 0 || g_stat(target, &st) || st.st_size <= limit) break;
    // only the lossy formats have a quality to give up
    if(strcmp(fmt->plugin_name, "jpeg") && strcmp(fmt->plugin_name, "webp") && strcmp(fmt->plugin_name, "jpegxl")
       && strcmp(fmt->plugin_name, "avif")) break;
    const int next = (quality > 0 ? quality : 92) - 8;
    if(next < 20) break;
    quality = next;
    g_unlink(target);
  }

  if(from != id && dt_is_valid_imgid(from)) _remove_image_row(from);
  if(mute.active) _xmp_unmute(&mute);
  return ok;
}

// pick the format module: an explicit name, else the extension the caller put
// on out_path, else darktable's configured export format
static dt_imageio_module_format_t *_pick_format(const char *format_name,
                                                const char *out_path, char **err)
{
  gchar *guess = NULL;
  const char *want = format_name;
  if(!want && out_path)
  {
    const char *dot = strrchr(out_path, '.');
    if(dot && dot[1]) want = guess = g_ascii_strdown(dot + 1, -1);
  }
  if(!want)
  {
    const char *conf = dt_conf_get_string_const("plugins/lighttable/export/format_name");
    want = (conf && *conf) ? conf : "jpeg";
  }

  // darktable knows jpeg by that name, not by the common abbreviation
  if(!g_strcmp0(want, "jpg")) want = "jpeg";
  if(!g_strcmp0(want, "tif")) want = "tiff";
  // the module registers as jpegxl; the extension and the documented name are jxl
  if(!g_strcmp0(want, "jxl")) want = "jpegxl";

  dt_imageio_module_format_t *fmt = dt_imageio_get_format_by_name(want);
  if(!fmt) _seterr(err, "export_images: unknown format '%s'", want);
  g_free(guess);
  return fmt;
}

gboolean dt_bridge_export_images(const char *in_path, int imgid_in,
                                 int width, int height,
                                 int history_end, const char *out_path,
                                 void *imgids_jsonarray, const char *out_dir,
                                 const char *format_name, int quality,
                                 gboolean upscale, gboolean high_quality,
                                 void *written_paths, void *skipped_paths,
                                 char **err)
{
  GPtrArray *written = (GPtrArray *)written_paths;
  GPtrArray *skipped_out = (GPtrArray *)skipped_paths;
  JsonArray *ids = (JsonArray *)imgids_jsonarray;
  const gboolean batch = ids && json_array_get_length(ids) > 0;

  if(history_end < -1)
  {
    _seterr(err, "history_end must be -1 (all) or >= 0");
    return FALSE;
  }
  if(out_path && out_dir)
  {
    _seterr(err, "export_images: give 'out_path' or 'out_dir', not both");
    return FALSE;
  }
  // out_path names one file, so it cannot describe a batch
  if(batch && out_path)
  {
    _seterr(err, "export_images: 'out_path' names a single file; use 'out_dir'"
                 " with 'imgids'");
    return FALSE;
  }
  if(!batch && !in_path && imgid_in <= 0)
  {
    _seterr(err, "export_images: need input.path/imgid, or 'imgids'");
    return FALSE;
  }

  dt_imageio_module_format_t *fmt = _pick_format(format_name, out_path, err);
  if(fmt && _export_opts.hdr && strcmp(fmt->plugin_name, "avif") && strcmp(fmt->plugin_name, "jpegxl"))
  {
    _seterr(err, "export_images: HDR needs the avif or jxl format");
    return FALSE;
  }
  if(!fmt) return FALSE;

  // the extension the module itself appends, so the name matches the bytes
  dt_imageio_module_data_t *probe = fmt->get_params(fmt);
  gchar *ext = g_strdup(probe ? fmt->extension(probe) : "png");
  if(probe) fmt->free_params(fmt, probe);

  // resolve the input up front so a path-addressed image has a real imgid
  // before its target is worked out: it then lands where an imgid-addressed
  // one would, rather than somewhere of its own
  GList *l = NULL;
  dt_mcp_scratch_t sc = { FALSE, NO_FILMID, NULL, { NULL, FALSE } };

  if(batch)
    l = _imgids_from_json(ids, err);
  else
  {
    const dt_imgid_t work = _resolve_input(in_path, imgid_in, &sc, err);
    if(dt_is_valid_imgid(work)) l = g_list_prepend(NULL, GINT_TO_POINTER(work));
  }
  if(!l) { g_free(ext); return FALSE; }

  // the targets handed out so far: _resolve_conflict() can only see the
  // filesystem, and a file is not there yet when the next image of the batch
  // resolves its own name against it
  GHashTable *claimed = g_hash_table_new_full(g_str_hash, g_str_equal,
                                              g_free, NULL);
  gboolean all_ok = TRUE;
  // a client exporting one photo per request says where it is in the batch, for {seq}
  int seq = MAX(_export_opts.sequence, 1);
  GList *untried = NULL;
  for(GList *i = l; i; i = g_list_next(i), seq++)
  {
    const dt_imgid_t id = GPOINTER_TO_INT(i->data);
    gchar *skipped = NULL;
    gchar *target = _export_target(id, seq, out_path, out_dir, ext, claimed,
                                   &skipped, err);
    // the conflict policy says leave it: report it, or an export that wrote
    // nothing is indistinguishable from one that had nothing to do
    if(skipped)
    {
      if(skipped_out) g_ptr_array_add(skipped_out, skipped);
      else g_free(skipped);
      continue;
    }
    if(!target) { all_ok = FALSE; untried = g_list_next(i); break; }
    g_hash_table_add(claimed, g_strdup(target));

    // as in _render_surface(): --read-only must not develop an image on its way
    // out to a JPEG
    dt_mcp_pristine_t pr;
    _pristine_hold(sc.active ? NO_IMGID : id, &pr);
    all_ok = _write_export_choices(id, target, fmt, quality, width, height, history_end,
                                   upscale, high_quality, err);
    _pristine_release(&pr);
    if(!all_ok) { untried = g_list_next(i); g_free(target); break; }
    if(written) g_ptr_array_add(written, g_strdup(target));
    g_free(target);
  }

  // the batch stops at the first failure, and the caller is told only which
  // files were written; without this the images after it go unmentioned and
  // read as if they had been exported
  if(!all_ok && untried && err && *err)
  {
    GString *m = g_string_new(*err);
    g_string_append(m, "; not attempted:");
    for(GList *j = untried; j; j = g_list_next(j))
      g_string_append_printf(m, " %d", GPOINTER_TO_INT(j->data));
    g_free(*err);
    *err = g_string_free(m, FALSE);
  }

  if(sc.active) _drop_scratch(&sc);
  g_hash_table_destroy(claimed);
  g_list_free(l);
  g_free(ext);
  return all_ok;
}

// the photo as it was imported but framed as it is now, so that before and after line up: rendered from a scratch
// duplicate whose only edits are the geometry ones
gboolean dt_bridge_render_before_png(int imgid, int width, int height, uint8_t **png_out, size_t *png_len, char **err)
{
  if(!_require_image(imgid, "render", err)) return FALSE;
  static const char *const framing[] = { "flip", "lens", "ashift", "clipping", "crop", NULL };
  dt_mcp_xmp_mute_t mute = { NULL, FALSE };
  _xmp_mute(&mute);
  const dt_imgid_t dup = dt_image_duplicate(imgid);
  gboolean ok = dt_is_valid_imgid(dup);
  if(!ok) _seterr(err, "render: could not prepare image %d", imgid);
  if(ok)
  {
    guint tagid = 0;
    if(dt_tag_new(PREVIEW_SCRATCH_TAG, &tagid)) dt_tag_attach(tagid, dup, FALSE, FALSE);
    _as_imported(dup);

    dt_develop_t now, plain;
    dt_dev_init(&now, FALSE);
    dt_dev_load_image(&now, imgid);
    dt_dev_pop_history_items_ext(&now, now.history_end);
    dt_dev_init(&plain, FALSE);
    dt_dev_load_image(&plain, dup);
    dt_dev_pop_history_items_ext(&plain, plain.history_end);
    for(int i = 0; framing[i]; i++)
    {
      dt_iop_module_t *from = dt_iop_get_module_by_op_priority(now.iop, framing[i], 0);
      dt_iop_module_t *to = dt_iop_get_module_by_op_priority(plain.iop, framing[i], 0);
      if(!from || !to) continue;
      if(from->enabled == to->enabled && !memcmp(from->params, to->params, to->params_size)) continue;
      memcpy(to->params, from->params, to->params_size);
      to->enabled = from->enabled;
      dt_dev_add_history_item_ext(&plain, to, from->enabled, TRUE);
    }
    dt_dev_write_history_ext(&plain, dup);
    dt_dev_cleanup(&now);
    dt_dev_cleanup(&plain);

    ok = dt_bridge_render_png(NULL, dup, width, height, NULL, FALSE, -1, png_out, png_len, err);
    _remove_image_row(dup);
  }
  _xmp_unmute(&mute);
  return ok;
}

