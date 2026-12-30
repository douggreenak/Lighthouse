/*
    This file is part of Lighthouse, a fork of darktable.

    Lighthouse is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.
*/

// photos laid out for paper (a PDF any computer can print) and for the web (a folder of pictures and one page)

#include "mcp/dt_bridge.h"

#include <cairo-pdf.h>
#include <cairo.h>
#include <glib.h>
#include <glib/gstdio.h>
#include <json-glib/json-glib.h>
#include <math.h>
#include <string.h>

#include "common/darktable.h"
#include "common/image.h"
#include "common/math.h"

#define MARK "<!-- made by Lighthouse: web gallery -->"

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

// the photo as edited, as a cairo picture whose long edge is at most `size`
static cairo_surface_t *_picture(const int imgid, const int size, char **err)
{
  int w = 0, h = 0;
  float *rgba = dt_bridge_render_rgba(imgid, size, &w, &h, err);
  if(!rgba) return NULL;
  cairo_surface_t *s = cairo_image_surface_create(CAIRO_FORMAT_RGB24, w, h);
  uint8_t *data = cairo_image_surface_get_data(s);
  const int stride = cairo_image_surface_get_stride(s);
  if(data)
    for(int y = 0; y < h; y++)
    {
      uint32_t *row = (uint32_t *)(data + (size_t)y * stride);
      for(int x = 0; x < w; x++)
      {
        const float *p = rgba + 4 * ((size_t)y * w + x);
        row[x] = (uint32_t)lroundf(255.0f * CLIP(p[0])) << 16 | (uint32_t)lroundf(255.0f * CLIP(p[1])) << 8
                 | (uint32_t)lroundf(255.0f * CLIP(p[2]));
      }
    }
  cairo_surface_mark_dirty(s);
  dt_free_align(rgba);
  if(cairo_surface_status(s) != CAIRO_STATUS_SUCCESS)
  {
    _err(err, "not enough memory for a picture of this size");
    cairo_surface_destroy(s);
    return NULL;
  }
  return s;
}

static gchar *_file_name(const int imgid)
{
  gboolean from_cache = FALSE;
  char path[PATH_MAX] = { 0 };
  dt_image_full_path(imgid, path, sizeof(path), &from_cache);
  return g_path_get_basename(path);
}

typedef struct _layout_t
{
  const char *name;
  int cols, rows;
  gboolean repeat;      // one photo fills the page
  gboolean turn;        // a picture is turned when that makes it larger
} _layout_t;

static const _layout_t _layouts[] = { { "full", 1, 1, FALSE, TRUE },   { "two", 1, 2, FALSE, TRUE },
                                      { "four", 2, 2, FALSE, TRUE },   { "nine", 3, 3, FALSE, TRUE },
                                      { "contact", 4, 5, FALSE, FALSE }, { "package", 3, 3, TRUE, TRUE } };

static const struct { const char *name; double w, h; } _papers[] = {   // in points, 72 to an inch
  { "letter", 612, 792 }, { "a4", 595.3, 841.9 }, { "4x6", 288, 432 }, { "5x7", 360, 504 }, { "8x10", 576, 720 },
  { "11x17", 792, 1224 } };

