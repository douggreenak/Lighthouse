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

#include "mcp/mcp_proof.h"

#include <glib/gstdio.h>
#include <lcms2.h>
#include <string.h>

// where the systems keep ICC profiles, one list for all of them: a folder that is not there is skipped
static GPtrArray *_folders(void)
{
  GPtrArray *f = g_ptr_array_new_with_free_func(g_free);
  g_ptr_array_add(f, g_build_filename(g_get_user_data_dir(), "icc", NULL));
  g_ptr_array_add(f, g_build_filename(g_get_home_dir(), ".color", "icc", NULL));
#ifdef _WIN32
  const char *root = g_getenv("SystemRoot");
  g_ptr_array_add(f, g_build_filename(root ? root : "C:\\Windows", "System32", "spool", "drivers", "color", NULL));
#elif defined(__APPLE__)
  g_ptr_array_add(f, g_build_filename(g_get_home_dir(), "Library", "ColorSync", "Profiles", NULL));
  g_ptr_array_add(f, g_strdup("/Library/ColorSync/Profiles"));
#else
  g_ptr_array_add(f, g_strdup("/usr/share/color/icc"));
  g_ptr_array_add(f, g_strdup("/usr/local/share/color/icc"));
  g_ptr_array_add(f, g_strdup("/var/lib/colord/icc"));
#endif
  return f;
}

static void _add(JsonArray *list, const char *name, const char *path)
{
  JsonObject *o = json_object_new();
  json_object_set_string_member(o, "name", name);
  json_object_set_string_member(o, "path", path);
  json_array_add_object_element(list, o);
}

// a profile a picture can be sent to: an RGB or CMYK output, display or color space profile
static gchar *_name_of(const char *path)
{
  cmsHPROFILE p = cmsOpenProfileFromFile(path, "r");
  if(!p) return NULL;
  const cmsProfileClassSignature kind = cmsGetDeviceClass(p);
  const cmsColorSpaceSignature space = cmsGetColorSpace(p);
  gchar *name = NULL;
  if((kind == cmsSigOutputClass || kind == cmsSigDisplayClass || kind == cmsSigColorSpaceClass)
     && (space == cmsSigRgbData || space == cmsSigCmykData || space == cmsSigGrayData))
  {
    char text[256] = { 0 };
    cmsGetProfileInfoASCII(p, cmsInfoDescription, "en", "US", text, sizeof(text));
    name = text[0] ? g_utf8_make_valid(text, -1) : g_path_get_basename(path);
  }
  cmsCloseProfile(p);
  return name;
}

static void _scan(JsonArray *list, const char *dir, const int depth)
{
  GDir *d = g_dir_open(dir, 0, NULL);
  if(!d) return;
  const char *entry;
  while((entry = g_dir_read_name(d)) && json_array_get_length(list) < 500)
  {
    gchar *path = g_build_filename(dir, entry, NULL);
    gchar *lower = g_ascii_strdown(entry, -1);
    if(g_file_test(path, G_FILE_TEST_IS_DIR))
    {
      if(depth < 3) _scan(list, path, depth + 1);
    }
    else if(g_str_has_suffix(lower, ".icc") || g_str_has_suffix(lower, ".icm"))
    {
      gchar *name = _name_of(path);
      if(name) _add(list, name, path);
      g_free(name);
    }
    g_free(lower);
    g_free(path);
  }
  g_dir_close(d);
}

static gint _by_name(gconstpointer a, gconstpointer b)
{
  return g_utf8_collate(json_object_get_string_member(*(JsonObject *const *)a, "name"),
                        json_object_get_string_member(*(JsonObject *const *)b, "name"));
}

JsonNode *mcp_proof_profiles(void)
{
  JsonArray *found = json_array_new();
  GPtrArray *folders = _folders();
  for(guint i = 0; i < folders->len; i++) _scan(found, g_ptr_array_index(folders, i), 0);
  g_ptr_array_free(folders, TRUE);

  GPtrArray *sorted = g_ptr_array_new();
  for(guint i = 0; i < json_array_get_length(found); i++)
    g_ptr_array_add(sorted, json_array_get_object_element(found, i));
  g_ptr_array_sort(sorted, _by_name);

  JsonArray *list = json_array_new();
  _add(list, "sRGB (screens, the web)", "srgb");
  _add(list, "Adobe RGB (wide-gamut print labs)", "adobergb");
  for(guint i = 0; i < sorted->len; i++)
    json_array_add_object_element(list, json_object_ref(g_ptr_array_index(sorted, i)));
  g_ptr_array_free(sorted, TRUE);
  json_array_unref(found);

  JsonNode *n = json_node_new(JSON_NODE_ARRAY);
  json_node_take_array(n, list);
  return n;
}

