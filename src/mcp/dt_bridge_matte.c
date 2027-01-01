/*
    Pixel-precise selections: a model that knows sky, or the salient subject, says roughly what is wanted, the picture
    itself says exactly where its edge is. The result is a matte, a gray image kept in the library's folder and read by
    the "external raster masks" module.
*/
#include "dt_bridge_matte.h"

#ifdef HAVE_AI

#include <cairo.h>
#include <curl/curl.h>
#include <glib/gstdio.h>
#include <math.h>
#include <string.h>

#include "ai/backend.h"
#include "common/curl_tools.h"
#include "common/darktable.h"
#include "common/file_location.h"
#include "common/guided_filter.h"
#include "common/math.h"

// the two models, from where their authors publish them (both MIT or Apache-2.0), checked against these sums
typedef struct _matte_model_t
{
  const char *id, *name, *url, *sha256;
  int size;
  float mean[3], std[3];
  const char *task;
} _matte_model_t;

static const _matte_model_t _models[] = {
  { "lighthouse-sky", "sky (U2-Net, MIT, xiongzhu666)",
    "https://huggingface.co/JianyuanWang/skyseg/resolve/main/skyseg.onnx",
    "ab9c34c64c3d821220a2886a4a06da4642ffa14d5b30e8d5339056a089aa1d39",
    320, { 0.485f, 0.456f, 0.406f }, { 0.229f, 0.224f, 0.225f }, "matte" },
  { "lighthouse-subject", "subject (IS-Net general use, Apache-2.0, Qin et al.)",
    "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx",
    "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a",
    1024, { 0.5f, 0.5f, 0.5f }, { 1.0f, 1.0f, 1.0f }, "matte" },
  // for Depth blur: how far off each part of a picture is
  { "lighthouse-depth", "depth (Depth Anything V2 Small, Apache-2.0, Yang et al.)",
    "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx",
    "afb6a5c28f3b6bf1618c6e43f02073ef9dfdc70e937502d51603e57b0a1df10c",
    518, { 0.485f, 0.456f, 0.406f }, { 0.229f, 0.224f, 0.225f }, "depth" },
  // for People (dt_bridge_faces.c): where the faces are, and whose they look like
  { "lighthouse-face-detect", "face detection (YuNet, MIT, Wu et al.)",
    "https://huggingface.co/opencv/face_detection_yunet/resolve/main/face_detection_yunet_2023mar.onnx",
    "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", 640, { 0 }, { 0 }, "face" },
  { "lighthouse-face-match", "face matching (SFace, Apache-2.0, Zhong et al.)",
    "https://huggingface.co/opencv/face_recognition_sface/resolve/main/face_recognition_sface_2021dec.onnx",
    "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79", 112, { 0 }, { 0 }, "face" },
  // for Remove with AI (dt_bridge_fill.c)
  { "lighthouse-inpaint", "remove (LaMa, Apache-2.0, Suvorov et al.)",
    "https://huggingface.co/Carve/LaMa-ONNX/resolve/main/lama_fp32.onnx",
    "1faef5301d78db7dda502fe59966957ec4b79dd64e16f03ed96913c7a4eb68d6", 512, { 0 }, { 0 }, "inpaint" },
};

static const _matte_model_t *_model(const char *id)
{
  for(size_t i = 0; i < G_N_ELEMENTS(_models); i++)
    if(!g_strcmp0(_models[i].id, id)) return &_models[i];
  return NULL;
}

static char *_model_dir(const char *id)
{
  return g_build_filename(g_get_user_data_dir(), "darktable", "models", id, NULL);
}

gboolean dt_matte_have_model(const char *id)
{
  char *dir = _model_dir(id);
  char *file = g_build_filename(dir, "model.onnx", NULL);
  char *conf = g_build_filename(dir, "config.json", NULL);
  const gboolean have = g_file_test(file, G_FILE_TEST_EXISTS) && g_file_test(conf, G_FILE_TEST_EXISTS);
  g_free(conf);
  g_free(file);
  g_free(dir);
  return have;
}

typedef struct _fetch_t
{
  FILE *f;
  GChecksum *sum;
  dt_matte_progress_t progress;
  const char *id;
} _fetch_t;

