/*
    This file is part of Lighthouse, a fork of darktable.

    Lighthouse is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.
*/

// the engine's denoise_photo tool: a raw photo cleaned of noise by a local model, kept as a new raw (DNG) in the project
//
// the model works on the sensor data, before any edit, so the new photo takes the edits of the old one and can be edited
// like it. It takes minutes on a computer without a fast graphics card, so it runs in a thread of its own: the call that
// starts it answers at once, and calls with an action ask how far it is or stop it

#include "mcp/dt_bridge.h"

#include <glib.h>
#include <glib/gstdio.h>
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
#include "common/ai/restore.h"
#include "common/ai/restore_raw_bayer.h"
#include "common/ai/restore_raw_linear.h"
#include "common/ai/restore_rgb.h"
#include "common/colorspaces.h"
#include "imageio/imageio_common.h"
#include "imageio/imageio_module.h"
#include <lcms2.h>
#include <tiffio.h>
#include "common/ai_models.h"
#include "common/colorlabels.h"
#include "common/exif.h"
#include "common/history.h"
#include "common/image.h"
#include "common/image_cache.h"
#include "common/metadata.h"
#include "common/mipmap_cache.h"
#include "common/tags.h"
#include "control/control.h"
#include "control/jobs.h"
#include "develop/develop.h"
#include "develop/imageop.h"
#include "imageio/imageio_dng.h"
#include "imageio/imageio_jpeg.h"

typedef struct _denoise_t
{
  dt_imgid_t imgid;
  dt_image_t img;
  dt_restore_sensor_class_t kind;
  float strength;
  char *source;
  char *out;
  float *cfa;          // the sensor data of a Bayer photo; the other kinds are read by the model's own code
  dt_job_t *job;       // carries the progress and the wish to stop, it is never queued
  GThread *thread;
  gint finished;
  int res;
  // to enlarge instead: the developed picture (float RGBA, linear Rec2020) and what is written along with it
  gboolean enlarge;
  float *pixels;
  int width, height;
  uint8_t *exif;
  int exif_len;
} _denoise_t;

static _denoise_t *_run = NULL;

static void _free_run(void)
{
  if(!_run) return;
  if(_run->thread) g_thread_join(_run->thread);
  dt_control_job_dispose(_run->job);
  dt_free_align(_run->cfa);
  g_free(_run->pixels);
  g_free(_run->exif);
  g_free(_run->source);
  g_free(_run->out);
  g_free(_run);
  _run = NULL;
}

// the camera's own small picture goes into the new file, for file managers
static uint8_t *_camera_jpeg(const char *path, dt_imageio_dng_preview_t *preview)
{
  uint8_t *buf = NULL;
  size_t size = 0;
  char *mime = NULL;
  dt_imageio_jpeg_t jpg;
  if(!dt_exif_get_thumbnail(path, &buf, &size, &mime) && buf && !g_strcmp0(mime, "image/jpeg") && size > 0
     && size < G_MAXINT && !dt_imageio_jpeg_decompress_header(buf, size, &jpg) && jpg.width > 0 && jpg.height > 0)
  {
    preview->data = buf;
    preview->len = (int)size;
    preview->width = jpg.width;
    preview->height = jpg.height;
  }
  else
  {
    free(buf);
    buf = NULL;
  }
  free(mime);
  return buf;
}

