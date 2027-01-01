/*
    Remove with AI: what was painted over is filled in by an inpainting model (LaMa). The model looks at the photo as it
    is right after demosaicing, and its pixels go into a file that the "AI remove" module lays over the picture at that
    same point, so the fill follows every later edit.
*/
#include "dt_bridge.h"
#include "dt_bridge_matte.h"

#ifdef HAVE_AI

#include <glib/gstdio.h>
#include <math.h>
#include <string.h>

#include "ai/backend.h"
#include "common/darktable.h"
#include "common/image.h"
#include "common/image_cache.h"
#include "common/mipmap_cache.h"
#include "control/conf.h"
#include "develop/develop.h"
#include "develop/pixelpipe_hb.h"

#define MODEL "lighthouse-inpaint"
#define NET 512            // the side of the square the model sees
#define MAX_PATCH 1024     // the longest side a fill is kept at
#define MAX_RENDER 3000

static void _fill_err(char **err, const char *msg)
{
  if(err) *err = g_strdup(msg);
}

// the picture as the fill module gets it, with any earlier fill in it: float RGBA, `scale` of the module's input
static float *_render_input(const int imgid, const double crop_frac, int *w, int *h, int *raw)
{
  dt_develop_t dev;
  dt_dev_init(&dev, FALSE);
  dt_dev_load_image(&dev, imgid);
  dt_mipmap_buffer_t buf;
  dt_mipmap_cache_get(&buf, imgid, DT_MIPMAP_FULL, DT_MIPMAP_BLOCKING, 'r');
  float *out = NULL;
  dt_dev_pixelpipe_t pipe;
  if(buf.buf && buf.width && buf.height
     && dt_dev_pixelpipe_init_export(&pipe, dev.image_storage.width, dev.image_storage.height, IMAGEIO_RGB | IMAGEIO_FLOAT,
                                     FALSE))
  {
    dt_dev_pixelpipe_set_icc(&pipe, DT_COLORSPACE_SRGB, NULL, DT_INTENT_PERCEPTUAL);
    dt_dev_pixelpipe_set_input(&pipe, &dev, (float *)buf.buf, buf.width, buf.height, buf.iscale);
    dt_dev_pixelpipe_create_nodes(&pipe, &dev);
    dt_dev_pixelpipe_synch_all(&pipe, &dev);
    dt_dev_pixelpipe_disable_after(&pipe, "lighthousefill");
    int fw = 0, fh = 0;
    dt_dev_pixelpipe_get_dimensions(&pipe, &dev, pipe.iwidth, pipe.iheight, &fw, &fh);
    // large enough that the part the model looks at has its full square of pixels, and no larger
    const double side = MAX(1.0, crop_frac * MAX(fw, fh));
    const double scale = MIN(MIN(1.0, 1.5 * NET / side), (double)MAX_RENDER / MAX(MAX(fw, fh), 1));
    *w = (int)(scale * fw);
    *h = (int)(scale * fh);
    if(*w >= 16 && *h >= 16 && !dt_dev_pixelpipe_process_no_gamma(&pipe, &dev, 0, 0, *w, *h, (float)scale) && pipe.backbuf)
    {
      out = g_try_malloc(sizeof(float) * 4 * *w * *h);
      if(out) memcpy(out, pipe.backbuf, sizeof(float) * 4 * *w * *h);
    }
    dt_dev_pixelpipe_cleanup(&pipe);
  }
  dt_mipmap_cache_release(&buf);
  *raw = dt_image_is_rawprepare_supported(&dev.image_storage) || dt_image_is_hdr(&dev.image_storage);
  dt_dev_cleanup(&dev);
  return out;
}

static inline float _to_net(const float x, const float gain, const int raw)
{
  if(!raw) return CLIP(x);
  const float v = CLIP(x * gain);
  return v <= 0.0031308f ? 12.92f * v : 1.055f * powf(v, 1.0f / 2.4f) - 0.055f;
}

static inline float _from_net(const float x, const float gain, const int raw)
{
  if(!raw) return CLIP(x);
  const float v = CLIP(x);
  return (v <= 0.04045f ? v / 12.92f : powf((v + 0.055f) / 1.055f, 2.4f)) / gain;
}

static int _by_size(const void *a, const void *b)
{
  const float d = *(const float *)a - *(const float *)b;
  return (d > 0) - (d < 0);
}

