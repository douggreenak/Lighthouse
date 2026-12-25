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
// library as a new picture kept inside the project (its merged/ folder), with the recipe (sources and settings) stored in
// the library so the merge can be opened again and redone. The sources are never touched.

#include "mcp/dt_bridge.h"

#include <glib.h>
#include <glib/gstdio.h>
#include <json-glib/json-glib.h>
#include <string.h>

#include "common/darktable.h"
#include "common/file_location.h"
#include "common/image.h"
#include "common/image_cache.h"
#include "common/mipmap_cache.h"
#include "common/database.h"
#include <sqlite3.h>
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

// <merged folder>/<first source's name>-HDR.jpg, or -Pano.jpg, numbered when that is taken
char *dt_bridge_project_picture(const int imgid, const char *suffix, const char *ext)
{
  char full[PATH_MAX] = { 0 };
  gboolean from_cache = FALSE;
  dt_image_full_path(imgid, full, sizeof(full), &from_cache);
  char *dir = dt_bridge_merged_dir();
  char *base = g_path_get_basename(full);
  char *dot = strrchr(base, '.');
  if(dot) *dot = '\0';
  char *out = NULL;
  for(int n = 0; n < 1000; n++)
  {
    g_free(out);
    out = n ? g_strdup_printf("%s/%s-%s-%d.%s", dir, base, suffix, n + 1, ext)
            : g_strdup_printf("%s/%s-%s.%s", dir, base, suffix, ext);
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

// the settings a merge understands, with their range; anything else is refused so a typo is not silently ignored
typedef struct { const char *mode; const char *key; double lo, hi; } _setting_t;
static const _setting_t _settings[] = {
  { "hdr", "align", 0, 1 },            // line the pictures up first (a handheld bracket moves a little)
  { "hdr", "contrast", 0, 2 },         // how much a pixel's local contrast counts when choosing between exposures
  { "hdr", "saturation", 0, 2 },       // ... its colour
  { "hdr", "exposure", 0, 2 },         // ... how well exposed it is
  { "hdr", "quality", 50, 100 },       // JPEG quality of the result
  { "panorama", "confidence", 0.1, 1 },// how sure two pictures must be to be joined: lower joins more
  { "panorama", "crop", 0, 1 },        // cut the ragged edge off
  { "panorama", "scans", 0, 1 },       // flat subjects (a map, a document) rather than a turning camera
  { "panorama", "quality", 50, 100 },
};

// settings -> helper options (--key=value); `err` set when a key or value is not allowed
static gboolean _settings_args(JsonObject *settings, const char *mode, GPtrArray *argv, char **err)
{
  if(!settings) return TRUE;
  GList *keys = json_object_get_members(settings);
  gboolean ok = TRUE;
  for(GList *k = keys; k && ok; k = g_list_next(k))
  {
    const char *key = k->data;
    const _setting_t *def = NULL;
    for(size_t i = 0; i < G_N_ELEMENTS(_settings); i++)
      if(!g_strcmp0(_settings[i].mode, mode) && !g_strcmp0(_settings[i].key, key)) def = &_settings[i];
    JsonNode *n = json_object_get_member(settings, key);
    double v = 0;
    if(!def)
    {
      _merge_err(err, "merge: '%s' is not a setting of a %s merge", key, mode);
      ok = FALSE;
    }
    else if(JSON_NODE_HOLDS_VALUE(n) && json_node_get_value_type(n) == G_TYPE_BOOLEAN)
      v = json_node_get_boolean(n) ? 1 : 0;
    else if(JSON_NODE_HOLDS_VALUE(n))
      v = json_node_get_double(n);
    else
    {
      _merge_err(err, "merge: setting '%s' must be a number or true/false", key);
      ok = FALSE;
    }
    if(ok && (v < def->lo || v > def->hi))
    {
      _merge_err(err, "merge: setting '%s' must be between %g and %g", key, def->lo, def->hi);
      ok = FALSE;
    }
    if(ok) g_ptr_array_add(argv, g_strdup_printf("--%s=%g", key, v));
  }
  g_list_free(keys);
  return ok;
}

// develop the sources, run the helper, leave the picture at `out`; width and height of the result come back
static gboolean _run_merge(GArray *ids, gboolean hdr, JsonObject *settings, const char *out, int *width, int *height,
                           char **err)
{
  char *helper = _helper_path();
  if(!helper)
  {
    _merge_err(err, "merge_images: this build has no HDR merge or panorama support (lighthouse-merge is missing)");
    return FALSE;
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
    return FALSE;
  }
  GPtrArray *argv = g_ptr_array_new_with_free_func(g_free);
  g_ptr_array_add(argv, g_strdup(helper));
  g_ptr_array_add(argv, g_strdup(hdr ? "hdr" : "pano"));
  g_ptr_array_add(argv, g_strdup(out));
  gboolean ok = _settings_args(settings, hdr ? "hdr" : "panorama", argv, err);
  for(guint i = 0; i < ids->len && ok; i++)
  {
    const int id = g_array_index(ids, int, i);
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
    g_ptr_array_add(argv, png);
  }
  if(ok)
  {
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
    if(ok && so && *so)
    {
      JsonParser *p = json_parser_new();
      if(json_parser_load_from_data(p, so, -1, NULL) && JSON_NODE_HOLDS_OBJECT(json_parser_get_root(p)))
      {
        JsonObject *o = json_node_get_object(json_parser_get_root(p));
        if(json_object_has_member(o, "width"))
        {
          *width = (int)json_object_get_int_member(o, "width");
          *height = (int)json_object_get_int_member(o, "height");
        }
      }
      g_object_unref(p);
    }
    g_free(so);
    g_free(se);
  }
  g_ptr_array_free(argv, TRUE);
  _rm_tree(scratch);
  g_free(tmpl);
  g_free(helper);
  return ok;
}

static char *_result_json(int imgid, const char *path, gboolean hdr, guint n, int w, int h)
{
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "imgid");
  json_builder_add_int_value(b, imgid);
  json_builder_set_member_name(b, "path");
  json_builder_add_string_value(b, path);
  json_builder_set_member_name(b, "mode");
  json_builder_add_string_value(b, hdr ? "hdr" : "panorama");
  json_builder_set_member_name(b, "inputs");
  json_builder_add_int_value(b, n);
  if(w > 0)
  {
    json_builder_set_member_name(b, "width");
    json_builder_add_int_value(b, w);
    json_builder_set_member_name(b, "height");
    json_builder_add_int_value(b, h);
  }
  json_builder_end_object(b);
  JsonGenerator *gen = json_generator_new();
  JsonNode *root = json_builder_get_root(b);
  json_generator_set_root(gen, root);
  char *result = json_generator_to_data(gen, NULL);
  json_node_free(root);
  g_object_unref(gen);
  g_object_unref(b);
  return result;
}

static char *_settings_text(JsonObject *settings)
{
  if(!settings) return g_strdup("{}");
  JsonNode *n = json_node_new(JSON_NODE_OBJECT);
  json_node_set_object(n, settings);
  JsonGenerator *gen = json_generator_new();
  json_generator_set_root(gen, n);
  char *t = json_generator_to_data(gen, NULL);
  g_object_unref(gen);
  json_node_free(n);
  return t;
}

static gboolean _ids_from_array(JsonArray *a, GArray *out)
{
  for(guint i = 0; a && i < json_array_get_length(a); i++)
  {
    const int id = (int)json_array_get_int_element(a, i);
    g_array_append_val(out, id);
  }
  return out->len > 0;
}

int dt_bridge_add_project_picture(const char *path, const char *roll_name, char **err)
{
  JsonArray *one = json_array_new();
  json_array_add_string_element(one, path);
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
    _merge_err(err, "the new picture was written to %s but could not be added to the library: %s", path,
               ierr ? ierr : "import failed");
    g_free(ierr);
    return 0;
  }
  g_free(ierr);

  dt_bridge_lh_tables();
  sqlite3_stmt *st = NULL;
  // the folder holding it is the project's own: it follows the project, and is named for what it holds
  char *mdir = dt_bridge_merged_dir();
  char *odir = g_path_get_dirname(path);
  if(!g_strcmp0(mdir, odir) && sqlite3_prepare_v2(dt_database_get(darktable.db),
       "INSERT INTO main.lighthouse_roll_info (film_id, name, internal)"
       " SELECT film_id, ?2, 1 FROM main.images WHERE id = ?1"
       " ON CONFLICT(film_id) DO UPDATE SET internal = 1,"
       "   name = CASE WHEN lighthouse_roll_info.name IS NULL THEN excluded.name"
       "               WHEN lighthouse_roll_info.name IN ('Merged photos', 'Denoised photos')"
       "                    AND lighthouse_roll_info.name != excluded.name THEN 'Merged and denoised photos'"
       "               ELSE lighthouse_roll_info.name END", -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, newid);
    sqlite3_bind_text(st, 2, roll_name, -1, SQLITE_TRANSIENT);
    sqlite3_step(st);
    sqlite3_finalize(st);
  }
  g_free(mdir);
  g_free(odir);
  return newid;
}

