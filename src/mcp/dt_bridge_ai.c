/*
    Local AI for the engine: the model list and download, and segmentation (a click on a subject becomes a mask).
    Models run on this machine; the only network use is downloading a model, and only when asked.
*/
#include "mcp/mcp_jsonrpc.h"
#include "dt_bridge.h"
#include "dt_bridge_matte.h"

#include <json-glib/json-glib.h>
#include <math.h>
#include <string.h>

#include "common/darktable.h"
#include "control/conf.h"
#include "common/debug.h"

#ifdef HAVE_AI
#include "ai/backend.h"
#include "common/ai/segmentation.h"
#include "common/ai_models.h"
#include "common/image.h"
#include "common/image_cache.h"
#include "common/ras2vect.h"
#include "develop/masks.h"

#define RENDER_TARGET 1024

static void _err(char **err, const char *fmt, ...) G_GNUC_PRINTF(2, 3);
static void _err(char **err, const char *fmt, ...)
{
  if(!err) return;
  va_list ap;
  va_start(ap, fmt);
  *err = g_strdup_vprintf(fmt, ap);
  va_end(ap);
}

static const char *_status_name(const dt_ai_model_status_t s)
{
  switch(s)
  {
    case DT_AI_MODEL_DOWNLOADED: return "downloaded";
    case DT_AI_MODEL_DOWNLOADING: return "downloading";
    case DT_AI_MODEL_UPDATE_AVAILABLE: return "update_available";
    case DT_AI_MODEL_UPDATE_REQUIRED: return "update_required";
    case DT_AI_MODEL_ERROR: return "error";
    default: return "not_downloaded";
  }
}

// AI starts switched off in darktable. A client that calls these has asked for it, so switch it on
// and make sure the registry (the model directories and the catalog) is loaded.
static gboolean _ensure_ai(void)
{
  if(!darktable.ai_registry) return FALSE;
  dt_conf_set_bool("plugins/ai/enabled", TRUE);     // the backend checks this setting too
  dt_ai_registry_set_enabled(TRUE);
  dt_ai_models_init_lazy();
  if(dt_ai_models_get_count() == 0) dt_ai_models_load_registry();
  return TRUE;
}

char *dt_bridge_ai_models_json(char **err)
{
  if(!_ensure_ai()) { _err(err, "the AI models registry is not available"); return NULL; }
  dt_ai_models_refresh_status();
  JsonBuilder *b = json_builder_new();
  json_builder_begin_array(b);
  for(int i = 0, n = dt_ai_models_get_count(); i < n; i++)
  {
    dt_ai_model_t *m = dt_ai_models_get_by_index(i);
    if(!m) continue;
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "id");
    json_builder_add_string_value(b, m->id);
    json_builder_set_member_name(b, "name");
    json_builder_add_string_value(b, m->name ? m->name : m->id);
    json_builder_set_member_name(b, "task");
    json_builder_add_string_value(b, m->task ? m->task : "");
    json_builder_set_member_name(b, "status");
    // selecting needs all three: the click model is not "downloaded" until the other two are there as well
    const gboolean partial = !g_strcmp0(m->task, "mask") && m->status == DT_AI_MODEL_DOWNLOADED
                             && !(dt_matte_have_model("lighthouse-sky") && dt_matte_have_model("lighthouse-subject"));
    json_builder_add_string_value(b, partial ? "not_downloaded" : _status_name(m->status));
    json_builder_set_member_name(b, "default");
    json_builder_add_boolean_value(b, m->is_default);
    json_builder_end_object(b);
    dt_ai_model_free(m);
  }
  json_builder_end_array(b);
  JsonGenerator *g = json_generator_new();
  JsonNode *root = json_builder_get_root(b);
  json_generator_set_root(g, root);
  char *out = json_generator_to_data(g, NULL);
  json_node_free(root);
  g_object_unref(g);
  g_object_unref(b);
  return out;
}

// the download's progress goes to the client as notifications, at most one for each percent
static void _download_progress(const char *model_id, const double progress, gpointer user_data)
{
  static int last = -1;
  const int pct = (int)(CLAMP(progress, 0.0, 1.0) * 100.0);
  if(pct == last) return;
  last = pct == 100 ? -1 : pct;
  mcp_jsonrpc_notify_progress("download_ai_model", model_id, pct / 100.0);
}