// Adobe RGB (1998), which lcms has no built-in for
static cmsHPROFILE _adobe_rgb(cmsContext ctx)
{
  const cmsCIExyY d65 = { 0.3127, 0.3290, 1.0 };
  const cmsCIExyYTRIPLE primaries = { { 0.64, 0.33, 1.0 }, { 0.21, 0.71, 1.0 }, { 0.15, 0.06, 1.0 } };
  cmsToneCurve *gamma = cmsBuildGamma(ctx, 563.0 / 256.0);
  cmsToneCurve *curves[3] = { gamma, gamma, gamma };
  cmsHPROFILE p = cmsCreateRGBProfileTHR(ctx, &d65, &primaries, curves);
  cmsFreeToneCurve(gamma);
  return p;
}

gboolean mcp_proof_apply(uint8_t *bgrx, int width, int height, int stride, const char *profile, gboolean relative,
                         gboolean warn, char **err)
{
  // a context of its own: the gray of the warning is set on it, not on the whole program
  cmsContext ctx = cmsCreateContext(NULL, NULL);
  if(!ctx)
  {
    *err = g_strdup("soft proof: out of memory");
    return FALSE;
  }
  cmsHPROFILE srgb = cmsCreate_sRGBProfileTHR(ctx);
  cmsHPROFILE proof = !g_strcmp0(profile, "srgb") ? cmsCreate_sRGBProfileTHR(ctx)
                    : !g_strcmp0(profile, "adobergb") ? _adobe_rgb(ctx)
                    : cmsOpenProfileFromFileTHR(ctx, profile, "r");
  cmsHTRANSFORM t = NULL;
  if(proof)
  {
    const cmsUInt16Number gray[cmsMAXCHANNELS] = { 0x8000, 0x8000, 0x8000 };
    cmsSetAlarmCodesTHR(ctx, gray);
    // the screen shows the proofed color as it is: relative colorimetric back from the device
    t = cmsCreateProofingTransformTHR(ctx, srgb, TYPE_BGRA_8, srgb, TYPE_BGRA_8, proof,
                                      relative ? INTENT_RELATIVE_COLORIMETRIC : INTENT_PERCEPTUAL,
                                      INTENT_RELATIVE_COLORIMETRIC,
                                      cmsFLAGS_SOFTPROOFING | cmsFLAGS_COPY_ALPHA | cmsFLAGS_BLACKPOINTCOMPENSATION
                                        | (warn ? cmsFLAGS_GAMUTCHECK : 0));
  }
  if(t)
    for(int y = 0; y < height; y++)
      cmsDoTransform(t, bgrx + (size_t)y * stride, bgrx + (size_t)y * stride, width);
  else
    *err = g_strdup_printf("soft proof: the profile %s cannot be used", profile);
  const gboolean ok = t != NULL;
  if(t) cmsDeleteTransform(t);
  if(proof) cmsCloseProfile(proof);
  cmsCloseProfile(srgb);
  cmsDeleteContext(ctx);
  return ok;
}

static cmsHPROFILE _screen_profile(const char *path)
{
  cmsHPROFILE p = path ? cmsOpenProfileFromFile(path, "r") : NULL;
  if(p && cmsGetColorSpace(p) != cmsSigRgbData)
  {
    cmsCloseProfile(p);
    p = NULL;
  }
  return p;
}

int mcp_screen_space(const char *path)
{
  cmsHPROFILE p = _screen_profile(path);
  if(!p) return 0;
  const cmsCIEXYZ *green = cmsReadTag(p, cmsSigGreenColorantTag);
  const double sum = green ? green->X + green->Y + green->Z : 0.0;
  // green's x: about 0.32 for sRGB, 0.285 for P3, 0.23 for Adobe RGB
  const int space = sum > 0.0 && green->X / sum < 0.26 ? 2 : 1;
  cmsCloseProfile(p);
  return space;
}

gboolean mcp_screen_apply(uint8_t *bgrx, int width, int height, int stride, void *from, const char *path)
{
  cmsHPROFILE to = _screen_profile(path);
  cmsHTRANSFORM t = to && from
    ? cmsCreateTransform(from, TYPE_BGRA_8, to, TYPE_BGRA_8, INTENT_RELATIVE_COLORIMETRIC,
                         cmsFLAGS_COPY_ALPHA | cmsFLAGS_BLACKPOINTCOMPENSATION)
    : NULL;
  if(t)
  {
    for(int y = 0; y < height; y++)
      cmsDoTransform(t, bgrx + (size_t)y * stride, bgrx + (size_t)y * stride, width);
    cmsDeleteTransform(t);
  }
  if(to) cmsCloseProfile(to);
  return t != NULL;
}
