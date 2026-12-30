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
#include "mcp/mcp_dust.h"

#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef struct _sums_t
{
  double *v, *v2;       // running totals of the gray and its square, one row and column larger than the picture
  int w, h;
} _sums_t;

// mean and variance of the gray in a box, clipped to the picture
static void _box(const _sums_t *s, const int x, const int y, const int r, double *n, double *sum, double *sum2)
{
  const int x0 = MAX(x - r, 0), x1 = MIN(x + r + 1, s->w), y0 = MAX(y - r, 0), y1 = MIN(y + r + 1, s->h);
  const size_t stride = s->w + 1;
#define AREA(t) ((t)[y1 * stride + x1] - (t)[y0 * stride + x1] - (t)[y1 * stride + x0] + (t)[y0 * stride + x0])
  *n = (double)(x1 - x0) * (y1 - y0);
  *sum = AREA(s->v);
  *sum2 = AREA(s->v2);
#undef AREA
}

// what surrounds (x, y): the box of half size `outer` without the one of `inner`
static void _around(const _sums_t *s, const int x, const int y, const int inner, const int outer,
                    double *mean, double *spread)
{
  double n, a, a2, m, b, b2;
  _box(s, x, y, outer, &n, &a, &a2);
  _box(s, x, y, inner, &m, &b, &b2);
  const double count = MAX(n - m, 1.0);
  *mean = (a - b) / count;
  *spread = sqrt(MAX((a2 - b2) / count - *mean * *mean, 0.0));
}

static int _stronger(const void *a, const void *b)
{
  const float d = ((const mcp_dust_spot_t *)b)->strength - ((const mcp_dust_spot_t *)a)->strength;
  return (d > 0) - (d < 0);
}

int mcp_dust_find(const float *rgba, int width, int height, mcp_dust_spot_t *out, int max)
{
  if(width < 64 || height < 64 || max < 1) return 0;
  const size_t n = (size_t)width * height;
  float *gray = g_try_new(float, n);
  uint8_t *dark = g_try_new0(uint8_t, n);
  int *stack = g_try_new(int, n);
  _sums_t s = { g_try_new0(double, (size_t)(width + 1) * (height + 1)),
                g_try_new0(double, (size_t)(width + 1) * (height + 1)), width, height };
  GArray *found = g_array_new(FALSE, FALSE, sizeof(mcp_dust_spot_t));
  if(!gray || !dark || !stack || !s.v || !s.v2) goto done;

  for(size_t i = 0; i < n; i++)
    gray[i] = 255.0f * (0.299f * rgba[4 * i] + 0.587f * rgba[4 * i + 1] + 0.114f * rgba[4 * i + 2]);
  for(int y = 0; y < height; y++)
  {
    double row = 0.0, row2 = 0.0;
    for(int x = 0; x < width; x++)
    {
      const double g = gray[(size_t)y * width + x];
      row += g;
      row2 += g * g;
      s.v[(size_t)(y + 1) * (width + 1) + x + 1] = s.v[(size_t)y * (width + 1) + x + 1] + row;
      s.v2[(size_t)(y + 1) * (width + 1) + x + 1] = s.v2[(size_t)y * (width + 1) + x + 1] + row2;
    }
  }

  // the largest speck looked for, and the box it is compared with
  const int big = MAX(MAX(width, height) / 70, 6);
  for(int y = 0; y < height; y++)
    for(int x = 0; x < width; x++)
    {
      double count, sum, sum2;
      _box(&s, x, y, big, &count, &sum, &sum2);
      const double mean = sum / count;
      // smoothed a touch, so grain is not taken for dust
      double m9, s9, q9;
      _box(&s, x, y, 1, &m9, &s9, &q9);
      dark[(size_t)y * width + x] = mean - s9 / m9 > 6.0;
    }

  for(size_t i = 0; i < n; i++)
  {
    if(dark[i] != 1) continue;
    int top = 0, area = 0, x0 = width, x1 = 0, y0 = height, y1 = 0;
    double sx = 0, sy = 0, level = 0;
    stack[top++] = (int)i;
    dark[i] = 2;
    while(top)
    {
      const int at = stack[--top], x = at % width, y = at / width;
      area++;
      sx += x;
      sy += y;
      level += gray[at];
      x0 = MIN(x0, x), x1 = MAX(x1, x), y0 = MIN(y0, y), y1 = MAX(y1, y);
      const int next[4] = { x > 0 ? at - 1 : -1, x < width - 1 ? at + 1 : -1, y > 0 ? at - width : -1,
                            y < height - 1 ? at + width : -1 };
      for(int k = 0; k < 4; k++)
        if(next[k] >= 0 && dark[next[k]] == 1)
        {
          dark[next[k]] = 2;
          stack[top++] = next[k];
        }
    }
    const int bw = x1 - x0 + 1, bh = y1 - y0 + 1, size = MAX(bw, bh);
    // round and compact: a wire, a bird's wing or an edge is not
    if(area < 7 || size > 2 * big || size > 1.8 * MIN(bw, bh) || area < 0.55 * bw * bh) continue;
    const int cx = (int)lround(sx / area), cy = (int)lround(sy / area);
    const int r = size / 2 + 2;
    double mean, spread;
    _around(&s, cx, cy, r + 1, r + 1 + MAX(size, 8), &mean, &spread);
    const double depth = mean - level / area;
    // on a smooth ground only, and clearly darker than its grain
    if(spread > 6.0 || depth < 7.0 || depth < 2.5 * spread) continue;

    // heal from the neighbor most like the surroundings
    const int reach = 3 * r + 2;
    double best = 1e30;
    int bx = -1, by = -1;
    for(int k = 0; k < 8; k++)
    {
      const int px = cx + (int)lround(reach * cos(k * G_PI / 4)), py = cy + (int)lround(reach * sin(k * G_PI / 4));
      if(px < r || py < r || px >= width - r || py >= height - r) continue;
      double count, sum, sum2;
      _box(&s, px, py, r, &count, &sum, &sum2);
      const double m = sum / count, sd = sqrt(MAX(sum2 / count - m * m, 0.0));
      const double unlike = fabs(m - mean) + 2.0 * sd;
      if(unlike < best) best = unlike, bx = px, by = py;
    }
    if(bx < 0) continue;
    const mcp_dust_spot_t spot = { (sx / area + 0.5f) / width, (sy / area + 0.5f) / height,
                                   (bx + 0.5f) / width, (by + 0.5f) / height,
                                   (float)(r + 1) / MIN(width, height), (float)depth };
    g_array_append_val(found, spot);
  }

done:;
  if(found->len > 1) qsort(found->data, found->len, sizeof(mcp_dust_spot_t), _stronger);
  const int count = MIN((int)found->len, max);
  if(count) memcpy(out, found->data, sizeof(mcp_dust_spot_t) * count);
  g_array_free(found, TRUE);
  g_free(gray);
  g_free(dark);
  g_free(stack);
  g_free(s.v);
  g_free(s.v2);
  return count;
}