char *dt_bridge_make_pages_json(void *imgids_jsonarray, const char *path, const char *layout, const char *paper,
                                const gboolean captions, const double margin_mm, char **err)
{
  JsonArray *ids = imgids_jsonarray;
  const int n = ids ? json_array_get_length(ids) : 0;
  if(!n || !path || !g_path_is_absolute(path) || !g_str_has_suffix(path, ".pdf"))
  {
    _err(err, "make_pages: needs 'imgids' and the full path of a .pdf as 'path'");
    return NULL;
  }
  const _layout_t *how = &_layouts[0];
  for(size_t i = 0; i < G_N_ELEMENTS(_layouts); i++)
    if(!g_strcmp0(layout, _layouts[i].name)) how = &_layouts[i];
  double pw = _papers[0].w, ph = _papers[0].h;
  for(size_t i = 0; i < G_N_ELEMENTS(_papers); i++)
    if(!g_strcmp0(paper, _papers[i].name)) pw = _papers[i].w, ph = _papers[i].h;

  const double margin = CLAMP(margin_mm, 0.0, 30.0) * 72.0 / 25.4, gap = how->cols * how->rows > 1 ? 8.0 : 0.0;
  const double cw = (pw - 2 * margin - gap * (how->cols - 1)) / how->cols;
  const double ch = (ph - 2 * margin - gap * (how->rows - 1)) / how->rows;
  const double words = captions && !how->repeat ? 11.0 : 0.0;
  const int size = (int)ceil(MAX(cw, ch - words) * 300.0 / 72.0);   // 300 dots to the inch

  cairo_surface_t *pdf = cairo_pdf_surface_create(path, pw, ph);
  cairo_t *cr = cairo_create(pdf);
  cairo_select_font_face(cr, "sans-serif", CAIRO_FONT_SLANT_NORMAL, CAIRO_FONT_WEIGHT_NORMAL);
  cairo_set_font_size(cr, 8.0);
  const int per = how->cols * how->rows;
  int cell = 0, pages = 0;
  gboolean ok = TRUE;
  for(int i = 0; i < n && ok; i++)
  {
    const int imgid = json_array_get_int_element(ids, i);
    cairo_surface_t *picture = _picture(imgid, size, err);
    if(!picture)
    {
      ok = FALSE;
      break;
    }
    // stored as a JPEG in the PDF, which is a small fraction of the size
    uint8_t *jpeg = NULL;
    size_t len = 0;
    if(dt_bridge_jpeg(picture, 92, &jpeg, &len))
      cairo_surface_set_mime_data(picture, CAIRO_MIME_TYPE_JPEG, jpeg, len, g_free, jpeg);
    const double w = cairo_image_surface_get_width(picture), h = cairo_image_surface_get_height(picture);
    for(int copy = 0; copy < (how->repeat ? per : 1); copy++)
    {
      const double x = margin + (cell % how->cols) * (cw + gap), y = margin + (cell / how->cols) * (ch + gap);
      const double room = ch - words;
      const gboolean turn = how->turn && MIN(cw / h, room / w) > MIN(cw / w, room / h) * 1.01;
      const double k = turn ? MIN(cw / h, room / w) : MIN(cw / w, room / h);
      cairo_save(cr);
      cairo_translate(cr, x + cw / 2, y + room / 2);
      if(turn) cairo_rotate(cr, M_PI / 2);
      cairo_scale(cr, k, k);
      cairo_set_source_surface(cr, picture, -w / 2, -h / 2);
      cairo_rectangle(cr, -w / 2, -h / 2, w, h);
      cairo_fill(cr);
      cairo_restore(cr);
      if(words > 0)
      {
        gchar *name = _file_name(imgid);
        cairo_text_extents_t te;
        cairo_text_extents(cr, name, &te);
        cairo_save(cr);
        cairo_rectangle(cr, x, y + room, cw, words);
        cairo_clip(cr);
        cairo_move_to(cr, x + MAX(0.0, (cw - te.width) / 2), y + ch - 2);
        cairo_set_source_rgb(cr, 0, 0, 0);
        cairo_show_text(cr, name);
        cairo_restore(cr);
        g_free(name);
      }
      if(++cell == per)
      {
        cell = 0;
        pages++;
        cairo_show_page(cr);
      }
    }
    cairo_surface_destroy(picture);
  }
  if(ok && cell)
  {
    pages++;
    cairo_show_page(cr);
  }
  cairo_destroy(cr);
  cairo_surface_finish(pdf);
  if(ok && cairo_surface_status(pdf) != CAIRO_STATUS_SUCCESS)
  {
    _err(err, "could not write %s: %s", path, cairo_status_to_string(cairo_surface_status(pdf)));
    ok = FALSE;
  }
  cairo_surface_destroy(pdf);
  if(!ok)
  {
    g_unlink(path);
    return NULL;
  }
  return g_strdup_printf("{\"pages\":%d}", pages);
}

static gboolean _save(cairo_surface_t *picture, const int quality, const char *folder, const char *sub, const int n,
                      char **err)
{
  uint8_t *jpeg = NULL;
  size_t len = 0;
  gchar *name = g_strdup_printf("%04d.jpg", n);
  gchar *path = g_build_filename(folder, sub, name, NULL);
  GError *why = NULL;
  const gboolean ok = dt_bridge_jpeg(picture, quality, &jpeg, &len)
                      && g_file_set_contents(path, (const char *)jpeg, len, &why);
  if(!ok) _err(err, "could not write %s: %s", path, why ? why->message : "the picture could not be encoded");
  if(why) g_error_free(why);
  g_free(jpeg);
  g_free(path);
  g_free(name);
  return ok;
}

static const char _page_style[] =
  "body{margin:0;background:#141414;color:#ddd;font:15px system-ui,sans-serif}h1{font-weight:500;margin:24px}"
  "main{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:12px;padding:0 24px 24px}"
  "figure{margin:0}main img{width:100%;aspect-ratio:1;object-fit:contain;background:#1e1e1e;cursor:pointer}"
  "figcaption{text-align:center;font-size:12px;padding:4px;overflow:hidden;text-overflow:ellipsis}"
  "#big{position:fixed;inset:0;background:rgba(0,0,0,.95);display:none;align-items:center;justify-content:center}"
  "#big.on{display:flex}#big img{max-width:96%;max-height:96%}";