char *dt_bridge_ai_download_json(const char *model_id, char **err)
{
  if(!_ensure_ai() || !model_id || !model_id[0])
  {
    _err(err, "give a model id (see list_ai_models)");
    return NULL;
  }
  // the depth and remove models are our own, not the registry's
  if(!strcmp(model_id, "lighthouse-depth") || !strcmp(model_id, "lighthouse-inpaint"))
  {
    char *why = NULL;
    if(!dt_matte_download(model_id, _download_progress, &why))
    {
      _err(err, "%s", why);
      g_free(why);
      return NULL;
    }
    return g_strdup_printf("{\"ok\":true,\"id\":\"%s\",\"downloaded\":true}", model_id);
  }
  dt_ai_models_refresh_status();
  dt_ai_model_t *m = dt_ai_models_get_by_id(model_id);
  if(!m) { _err(err, "no such model: %s", model_id); return NULL; }
  const gboolean have = m->status == DT_AI_MODEL_DOWNLOADED;
  const gboolean selects = !g_strcmp0(m->task, "mask");
  dt_ai_model_free(m);
  if(!have)
  {
    char *e = dt_ai_models_download_sync(model_id, _download_progress, NULL, NULL);
    if(e)
    {
      _err(err, "could not download %s: %s", model_id, e);
      g_free(e);
      return NULL;
    }
  }
  if(selects)
  {
    char *why = NULL;
    if(!dt_matte_download("lighthouse-sky", _download_progress, &why)
       || !dt_matte_download("lighthouse-subject", _download_progress, &why))
    {
      _err(err, "%s", why);
      g_free(why);
      return NULL;
    }
  }
  return g_strdup_printf("{\"ok\":true,\"id\":\"%s\",\"downloaded\":true}", model_id);
}

// area of a closed path from its corners (shoelace), to pick the biggest outline
static double _area(const GList *pts)
{
  double a = 0;
  const GList *first = pts;
  for(const GList *l = pts; l; l = g_list_next(l))
  {
    const dt_masks_point_path_t *p = l->data;
    const dt_masks_point_path_t *q = (g_list_next(l) ? g_list_next(l) : first)->data;
    a += (double)p->corner[0] * q->corner[1] - (double)q->corner[0] * p->corner[1];
  }
  return fabs(a) / 2;
}


// a point on the upright picture as imported, as one on the picture as edited now: `_to_upright` backwards
static void _from_upright(const int imgid, double *x, double *y)
{
  const dt_image_t *img = dt_image_cache_get(imgid, 'r');
  if(!img) return;
  const dt_image_orientation_t o = dt_image_orientation(img);
  dt_image_cache_read_release(img);
  const double fx = o & ORIENTATION_SWAP_XY ? *y : *x, fy = o & ORIENTATION_SWAP_XY ? *x : *y;
  *x = o & ORIENTATION_FLIP_X ? 1.0 - fx : fx;
  *y = o & ORIENTATION_FLIP_Y ? 1.0 - fy : fy;
  dt_bridge_matte_to_view(imgid, x, y);
}

// outline the mask (high inside the subject) as a `path` shape in fractions of the picture as edited now. The mask covers
// the part of the upright picture that starts at (ox, oy) and is fw x fh of it. NULL when there is no outline; `mask` is freed
static char *_trace(const int imgid, float *mask, const int mw, const int mh, const double ox, const double oy,
                    const double fw, const double fh, const int turd, const double alpha, const double border, double *area_frac)
{
  // potrace traces dark ink on white and the mask is high inside the subject: invert both
  const size_t n = (size_t)mw * mh;
  float *inv = g_try_malloc(n * sizeof(float));
  if(!inv) { g_free(mask); return NULL; }
  for(size_t i = 0; i < n; i++) inv[i] = 1.0f - mask[i];
  g_free(mask);
  GList *signs = NULL;
  GList *forms = ras2forms(inv, mw, mh, NULL, 0.5f, turd, alpha, &signs);
  g_free(inv);
  dt_print(DT_DEBUG_AI, "[segment] %dx%d mask, %d outlines", mw, mh, g_list_length(forms));

  // the biggest outer outline (holes and specks are left out)
  dt_masks_form_t *best = NULL;
  double best_area = 0;
  GList *s = signs;
  for(GList *l = forms; l; l = g_list_next(l), s = s ? g_list_next(s) : NULL)
  {
    dt_masks_form_t *f = l->data;
    if(s && GPOINTER_TO_INT(s->data) == '-') continue;
    const double a = _area(f->points);
    if(a > best_area) { best_area = a; best = f; }
  }
  char *shape = NULL;
  if(best && g_list_length(best->points) >= 3)
  {
    JsonBuilder *b = json_builder_new();
    json_builder_begin_object(b);
    json_builder_set_member_name(b, "type");
    json_builder_add_string_value(b, "path");
    json_builder_set_member_name(b, "border");
    json_builder_add_double_value(b, border);
    json_builder_set_member_name(b, "nodes");
    json_builder_begin_array(b);
    for(GList *l = best->points; l; l = g_list_next(l))
    {
      const dt_masks_point_path_t *p = l->data;
      json_builder_begin_array(b);
      const float xs[6] = { p->corner[0], p->corner[1], p->ctrl1[0], p->ctrl1[1], p->ctrl2[0], p->ctrl2[1] };
      for(int k = 0; k < 6; k += 2)
      {
        double x = ox + xs[k] / mw * fw, y = oy + xs[k + 1] / mh * fh;
        _from_upright(imgid, &x, &y);
        json_builder_add_double_value(b, CLAMP(x, -0.05, 1.05));
        json_builder_add_double_value(b, CLAMP(y, -0.05, 1.05));
      }
      json_builder_end_array(b);
    }
    json_builder_end_array(b);
    json_builder_end_object(b);
    JsonGenerator *g = json_generator_new();
    JsonNode *root = json_builder_get_root(b);
    json_generator_set_root(g, root);
    shape = json_generator_to_data(g, NULL);
    json_node_free(root);
    g_object_unref(g);
    g_object_unref(b);
    *area_frac = best_area / ((double)mw * mh) * fw * fh;
  }
  g_list_free_full(forms, (GDestroyNotify)dt_masks_free_form);
  g_list_free(signs);
  return shape;
}