char *dt_bridge_merge_images_json(void *imgids_jsonarray, const char *mode, void *settings_jsonobject, gboolean hide_sources,
                                  const char *out_path, char **err)
{
  const gboolean hdr = mode && !g_strcmp0(mode, "hdr");
  const gboolean pano = mode && !g_strcmp0(mode, "panorama");
  if(!hdr && !pano)
  {
    _merge_err(err, "merge_images: mode must be 'hdr' or 'panorama'");
    return NULL;
  }
  GArray *ids = g_array_new(FALSE, FALSE, sizeof(int));
  _ids_from_array((JsonArray *)imgids_jsonarray, ids);
  const guint max = hdr ? MERGE_MAX_HDR : MERGE_MAX_PANO;
  if(ids->len < 2 || ids->len > max)
  {
    _merge_err(err, "merge_images: %s needs 2 to %u pictures, got %u", hdr ? "an HDR merge" : "a panorama", max, ids->len);
    g_array_free(ids, TRUE);
    return NULL;
  }
  JsonObject *settings = (JsonObject *)settings_jsonobject;
  char *out = out_path && *out_path ? g_strdup(out_path) : dt_bridge_project_picture(g_array_index(ids, int, 0), hdr ? "HDR" : "Pano", "jpg");
  int w = 0, h = 0;
  char *result = NULL;
  if(_run_merge(ids, hdr, settings, out, &w, &h, err))
  {
    const int newid = dt_bridge_add_project_picture(out, "Merged photos", err);
    if(newid > 0)
    {
      sqlite3 *db = dt_database_get(darktable.db);
      dt_bridge_lh_tables();
      sqlite3_stmt *st = NULL;
      char *stext = _settings_text(settings);
      if(sqlite3_prepare_v2(db, "INSERT OR REPLACE INTO main.lighthouse_merges (result_id, mode, settings, hide_sources)"
                                " VALUES (?1, ?2, ?3, ?4)", -1, &st, NULL) == SQLITE_OK)
      {
        sqlite3_bind_int(st, 1, newid);
        sqlite3_bind_text(st, 2, hdr ? "hdr" : "panorama", -1, SQLITE_STATIC);
        sqlite3_bind_text(st, 3, stext, -1, SQLITE_TRANSIENT);
        sqlite3_bind_int(st, 4, hide_sources ? 1 : 0);
        sqlite3_step(st);
        sqlite3_finalize(st);
      }
      g_free(stext);
      sqlite3_exec(db, "BEGIN", NULL, NULL, NULL);
      for(guint i = 0; i < ids->len; i++)
        if(sqlite3_prepare_v2(db, "INSERT OR REPLACE INTO main.lighthouse_merge_sources VALUES (?1, ?2, ?3)", -1, &st, NULL)
           == SQLITE_OK)
        {
          sqlite3_bind_int(st, 1, newid);
          sqlite3_bind_int(st, 2, i);
          sqlite3_bind_int(st, 3, g_array_index(ids, int, i));
          sqlite3_step(st);
          sqlite3_finalize(st);
        }
      sqlite3_exec(db, "COMMIT", NULL, NULL, NULL);
      result = _result_json(newid, out, hdr, ids->len, w, h);
    }
  }
  g_array_free(ids, TRUE);
  g_free(out);
  return result;
}

