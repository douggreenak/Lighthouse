/*
    This file is part of Lighthouse, a fork of darktable.

    Lighthouse is free software: you can redistribute it and/or modify
    it under the terms of the GNU General Public License as published by
    the Free Software Foundation, either version 3 of the License, or
    (at your option) any later version.
*/

// the engine's merge_images tool: HDR exposure fusion and panorama stitching
//
// each source is developed with its own edits and written as a PNG in a scratch folder, the lighthouse-merge program
// (built when OpenCV's photo and stitching modules are available) combines them, and the result is imported into the
// library as a new picture beside the first source. The sources are never touched.

#include "mcp/dt_bridge.h"

#include <glib.h>
#include <glib/gstdio.h>
#include <json-glib/json-glib.h>
#include <string.h>

#include "common/darktable.h"
#include "common/file_location.h"
#include "common/image.h"
#include "whereami.h"

#define MERGE_MAX_HDR 12
#define MERGE_MAX_PANO 30

static void _merge_err(char **err, const char *fmt, ...) G_GNUC_PRINTF(2, 3);
static void _merge_err(char **err, const char *fmt, ...)
{
  if(!err) return;
  va_list ap;
  va_start(ap, fmt);
  g_free(*err);
  *err = g_strdup_vprintf(fmt, ap);
  va_end(ap);
}

// the helper sits beside the engine
static char *_helper_path(void)
{
  char *dir = NULL;
  int dirlen = 0;
  const int len = wai_getExecutablePath(NULL, 0, &dirlen);
  if(len > 0)
  {
    char *exe = g_malloc(len + 1);
    wai_getExecutablePath(exe, len, &dirlen);
    exe[dirlen] = '\0';
    dir = exe;
  }
  if(!dir) return NULL;
  char *p = g_build_filename(dir, "lighthouse-merge"
#ifdef _WIN32
                                  ".exe"
#endif
                             , NULL);
  g_free(dir);
  if(!g_file_test(p, G_FILE_TEST_IS_EXECUTABLE))
  {
    g_free(p);
    return NULL;
  }
  return p;
}

// <folder of the first source>/<its name>-HDR.jpg, or -Pano.jpg, numbered when that is taken
static char *_default_out(const int imgid, const char *suffix)
{
  char full[PATH_MAX] = { 0 };
  gboolean from_cache = FALSE;
  dt_image_full_path(imgid, full, sizeof(full), &from_cache);
  char *dir = g_path_get_dirname(full);
  char *base = g_path_get_basename(full);
  char *dot = strrchr(base, '.');
  if(dot) *dot = '\0';
  char *out = NULL;
  for(int n = 0; n < 1000; n++)
  {
    g_free(out);
    out = n ? g_strdup_printf("%s/%s-%s-%d.jpg", dir, base, suffix, n + 1)
            : g_strdup_printf("%s/%s-%s.jpg", dir, base, suffix);
    if(!g_file_test(out, G_FILE_TEST_EXISTS)) break;
  }
  g_free(dir);
  g_free(base);
  return out;
}

static void _rm_tree(const char *dir)
{
  GDir *d = g_dir_open(dir, 0, NULL);
  if(d)
  {
    const char *n;
    while((n = g_dir_read_name(d)))
    {
      char *f = g_build_filename(dir, n, NULL);
      g_unlink(f);
      g_free(f);
    }
    g_dir_close(d);
  }
  g_rmdir(dir);
}