static size_t _fetch_write(void *ptr, size_t size, size_t n, void *data)
{
  _fetch_t *t = data;
  g_checksum_update(t->sum, ptr, size * n);
  return fwrite(ptr, size, n, t->f);
}

static int _fetch_progress(void *data, curl_off_t total, curl_off_t now, curl_off_t ut, curl_off_t un)
{
  _fetch_t *t = data;
  if(t->progress && total > 0) t->progress(t->id, (double)now / total, NULL);
  return 0;
}

gboolean dt_matte_download(const char *id, dt_matte_progress_t progress, char **err)
{
  const _matte_model_t *m = _model(id);
  if(!m) { if(err) *err = g_strdup_printf("no such model: %s", id); return FALSE; }
  if(dt_matte_have_model(id)) return TRUE;
  char *dir = _model_dir(id);
  g_mkdir_with_parents(dir, 0700);
  char *part = g_build_filename(dir, "model.part", NULL);
  _fetch_t t = { g_fopen(part, "wb"), g_checksum_new(G_CHECKSUM_SHA256), progress, id };
  CURL *curl = t.f ? curl_easy_init() : NULL;
  CURLcode res = CURLE_WRITE_ERROR;
  if(curl)
  {
    dt_curl_init(curl, FALSE);
    curl_easy_setopt(curl, CURLOPT_URL, m->url);
    curl_easy_setopt(curl, CURLOPT_FOLLOWLOCATION, 1L);
    curl_easy_setopt(curl, CURLOPT_FAILONERROR, 1L);
    curl_easy_setopt(curl, CURLOPT_WRITEFUNCTION, _fetch_write);
    curl_easy_setopt(curl, CURLOPT_WRITEDATA, &t);
    curl_easy_setopt(curl, CURLOPT_NOPROGRESS, 0L);
    curl_easy_setopt(curl, CURLOPT_XFERINFOFUNCTION, _fetch_progress);
    curl_easy_setopt(curl, CURLOPT_XFERINFODATA, &t);
    res = curl_easy_perform(curl);
    curl_easy_cleanup(curl);
  }
  const gboolean closed = t.f && fclose(t.f) == 0;
  gboolean ok = closed && res == CURLE_OK && !strcmp(g_checksum_get_string(t.sum), m->sha256);
  if(ok)
  {
    char *file = g_build_filename(dir, "model.onnx", NULL);
    char *conf = g_build_filename(dir, "config.json", NULL);
    char *json = g_strdup_printf("{\"id\":\"%s\",\"name\":\"%s\",\"task\":\"%s\"}", m->id, m->name, m->task);
    ok = g_rename(part, file) == 0 && g_file_set_contents(conf, json, -1, NULL);
    g_free(json);
    g_free(conf);
    g_free(file);
  }
  if(!ok)
  {
    g_unlink(part);
    if(err)
      *err = g_strdup_printf("could not download the model %s: %s", id,
                             res != CURLE_OK ? curl_easy_strerror(res) : "the file is not the expected one");
  }
  g_checksum_free(t.sum);
  g_free(part);
  g_free(dir);
  return ok;
}

// bilinear for any size change; a large reduction averages the pixels it covers, so fine detail does not alias
static void _resize(const float *in, const int iw, const int ih, float *out, const int ow, const int oh, const int ch)
{
  const float sx = (float)iw / ow, sy = (float)ih / oh;
  const int nx = MAX(1, (int)ceilf(sx)), ny = MAX(1, (int)ceilf(sy));
  DT_OMP_FOR()
  for(int y = 0; y < oh; y++)
    for(int x = 0; x < ow; x++)
      for(int c = 0; c < ch; c++)
      {
        float sum = 0.0f;
        for(int j = 0; j < ny; j++)
          for(int i = 0; i < nx; i++)
          {
            const float fx = CLAMP((x + (i + 0.5f) / nx) * sx - 0.5f, 0.0f, iw - 1.0f);
            const float fy = CLAMP((y + (j + 0.5f) / ny) * sy - 0.5f, 0.0f, ih - 1.0f);
            const int x0 = (int)fx, y0 = (int)fy, x1 = MIN(x0 + 1, iw - 1), y1 = MIN(y0 + 1, ih - 1);
            const float ax = fx - x0, ay = fy - y0;
            sum += (1 - ay) * ((1 - ax) * in[((size_t)y0 * iw + x0) * ch + c] + ax * in[((size_t)y0 * iw + x1) * ch + c])
                   + ay * ((1 - ax) * in[((size_t)y1 * iw + x0) * ch + c] + ax * in[((size_t)y1 * iw + x1) * ch + c]);
          }
        out[((size_t)y * ow + x) * ch + c] = sum / (nx * ny);
      }
}