static int _denoise(_denoise_t *r)
{
  static dt_restore_env_t *env = NULL;
  if(!env) env = dt_restore_env_init();
  if(!env) return 1;
  dt_restore_context_t *ctx = r->kind == DT_RESTORE_SENSOR_CLASS_BAYER    ? dt_restore_load_rawdenoise_bayer(env)
                              : r->kind == DT_RESTORE_SENSOR_CLASS_XTRANS ? dt_restore_load_rawdenoise_xtrans(env)
                                                                          : dt_restore_load_rawdenoise_linear(env);
  if(!ctx) return 1;

  int w = r->img.width, h = r->img.height, res = 1;
  uint16_t *cfa = NULL;
  float *rgb = NULL;
  if(r->kind == DT_RESTORE_SENSOR_CLASS_BAYER)
  {
    cfa = g_try_malloc(sizeof(uint16_t) * w * h);
    if(cfa) res = dt_restore_raw_bayer(ctx, &r->img, r->cfa, w, h, cfa, r->strength, r->job);
  }
  else
  {
    res = dt_restore_raw_linear(ctx, r->imgid, &rgb, &w, &h, r->strength, r->job);
    if(!rgb) res = 1;
  }
  dt_restore_unref(ctx);

  if(!res && dt_control_job_get_state(r->job) != DT_JOB_STATE_CANCELLED)
  {
    uint8_t *exif = NULL;
    const int exif_len = dt_exif_read_blob(&exif, r->source, r->imgid, FALSE, w, h, TRUE);
    dt_imageio_dng_preview_t preview = { 0 };
    uint8_t *jpeg = _camera_jpeg(r->source, &preview);
    res = cfa ? dt_imageio_dng_write_cfa_bayer(r->out, cfa, w, h, &r->img, exif, exif_len, jpeg ? &preview : NULL)
              : dt_imageio_dng_write_linear(r->out, rgb, w, h, &r->img, exif, exif_len, jpeg ? &preview : NULL);
    if(res) g_unlink(r->out);
    free(jpeg);
    g_free(exif);
  }
  g_free(cfa);
  dt_free_align(rgb);
  return res;
}

// -- enlarging --------------------------------------------------------------------------------
// the model works on the developed picture, so the edits are part of the new photo

#define _ENLARGE_MODEL "upscale-realplksr"
#define _ENLARGE_MAX_MP 200

typedef struct _capture_t
{
  dt_imageio_module_data_t parent;
  _denoise_t *run;
} _capture_t;

static int _capture_write(dt_imageio_module_data_t *data, const char *filename, const void *in,
                          dt_colorspaces_color_profile_type_t over_type, const char *over_filename, void *exif,
                          int exif_len, dt_imgid_t imgid, int num, int total, dt_dev_pixelpipe_t *pipe,
                          const gboolean export_masks)
{
  _denoise_t *r = ((_capture_t *)data)->run;
  r->width = data->width;
  r->height = data->height;
  const size_t bytes = sizeof(float) * 4 * r->width * r->height;
  r->pixels = g_try_malloc(bytes);
  if(!r->pixels) return 1;
  memcpy(r->pixels, in, bytes);
  if(exif && exif_len > 0)
  {
    r->exif = g_malloc(exif_len);
    memcpy(r->exif, exif, exif_len);
    r->exif_len = exif_len;
  }
  return 0;
}

static int _capture_bpp(dt_imageio_module_data_t *data) { return 32; }
static int _capture_levels(dt_imageio_module_data_t *data) { return IMAGEIO_RGB | IMAGEIO_FLOAT; }
static const char *_capture_mime(dt_imageio_module_data_t *data) { return "memory"; }

typedef struct _rows_t
{
  TIFF *tif;
  cmsHTRANSFORM xform;
  uint16_t *row;
} _rows_t;

static int _write_row(const float *scanline, int width, int y, void *user)
{
  _rows_t *w = user;
  cmsDoTransform(w->xform, scanline, w->row, width);
  return TIFFWriteScanline(w->tif, w->row, y, 0) < 0;
}