// where the mask is above one half: its box in pixels, false when nowhere
static gboolean _mask_box(const float *mask, const int mw, const int mh, int *x0, int *y0, int *x1, int *y1)
{
  *x0 = mw;
  *y0 = mh;
  *x1 = *y1 = -1;
  for(int y = 0; y < mh; y++)
    for(int x = 0; x < mw; x++)
      if(mask[(size_t)y * mw + x] > 0.5f)
      {
        if(x < *x0) *x0 = x;
        if(x > *x1) *x1 = x;
        if(y < *y0) *y0 = y;
        *y1 = y;
      }
  return *x1 >= 0;
}

#define MATTE_TARGET 2048

static int _by_value(gconstpointer a, gconstpointer b)
{
  const float d = *(const float *)a - *(const float *)b;
  return (d > 0) - (d < 0);
}

// the whole picture (upright, uncropped), as floats 0..1
static float *_matte_render(const int imgid, int *w, int *h)
{
  int width = 0, height = 0;
  dt_masks_pixel_render_t *render = dt_masks_pixel_render_init_whole(imgid, &width, &height);
  if(!render) return NULL;
  const double scale = fmin(1.0, (double)MATTE_TARGET / MAX(width, height));
  *w = (int)(scale * width);
  *h = (int)(scale * height);
  uint8_t *rgb = dt_masks_pixel_render(render, *w, *h, (float)scale);
  dt_masks_pixel_render_cleanup(render);
  if(!rgb) return NULL;
  float *out = g_try_malloc(sizeof(float) * 3 * *w * *h);
  for(size_t k = 0; out && k < (size_t)3 * *w * *h; k++) out[k] = rgb[k] / 255.0f;
  g_free(rgb);
  return out;
}

// save an upright matte the way the raster mask module wants it, in the sensor's orientation, under a name made
// from what is in it. The name, or NULL
static char *_matte_save(const int imgid, const float *mask, const int w, const int h)
{
  const dt_image_t *img = dt_image_cache_get(imgid, 'r');
  if(!img) return NULL;
  const dt_image_orientation_t o = dt_image_orientation(img);
  dt_image_cache_read_release(img);
  const int sw = o & ORIENTATION_SWAP_XY ? h : w, sh = o & ORIENTATION_SWAP_XY ? w : h;
  float *sensor = g_try_malloc(sizeof(float) * sw * sh);
  if(!sensor) return NULL;
  for(int y = 0; y < sh; y++)
    for(int x = 0; x < sw; x++)
    {
      const int fx = o & ORIENTATION_FLIP_X ? sw - 1 - x : x, fy = o & ORIENTATION_FLIP_Y ? sh - 1 - y : y;
      const int ux = o & ORIENTATION_SWAP_XY ? fy : fx, uy = o & ORIENTATION_SWAP_XY ? fx : fy;
      sensor[(size_t)y * sw + x] = mask[(size_t)uy * w + ux];
    }
  char *sum = g_compute_checksum_for_data(G_CHECKSUM_SHA1, (const guchar *)sensor, sizeof(float) * sw * sh);
  char *name = g_strdup_printf("%.24s.png", sum);
  g_free(sum);
  if(!dt_matte_write(sensor, sw, sh, name)) { g_free(name); name = NULL; }
  g_free(sensor);
  return name;
}