// -- the recipe of a merged picture ------------------------------------------------------------------------------------
char *dt_bridge_get_merge_json(int imgid, char **err)
{
  sqlite3 *db = dt_database_get(darktable.db);
  dt_bridge_lh_tables();
  sqlite3_stmt *st = NULL;
  if(!db || sqlite3_prepare_v2(db, "SELECT mode, settings, hide_sources FROM main.lighthouse_merges WHERE result_id = ?1",
                               -1, &st, NULL) != SQLITE_OK)
  {
    _merge_err(err, "get_merge: the library cannot be read");
    return NULL;
  }
  sqlite3_bind_int(st, 1, imgid);
  if(sqlite3_step(st) != SQLITE_ROW)
  {
    sqlite3_finalize(st);
    _merge_err(err, "get_merge: picture %d was not made by a merge", imgid);
    return NULL;
  }
  JsonBuilder *b = json_builder_new();
  json_builder_begin_object(b);
  json_builder_set_member_name(b, "mode");
  json_builder_add_string_value(b, (const char *)sqlite3_column_text(st, 0));
  json_builder_set_member_name(b, "hide_sources");
  json_builder_add_boolean_value(b, sqlite3_column_int(st, 2) != 0);
  json_builder_set_member_name(b, "settings");
  const char *stext = (const char *)sqlite3_column_text(st, 1);
  JsonParser *p = json_parser_new();
  if(stext && json_parser_load_from_data(p, stext, -1, NULL)) json_builder_add_value(b, json_node_copy(json_parser_get_root(p)));
  else { json_builder_begin_object(b); json_builder_end_object(b); }
  g_object_unref(p);
  sqlite3_finalize(st);
  json_builder_set_member_name(b, "sources");
  json_builder_begin_array(b);
  if(sqlite3_prepare_v2(db, "SELECT s.source_id, EXISTS (SELECT 1 FROM main.images i WHERE i.id = s.source_id)"
                            "  FROM main.lighthouse_merge_sources s WHERE s.result_id = ?1 ORDER BY s.pos", -1, &st, NULL)
     == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      json_builder_begin_object(b);
      json_builder_set_member_name(b, "imgid");
      json_builder_add_int_value(b, sqlite3_column_int(st, 0));
      json_builder_set_member_name(b, "present");
      json_builder_add_boolean_value(b, sqlite3_column_int(st, 1) != 0);
      json_builder_end_object(b);
    }
    sqlite3_finalize(st);
  }
  json_builder_end_array(b);
  json_builder_end_object(b);
  JsonGenerator *gen = json_generator_new();
  JsonNode *root = json_builder_get_root(b);
  json_generator_set_root(gen, root);
  char *out = json_generator_to_data(gen, NULL);
  json_node_free(root);
  g_object_unref(gen);
  g_object_unref(b);
  return out;
}