// the model's answer for the part of `rgb` (0..1) at x0,y0 of cw x ch pixels, as a cw x ch probability
static float *_infer(dt_ai_context_t *ctx, const _matte_model_t *m, const float *rgb, const int w, const int x0,
                     const int y0, const int cw, const int ch, const gboolean mirror)
{
  const int s = m->size;
  float *crop = g_try_malloc(sizeof(float) * 3 * cw * ch);
  float *small = g_try_malloc(sizeof(float) * 3 * s * s);
  float *input = g_try_malloc(sizeof(float) * 3 * s * s);
  float *result = g_try_malloc(sizeof(float) * cw * ch);
  const int nout = dt_ai_get_output_count(ctx);
  dt_ai_tensor_t *outs = g_new0(dt_ai_tensor_t, MAX(nout, 1));
  int64_t *shapes = g_new0(int64_t, 4 * MAX(nout, 1));
  gboolean ok = crop && small && input && result && nout > 0;
  if(ok)
  {
    for(int y = 0; y < ch; y++)
      for(int x = 0; x < cw; x++)
        memcpy(crop + ((size_t)y * cw + (mirror ? cw - 1 - x : x)) * 3, rgb + ((size_t)(y0 + y) * w + x0 + x) * 3,
               3 * sizeof(float));
    _resize(crop, cw, ch, small, s, s, 3);
    for(int c = 0; c < 3; c++)
      for(size_t k = 0; k < (size_t)s * s; k++) input[c * (size_t)s * s + k] = (small[3 * k + c] - m->mean[c]) / m->std[c];
  }
  for(int i = 0; ok && i < nout; i++)
  {
    const int nd = dt_ai_get_output_shape(ctx, i, shapes + 4 * i, 4);
    size_t n = 1;
    for(int d = 0; d < nd && d < 4; d++) n *= MAX(shapes[4 * i + d], 1);
    outs[i] = (dt_ai_tensor_t){ g_try_malloc(sizeof(float) * n), DT_AI_FLOAT, shapes + 4 * i, nd };
    ok = nd > 0 && outs[i].data;
  }
  if(ok)
  {
    int64_t in_shape[4] = { 1, 3, s, s };
    dt_ai_tensor_t in = { input, DT_AI_FLOAT, in_shape, 4 };
    ok = dt_ai_run(ctx, &in, 1, outs, nout) == 0;
  }
  if(ok)
  {
    float *p = outs[0].data;
    for(size_t k = 0; k < (size_t)s * s; k++) p[k] = CLIP(p[k]);
    _resize(p, s, s, result, cw, ch, 1);
    if(mirror)
      for(int y = 0; y < ch; y++)
        for(int x = 0; x < cw / 2; x++)
        {
          float *a = result + (size_t)y * cw + x, *b = result + (size_t)y * cw + cw - 1 - x;
          const float t = *a; *a = *b; *b = t;
        }
  }
  for(int i = 0; i < nout; i++) g_free(outs[i].data);
  g_free(outs);
  g_free(shapes);
  g_free(crop);
  g_free(small);
  g_free(input);
  if(!ok) { g_free(result); return NULL; }
  return result;
}

static dt_ai_context_t *_load(const char *id)
{
  dt_ai_environment_t *env = dt_ai_env_init(NULL);      // scanned afresh: the model may just have been downloaded
  dt_ai_context_t *ctx = env ? dt_ai_load_model(env, id, "model.onnx", DT_AI_PROVIDER_CONFIGURED) : NULL;
  if(env) dt_ai_env_destroy(env);
  return ctx;
}