// a point on the picture as edited now (cropped, turned), as a point on the upright picture as imported
static void _to_upright(const int imgid, double *x, double *y)
{
  dt_bridge_view_to_matte(imgid, x, y);
  const dt_image_t *img = dt_image_cache_get(imgid, 'r');
  if(!img) return;
  const dt_image_orientation_t o = dt_image_orientation(img);
  dt_image_cache_read_release(img);
  const double fx = o & ORIENTATION_FLIP_X ? 1.0 - *x : *x, fy = o & ORIENTATION_FLIP_Y ? 1.0 - *y : *y;
  *x = CLAMP(o & ORIENTATION_SWAP_XY ? fy : fx, 0.0, 1.0);
  *y = CLAMP(o & ORIENTATION_SWAP_XY ? fx : fy, 0.0, 1.0);
}

// {"matte": name, "area": share, "shape": a traced outline, for what still wants one}
static char *_matte_answer(const int imgid, float *mask, const int w, const int h, char **err)
{
  size_t n = 0;
  for(size_t k = 0; k < (size_t)w * h; k++) n += mask[k] > 0.5f;
  char *name = n ? _matte_save(imgid, mask, w, h) : NULL;
  if(!name)
  {
    g_free(mask);
    _err(err, n ? "could not save the selection" : "found nothing there");
    return NULL;
  }
  double area = 0;
  char *shape = _trace(imgid, mask, w, h, 0.0, 0.0, 1.0, 1.0, 50, 1.0, 0.001, &area);    // frees `mask`
  char *out = g_strdup_printf("{\"matte\":\"%s\",\"area\":%.4f%s%s}", name, (double)n / ((size_t)w * h),
                              shape ? ",\"shape\":" : "", shape ? shape : "");
  g_free(shape);
  g_free(name);
  return out;
}

// how far in depth something is from what stays sharp before it starts to blur, and where each strength is full
#define DEPTH_SHARP 0.08f
#define DEPTH_MID 0.2f
#define DEPTH_FAR 0.3f

// two mattes for a blur that grows with the distance from what was pointed at: `matte` takes the milder blur and
// `far`, which starts where `matte` is full, the stronger one on top
static char *_depth_answer(const int imgid, const double x, const double y, char **err)
{
  int w = 0, h = 0;
  float *rgbf = _matte_render(imgid, &w, &h);
  if(!rgbf) { _err(err, "could not render image %d", imgid); return NULL; }
  char *why = NULL;
  float *closeness = dt_matte_depth(rgbf, w, h, &why);
  g_free(rgbf);
  if(!closeness) { _err(err, "%s", why); g_free(why); return NULL; }
  // the middle value around the point: one stray pixel does not decide what is in focus
  const int r = MAX(2, MAX(w, h) / 150), cx = (int)(x * (w - 1)), cy = (int)(y * (h - 1));
  GArray *around = g_array_new(FALSE, FALSE, sizeof(float));
  for(int j = MAX(0, cy - r); j <= MIN(h - 1, cy + r); j++)
    for(int i = MAX(0, cx - r); i <= MIN(w - 1, cx + r); i++) g_array_append_val(around, closeness[(size_t)j * w + i]);
  g_array_sort(around, _by_value);
  const float focus = g_array_index(around, float, around->len / 2);
  g_array_free(around, TRUE);

  const size_t n = (size_t)w * h;
  float *mid = g_try_malloc(sizeof(float) * n), *beyond = g_try_malloc(sizeof(float) * n);
  char *mid_name = NULL, *far_name = NULL;
  size_t blurred = 0, farther = 0;
  if(mid && beyond)
  {
    for(size_t k = 0; k < n; k++)
    {
      const float off = fabsf(closeness[k] - focus) - DEPTH_SHARP;
      mid[k] = CLIP(off / DEPTH_MID);
      beyond[k] = CLIP((off - DEPTH_MID) / DEPTH_FAR);
      blurred += mid[k] > 0.5f;
      farther += beyond[k] > 0.5f;
    }
    if(blurred > n / 200) mid_name = _matte_save(imgid, mid, w, h);
    if(farther > n / 200) far_name = _matte_save(imgid, beyond, w, h);
  }
  g_free(closeness);
  g_free(mid);
  g_free(beyond);
  if(!mid_name)
  {
    g_free(far_name);
    _err(err, blurred > n / 200 ? "could not save the selection" : "everything here is at about the same distance");
    return NULL;
  }
  char *out = far_name ? g_strdup_printf("{\"matte\":\"%s\",\"far\":\"%s\",\"area\":%.4f}", mid_name, far_name,
                                         (double)blurred / n)
                       : g_strdup_printf("{\"matte\":\"%s\",\"area\":%.4f}", mid_name, (double)blurred / n);
  g_free(mid_name);
  g_free(far_name);
  return out;
}