// raw data is linear and often dim: the gain that puts its brighter parts near the top of what the model expects
static float _gain(const float *rgba, const int w, const int x0, const int y0, const int cw, const int ch)
{
  float sample[4096];
  int n = 0;
  const int step = MAX(1, (int)sqrt((double)cw * ch / 4000.0));
  for(int y = y0; y < y0 + ch && n < 4096; y += step)
    for(int x = x0; x < x0 + cw && n < 4096; x += step)
    {
      const float *p = rgba + 4 * ((size_t)y * w + x);
      sample[n++] = MAX(p[0], MAX(p[1], p[2]));
    }
  if(!n) return 1.0f;
  qsort(sample, n, sizeof(float), _by_size);
  return CLAMP(0.9f / MAX(sample[(int)(0.99 * (n - 1))], 1e-4f), 0.25f, 16.0f);
}

// run the model on the NET x NET picture and hole: `picture` is replaced by its answer
static gboolean _inpaint(float *picture, const float *hole, char **err)
{
  dt_conf_set_bool("plugins/ai/enabled", TRUE);     // AI starts switched off; asking for a fill is asking for it
  dt_ai_environment_t *env = dt_ai_env_init(NULL);
  dt_ai_context_t *ctx = env ? dt_ai_load_model(env, MODEL, "model.onnx", DT_AI_PROVIDER_CONFIGURED) : NULL;
  if(env) dt_ai_env_destroy(env);
  if(!ctx)
  {
    _fill_err(err, "the Remove model could not be loaded");
    return FALSE;
  }
  const size_t n = (size_t)NET * NET;
  float *image = g_try_malloc(sizeof(float) * 3 * n), *mask = g_try_malloc(sizeof(float) * n),
        *answer = g_try_malloc(sizeof(float) * 3 * n);
  gboolean ok = image && mask && answer;
  if(ok)
  {
    for(size_t k = 0; k < n; k++)
    {
      mask[k] = hole[k] > 0.01f ? 1.0f : 0.0f;
      for(int c = 0; c < 3; c++) image[c * n + k] = picture[3 * k + c];
    }
    int64_t image_shape[4] = { 1, 3, NET, NET }, mask_shape[4] = { 1, 1, NET, NET }, out_shape[4] = { 1, 3, NET, NET };
    dt_ai_tensor_t in[2] = { { image, DT_AI_FLOAT, image_shape, 4 }, { mask, DT_AI_FLOAT, mask_shape, 4 } };
    dt_ai_tensor_t out = { answer, DT_AI_FLOAT, out_shape, 4 };
    ok = dt_ai_run(ctx, in, 2, &out, 1) == 0;
  }
  dt_ai_unload_model(ctx);
  if(ok)
  {
    // this export of the model answers in 0..255
    float top = 0.0f;
    for(size_t k = 0; k < 3 * n; k++) top = MAX(top, answer[k]);
    const float unit = top > 2.0f ? 255.0f : 1.0f;
    for(size_t k = 0; k < n; k++)
      for(int c = 0; c < 3; c++) picture[3 * k + c] = answer[c * n + k] / unit;
  }
  else
    _fill_err(err, "the Remove model failed");
  g_free(image);
  g_free(mask);
  g_free(answer);
  return ok;
}

// paint the disc at (cx, cy) into the hole
static void _disc(float *hole, const int w, const int h, const float cx, const float cy, const float r)
{
  for(int y = MAX(0, (int)(cy - r)); y <= MIN(h - 1, (int)(cy + r + 1)); y++)
    for(int x = MAX(0, (int)(cx - r)); x <= MIN(w - 1, (int)(cx + r + 1)); x++)
      if((x + 0.5f - cx) * (x + 0.5f - cx) + (y + 0.5f - cy) * (y + 0.5f - cy) <= r * r) hole[(size_t)y * w + x] = 1.0f;
}

// [[x,y], ...] as an array of floats
static GArray *_points(JsonNode *node)
{
  if(!node || !JSON_NODE_HOLDS_ARRAY(node)) return NULL;
  JsonArray *a = json_node_get_array(node);
  GArray *out = g_array_new(FALSE, FALSE, sizeof(float));
  for(guint i = 0; i < json_array_get_length(a) && i < 20000; i++)
  {
    JsonNode *en = json_array_get_element(a, i);
    if(!JSON_NODE_HOLDS_ARRAY(en) || json_array_get_length(json_node_get_array(en)) < 2) continue;
    for(int c = 0; c < 2; c++)
    {
      const float v = CLAMP(json_array_get_double_element(json_node_get_array(en), c), -0.1, 1.1);
      g_array_append_val(out, v);
    }
  }
  return out;
}