// the sky model sees 320 x 320. It looks at the picture as it is, mirrored, and brightened: dim and hazy sky that it
// passes over in the first two is plain to it in the third
static float *_sky_probability(const float *rgb, const int w, const int h, char **err)
{
  const _matte_model_t *m = _model("lighthouse-sky");
  dt_ai_context_t *ctx = _load(m->id);
  if(!ctx) { *err = g_strdup("could not load the sky model"); return NULL; }
  const size_t n = (size_t)w * h;
  float *bright = g_try_malloc(sizeof(float) * 3 * n);
  for(size_t k = 0; bright && k < 3 * n; k++) bright[k] = sqrtf(rgb[k]);
  float *p = _infer(ctx, m, rgb, w, 0, 0, w, h, FALSE);
  float *mirrored = _infer(ctx, m, rgb, w, 0, 0, w, h, TRUE);
  float *lit = bright ? _infer(ctx, m, bright, w, 0, 0, w, h, FALSE) : NULL;
  dt_ai_unload_model(ctx);
  g_free(bright);
  if(p && mirrored)
    for(size_t k = 0; k < n; k++) p[k] = 0.5f * (p[k] + mirrored[k]);
  if(p && lit)
  {
    // real sky stays sky when it is brightened; dark rock that passed for a night sky does not
    size_t sure = 0, sure_lit = 0;
    for(size_t k = 0; k < n; k++)
    {
      sure += p[k] > 0.7f;
      sure_lit += lit[k] > 0.7f;
    }
    const gboolean mistaken = sure_lit < sure / 10;
    for(size_t k = 0; k < n; k++) p[k] = mistaken ? 0.0f : MAX(p[k], lit[k]);
    dt_print(DT_DEBUG_AI, "[sky] sure of %.3f of the picture, brightened %.3f", (double)sure / n, (double)sure_lit / n);
  }
  g_free(mirrored);
  g_free(lit);
  if(!p) *err = g_strdup("the sky model failed");
  return p;
}

float *dt_matte_depth(const float *rgb, const int w, const int h, char **err)
{
  const _matte_model_t *m = _model("lighthouse-depth");
  dt_ai_context_t *ctx = _load(m->id);
  if(!ctx) { *err = g_strdup("could not load the depth model"); return NULL; }
  // the picture keeps its shape, and the model wants both sides in steps of 14
  const float k = (float)m->size / MAX(w, h);
  const int sw = MAX(14, (int)lroundf(w * k / 14) * 14), sh = MAX(14, (int)lroundf(h * k / 14) * 14);
  const size_t n = (size_t)sw * sh;
  float *small = g_try_malloc(sizeof(float) * 3 * n);
  float *input = g_try_malloc(sizeof(float) * 3 * n);
  float *closeness = g_try_malloc(sizeof(float) * n);
  float *out = g_try_malloc(sizeof(float) * w * h);
  gboolean ok = small && input && closeness && out && dt_ai_get_output_count(ctx) == 1;
  if(ok)
  {
    _resize(rgb, w, h, small, sw, sh, 3);
    for(int c = 0; c < 3; c++)
      for(size_t i = 0; i < n; i++) input[c * n + i] = (small[3 * i + c] - m->mean[c]) / m->std[c];
    int64_t in_shape[4] = { 1, 3, sh, sw }, out_shape[3] = { 1, sh, sw };
    dt_ai_tensor_t in = { input, DT_AI_FLOAT, in_shape, 4 };
    dt_ai_tensor_t answer = { closeness, DT_AI_FLOAT, out_shape, 3 };
    ok = dt_ai_run(ctx, &in, 1, &answer, 1) == 0;
  }
  dt_ai_unload_model(ctx);
  if(ok)
  {
    // the answer is larger for what is nearer, on no particular scale: 0 is the farthest here, 1 the nearest
    float lo = closeness[0], hi = closeness[0];
    for(size_t i = 1; i < n; i++) lo = MIN(lo, closeness[i]), hi = MAX(hi, closeness[i]);
    for(size_t i = 0; i < n; i++) closeness[i] = (closeness[i] - lo) / MAX(hi - lo, 1e-6f);
    float *big = g_try_malloc(sizeof(float) * w * h);
    ok = big != NULL;
    if(ok)
    {
      _resize(closeness, sw, sh, big, w, h, 1);
      // so that a closeness thing's blur stops at its edge and not beside it
      guided_filter(rgb, big, out, w, h, 3, MAX(3, w / 200), 0.01f, 1.0f, 0.0f, 1.0f);
    }
    g_free(big);
  }
  g_free(small);
  g_free(input);
  g_free(closeness);
  if(!ok)
  {
    g_free(out);
    *err = g_strdup("the depth model failed");
    return NULL;
  }
  return out;
}

