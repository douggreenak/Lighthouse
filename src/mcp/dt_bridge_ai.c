/*
    Local AI for the engine: the model list and download, and segmentation (a click on a subject becomes a mask).
    Models run on this machine; the only network use is downloading a model, and only when asked.
*/
#include "mcp/mcp_jsonrpc.h"
#include "dt_bridge.h"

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
    json_builder_add_string_value(b, _status_name(m->status));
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
  dt_ai_models_refresh_status();
  dt_ai_model_t *m = dt_ai_models_get_by_id(model_id);
  if(!m) { _err(err, "no such model: %s", model_id); return NULL; }
  const gboolean have = m->status == DT_AI_MODEL_DOWNLOADED;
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


// Sky has no single place to click, so find it from the pixels: smooth areas in the upper part of the
// picture that are blue, or bright and nearly colorless (overcast). A few spread-out seed points from
// those areas go to the model as positives; a couple near the bottom, if they are clearly not sky, as negatives.
static gboolean _sky_candidate(const uint8_t *rgb, const int w, const int h, const int x, const int y)
{
  const uint8_t *p = rgb + 3 * ((size_t)y * w + x);
  const int r = p[0], g = p[1], b = p[2];
  const int lum = (2126 * r + 7152 * g + 722 * b) / 10000;
  const int hi = MAX(r, MAX(g, b)), lo = MIN(r, MIN(g, b));
  const gboolean blue = b >= r + 15 && b >= g && lum > 70;
  const gboolean overcast = hi - lo < 28 && lum > 165;
  if(!blue && !overcast) return FALSE;
  // smooth: little change to the next pixel across and down
  const uint8_t *q = p + (x + 1 < w ? 3 : -3), *d = p + (y + 1 < h ? 3 * w : -3 * (ptrdiff_t)w);
  const int gx = abs(p[0] - q[0]) + abs(p[1] - q[1]) + abs(p[2] - q[2]);
  const int gy = abs(p[0] - d[0]) + abs(p[1] - d[1]) + abs(p[2] - d[2]);
  return gx + gy < 40;
}

#define SKY_COLS 4
#define SKY_ROWS 3

// fills `out` with up to 10 points and returns how many, 0 when the picture has no sky.
// Sky reaches the top edge: a cell only counts when the cells above it in its column count too, which keeps
// bright snow, ice and haze lower in the picture (or an aerial view with no sky at all) from being picked.
static int _sky_points(const uint8_t *rgb, const int w, const int h, dt_seg_point_t *out)
{
  const int top = (int)(h * 0.65);
  const int cw = w / SKY_COLS, ch = MAX(1, top / SKY_ROWS);
  double fx[SKY_ROWS][SKY_COLS], fy[SKY_ROWS][SKY_COLS];
  gboolean ok[SKY_ROWS][SKY_COLS];
  int ntop = 0;
  for(int cy = 0; cy < SKY_ROWS; cy++)
    for(int cx = 0; cx < SKY_COLS; cx++)
    {
      size_t hit = 0, all = 0;
      double sx = 0, sy = 0;
      for(int y = cy * ch; y < (cy + 1) * ch && y < top; y += 3)
        for(int x = cx * cw; x < (cx + 1) * cw; x += 3)
        {
          all++;
          if(_sky_candidate(rgb, w, h, x, y)) { hit++; sx += x; sy += y; }
        }
      // a cell counts when most of it looks like sky
      ok[cy][cx] = all && hit * 10 >= all * 6 && (cy == 0 || ok[cy - 1][cx]);
      fx[cy][cx] = hit ? sx / hit : 0;
      fy[cy][cx] = hit ? sy / hit : 0;
      if(cy == 0 && ok[cy][cx]) ntop++;
    }
  if(ntop < 2) return 0;
  int n = 0;
  for(int cy = 0; cy < SKY_ROWS; cy++)
    for(int cx = 0; cx < SKY_COLS; cx++)
      if(ok[cy][cx] && n < 8)
      {
        out[n].x = (float)fx[cy][cx];
        out[n].y = (float)fy[cy][cx];
        out[n].label = 1;
        n++;
      }
  // two negatives low in the picture, only where the pixels are clearly not sky
  const int xs[2] = { w * 3 / 10, w * 7 / 10 };
  for(int i = 0; i < 2; i++)
  {
    gboolean skyish = FALSE;
    for(int dy = 0; dy < 12 && !skyish; dy += 3)
      skyish = _sky_candidate(rgb, w, h, xs[i], h - 1 - dy);
    if(!skyish)
    {
      out[n].x = (float)xs[i];
      out[n].y = (float)(h - 1 - 6);
      out[n].label = 0;
      n++;
    }
  }
  return n;
}