static int _enlarge(_denoise_t *r)
{
  static dt_restore_env_t *env = NULL;
  if(!env) env = dt_restore_env_init();
  dt_restore_context_t *ctx = env ? dt_restore_load_upscale_x2(env) : NULL;
  if(!ctx) return 1;

  // a wide profile, so that no color of the original is lost on the way out
  const dt_colorspaces_color_profile_t *from =
    dt_colorspaces_get_profile(DT_COLORSPACE_LIN_REC2020, "", DT_PROFILE_DIRECTION_OUT);
  const dt_colorspaces_color_profile_t *to =
    dt_colorspaces_get_profile(DT_COLORSPACE_PROPHOTO_RGB, "", DT_PROFILE_DIRECTION_OUT);
  int res = 1;
  _rows_t w = { 0 };
  if(from && to)
    w.xform = cmsCreateTransform(from->profile, TYPE_RGB_FLT, to->profile, TYPE_RGB_16, INTENT_RELATIVE_COLORIMETRIC, 0);
  w.row = g_try_malloc(sizeof(uint16_t) * 3 * 2 * r->width);
#ifdef _WIN32
  wchar_t *wide = g_utf8_to_utf16(r->out, -1, NULL, NULL, NULL);
  w.tif = TIFFOpenW(wide, "w");
  g_free(wide);
#else
  w.tif = TIFFOpen(r->out, "w");
#endif
  if(w.xform && w.row && w.tif)
  {
    dt_restore_set_profile(ctx, from->profile);
    TIFFSetField(w.tif, TIFFTAG_IMAGEWIDTH, 2 * r->width);
    TIFFSetField(w.tif, TIFFTAG_IMAGELENGTH, 2 * r->height);
    TIFFSetField(w.tif, TIFFTAG_SAMPLESPERPIXEL, 3);
    TIFFSetField(w.tif, TIFFTAG_BITSPERSAMPLE, 16);
    TIFFSetField(w.tif, TIFFTAG_PLANARCONFIG, PLANARCONFIG_CONTIG);
    TIFFSetField(w.tif, TIFFTAG_PHOTOMETRIC, PHOTOMETRIC_RGB);
    TIFFSetField(w.tif, TIFFTAG_COMPRESSION, COMPRESSION_ADOBE_DEFLATE);
    TIFFSetField(w.tif, TIFFTAG_PREDICTOR, PREDICTOR_HORIZONTAL);
    TIFFSetField(w.tif, TIFFTAG_ROWSPERSTRIP, TIFFDefaultStripSize(w.tif, 0));
    uint32_t len = 0;
    cmsSaveProfileToMem(to->profile, NULL, &len);
    uint8_t *icc = len ? g_malloc(len) : NULL;
    if(icc && cmsSaveProfileToMem(to->profile, icc, &len)) TIFFSetField(w.tif, TIFFTAG_ICCPROFILE, len, icc);
    g_free(icc);
    res = dt_restore_process_tiled(ctx, r->pixels, r->width, r->height, 2, _write_row, &w, r->job);
  }
  if(w.tif) TIFFClose(w.tif);
  if(w.xform) cmsDeleteTransform(w.xform);
  g_free(w.row);
  dt_restore_unref(ctx);
  if(!res && r->exif) dt_exif_write_blob(r->exif, r->exif_len, r->out, 0);
  if(res) g_unlink(r->out);
  return res;
}

static gpointer _denoise_thread(gpointer data)
{
  _denoise_t *r = data;
  r->res = r->enlarge ? _enlarge(r) : _denoise(r);
  g_atomic_int_set(&r->finished, 1);
  return NULL;
}

static gboolean _have_model(const char *id, const char *what, char **err)
{
  if(!darktable.ai_registry)
  {
    _err(err, "AI is not available in this build");
    return FALSE;
  }
  dt_conf_set_bool("plugins/ai/enabled", TRUE);
  dt_ai_registry_set_enabled(TRUE);
  dt_ai_models_init_lazy();
  if(dt_ai_models_get_count() == 0) dt_ai_models_load_registry();
  dt_ai_models_refresh_status();
  dt_ai_model_t *m = dt_ai_models_get_by_id(id);
  const gboolean have = m && m->status == DT_AI_MODEL_DOWNLOADED;
  if(m) dt_ai_model_free(m);
  if(!have) _err(err, "the %s model is not downloaded: call download_ai_model with %s first", what, id);
  return have;
}