// solve the small system of the color fit (Gauss-Jordan, 6 unknowns, 3 right-hand sides)
static gboolean _solve6(double a[6][9])
{
  for(int c = 0; c < 6; c++)
  {
    int p = c;
    for(int r = c + 1; r < 6; r++)
      if(fabs(a[r][c]) > fabs(a[p][c])) p = r;
    if(fabs(a[p][c]) < 1e-12) return FALSE;
    for(int k = 0; k < 9; k++) { const double t = a[c][k]; a[c][k] = a[p][k]; a[p][k] = t; }
    for(int r = 0; r < 6; r++)
    {
      if(r == c) continue;
      const double f = a[r][c] / a[c][c];
      for(int k = c; k < 9; k++) a[r][k] -= f * a[c][k];
    }
  }
  for(int c = 0; c < 6; c++)
    for(int k = 6; k < 9; k++) a[c][k] /= a[c][c];
  return TRUE;
}

static inline void _terms(const int x, const int y, const int w, const int h, double t[6])
{
  const double u = (double)x / w - 0.5, v = (double)y / h - 0.5;
  t[0] = 1; t[1] = u; t[2] = v; t[3] = u * u; t[4] = v * v; t[5] = u * v;
}

// where the model is unsure toward a frame edge but the picture carries on unchanged, the sky carries on too: fit how
// the certain sky's color varies across the frame, then let it spread over smooth pixels that follow that fit
static void _sky_extend(const float *rgb, float *p, const int w, const int h)
{
  double a[6][9] = { { 0 } };
  size_t n = 0;
  for(int y = 0; y < h; y += 3)
    for(int x = 0; x < w; x += 3)
    {
      if(p[(size_t)y * w + x] < 0.9f) continue;
      double t[6];
      _terms(x, y, w, h, t);
      const float *c = rgb + 3 * ((size_t)y * w + x);
      for(int i = 0; i < 6; i++)
      {
        for(int j = 0; j < 6; j++) a[i][j] += t[i] * t[j];
        for(int k = 0; k < 3; k++) a[i][6 + k] += t[i] * c[k];
      }
      n++;
    }
  if(n < 200) return;
  for(int i = 1; i < 6; i++) a[i][i] += 0.0005 * n;     // keep the fit from bending wildly away from what it saw
  if(!_solve6(a)) return;
  float *d = g_malloc(sizeof(float) * w * h);
  double err2 = 0;
  size_t ne = 0;
  for(int y = 0; y < h; y++)
    for(int x = 0; x < w; x++)
    {
      double t[6];
      _terms(x, y, w, h, t);
      const float *c = rgb + 3 * ((size_t)y * w + x);
      double s = 0;
      for(int k = 0; k < 3; k++)
      {
        double f = 0;
        for(int i = 0; i < 6; i++) f += a[i][6 + k] * t[i];
        s += (c[k] - f) * (c[k] - f);
      }
      d[(size_t)y * w + x] = sqrtf((float)s);
      if(p[(size_t)y * w + x] >= 0.9f) { err2 += s; ne++; }
    }
  const float tol = CLAMP(2.0f * sqrtf((float)(err2 / MAX(ne, 1))), 0.04f, 0.16f);
  // spread from the certain sky, one neighbor at a time, over pixels that fit and do not jump from the last one
  int *queue = g_malloc(sizeof(int) * w * h);
  uint8_t *seen = g_malloc0((size_t)w * h);
  size_t head = 0, tail = 0;
  for(int k = 0; k < w * h; k++)
    if(p[k] >= 0.9f) { seen[k] = 1; queue[tail++] = k; }
  while(head < tail)
  {
    const int k = queue[head++], x = k % w, y = k / w;
    const int nb[4] = { x > 0 ? k - 1 : -1, x < w - 1 ? k + 1 : -1, y > 0 ? k - w : -1, y < h - 1 ? k + w : -1 };
    for(int i = 0; i < 4; i++)
    {
      const int j = nb[i];
      if(j < 0 || seen[j] || d[j] > tol) continue;
      const float jump = fabsf(rgb[3 * j] - rgb[3 * k]) + fabsf(rgb[3 * j + 1] - rgb[3 * k + 1])
                         + fabsf(rgb[3 * j + 2] - rgb[3 * k + 2]);
      if(jump > 0.07f) continue;
      seen[j] = 1;
      p[j] = MAX(p[j], 0.95f);
      queue[tail++] = j;
    }
  }
  g_free(seen);
  g_free(queue);
  g_free(d);
}