// the painted strokes, moved from the picture on screen to the fill module's input. Each is a GArray of
// x,y fractions. `radius` is the brush in fractions of the input's width
static GPtrArray *_areas(const int imgid, JsonArray *strokes, const double brush, const double aspect, float *radius)
{
  GPtrArray *out = g_ptr_array_new_with_free_func((GDestroyNotify)g_array_unref);
  for(guint i = 0; strokes && i < json_array_get_length(strokes) && i < 500; i++)
  {
    GArray *line = _points(json_array_get_element(strokes, i));
    if(!line || line->len < 2) { if(line) g_array_unref(line); continue; }
    // points close enough together that a bending lens cannot open a gap between two of them
    GArray *dense = g_array_new(FALSE, FALSE, sizeof(float));
    for(guint k = 0; k < line->len / 2; k++)
    {
      const float *a = &g_array_index(line, float, 2 * k);
      const float *b = k + 1 < line->len / 2 ? a + 2 : a;
      const int steps = MAX(1, (int)(hypotf(b[0] - a[0], b[1] - a[1]) / 0.01f));
      for(int s = 0; s < steps; s++)
      {
        const float p[2] = { a[0] + (b[0] - a[0]) * s / steps, a[1] + (b[1] - a[1]) * s / steps };
        g_array_append_vals(dense, p, 2);
      }
    }
    g_array_unref(line);
    g_ptr_array_add(out, dense);
  }
  // how wide the brush is there: measure it in the middle of what was painted
  *radius = 0.0f;
  if(out->len)
  {
    const GArray *first = g_ptr_array_index(out, 0);
    const float mx = g_array_index(first, float, 0), my = g_array_index(first, float, 1);
    float probe[4] = { mx, my, mx + (float)(brush * MIN(1.0, 1.0 / aspect)), my };
    dt_bridge_view_to_fill(imgid, probe, 2);
    *radius = hypotf(probe[2] - probe[0], probe[3] - probe[1]);
  }
  for(guint i = 0; i < out->len; i++)
  {
    GArray *a = g_ptr_array_index(out, i);
    dt_bridge_view_to_fill(imgid, (float *)a->data, a->len / 2);
  }
  return out;
}

// the fills already in the photo and this one, in a file named after what is in it. The name, or NULL
static char *_save(const int imgid, const float box[4], const int pw, const int ph, const float *rgba, char **err)
{
  GByteArray *data = g_byte_array_new();
  g_byte_array_append(data, (const guint8 *)"LHF1", 4);
  uint32_t count = 0;
  g_byte_array_append(data, (const guint8 *)&count, sizeof(count));
  char *old = dt_bridge_fill_file(imgid);
  if(old)
  {
    char *path = dt_matte_path(old);
    gchar *was = NULL;
    gsize len = 0;
    if(!g_file_get_contents(path, &was, &len, NULL) || len < 8 || memcmp(was, "LHF1", 4))
    {
      _fill_err(err, "what was removed before cannot be read: its file in lighthouse-mattes is gone or damaged");
      g_free(path);
      g_free(old);
      g_free(was);
      g_byte_array_unref(data);
      return NULL;
    }
    memcpy(&count, was + 4, sizeof(count));
    g_byte_array_append(data, (const guint8 *)was + 8, len - 8);
    g_free(was);
    g_free(path);
    g_free(old);
  }
  if(count >= 64)
  {
    _fill_err(err, "this photo has as many AI removals as it can hold");
    g_byte_array_unref(data);
    return NULL;
  }
  count++;
  memcpy(data->data + 4, &count, sizeof(count));
  const uint32_t size[2] = { pw, ph };
  g_byte_array_append(data, (const guint8 *)box, 4 * sizeof(float));
  g_byte_array_append(data, (const guint8 *)size, sizeof(size));
  g_byte_array_append(data, (const guint8 *)rgba, sizeof(float) * 4 * pw * ph);
  char *sum = g_compute_checksum_for_data(G_CHECKSUM_SHA1, data->data, data->len);
  char *name = g_strdup_printf("%.24s.lhf", sum);
  g_free(sum);
  char *path = dt_matte_path(name), *dir = g_path_get_dirname(path);
  g_mkdir_with_parents(dir, 0700);
  if(!g_file_set_contents(path, (const char *)data->data, data->len, NULL))
  {
    _fill_err(err, "could not save the fill");
    g_clear_pointer(&name, g_free);
  }
  g_free(dir);
  g_free(path);
  g_byte_array_unref(data);
  return name;
}