static char *_start(const int imgid, const double strength, char **err)
{
  if(_run)
  {
    _err(err, "a photo is already being denoised");
    return NULL;
  }
  if(!_have_model("rawdenoise-nind", "denoise", err)) return NULL;

  // the kind of sensor is only known once the raw has been read
  dt_mipmap_buffer_t buf;
  dt_mipmap_cache_get(&buf, imgid, DT_MIPMAP_FULL, DT_MIPMAP_BLOCKING, 'r');
  if(!buf.buf)
  {
    dt_mipmap_cache_release(&buf);
    _err(err, "could not read photo %d", imgid);
    return NULL;
  }
  _denoise_t *r = g_new0(_denoise_t, 1);
  const dt_image_t *img = dt_image_cache_get(imgid, 'r');
  if(img)
  {
    r->img = *img;
    dt_image_cache_read_release(img);
  }
  r->imgid = imgid;
  r->strength = CLAMP(strength, 0.0, 1.0);
  r->kind = img ? dt_restore_classify_sensor(&r->img) : DT_RESTORE_SENSOR_CLASS_UNSUPPORTED;

  gboolean ok = r->kind != DT_RESTORE_SENSOR_CLASS_UNSUPPORTED;
  if(!ok) _err(err, "AI denoise works on raw photos in color");
  if(ok && r->kind == DT_RESTORE_SENSOR_CLASS_BAYER)
  {
    const size_t n = (size_t)r->img.width * r->img.height;
    r->cfa = dt_alloc_align_float(n);
    ok = r->cfa && (r->img.buf_dsc.datatype == TYPE_UINT16 || r->img.buf_dsc.datatype == TYPE_FLOAT);
    if(!ok)
      _err(err, "could not prepare photo %d", imgid);
    else if(r->img.buf_dsc.datatype == TYPE_UINT16)
    {
      const uint16_t *in = (const uint16_t *)buf.buf;
      DT_OMP_FOR()
      for(size_t i = 0; i < n; i++) r->cfa[i] = in[i];
    }
    else
      memcpy(r->cfa, buf.buf, n * sizeof(float));
  }
  dt_mipmap_cache_release(&buf);

  if(ok)
  {
    char path[PATH_MAX] = { 0 };
    gboolean from_cache = FALSE;
    dt_image_full_path(imgid, path, sizeof(path), &from_cache);
    r->source = g_strdup(path);
    r->out = dt_bridge_project_picture(imgid, "Denoised", "dng");
    r->job = dt_control_job_create_unqueued("denoise");
    dt_control_job_add_progress(r->job, "denoise", FALSE);
    ok = r->job != NULL;
    if(!ok) _err(err, "could not start");
  }
  _run = r;
  if(!ok)
  {
    _free_run();
    return NULL;
  }
  r->thread = g_thread_new("denoise", _denoise_thread, r);
  return g_strdup_printf("{\"state\":\"running\",\"imgid\":%d,\"progress\":0}", imgid);
}

static char *_start_enlarge(const int imgid, char **err)
{
  if(_run)
  {
    _err(err, "a photo is already being worked on");
    return NULL;
  }
  if(!_have_model(_ENLARGE_MODEL, "enlarging", err)) return NULL;

  int w = 0, h = 0;
  const dt_image_t *img = dt_image_cache_get(imgid, 'r');
  if(img)
  {
    w = img->width;
    h = img->height;
    dt_image_cache_read_release(img);
  }
  if(!img)
  {
    _err(err, "no photo %d", imgid);
    return NULL;
  }
  if(4.0 * w * h > _ENLARGE_MAX_MP * 1e6)
  {
    _err(err, "this photo is too large to enlarge: the result would be over %d megapixels", _ENLARGE_MAX_MP);
    return NULL;
  }

  _denoise_t *r = g_new0(_denoise_t, 1);
  r->imgid = imgid;
  r->enlarge = TRUE;
  _run = r;

  // developing is quick and is done here, on the thread every other picture is developed on
  dt_imageio_module_format_t fmt = { .mime = _capture_mime, .levels = _capture_levels, .bpp = _capture_bpp,
                                     .write_image = _capture_write };
  _capture_t capture = { .run = r };
  const gboolean failed = dt_imageio_export_with_flags(
    imgid, "unused", &fmt, &capture.parent, FALSE /*ignore_exif*/, FALSE, TRUE /*high_quality*/, FALSE, FALSE, 1.0,
    FALSE, NULL, FALSE, FALSE, DT_COLORSPACE_LIN_REC2020, NULL, DT_INTENT_PERCEPTUAL, NULL, NULL, 1, 1, NULL, -1);
  if(!failed && r->pixels)
  {
    r->out = dt_bridge_project_picture(imgid, "Enlarged", "tif");
    r->job = dt_control_job_create_unqueued("enlarge");
    if(r->job) dt_control_job_add_progress(r->job, "enlarge", FALSE);
  }
  if(!r->out || !r->job)
  {
    _err(err, "could not prepare photo %d", imgid);
    _free_run();
    return NULL;
  }
  r->thread = g_thread_new("enlarge", _denoise_thread, r);
  return g_strdup_printf("{\"state\":\"running\",\"imgid\":%d,\"progress\":0}", imgid);
}