// What the models say about the whole of a picture takes seconds and is the same wherever one clicks: it is worked out
// once, on a thread of its own when a client says that a click is coming (`prepare`), and kept for the next click.
typedef struct _look_t
{
  char *key;                  // the picture and the model
  char *model;
  uint8_t *rgb;               // what the click model sees
  int rw, rh;
  double scale;               // of that to the full size, width x height
  int width, height;
  float *rgbf;                // what the cut-out is made from; NULL until a selection that wants one
  int w, h;
  dt_seg_context_t *seg;      // has read the whole picture
  float *salient;             // w x h
  gboolean salient_tried;
  gint cancel;
  GThread *thread;
  gint64 used;
} _look_t;

static _look_t *_look = NULL;

static void _look_wait(void)
{
  if(_look && _look->thread) g_thread_join(_look->thread);
  if(_look) _look->thread = NULL;
}

static void _look_free(void)
{
  if(!_look) return;
  g_atomic_int_set(&_look->cancel, 1);
  _look_wait();
  dt_seg_free(_look->seg);
  g_free(_look->key);
  g_free(_look->model);
  g_free(_look->rgb);
  g_free(_look->rgbf);
  g_free(_look->salient);
  g_free(_look);
  _look = NULL;
}

// the slow part; touches nothing but `l`
static gpointer _look_work(gpointer data)
{
  _look_t *l = data;
  if(!l->seg)
  {
    dt_ai_environment_t *env = dt_ai_env_init(NULL);
    l->seg = env ? dt_seg_load(env, l->model) : NULL;
    if(env) dt_ai_env_destroy(env);
    if(l->seg && !dt_seg_encode_image(l->seg, l->rgb, l->rw, l->rh))
    {
      dt_seg_free(l->seg);
      l->seg = NULL;
    }
  }
  if(l->rgbf && !l->salient_tried && !g_atomic_int_get(&l->cancel))
  {
    l->salient = dt_matte_salient(l->rgbf, l->w, l->h);
    l->salient_tried = TRUE;
  }
  return NULL;
}

// make `_look` the one for this picture, ready to be worked on. FALSE with `err` set when it cannot be drawn
static gboolean _look_at(const int imgid, const char *model, const gboolean outline, char **err)
{
  const dt_image_t *img = dt_image_cache_get(imgid, 'r');
  if(!img) { _err(err, "no such image: %d", imgid); return FALSE; }
  char *key = g_strdup_printf("%d %d %d %s %s", imgid, img->film_id, dt_image_orientation(img), model, img->filename);
  dt_image_cache_read_release(img);
  if(_look && g_strcmp0(_look->key, key)) _look_free();
  _look_wait();
  if(!_look)
  {
    int width = 0, height = 0;
    dt_masks_pixel_render_t *render = dt_masks_pixel_render_init_whole(imgid, &width, &height);
    const double scale = render ? fmin(1.0, (double)RENDER_TARGET / MAX(width, height)) : 0.0;
    const int rw = (int)(scale * width), rh = (int)(scale * height);
    uint8_t *rgb = render ? dt_masks_pixel_render(render, rw, rh, (float)scale) : NULL;
    dt_masks_pixel_render_cleanup(render);
    if(!rgb)
    {
      g_free(key);
      _err(err, "could not render image %d", imgid);
      return FALSE;
    }
    _look = g_new0(_look_t, 1);
    _look->key = g_steal_pointer(&key);
    _look->model = g_strdup(model);
    _look->rgb = rgb;
    _look->rw = rw;
    _look->rh = rh;
    _look->scale = scale;
    _look->width = width;
    _look->height = height;
  }
  g_free(key);
  if(!outline && !_look->rgbf) _look->rgbf = _matte_render(imgid, &_look->w, &_look->h);
  _look->used = g_get_monotonic_time();
  return TRUE;
}

// the models hold several hundred MB: let go of them some time after the last click
#define LOOK_KEEP_USEC (90 * G_TIME_SPAN_SECOND)

gboolean dt_bridge_ai_is_idle(void)
{
  return _look && g_get_monotonic_time() - _look->used > LOOK_KEEP_USEC;
}

void dt_bridge_ai_release(void)
{
  _look_free();
}