// redo a merge with new settings (or another choice about hiding the sources), keeping the same picture in the library
char *dt_bridge_remerge_json(int imgid, void *settings_jsonobject, int hide_sources, char **err)
{
  sqlite3 *db = dt_database_get(darktable.db);
  dt_bridge_lh_tables();
  sqlite3_stmt *st = NULL;
  char *mode = NULL, *stext = NULL;
  int hide = 0;
  if(db && sqlite3_prepare_v2(db, "SELECT mode, settings, hide_sources FROM main.lighthouse_merges WHERE result_id = ?1",
                              -1, &st, NULL) == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    if(sqlite3_step(st) == SQLITE_ROW)
    {
      mode = g_strdup((const char *)sqlite3_column_text(st, 0));
      stext = g_strdup((const char *)sqlite3_column_text(st, 1));
      hide = sqlite3_column_int(st, 2);
    }
    sqlite3_finalize(st);
  }
  if(!mode)
  {
    _merge_err(err, "remerge: picture %d was not made by a merge", imgid);
    g_free(stext);
    return NULL;
  }
  const gboolean hdr = !g_strcmp0(mode, "hdr");
  GArray *ids = g_array_new(FALSE, FALSE, sizeof(int));
  if(sqlite3_prepare_v2(db, "SELECT source_id FROM main.lighthouse_merge_sources WHERE result_id = ?1 ORDER BY pos", -1, &st, NULL)
     == SQLITE_OK)
  {
    sqlite3_bind_int(st, 1, imgid);
    while(sqlite3_step(st) == SQLITE_ROW)
    {
      const int id = sqlite3_column_int(st, 0);
      g_array_append_val(ids, id);
    }
    sqlite3_finalize(st);
  }
  char *result = NULL;
  for(guint i = 0; i < ids->len; i++)
  {
    sqlite3_prepare_v2(db, "SELECT 1 FROM main.images WHERE id = ?1", -1, &st, NULL);
    sqlite3_bind_int(st, 1, g_array_index(ids, int, i));
    const gboolean there = sqlite3_step(st) == SQLITE_ROW;
    sqlite3_finalize(st);
    if(!there)
    {
      _merge_err(err, "remerge: a picture this merge was made from is no longer in the library");
      goto out;
    }
  }
  {
    // the settings asked for replace the stored ones; without any, the stored ones are used again
    JsonParser *sp = json_parser_new();
    JsonObject *settings = (JsonObject *)settings_jsonobject;
    if(!settings && json_parser_load_from_data(sp, stext, -1, NULL) && JSON_NODE_HOLDS_OBJECT(json_parser_get_root(sp)))
      settings = json_node_get_object(json_parser_get_root(sp));
    char path[PATH_MAX] = { 0 };
    gboolean from_cache = FALSE;
    dt_image_full_path(imgid, path, sizeof(path), &from_cache);
    char *tmp_out = g_strdup_printf("%s.new.jpg", path);
    int w = 0, h = 0;
    if(_run_merge(ids, hdr, settings, tmp_out, &w, &h, err))
    {
      if(g_rename(tmp_out, path) != 0)
        _merge_err(err, "remerge: could not replace %s", path);
      else
      {
        char *t = _settings_text(settings);
        const int new_hide = hide_sources < 0 ? hide : (hide_sources ? 1 : 0);
        if(sqlite3_prepare_v2(db, "UPDATE main.lighthouse_merges SET settings = ?2, hide_sources = ?3,"
                                  " rev = rev + 1 WHERE result_id = ?1", -1, &st, NULL) == SQLITE_OK)
        {
          sqlite3_bind_int(st, 1, imgid);
          sqlite3_bind_text(st, 2, t, -1, SQLITE_TRANSIENT);
          sqlite3_bind_int(st, 3, new_hide);
          sqlite3_step(st);
          sqlite3_finalize(st);
        }
        g_free(t);
        // the library still holds the old picture's size and thumbnails
        dt_image_t *img = dt_image_cache_get(imgid, 'w');
        if(img)
        {
          img->width = img->height = img->final_width = img->final_height = 0;
          dt_image_cache_write_release(img, DT_IMAGE_CACHE_RELAXED);
        }
        dt_mipmap_cache_remove(imgid);
        result = _result_json(imgid, path, hdr, ids->len, w, h);
      }
    }
    else
      g_unlink(tmp_out);
    g_free(tmp_out);
    g_object_unref(sp);
  }
out:
  g_array_free(ids, TRUE);
  g_free(mode);
  g_free(stext);
  return result;
}