// outline the mask (high inside the subject) as a `path` shape in fractions of the whole picture. The mask covers the
// part of the picture that starts at (ox, oy) and is fw x fh of it. NULL when there is no outline; `mask` is freed
static char *_trace(float *mask, const int mw, const int mh, const double ox, const double oy, const double fw,
                    const double fh, const int turd, const double alpha, const double border, double *area_frac)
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
      for(int k = 0; k < 6; k++)
      {
        const double f = xs[k] / (k % 2 ? mh : mw);
        json_builder_add_double_value(b, CLAMP((k % 2 ? oy : ox) + f * (k % 2 ? fh : fw), -0.05, 1.05));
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

char *dt_bridge_segment_json(int imgid, void *points_jsonarray, const char *model_id, const char *target, char **err)
{
  const gboolean sky = target && !g_strcmp0(target, "sky");
  JsonArray *pts = points_jsonarray;
  const guint np = pts ? json_array_get_length(pts) : 0;
  if(!sky && (np < 1 || np > 32)) { _err(err, "give 1 to 32 `points`, each {x, y, label} with x and y as fractions of the image"); return NULL; }
  if(!_ensure_ai()) { _err(err, "AI is not available in this build"); return NULL; }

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

  int width = 0, height = 0;
  dt_masks_pixel_render_t *render = dt_masks_pixel_render_init(imgid, 0, &width, &height);
  if(!render) { _err(err, "could not render image %d", imgid); g_free(model); return NULL; }
  const double scale = fmin(1.0, fmin((double)RENDER_TARGET / width, (double)RENDER_TARGET / height));
  const int rw = (int)(scale * width), rh = (int)(scale * height);
  uint8_t *rgb = dt_masks_pixel_render(render, rw, rh, (float)scale);
  dt_masks_pixel_render_cleanup(render);
  if(!rgb) { _err(err, "could not render image %d", imgid); g_free(model); return NULL; }

  static dt_ai_environment_t *env = NULL;
  if(!env) env = dt_ai_env_init(NULL);
  dt_seg_context_t *seg = env ? dt_seg_load(env, model) : NULL;
  if(!seg)
  {
    _err(err, "could not load the model %s", model);
    g_free(rgb);
    g_free(model);
    return NULL;
  }
  g_free(model);

  char *out = NULL;
  if(!dt_seg_encode_image(seg, rgb, rw, rh))
  {
    _err(err, "the model could not read the image");
    goto done;
  }
  dt_seg_point_t *prompts = g_new0(dt_seg_point_t, sky ? 12 : np);
  int nprompt = (int)np;
  double prompts_frac[64] = { 0 };       // the points as fractions of the picture, for the closer look
  int prompts_label[32] = { 0 };
  if(sky)
  {
    nprompt = _sky_points(rgb, rw, rh, prompts);
    if(nprompt < 1) { _err(err, "no sky found in this photo"); g_free(prompts); goto done; }
  }
  for(guint i = 0; i < (sky ? 0 : np); i++)
  {
    JsonObject *o = json_array_get_object_element(pts, i);
    if(!o || !json_object_has_member(o, "x") || !json_object_has_member(o, "y"))
    {
      _err(err, "point %u needs x and y", i);
      g_free(prompts);
      goto done;
    }
    prompts[i].x = (float)(CLAMP(json_object_get_double_member(o, "x"), 0.0, 1.0) * rw);
    prompts[i].y = (float)(CLAMP(json_object_get_double_member(o, "y"), 0.0, 1.0) * rh);
    prompts[i].label = json_object_has_member(o, "label") && json_object_get_int_member(o, "label") == 0 ? 0 : 1;
    prompts_frac[2 * i] = CLAMP(json_object_get_double_member(o, "x"), 0.0, 1.0);
    prompts_frac[2 * i + 1] = CLAMP(json_object_get_double_member(o, "y"), 0.0, 1.0);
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
  const double bw = (bx1 - bx0 + 1.0) / mw, bh = (by1 - by0 + 1.0) / mh;     // fractions of the picture
  if(!sky && fmax(bw, bh) < 0.3 && scale < 0.999)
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
      dt_masks_pixel_render_t *r2 = dt_masks_pixel_render_init(imgid, 0, &width, &height);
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
          dt_seg_reset_encoding(seg);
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
              if(ok)
                shape = _trace(mask2, m2w, m2h, ox, oy, cw_frac, ch_frac, 3, 0.7, 0.0015, &area);
              else
                g_free(mask2);
            }
            else
              g_free(mask2);
          }
          g_free(p2);
        }
        g_free(crop);
        g_free(big);
      }
    }
  }
  if(!shape) shape = _trace(mask, mw, mh, 0.0, 0.0, 1.0, 1.0, 50, 1.0, 0.003, &area);
  else g_free(mask);
  if(!shape)
  {
    _err(err, "the model found nothing at that point");
    goto done;
  }
  out = g_strdup_printf("{\"shape\":%s,\"area\":%.4f}", shape, area);
  g_free(shape);

done:
  dt_seg_free(seg);
  g_free(rgb);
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
char *dt_bridge_segment_json(int imgid, void *points_jsonarray, const char *model_id, const char *target, char **err) { return _no_ai(err); }

#endif