char *dt_bridge_fill_json(const int imgid, void *strokes_jsonarray, const double radius, char **err)
{
  if(!dt_matte_have_model(MODEL))
  {
    _fill_err(err, "the Remove model is not downloaded: call download_ai_model with lighthouse-inpaint first");
    return NULL;
  }
  double aspect = 1.0;
  if(!dt_bridge_view_aspect(imgid, &aspect))
  {
    _fill_err(err, "no such photo");
    return NULL;
  }
  const double brush = CLAMP(radius, 0.001, 0.25);
  float rx = 0.0f;
  GPtrArray *areas = _areas(imgid, strokes_jsonarray, brush, aspect, &rx);
  char *answer = NULL;
  float *render = NULL, *hole = NULL, *picture = NULL, *small = NULL, *rgba = NULL;
  if(!areas->len)
  {
    _fill_err(err, "give `strokes` (lists of [x, y] points) with a `radius`");
    goto done;
  }
  // how big a part of the photo this is decides how finely it is rendered
  float lo[2] = { 2.0f, 2.0f }, hi[2] = { -1.0f, -1.0f };
  for(guint i = 0; i < areas->len; i++)
  {
    const GArray *a = g_ptr_array_index(areas, i);
    for(guint k = 0; k < a->len; k++)
    {
      const float v = g_array_index(a, float, k);
      lo[k & 1] = MIN(lo[k & 1], v);
      hi[k & 1] = MAX(hi[k & 1], v);
    }
  }
  const double crop_frac = CLAMP(2.5 * MAX(hi[0] - lo[0] + 2 * rx, hi[1] - lo[1] + 2 * rx), 0.05, 1.0);

  int w = 0, h = 0, raw = 0;
  render = _render_input(imgid, crop_frac, &w, &h, &raw);
  if(!render)
  {
    _fill_err(err, "could not render this photo");
    goto done;
  }
  hole = g_try_malloc0(sizeof(float) * w * h);
  if(!hole) goto done;
  const float r = rx * w;
  for(guint i = 0; i < areas->len; i++)
  {
    const GArray *a = g_ptr_array_index(areas, i);
    const int n = a->len / 2;
    float *px = g_malloc(sizeof(float) * 2 * n);
    for(int k = 0; k < n; k++)
    {
      px[2 * k] = g_array_index(a, float, 2 * k) * w;
      px[2 * k + 1] = g_array_index(a, float, 2 * k + 1) * h;
    }
    for(int k = 0; k < n; k++)
    {
      // the points are close together: a disc at each, and between them, is the stroke
      const float dx = k + 1 < n ? px[2 * k + 2] - px[2 * k] : 0.0f, dy = k + 1 < n ? px[2 * k + 3] - px[2 * k + 1] : 0.0f;
      const int m = MAX(1, (int)(hypotf(dx, dy) / MAX(1.0f, r / 3)));
      for(int t = 0; t < m; t++) _disc(hole, w, h, px[2 * k] + dx * t / m, px[2 * k + 1] + dy * t / m, MAX(r, 1.5f));
    }
    g_free(px);
  }
  int x0 = w, y0 = h, x1 = -1, y1 = -1;
  size_t covered = 0;
  for(int y = 0; y < h; y++)
    for(int x = 0; x < w; x++)
      if(hole[(size_t)y * w + x] > 0.5f)
      {
        x0 = MIN(x0, x), x1 = MAX(x1, x), y0 = MIN(y0, y), y1 = MAX(y1, y);
        covered++;
      }
  if(x1 < 0) { _fill_err(err, "nothing of the photo is covered"); goto done; }
  if(covered > (size_t)w * h / 2) { _fill_err(err, "that covers most of the photo: paint less"); goto done; }

  // the model's square: around the hole, with as much again of the surroundings, inside the picture
  const int want = MAX(MIN(NET, MIN(w, h)), (int)(2.2f * MAX(x1 - x0 + 1, y1 - y0 + 1)));
  const int cw = MIN(want, w), ch = MIN(want, h);
  const int cx = CLAMP((x0 + x1) / 2 - cw / 2, 0, w - cw), cy = CLAMP((y0 + y1) / 2 - ch / 2, 0, h - ch);
  const float gain = raw ? _gain(render, w, cx, cy, cw, ch) : 1.0f;
  picture = g_try_malloc(sizeof(float) * 3 * cw * ch);
  float *part = g_try_malloc(sizeof(float) * cw * ch);
  small = g_try_malloc(sizeof(float) * 3 * NET * NET);
  float *small_hole = g_try_malloc(sizeof(float) * NET * NET);
  gboolean ok = picture && part && small && small_hole;
  if(ok)
  {
    for(int y = 0; y < ch; y++)
      for(int x = 0; x < cw; x++)
      {
        const float *p = render + 4 * ((size_t)(cy + y) * w + cx + x);
        for(int c = 0; c < 3; c++) picture[3 * ((size_t)y * cw + x) + c] = _to_net(p[c], gain, raw);
        part[(size_t)y * cw + x] = hole[(size_t)(cy + y) * w + cx + x];
      }
    dt_matte_resize(picture, cw, ch, small, NET, NET, 3);
    dt_matte_resize(part, cw, ch, small_hole, NET, NET, 1);
    ok = _inpaint(small, small_hole, err);
  }
  g_free(part);
  g_free(small_hole);
  if(!ok) goto done;
  dt_matte_resize(small, NET, NET, picture, cw, ch, 3);

  // what is kept: the hole and a soft rim around it
  const int feather = MAX(2, (int)(0.004f * MAX(w, h)));
  const int bx0 = MAX(cx, x0 - feather), bx1 = MIN(cx + cw - 1, x1 + feather);
  const int by0 = MAX(cy, y0 - feather), by1 = MIN(cy + ch - 1, y1 + feather);
  const int bw = bx1 - bx0 + 1, bh = by1 - by0 + 1;
  rgba = g_try_malloc(sizeof(float) * 4 * bw * bh);
  if(!rgba) goto done;
  for(int y = 0; y < bh; y++)
    for(int x = 0; x < bw; x++)
    {
      const int X = bx0 + x, Y = by0 + y;
      float *o = rgba + 4 * ((size_t)y * bw + x);
      for(int c = 0; c < 3; c++) o[c] = _from_net(picture[3 * ((size_t)(Y - cy) * cw + X - cx) + c], gain, raw);
      float alpha = hole[(size_t)Y * w + X];
      if(alpha < 0.5f)
      {
        float near = feather + 1.0f;
        for(int j = -feather; j <= feather; j++)
          for(int i = -feather; i <= feather; i++)
            if(X + i >= 0 && X + i < w && Y + j >= 0 && Y + j < h && hole[(size_t)(Y + j) * w + X + i] > 0.5f)
              near = MIN(near, hypotf(i, j));
        alpha = CLIP(1.0f - near / (feather + 1.0f));
      }
      o[3] = alpha;
    }
  int pw = bw, ph = bh;
  float *kept = rgba;
  if(MAX(bw, bh) > MAX_PATCH)
  {
    const double k = (double)MAX_PATCH / MAX(bw, bh);
    pw = MAX(1, (int)(bw * k)), ph = MAX(1, (int)(bh * k));
    kept = g_try_malloc(sizeof(float) * 4 * pw * ph);
    if(!kept) goto done;
    dt_matte_resize(rgba, bw, bh, kept, pw, ph, 4);
  }
  const float box[4] = { (float)bx0 / w, (float)by0 / h, (float)bw / w, (float)bh / h };
  char *name = _save(imgid, box, pw, ph, kept, err);
  if(kept != rgba) g_free(kept);
  if(name && dt_bridge_set_fill(imgid, name, err)) answer = g_strdup_printf("{\"ok\":true,\"file\":\"%s\"}", name);
  g_free(name);

done:
  g_ptr_array_free(areas, TRUE);
  g_free(render);
  g_free(hole);
  g_free(picture);
  g_free(small);
  g_free(rgba);
  if(!answer && err && !*err) *err = g_strdup("not enough memory");
  return answer;
}

#else // HAVE_AI

#include <glib.h>

char *dt_bridge_fill_json(const int imgid, void *strokes_jsonarray, const double radius, char **err)
{
  if(err) *err = g_strdup("AI is not available in this build");
  return NULL;
}

#endif // HAVE_AI