// the steps before a photo is a picture: the clean copy of a sensor that is not Bayer has been through them already, and doing
// them again would take the black level off twice
static const char *const _raw_steps[] = { "rawprepare", "hotpixels", "rawdenoise", "cacorrect", "highlights", "demosaic", NULL };

static void _copy_edits(const dt_imgid_t from, const dt_imgid_t to, const gboolean mosaic)
{
  if(mosaic)
  {
    dt_history_copy_and_paste_on_image(from, to, FALSE, NULL, TRUE, TRUE, FALSE);
    return;
  }
  dt_develop_t src, dst;
  dt_dev_init(&src, FALSE);
  dt_dev_init(&dst, FALSE);
  src.iop = dt_iop_load_modules_ext(&src, TRUE);
  dst.iop = dt_iop_load_modules_ext(&dst, TRUE);
  dt_dev_read_history_ext(&src, from, TRUE);
  dt_dev_read_history_ext(&dst, to, TRUE);
  dt_dev_pop_history_items_ext(&src, src.history_end);
  dt_dev_pop_history_items_ext(&dst, dst.history_end);

  // the copy holds the whole sensor: leave the same margins off, or every crop and mask would sit a little to one side
  dt_iop_module_t *a = dt_iop_get_module_by_op_priority(src.iop, "rawprepare", -1);
  dt_iop_module_t *b = dt_iop_get_module_by_op_priority(dst.iop, "rawprepare", -1);
  if(a && b && a->enabled && b->enabled && src.image_storage.width == dst.image_storage.width
     && src.image_storage.height == dst.image_storage.height)
  {
    const char *const sides[] = { "left", "top", "right", "bottom" };
    for(int i = 0; i < 4; i++)
    {
      const int32_t *p = a->so->get_p(a->params, sides[i]);
      int32_t *q = b->so->get_p(b->params, sides[i]);
      if(p && q) *q = *p;
    }
    dt_dev_add_history_item_ext(&dst, b, TRUE, TRUE);
    dt_dev_write_history_ext(&dst, to);
  }

  // newest first, as the copy wants them
  GList *steps = NULL;
  int n = 0;
  for(const GList *l = src.history; l && n < src.history_end; l = g_list_next(l), n++)
  {
    const dt_dev_history_item_t *h = l->data;
    if(h->module && !g_strv_contains(_raw_steps, h->module->op)) steps = g_list_prepend(steps, GINT_TO_POINTER(n));
  }
  dt_dev_cleanup(&src);
  dt_dev_cleanup(&dst);
  if(steps) dt_history_copy_and_paste_on_image(from, to, TRUE, steps, TRUE, TRUE, FALSE);
  g_list_free(steps);
}

// stars, colors, flag, keywords, texts and place: without them the copy would drop out of the filters the original is in
static void _copy_marks(const dt_imgid_t from, const dt_imgid_t to)
{
  const dt_image_t *src = dt_image_cache_get(from, 'r');
  if(!src) return;
  const int rating = dt_image_get_xmp_rating(src);
  dt_image_cache_read_release(src);
  dt_image_t *dst = dt_image_cache_get(to, 'w');
  if(dst)
  {
    dt_image_set_xmp_rating(dst, rating);
    dt_image_cache_write_release(dst, DT_IMAGE_CACHE_SAFE);
  }
  const int colors = dt_colorlabels_get_labels(from);
  for(int c = 0; c < DT_COLORLABELS_LAST; c++)
    if(colors & (1 << c)) dt_colorlabels_set_label(to, c);

  dt_image_geoloc_t place = { NAN, NAN, NAN };
  dt_image_get_location(from, &place);
  if(!isnan(place.longitude) && !isnan(place.latitude)) dt_image_set_location(to, &place, FALSE, FALSE);

  GList *one = g_list_prepend(NULL, GINT_TO_POINTER(to));
  GList *texts = dt_metadata_get_list_id(from);
  if(texts) dt_metadata_set_list_id(one, texts, FALSE, FALSE);
  g_list_free_full(texts, g_free);
  GList *tags = NULL;
  dt_tag_get_attached(from, &tags, TRUE);
  for(const GList *t = tags; t; t = g_list_next(t)) dt_tag_attach_images(((dt_tag_t *)t->data)->id, one, FALSE);
  dt_tag_free_result(&tags);
  g_list_free(one);
}

