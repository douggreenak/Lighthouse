/*
    Pixel-precise selections, see dt_bridge_matte.c.
*/
#pragma once

#include <glib.h>

// where mattes are kept, under the library's folder; the rasterfile module reads a relative path from there
#define DT_MATTE_DIR "lighthouse-mattes"

typedef void (*dt_matte_progress_t)(const char *model_id, const double progress, gpointer user_data);

gboolean dt_matte_have_model(const char *id);
gboolean dt_matte_download(const char *id, dt_matte_progress_t progress, char **err);

/** `rgb` is w x h x 3 floats 0..1; a matte of the same size, or NULL with `err` set */
float *dt_matte_sky(const float *rgb, const int w, const int h, char **err);
/** what stands out in the whole picture, w x h, whatever is clicked later; NULL without the model */
float *dt_matte_salient(const float *rgb, const int w, const int h);
/** `salient` is that answer (may be NULL, is not changed). `pointed` (w x h, may be NULL) is what the click model saw at seed_x, seed_y */
float *dt_matte_subject(const float *rgb, const int w, const int h, const float *salient, const float *pointed,
                        const int seed_x, const int seed_y, char **err);
/** how near each pixel is, 0 (farthest) to 1, w x h; NULL with `err` set */
float *dt_matte_depth(const float *rgb, const int w, const int h, char **err);
void dt_matte_resize(const float *in, const int iw, const int ih, float *out, const int ow, const int oh, const int ch);

char *dt_matte_path(const char *file);
gboolean dt_matte_write(const float *mask, const int w, const int h, const char *file);