// snap a rough probability to the edges in the picture, then firm it up: what is half in stays soft, the rest is decided
static void _refine(const float *rgb, float *p, const int w, const int h)
{
  float *out = g_malloc(sizeof(float) * w * h);
  guided_filter(rgb, p, out, w, h, 3, MAX(3, w / 200), 0.01f, 1.0f, 0.0f, 1.0f);
  for(size_t k = 0; k < (size_t)w * h; k++) p[k] = CLIP((out[k] - 0.25f) / 0.5f);
  g_free(out);
}

float *dt_matte_sky(const float *rgb, const int w, const int h, char **err)
{
  float *p = _sky_probability(rgb, w, h, err);
  if(!p) return NULL;
  size_t sure = 0;
  for(size_t k = 0; k < (size_t)w * h; k++) sure += p[k] > 0.7f;
  if(sure < (size_t)w * h / 200)
  {
    g_free(p);
    *err = g_strdup("no sky found in this photo");
    return NULL;
  }
  _sky_extend(rgb, p, w, h);
  _refine(rgb, p, w, h);
  return p;
}

// keep the part of `p` above one half that holds pixel `seed`, and its soft rim
static size_t _component(float *p, const int w, const int h, const int seed)
{
  int *queue = g_malloc(sizeof(int) * w * h);
  uint8_t *in = g_malloc0((size_t)w * h);
  size_t head = 0, tail = 0;
  if(p[seed] > 0.5f) { in[seed] = 1; queue[tail++] = seed; }
  while(head < tail)
  {
    const int k = queue[head++], x = k % w, y = k / w;
    const int nb[4] = { x > 0 ? k - 1 : -1, x < w - 1 ? k + 1 : -1, y > 0 ? k - w : -1, y < h - 1 ? k + w : -1 };
    for(int i = 0; i < 4; i++)
      if(nb[i] >= 0 && !in[nb[i]] && p[nb[i]] > 0.5f) { in[nb[i]] = 1; queue[tail++] = nb[i]; }
  }
  // the rim: what is within a few pixels of the part
  const int rim = MAX(3, w / 150);
  for(int r = 0; r < rim; r++)
  {
    const size_t end = tail;
    for(size_t q = r ? head : 0; q < end; q++)
    {
      const int k = queue[q], x = k % w, y = k / w;
      const int nb[4] = { x > 0 ? k - 1 : -1, x < w - 1 ? k + 1 : -1, y > 0 ? k - w : -1, y < h - 1 ? k + w : -1 };
      for(int i = 0; i < 4; i++)
        if(nb[i] >= 0 && !in[nb[i]]) { in[nb[i]] = 1; queue[tail++] = nb[i]; }
    }
    head = end;
  }
  size_t n = 0;
  for(int k = 0; k < w * h; k++)
  {
    if(!in[k]) p[k] = 0.0f;
    n += p[k] > 0.5f;
  }
  g_free(in);
  g_free(queue);
  return n;
}