char *dt_bridge_merge_images_json(void *imgids_jsonarray, const char *mode, const char *out_path, char **err)
{
  JsonArray *ids = (JsonArray *)imgids_jsonarray;
  const gboolean hdr = mode && !g_strcmp0(mode, "hdr");
  const gboolean pano = mode && !g_strcmp0(mode, "panorama");
  if(!hdr && !pano)
  {
    _merge_err(err, "merge_images: mode must be 'hdr' or 'panorama'");
    return NULL;
  }
  const guint n = ids ? json_array_get_length(ids) : 0;
  const guint max = hdr ? MERGE_MAX_HDR : MERGE_MAX_PANO;
  if(n < 2 || n > max)
  {
    _merge_err(err, "merge_images: %s needs 2 to %u pictures, got %u", hdr ? "an HDR merge" : "a panorama", max, n);
    return NULL;
  }
  char *helper = _helper_path();
  if(!helper)
  {
    _merge_err(err, "merge_images: this build has no HDR merge or panorama support (lighthouse-merge is missing)");
    return NULL;
  }

  char cache[PATH_MAX] = { 0 };
  dt_loc_get_user_cache_dir(cache, sizeof(cache));
  char *tmpl = g_build_filename(cache, "merge-XXXXXX", NULL);
  char *scratch = g_mkdtemp(tmpl);
  if(!scratch)
  {
    _merge_err(err, "merge_images: could not make a scratch folder in %s", cache);
    g_free(tmpl);
    g_free(helper);
    return NULL;
  }

  char *result = NULL;
  char *out = out_path && *out_path ? g_strdup(out_path) : NULL;
  GPtrArray *argv = g_ptr_array_new_with_free_func(g_free);
  g_ptr_array_add(argv, g_strdup(helper));
  g_ptr_array_add(argv, g_strdup(hdr ? "hdr" : "pano"));
  int first = 0;
  gboolean ok = TRUE;
  for(guint i = 0; i < n && ok; i++)
  {
    const int id = (int)json_array_get_int_element(ids, i);
    if(!i) first = id;
    char *png = g_strdup_printf("%s/%02u.png", scratch, i);
    GPtrArray *written = g_ptr_array_new_with_free_func(g_free);
    char *e = NULL;
    // as developed: the sources' own edits and crops are part of what is merged
    if(!dt_bridge_export_images(NULL, id, 0, 0, -1, png, NULL, NULL, "png", 0, FALSE, FALSE, written, NULL, &e))
    {
      _merge_err(err, "merge_images: could not develop picture %d: %s", id, e ? e : "export failed");
      ok = FALSE;
    }
    g_free(e);
    g_ptr_array_free(written, TRUE);
    if(ok && !g_file_test(png, G_FILE_TEST_EXISTS))
    {
      _merge_err(err, "merge_images: picture %d was not developed", id);
      ok = FALSE;
    }
    g_ptr_array_add(argv, png);       // the array frees it; the output path goes in before the inputs below
  }
  if(ok)
  {
    if(!out) out = _default_out(first, hdr ? "HDR" : "Pano");
    // lighthouse-merge MODE OUT IN...: the output goes after the mode, before the inputs
    g_ptr_array_insert(argv, 2, g_strdup(out));
    g_ptr_array_add(argv, NULL);
    gchar *so = NULL, *se = NULL;
    gint status = 0;
    GError *ge = NULL;
    if(!g_spawn_sync(NULL, (gchar **)argv->pdata, NULL, G_SPAWN_DEFAULT, NULL, NULL, &so, &se, &status, &ge))
    {
      _merge_err(err, "merge_images: could not start lighthouse-merge: %s", ge ? ge->message : "?");
      ok = FALSE;
    }
    else if(!g_spawn_check_exit_status(status, NULL))
    {
      char *msg = se ? g_strstrip(g_strdup(se)) : g_strdup("the merge failed");
      _merge_err(err, "%s", *msg ? msg : "the merge failed");
      g_free(msg);
      ok = FALSE;
    }
    if(ge) g_error_free(ge);
    if(ok)
    {
      // bring the new file into the library
      JsonArray *one = json_array_new();
      json_array_add_string_element(one, out);
      char *ierr = NULL;
      char *imp = dt_bridge_import_images_json(one, NULL, FALSE, &ierr);
      json_array_unref(one);
      int newid = 0;
      if(imp)
      {
        JsonParser *p = json_parser_new();
        if(json_parser_load_from_data(p, imp, -1, NULL))
        {
          JsonObject *o = json_node_get_object(json_parser_get_root(p));
          JsonArray *imgs = o && json_object_has_member(o, "images") ? json_object_get_array_member(o, "images") : NULL;
          JsonObject *i0 = imgs && json_array_get_length(imgs) ? json_array_get_object_element(imgs, 0) : NULL;
          if(i0 && json_object_has_member(i0, "imgid")) newid = (int)json_object_get_int_member(i0, "imgid");
        }
        g_object_unref(p);
        g_free(imp);
      }
      if(newid <= 0)
      {
        _merge_err(err, "merge_images: the merged picture was written to %s but could not be added to the library: %s", out,
                   ierr ? ierr : "import failed");
        ok = FALSE;
      }
      else
      {
        JsonBuilder *b = json_builder_new();
        json_builder_begin_object(b);
        json_builder_set_member_name(b, "imgid");
        json_builder_add_int_value(b, newid);
        json_builder_set_member_name(b, "path");
        json_builder_add_string_value(b, out);
        json_builder_set_member_name(b, "mode");
        json_builder_add_string_value(b, hdr ? "hdr" : "panorama");
        json_builder_set_member_name(b, "inputs");
        json_builder_add_int_value(b, n);
        // lighthouse-merge's own report: width and height
        if(so && *so)
        {
          JsonParser *p = json_parser_new();
          if(json_parser_load_from_data(p, so, -1, NULL) && JSON_NODE_HOLDS_OBJECT(json_parser_get_root(p)))
          {
            JsonObject *o = json_node_get_object(json_parser_get_root(p));
            if(json_object_has_member(o, "width"))
            {
              json_builder_set_member_name(b, "width");
              json_builder_add_int_value(b, json_object_get_int_member(o, "width"));
              json_builder_set_member_name(b, "height");
              json_builder_add_int_value(b, json_object_get_int_member(o, "height"));
            }
          }
          g_object_unref(p);
        }
        json_builder_end_object(b);
        JsonGenerator *gen = json_generator_new();
        JsonNode *root = json_builder_get_root(b);
        json_generator_set_root(gen, root);
        result = json_generator_to_data(gen, NULL);
        json_node_free(root);
        g_object_unref(gen);
        g_object_unref(b);
      }
      g_free(ierr);
    }
    g_free(so);
    g_free(se);
  }
  g_ptr_array_free(argv, TRUE);
  _rm_tree(scratch);
  g_free(tmpl);
  g_free(out);
  g_free(helper);
  return result;
}