static const char _page_script[] =
  "var a=document.querySelectorAll('main img'),b=document.getElementById('big'),p=b.querySelector('img'),i=0;"
  "function s(n){i=(n+a.length)%a.length;p.src=a[i].getAttribute('data-big');b.className='on'}"
  "a.forEach(function(m,n){m.onclick=function(){s(n)}});b.onclick=function(){b.className=''};"
  "document.onkeydown=function(e){if(!b.className)return;if(e.key=='Escape')b.className='';"
  "if(e.key=='ArrowRight')s(i+1);if(e.key=='ArrowLeft')s(i-1)};";

char *dt_bridge_make_gallery_json(void *imgids_jsonarray, const char *folder, const char *title,
                                  const gboolean captions, char **err)
{
  JsonArray *ids = imgids_jsonarray;
  const int n = ids ? json_array_get_length(ids) : 0;
  if(!n || !folder || !g_path_is_absolute(folder))
  {
    _err(err, "make_gallery: needs 'imgids' and the full path of a 'folder'");
    return NULL;
  }
  gchar *index = g_build_filename(folder, "index.html", NULL);
  gchar *old = NULL;
  if(g_file_get_contents(index, &old, NULL, NULL) && !strstr(old, MARK))
  {
    _err(err, "%s already holds a web page of its own: choose an empty folder", folder);
    g_free(old);
    g_free(index);
    return NULL;
  }
  g_free(old);
  gchar *big = g_build_filename(folder, "photos", NULL), *small = g_build_filename(folder, "thumbs", NULL);
  gboolean ok = !g_mkdir_with_parents(big, 0755) && !g_mkdir_with_parents(small, 0755);
  if(!ok) _err(err, "could not make folders in %s", folder);
  g_free(big);
  g_free(small);

  gchar *heading = g_markup_escape_text(title && *title ? title : "Photos", -1);
  GString *page = g_string_new(NULL);
  g_string_append_printf(page, "<!DOCTYPE html>\n" MARK "\n<html><head><meta charset=\"utf-8\">"
                               "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                               "<title>%s</title><style>%s</style></head><body><h1>%s</h1><main>\n",
                         heading, _page_style, heading);
  g_free(heading);
  for(int i = 0; i < n && ok; i++)
  {
    const int imgid = json_array_get_int_element(ids, i);
    // made from the pixels alone: no camera data and no place goes with them
    cairo_surface_t *picture = _picture(imgid, 2048, err);
    ok = picture && _save(picture, 88, folder, "photos", i + 1, err);
    if(ok)
    {
      const double w = cairo_image_surface_get_width(picture), h = cairo_image_surface_get_height(picture);
      const double k = MIN(1.0, 480.0 / MAX(w, h));
      cairo_surface_t *thumb = cairo_image_surface_create(CAIRO_FORMAT_RGB24, MAX((int)(w * k), 1), MAX((int)(h * k), 1));
      cairo_t *cr = cairo_create(thumb);
      cairo_scale(cr, k, k);
      cairo_set_source_surface(cr, picture, 0, 0);
      cairo_pattern_set_filter(cairo_get_source(cr), CAIRO_FILTER_GOOD);
      cairo_paint(cr);
      cairo_destroy(cr);
      ok = _save(thumb, 82, folder, "thumbs", i + 1, err);
      cairo_surface_destroy(thumb);
      gchar *name = captions ? _file_name(imgid) : NULL;
      gchar *escaped = name ? g_markup_escape_text(name, -1) : NULL;
      g_string_append_printf(page, "<figure><img src=\"thumbs/%04d.jpg\" data-big=\"photos/%04d.jpg\" alt=\"%s\">",
                             i + 1, i + 1, escaped ? escaped : "Photo");
      if(escaped) g_string_append_printf(page, "<figcaption>%s</figcaption>", escaped);
      g_string_append(page, "</figure>\n");
      g_free(escaped);
      g_free(name);
    }
    if(picture) cairo_surface_destroy(picture);
  }
  g_string_append_printf(page, "</main><div id=\"big\"><img alt=\"\"></div><script>%s</script></body></html>\n",
                         _page_script);
  GError *why = NULL;
  if(ok && !g_file_set_contents(index, page->str, page->len, &why))
  {
    _err(err, "could not write %s: %s", index, why->message);
    g_error_free(why);
    ok = FALSE;
  }
  g_string_free(page, TRUE);
  g_free(index);
  return ok ? g_strdup_printf("{\"photos\":%d}", n) : NULL;
}