float *dt_matte_salient(const float *rgb, const int w, const int h)
{
  const _matte_model_t *m = _model("lighthouse-subject");
  dt_ai_context_t *ctx = dt_matte_have_model(m->id) ? _load(m->id) : NULL;
  if(!ctx) return NULL;
  float *p = _infer(ctx, m, rgb, w, 0, 0, w, h, FALSE);
  dt_ai_unload_model(ctx);
  return p;
}

float *dt_matte_subject(const float *rgb, const int w, const int h, const float *salient, const float *pointed,
                        const int seed_x, const int seed_y, char **err)
{
  const size_t n = (size_t)w * h;
  float *out = NULL;
  if(salient)
  {
    float *p = g_try_malloc(sizeof(float) * n);
    if(p) memcpy(p, salient, sizeof(float) * n);
    // its cut-out is the finer one, used when it and the click agree on what the thing is
    int seed = seed_y * w + seed_x;
    const int reach = MAX(4, w / 100);
    for(int r = 1; p && p[seed] <= 0.5f && r <= reach; r++)
      for(int a = 0; a < 16; a++)
      {
        const int x = seed_x + (int)lroundf(r * cosf(a * (float)M_PI / 8.0f));
        const int y = seed_y + (int)lroundf(r * sinf(a * (float)M_PI / 8.0f));
        if(x >= 0 && y >= 0 && x < w && y < h && p[y * w + x] > 0.5f) { seed = y * w + x; break; }
      }
    if(p && _component(p, w, h, seed) > n / 2000)
    {
      size_t both = 0, either = 0, meant = 0;
      for(size_t k = 0; pointed && k < n; k++)
      {
        const gboolean a = p[k] > 0.5f, b = pointed[k] > 0.5f;
        both += a && b;
        either += a || b;
        meant += b;
      }
      // a click answered with most of the frame was not understood: thin things, like a fence, do that
      if(!pointed || both * 2 > either || meant * 5 > n * 3) out = p;
    }
    if(!out) g_free(p);
  }
  if(!out && pointed)
  {
    // the click model is sure or it is not: its half-hearted values would come out of the edge fitting as blotches
    out = g_malloc(sizeof(float) * n);
    for(size_t k = 0; k < n; k++) out[k] = pointed[k] > 0.5f ? 1.0f : 0.0f;
  }
  if(!out) { *err = g_strdup("found nothing at that point"); return NULL; }
  _refine(rgb, out, w, h);
  return out;
}

void dt_matte_resize(const float *in, const int iw, const int ih, float *out, const int ow, const int oh, const int ch)
{
  _resize(in, iw, ih, out, ow, oh, ch);
}

#endif // HAVE_AI

#include <cairo.h>
#include <glib/gstdio.h>

#include "common/darktable.h"
#include "common/file_location.h"
#include "common/math.h"

char *dt_matte_path(const char *file)
{
  char config[PATH_MAX] = { 0 };
  dt_loc_get_user_config_dir(config, sizeof(config));
  return g_build_filename(config, DT_MATTE_DIR, file, NULL);
}

gboolean dt_matte_write(const float *mask, const int w, const int h, const char *file)
{
  char *path = dt_matte_path(file);
  char *dir = g_path_get_dirname(path);
  g_mkdir_with_parents(dir, 0700);
  cairo_surface_t *surf = cairo_image_surface_create(CAIRO_FORMAT_RGB24, w, h);
  const int stride = cairo_image_surface_get_stride(surf);
  cairo_surface_flush(surf);
  unsigned char *data = cairo_image_surface_get_data(surf);
  for(int y = 0; y < h; y++)
  {
    uint32_t *row = (uint32_t *)(data + (size_t)y * stride);
    for(int x = 0; x < w; x++)
    {
      const uint32_t v = (uint32_t)(CLIP(mask[(size_t)y * w + x]) * 255.0f + 0.5f);
      row[x] = v << 16 | v << 8 | v;
    }
  }
  cairo_surface_mark_dirty(surf);
  const gboolean ok = cairo_surface_write_to_png(surf, path) == CAIRO_STATUS_SUCCESS;
  cairo_surface_destroy(surf);
  g_free(dir);
  g_free(path);
  return ok;
}