// the new file joins the library with the edits of the photo it was made from, stacked on it
static char *_finish(char **err)
{
  const dt_imgid_t from = _run->imgid;
  const gboolean stopped = dt_control_job_get_state(_run->job) == DT_JOB_STATE_CANCELLED;
  const gboolean mosaic = _run->kind == DT_RESTORE_SENSOR_CLASS_BAYER;
  const gboolean enlarged = _run->enlarge;
  const char *roll = enlarged ? "Enlarged photos" : "Denoised photos";
  const int res = _run->res;
  char *out = g_strdup(_run->out);
  _free_run();
  if(stopped)
  {
    g_unlink(out);
    g_free(out);
    return g_strdup("{\"state\":\"stopped\"}");
  }
  if(res)
  {
    g_free(out);
    _err(err, "the photo could not be %s (not enough memory, or the model could not be read)",
         enlarged ? "enlarged" : "denoised");
    return NULL;
  }
  const int id = dt_bridge_add_project_picture(out, roll, err);
  if(id <= 0)
  {
    g_free(out);
    return NULL;
  }
  // whether a DNG is raw is only known once it has been read, and where the exposure slider has its zero depends on that
  dt_mipmap_buffer_t buf;
  dt_mipmap_cache_get(&buf, id, DT_MIPMAP_FULL, DT_MIPMAP_BLOCKING, 'r');
  dt_mipmap_cache_release(&buf);
  if(!enlarged) _copy_edits(from, id, mosaic);     // an enlarged photo has them in its pixels
  _copy_marks(from, id);

  JsonArray *both = json_array_new();
  json_array_add_int_element(both, id);
  json_array_add_int_element(both, from);
  g_free(dt_bridge_stack_images_json(both, FALSE, 0.0, NULL));
  json_array_unref(both);

  JsonObject *o = json_object_new();
  json_object_set_string_member(o, "state", "done");
  json_object_set_int_member(o, "imgid", id);
  json_object_set_int_member(o, "source", from);
  json_object_set_string_member(o, "path", out);
  JsonNode *n = json_node_init_object(json_node_alloc(), o);
  char *text = json_to_string(n, FALSE);
  json_node_free(n);
  json_object_unref(o);
  g_free(out);
  return text;
}

char *dt_bridge_denoise_json(const int imgid, const double strength, const gboolean enlarge, const char *action,
                             char **err)
{
  if(!action || !*action || !g_strcmp0(action, "start"))
    return enlarge ? _start_enlarge(imgid, err) : _start(imgid, strength, err);
  if(!_run) return g_strdup("{\"state\":\"idle\"}");
  if(!g_strcmp0(action, "stop")) dt_control_job_cancel(_run->job);
  if(g_atomic_int_get(&_run->finished)) return _finish(err);
  char num[G_ASCII_DTOSTR_BUF_SIZE];
  g_ascii_formatd(num, sizeof(num), "%.3f", dt_control_job_get_progress(_run->job));
  return g_strdup_printf("{\"state\":\"running\",\"imgid\":%d,\"progress\":%s}", _run->imgid, num);
}

void dt_bridge_denoise_shutdown(void)
{
  if(!_run) return;
  dt_control_job_cancel(_run->job);
  char *out = g_strdup(_run->out);
  _free_run();
  // never imported, so nothing refers to it
  g_unlink(out);
  g_free(out);
}

#else  // no AI in this build

char *dt_bridge_denoise_json(const int imgid, const double strength, const gboolean enlarge, const char *action, char **err)
{
  _err(err, "this build of the engine has no AI support (it was built without USE_AI)");
  return NULL;
}

void dt_bridge_denoise_shutdown(void) {}

#endif