char *dt_bridge_segment_json(int imgid, void *points_jsonarray, const char *model_id, const char *target,
                             const gboolean prepare, char **err)
{
  const gboolean sky = target && !g_strcmp0(target, "sky");
  JsonArray *pts = points_jsonarray;
  const guint np = pts ? json_array_get_length(pts) : 0;
  if(target && !strcmp(target, "depth"))
  {
    if(!_ensure_ai()) { _err(err, "AI is not available in this build"); return NULL; }
    const gboolean have = dt_matte_have_model("lighthouse-depth");
    if(prepare) return g_strdup_printf("{\"ready\":%s}", have ? "true" : "false");
    JsonObject *o = np ? json_array_get_object_element(pts, 0) : NULL;
    if(!o || !json_object_has_member(o, "x") || !json_object_has_member(o, "y"))
    {
      _err(err, "depth needs a point {x, y} on what should stay sharp");
      return NULL;
    }
    if(!have)
    {
      _err(err, "the depth model is not downloaded: call download_ai_model with lighthouse-depth first");
      return NULL;
    }
    double px = CLAMP(json_object_get_double_member(o, "x"), 0.0, 1.0);
    double py = CLAMP(json_object_get_double_member(o, "y"), 0.0, 1.0);
    _to_upright(imgid, &px, &py);
    return _depth_answer(imgid, px, py, err);
  }
  if(!sky && !prepare && (np < 1 || np > 32)) { _err(err, "give 1 to 32 `points`, each {x, y, label} with x and y as fractions of the image"); return NULL; }
  if(!_ensure_ai()) { _err(err, "AI is not available in this build"); return NULL; }

  if(sky)
  {
    if(!dt_matte_have_model("lighthouse-sky"))
    {
      _err(err, "the sky model is not downloaded: call download_ai_model first");
      return NULL;
    }
    int w = 0, h = 0;
    float *rgbf = _matte_render(imgid, &w, &h);
    if(!rgbf) { _err(err, "could not render image %d", imgid); return NULL; }
    char *why = NULL;
    float *matte = dt_matte_sky(rgbf, w, h, &why);
    g_free(rgbf);
    if(!matte) { _err(err, "%s", why ? why : "no sky found in this photo"); g_free(why); return NULL; }
    return _matte_answer(imgid, matte, w, h, err);
  }
  // "outline" wants the traced shape alone, with no matte. "hover" is the quick one, asked for as the pointer moves:
  // no second, closer look, and nothing there is not a reason to forget what is known about the picture
  const gboolean hover = target && !g_strcmp0(target, "hover");
  const gboolean outline = hover || (target && !g_strcmp0(target, "outline"));

  char *model = model_id && model_id[0] ? g_strdup(model_id) : dt_ai_models_get_active_for_task("mask");
  if(!model || !model[0])
  {
    g_free(model);
    _err(err, "no mask model is chosen: download one with download_ai_model (list_ai_models shows them)");
    return NULL;
  }
  dt_ai_models_refresh_status();
  dt_ai_model_t *m = dt_ai_models_get_by_id(model);
  const gboolean have = m && m->status == DT_AI_MODEL_DOWNLOADED;
  if(m) dt_ai_model_free(m);
  if(!have)
  {
    _err(err, "the model %s is not downloaded: call download_ai_model first", model);
    g_free(model);
    return NULL;
  }

  const gboolean drawn = _look_at(imgid, model, outline, err);
  g_free(model);
  if(!drawn) return NULL;
  if(prepare)
  {
    _look->thread = g_thread_new("segment-prepare", _look_work, _look);
    return g_strdup("{\"preparing\":true}");
  }
  _look_work(_look);
  dt_seg_context_t *seg = _look->seg;
  if(!seg)
  {
    _look_free();
    _err(err, "the model could not be loaded, or could not read the image");
    return NULL;
  }
  const int rw = _look->rw, rh = _look->rh, width = _look->width, height = _look->height;
  const double scale = _look->scale;
  dt_seg_reset_prev_mask(seg);          // the click before was another question

  char *out = NULL;
  dt_seg_point_t *prompts = g_new0(dt_seg_point_t, np);
  int nprompt = (int)np;
  double prompts_frac[64] = { 0 };       // the points as fractions of the picture, for the closer look
  int prompts_label[32] = { 0 };
  for(guint i = 0; i < np; i++)
  {
    JsonObject *o = json_array_get_object_element(pts, i);
    if(!o || !json_object_has_member(o, "x") || !json_object_has_member(o, "y"))
    {
      _err(err, "point %u needs x and y", i);
      g_free(prompts);
      goto done;
    }
    double px = CLAMP(json_object_get_double_member(o, "x"), 0.0, 1.0);
    double py = CLAMP(json_object_get_double_member(o, "y"), 0.0, 1.0);
    _to_upright(imgid, &px, &py);
    prompts[i].x = (float)(px * rw);
    prompts[i].y = (float)(py * rh);
    prompts[i].label = json_object_has_member(o, "label") && json_object_get_int_member(o, "label") == 0 ? 0 : 1;
    prompts_frac[2 * i] = px;
    prompts_frac[2 * i + 1] = py;
    prompts_label[i] = prompts[i].label;
  }
  int mw = 0, mh = 0;
  float *mask = dt_seg_compute_mask(seg, prompts, nprompt, &mw, &mh);
  g_free(prompts);
  if(!mask || mw <= 0 || mh <= 0)
  {
    g_free(mask);
    _err(err, "the model found nothing at that point");
    goto done;
  }

  int bx0, by0, bx1, by1;
  const gboolean found = _mask_box(mask, mw, mh, &bx0, &by0, &bx1, &by1);
  if(!found)
  {
    g_free(mask);
    _err(err, "the model found nothing at that point");
    goto done;
  }
  dt_print(DT_DEBUG_AI, "[segment] mask box %d,%d..%d,%d of %dx%d", bx0, by0, bx1, by1, mw, mh);

  // A small object is a few dozen pixels of a render that is at most RENDER_TARGET across: the model sees a blob.
  // Look again at just that part of the picture, at a size it can use, and outline it from there.
  double area = 0;
  char *shape = NULL;
  float *closer = NULL;       // the closer look's mask, and the part of the picture it covers
  int closer_w = 0, closer_h = 0;
  double closer_at[4] = { 0 };
  const double bw = (bx1 - bx0 + 1.0) / mw, bh = (by1 - by0 + 1.0) / mh;     // fractions of the picture
  if(!hover && fmax(bw, bh) < 0.3 && scale < 0.999)
  {
    const double side = CLAMP(fmax(bw, bh) * 2.2 + 0.01, 0.06, 0.6);          // fraction of the long edge
    const double longe = MAX(width, height);
    const double cw_frac = MIN(1.0, side * longe / width), ch_frac = MIN(1.0, side * longe / height);
    const double cx = (bx0 + bx1 + 1.0) / 2 / mw, cy = (by0 + by1 + 1.0) / 2 / mh;
    const double ox = CLAMP(cx - cw_frac / 2, 0.0, 1.0 - cw_frac), oy = CLAMP(cy - ch_frac / 2, 0.0, 1.0 - ch_frac);
    // render at the scale that makes the crop RENDER_TARGET across, never more than the photo's own pixels
    double s2 = fmin(1.0, RENDER_TARGET / (side * longe));
    while(s2 > scale && (double)width * s2 * height * s2 > 40e6) s2 *= 0.9;
    if(s2 > scale * 1.25)
    {
      int full_w = 0, full_h = 0;
      dt_masks_pixel_render_t *r2 = dt_masks_pixel_render_init_whole(imgid, &full_w, &full_h);
      const int fw2 = (int)(width * s2), fh2 = (int)(height * s2);
      uint8_t *big = r2 ? dt_masks_pixel_render(r2, fw2, fh2, (float)s2) : NULL;
      if(r2) dt_masks_pixel_render_cleanup(r2);
      if(big)
      {
        const int cx0 = (int)(ox * fw2), cy0 = (int)(oy * fh2);
        const int ccw = MIN(fw2 - cx0, (int)(cw_frac * fw2)), cch = MIN(fh2 - cy0, (int)(ch_frac * fh2));
        uint8_t *crop = g_try_malloc((size_t)ccw * cch * 3);
        if(crop && ccw > 32 && cch > 32)
        {
          for(int y = 0; y < cch; y++)
            memcpy(crop + (size_t)y * ccw * 3, big + ((size_t)(cy0 + y) * fw2 + cx0) * 3, (size_t)ccw * 3);
          dt_seg_point_t *p2 = g_new0(dt_seg_point_t, np);
          int n2 = 0;
          for(guint i = 0; i < np; i++)
          {
            const double px = prompts_frac[2 * i], py = prompts_frac[2 * i + 1];
            if(px < ox || px > ox + cw_frac || py < oy || py > oy + ch_frac) continue;
            p2[n2].x = (float)((px - ox) / cw_frac * ccw);
            p2[n2].y = (float)((py - oy) / ch_frac * cch);
            p2[n2].label = prompts_label[i];
            n2++;
          }
          dt_seg_encoding_t *whole = dt_seg_take_encoding(seg);
          if(n2 > 0 && dt_seg_encode_image(seg, crop, ccw, cch))
          {
            dt_seg_reset_prev_mask(seg);        // the first look's mask is of another picture
            int m2w = 0, m2h = 0;
            float *mask2 = dt_seg_compute_mask(seg, p2, n2, &m2w, &m2h);
            if(mask2 && m2w > 0 && m2h > 0)
            {
              int ax0, ay0, ax1, ay1;
              // the closer look must still find the thing: about as big as the first, not the whole crop
              const gboolean ok = _mask_box(mask2, m2w, m2h, &ax0, &ay0, &ax1, &ay1)
                                  && (ax1 - ax0 + 1.0) / m2w < 0.9 && (ay1 - ay0 + 1.0) / m2h < 0.9
                                  && (ax1 - ax0 + 1.0) * cw_frac / m2w > bw * 0.3;
              dt_print(DT_DEBUG_AI, "[segment] closer look: crop %dx%d at %d,%d of %dx%d, mask box %d,%d..%d,%d of %dx%d, %d points", ccw, cch, cx0, cy0, fw2, fh2, ax0, ay0, ax1, ay1, m2w, m2h, n2);
              if(ok && !closer && (closer = g_try_malloc(sizeof(float) * m2w * m2h)))
              {
                memcpy(closer, mask2, sizeof(float) * m2w * m2h);
                closer_w = m2w;
                closer_h = m2h;
                closer_at[0] = ox;
                closer_at[1] = oy;
                closer_at[2] = cw_frac;
                closer_at[3] = ch_frac;
              }
              if(ok)
                shape = _trace(imgid, mask2, m2w, m2h, ox, oy, cw_frac, ch_frac, 3, 0.7, 0.0015, &area);
              else
                g_free(mask2);
            }
            else
              g_free(mask2);
          }
          dt_seg_put_encoding(seg, whole);
          g_free(p2);
        }
        g_free(crop);
        g_free(big);
      }
    }
  }
  if(!outline)
  {
    const int w = _look->w, h = _look->h;
    int k0 = -1;
    for(guint i = 0; i < np && k0 < 0; i++)
      if(prompts_label[i]) k0 = (int)i;
    const float *rgbf = k0 >= 0 ? _look->rgbf : NULL;
    float *pointed = rgbf ? g_try_malloc0(sizeof(float) * w * h) : NULL;
    if(pointed)
    {
      if(closer)
      {
        const int x0 = (int)(closer_at[0] * w), y0 = (int)(closer_at[1] * h);
        const int cw = MIN(w - x0, (int)(closer_at[2] * w)), ch = MIN(h - y0, (int)(closer_at[3] * h));
        float *part = g_try_malloc(sizeof(float) * cw * ch);
        if(part)
        {
          dt_matte_resize(closer, closer_w, closer_h, part, cw, ch, 1);
          for(int y = 0; y < ch; y++) memcpy(pointed + (size_t)(y0 + y) * w + x0, part + (size_t)y * cw, sizeof(float) * cw);
          g_free(part);
        }
      }
      else
        dt_matte_resize(mask, mw, mh, pointed, w, h, 1);
      char *why = NULL;
      float *matte = dt_matte_subject(rgbf, w, h, _look->salient, pointed, MIN(w - 1, (int)(prompts_frac[2 * k0] * w)),
                                      MIN(h - 1, (int)(prompts_frac[2 * k0 + 1] * h)), &why);
      if(matte) out = _matte_answer(imgid, matte, w, h, err);
      else _err(err, "%s", why ? why : "found nothing at that point");
      g_free(why);
      g_free(pointed);
      g_free(closer);
      g_free(mask);
      g_free(shape);
      goto done;
    }
  }
  g_free(closer);
  if(!shape) shape = _trace(imgid, mask, mw, mh, 0.0, 0.0, 1.0, 1.0, 50, 1.0, 0.003, &area);
  else g_free(mask);
  if(!shape)
  {
    _err(err, "the model found nothing at that point");
    goto done;
  }
  out = g_strdup_printf("{\"shape\":%s,\"area\":%.4f}", shape, area);
  g_free(shape);

done:
  _look->used = g_get_monotonic_time();
  // a try again after an edit should see the photo as it is then
  if(!out && !hover) _look_free();
  return out;
}

#else  // no AI in this build

static char *_no_ai(char **err)
{
  if(err) *err = g_strdup("this build of the engine has no AI support (it was built without USE_AI)");
  return NULL;
}

char *dt_bridge_ai_models_json(char **err) { return _no_ai(err); }
char *dt_bridge_ai_download_json(const char *model_id, char **err) { return _no_ai(err); }
char *dt_bridge_segment_json(int imgid, void *points_jsonarray, const char *model_id, const char *target,
                             const gboolean prepare, char **err) { return _no_ai(err); }
gboolean dt_bridge_ai_is_idle(void) { return FALSE; }
void dt_bridge_ai_release(void) {}

#endif
