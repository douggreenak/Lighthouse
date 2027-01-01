/*
    This file is part of darktable,
    Copyright (C) 2027 darktable developers.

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

// Pixels that were made to replace something in a photo (Remove with AI, in Lighthouse). They are kept in a file in
// the library's lighthouse-mattes folder and laid over the picture right after demosaicing, before anything moves or
// colors it, so they follow the crop, the lens correction and every later edit like the rest of the photo

#include "common/darktable.h"
#include "common/file_location.h"
#include "common/imagebuf.h"
#include "common/math.h"
#include "develop/imageop.h"
#include "develop/imageop_math.h"
#include "iop/iop_api.h"

#include <glib/gstdio.h>
#include <stdio.h>
#include <string.h>

DT_MODULE_INTROSPECTION(1, dt_iop_lighthousefill_params_t)

typedef struct dt_iop_lighthousefill_params_t
{
  char file[64];      // a .lhf file in lighthouse-mattes, named after what is in it
} dt_iop_lighthousefill_params_t;

// one filled area: where it lies, as fractions of the module's whole input, and its pixels (RGB and how much they cover)
typedef struct _patch_t
{
  float box[4];       // left, top, width, height
  uint32_t w, h;
  float *rgba;
} _patch_t;

#define MAX_PATCHES 64
#define MAX_SIDE 2048

typedef struct dt_iop_lighthousefill_data_t
{
  char file[64];
  int count;
  _patch_t patch[MAX_PATCHES];
} dt_iop_lighthousefill_data_t;

const char *name()
{
  return _("AI remove");
}

int default_group()
{
  return IOP_GROUP_CORRECT | IOP_GROUP_TECHNICAL;
}

int flags()
{
  // made for one photo: never copied to another with the rest of its history
  return IOP_FLAGS_ONE_INSTANCE | IOP_FLAGS_UNSAFE_COPY | IOP_FLAGS_HIDDEN;
}

dt_iop_colorspace_type_t default_colorspace(dt_iop_module_t *self,
                                            dt_dev_pixelpipe_t *pipe,
                                            dt_dev_pixelpipe_iop_t *piece)
{
  return IOP_CS_RGB;
}

static void _free_patches(dt_iop_lighthousefill_data_t *d)
{
  for(int i = 0; i < d->count; i++) dt_free_align(d->patch[i].rgba);
  d->count = 0;
}

// "LHF1", the number of patches, then each patch: box, size, pixels. A file that is short or wrong fills nothing
static void _load(dt_iop_lighthousefill_data_t *d)
{
  _free_patches(d);
  gchar *leaf = g_path_get_basename(d->file);
  if(!d->file[0] || strcmp(leaf, d->file))
  {
    g_free(leaf);
    return;
  }
  g_free(leaf);
  char config[PATH_MAX] = { 0 };
  dt_loc_get_user_config_dir(config, sizeof(config));
  gchar *path = g_build_filename(config, "lighthouse-mattes", d->file, NULL);
  FILE *f = g_fopen(path, "rb");
  g_free(path);
  if(!f) return;
  char magic[4];
  uint32_t count = 0;
  if(fread(magic, 1, 4, f) == 4 && !memcmp(magic, "LHF1", 4) && fread(&count, sizeof(count), 1, f) == 1
     && count <= MAX_PATCHES)
    for(uint32_t i = 0; i < count; i++)
    {
      _patch_t *p = &d->patch[d->count];
      if(fread(p->box, sizeof(float), 4, f) != 4 || fread(&p->w, sizeof(p->w), 1, f) != 1
         || fread(&p->h, sizeof(p->h), 1, f) != 1 || p->w < 1 || p->h < 1 || p->w > MAX_SIDE || p->h > MAX_SIDE
         || !(p->box[2] > 0.0f) || !(p->box[3] > 0.0f))
        break;
      const size_t n = (size_t)4 * p->w * p->h;
      p->rgba = dt_alloc_align_float(n);
      if(!p->rgba) break;
      if(fread(p->rgba, sizeof(float), n, f) != n)
      {
        dt_free_align(p->rgba);
        break;
      }
      d->count++;
    }
  fclose(f);
}

void commit_params(dt_iop_module_t *self,
                   dt_iop_params_t *params,
                   dt_dev_pixelpipe_t *pipe,
                   dt_dev_pixelpipe_iop_t *piece)
{
  const dt_iop_lighthousefill_params_t *p = (dt_iop_lighthousefill_params_t *)params;
  dt_iop_lighthousefill_data_t *d = piece->data;
  char file[64];
  g_strlcpy(file, p->file, sizeof(file));
  // the name is made from the contents: the same name is the same pixels
  if(strcmp(file, d->file) || !d->count)
  {
    g_strlcpy(d->file, file, sizeof(d->file));
    _load(d);
  }
}

void init_pipe(dt_iop_module_t *self,
               dt_dev_pixelpipe_t *pipe,
               dt_dev_pixelpipe_iop_t *piece)
{
  piece->data = calloc(1, sizeof(dt_iop_lighthousefill_data_t));
}

void cleanup_pipe(dt_iop_module_t *self,
                  dt_dev_pixelpipe_t *pipe,
                  dt_dev_pixelpipe_iop_t *piece)
{
  if(piece->data) _free_patches(piece->data);
  free(piece->data);
  piece->data = NULL;
}

void process(dt_iop_module_t *self,
             dt_dev_pixelpipe_iop_t *piece,
             const void *const ivoid,
             void *const ovoid,
             const dt_iop_roi_t *const roi_in,
             const dt_iop_roi_t *const roi_out)
{
  const dt_iop_lighthousefill_data_t *d = piece->data;
  dt_iop_image_copy_by_size(ovoid, ivoid, roi_out->width, roi_out->height, piece->colors);
  if(piece->colors != 4) return;
  const float fw = piece->buf_in.width * roi_out->scale, fh = piece->buf_in.height * roi_out->scale;
  float *const out = ovoid;
  for(int k = 0; k < d->count; k++)
  {
    const _patch_t *const p = &d->patch[k];
    const int x0 = MAX(0, (int)floorf(p->box[0] * fw) - roi_out->x);
    const int x1 = MIN(roi_out->width, (int)ceilf((p->box[0] + p->box[2]) * fw) - roi_out->x);
    const int y0 = MAX(0, (int)floorf(p->box[1] * fh) - roi_out->y);
    const int y1 = MIN(roi_out->height, (int)ceilf((p->box[1] + p->box[3]) * fh) - roi_out->y);
    DT_OMP_FOR()
    for(int y = y0; y < y1; y++)
    {
      const float v = CLAMP(((roi_out->y + y + 0.5f) / fh - p->box[1]) / p->box[3] * p->h - 0.5f, 0.0f, p->h - 1.0f);
      const int v0 = (int)v, v1 = MIN(v0 + 1, (int)p->h - 1);
      const float av = v - v0;
      for(int x = x0; x < x1; x++)
      {
        const float u = CLAMP(((roi_out->x + x + 0.5f) / fw - p->box[0]) / p->box[2] * p->w - 0.5f, 0.0f, p->w - 1.0f);
        const int u0 = (int)u, u1 = MIN(u0 + 1, (int)p->w - 1);
        const float au = u - u0;
        float value[4];
        for(int c = 0; c < 4; c++)
          value[c] = (1.0f - av) * ((1.0f - au) * p->rgba[4 * ((size_t)v0 * p->w + u0) + c]
                                    + au * p->rgba[4 * ((size_t)v0 * p->w + u1) + c])
                     + av * ((1.0f - au) * p->rgba[4 * ((size_t)v1 * p->w + u0) + c]
                             + au * p->rgba[4 * ((size_t)v1 * p->w + u1) + c]);
        float *const pixel = out + 4 * ((size_t)y * roi_out->width + x);
        for(int c = 0; c < 3; c++) pixel[c] += value[3] * (value[c] - pixel[c]);
      }
    }
  }
}

// clang-format off
// modelines: These editor modelines have been set for all relevant files by tools/update_modelines.py
// vim: shiftwidth=2 expandtab tabstop=2 cindent
// kate: tab-indents: off; indent-width 2; replace-tabs on; indent-mode cstyle; remove-trailing-spaces modified;
// clang-format on
