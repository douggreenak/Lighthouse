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

// the only translation unit that calls into libdarktable. everything here is
// plain C (+ json-glib for value marshalling) so the transport and tool layers
// never touch darktable internals directly

#pragma once

#include <glib.h>
#include <stdint.h>

// the *_json helpers return a newly-allocated string (free with g_free), or
// NULL on error with *err set to a g_malloc'd message

/** JSON array of [{ operation, version, have_introspection, doc_url }] */
char *dt_bridge_list_modules_json(void);

/** JSON description of a module's parameter layout (fields, ranges, doc_url) */
char *dt_bridge_module_schema_json(const char *op, char **err);

/** decode a hex op_params blob into a JSON { field: value } object */
char *dt_bridge_decode_params_json(const char *op, const char *blob_hex, char **err);

/** seed a module's defaults, apply `fields` (a JsonObject*, void* to keep this
    header light), and return a hex op_params blob */
char *dt_bridge_encode_params_hex(const char *op, void *fields_jsonobject, char **err);

/** the photo without edits but framed (cropped, turned, lens-corrected) as it is now */
/** the render functions below give a JPEG and not a PNG while this is on */
void dt_bridge_render_set_jpeg(gboolean on);
gboolean dt_bridge_render_before_png(int imgid, int width, int height, uint8_t **png_out, size_t *png_len, char **err);

/** render a raw (by path or imgid) through the base pipeline plus an optional
    module `stack` (JsonArray*), on a throwaway duplicate so the source is
    untouched; on success hands back a g_malloc'd PNG in png_out / png_len */
gboolean dt_bridge_render_png(const char *path, int imgid_in, int width, int height,
                              void *stack_jsonarray, gboolean disable_tone_mappers,
                              int history_end, uint8_t **png_out, size_t *png_len,
                              char **err);

/** a small PNG of a library image, cached on disk under the user cache dir.
    the cache key is imgid, size and the image's current history hash, so an
    edit makes the next call re-render; `cached` reports whether it was a hit */
/** FALSE, with the reason in `err`, when the photo's original cannot be read now (see mcp_reach.h) */
gboolean dt_bridge_original_readable(int imgid, char **err);
/** have darktable leave alone the files of photos whose share or drive is away; once, after dt_init */
void dt_bridge_watch_originals(void);

/** keep a commit_edit of a photo that cannot be read now; `stack` is its JSON array */
gboolean dt_bridge_commit_later(int imgid, const char *stack, char **err);
/** apply the kept edits of the photos that can be read again */
void dt_bridge_apply_pending(void);

/** make the thumbnail if it is not made yet; `cached` says it already was */
gboolean dt_bridge_thumbnail_build(int imgid, int size, gboolean *cached, char **err);
gboolean dt_bridge_thumbnail_png(int imgid, int size, uint8_t **png_out,
                                 size_t *png_len, gboolean *cached, char **err);

/** the camera's own stored preview of a photo, unedited, up to 2048 px: a quick, sharper stand-in until a render arrives */
gboolean dt_bridge_quick_look_png(int imgid, int size, uint8_t **png_out, size_t *png_len, char **err);

/** thumbnails run on a few worker threads, so a cold library fills in parallel. a worker only reads and decodes
    (the mipmap cache and the image cache are thread safe); a photo that has to be rendered through the pixelpipe
    shares the pipeline with the request thread, so that path, and every other tool, runs under this lock */
void dt_bridge_pipe_lock(void);
void dt_bridge_pipe_unlock(void);
/** call once from each worker thread before it makes a thumbnail */
void dt_bridge_mark_pool_thread(void);
/** a worker rendering a thumbnail may write the photo's auto-applied history: the request loop must not announce that
    as an edit by another process. busy is true while one does; take_dirty is true once after one has finished */
gboolean dt_bridge_pool_busy(void);
gboolean dt_bridge_pool_take_dirty(void);

/** called from the thread that reads requests: stop a running preview that is far bigger than the one just asked for */
void dt_bridge_preview_interrupt(int newsize);
/** true once if the last preview was stopped by dt_bridge_preview_interrupt (the caller then reports it as cancelled) */
gboolean dt_bridge_preview_cancelled(void);

/** save a stack onto a library image without rendering it (see dt_bridge_render_png, which also saves one) */
char *dt_bridge_auto_settings_json(int imgid, char **err);
gboolean dt_bridge_commit_edit(int imgid, void *stack_jsonarray, char **err);

/** a screen-sized JPEG of a library image as saved, cached on disk like the thumbnails (see dt_bridge_thumbnail_png) */
gboolean dt_bridge_view_jpeg(int imgid, int size, uint8_t **out, size_t *len, gboolean *cached, char **err);

/** render a library image with `stack` (JsonArray*) applied on top of its
    current edits, for live feedback while a slider moves. unlike render, nothing
    persists: the stack goes to a throwaway duplicate that is deleted before this
    returns, so the image, its history and its sidecar are untouched. `size` is
    the longest side in pixels */
/** JPEG quality (1-100, default 90) of the next preview asked for as a JPEG; 95 and up also keeps every color sample */
void dt_bridge_preview_set_jpeg_quality(int q);
/** Show the next preview as its fine detail alone, to find sensor dust. */
// draw the next preview with this style on top of the saved edits, without applying it; NULL for none
void dt_bridge_preview_set_style(const char *name);
gboolean dt_bridge_style_exists(const char *name);
void dt_bridge_preview_set_dust(gboolean on);
// the next preview draws only this part of the picture, in fractions of it (x, y, width, height), at the scale at which
// the whole of it would be `size` pixels long: what is in view when zoomed in. NULL draws all of it
void dt_bridge_preview_set_region(const double *xywh);
// where the last preview's pixels lie: x, y, width and height of the part and the width and height of the whole
void dt_bridge_preview_get_place(int place[6]);
// the pixels the photo of the last preview has at 100%, turned and cropped as it was drawn; 0 x 0 when not known
void dt_bridge_preview_get_photo_size(int *w, int *h);

gboolean dt_bridge_preview_png(int imgid, int size, void *stack_jsonarray,
                               gboolean jpeg, uint8_t **png_out, size_t *png_len, char **err);

/** slider values for a light of `kelvin` (0: as shot) on this photo */
char *dt_bridge_white_balance_preset_json(int imgid, double kelvin, double tint, char **err);
/** the white balance that turns the point (x, y) of the preview, as fractions of its width and height, grey:
    {"rel_temperature":K,"rel_tint":t}, the values of the clients' two sliders. `stack` is the edit as it is
    shown; nothing is saved. NULL with `err` set for a point too dark or blown out to tell */
char *dt_bridge_pick_white_balance_json(int imgid, double x, double y, void *stack_jsonarray, char **err);

/** turn or mirror photos as they are shown: op is rotate_left, rotate_right, flip_horizontal or flip_vertical.
    A crop turns with the photo. Returns {"changed":[ids],"failed":[{imgid,error}]} */
struct _JsonArray;
char *dt_bridge_transform_images_json(struct _JsonArray *imgids, const char *op, char **err);

/** rename photo files (and their sidecars) after `pattern`: {name} {seq} {date} {year} {month} {day}; the extension
    is kept and {date} is the capture date. Nothing is renamed if any new name is taken. Returns {"renamed":[ids]} */
char *dt_bridge_rename_images_json(struct _JsonArray *imgids, const char *pattern, char **err);

/** move capture times so that the first photo gets `to` ("YYYY-MM-DD HH:MM:SS"), the others by the same amount */
char *dt_bridge_set_capture_time_json(struct _JsonArray *imgids, const char *to, char **err);

/** a number that changes whenever another connection or process writes the library
    database (sqlite's data_version); 0 if it cannot be read. writes made through this
    engine do not change it, so a change between two calls is somebody else's edit */
guint64 dt_bridge_db_version(void);

/** drop the duplicate that previews keep between calls. every tool other than
    preview calls this first, so a client never sees the extra row */
void dt_bridge_preview_release(void);

/** remove duplicates a crashed engine left behind; call once after start */
void dt_bridge_preview_sweep(void);

/** like render, but returns per-channel statistics as JSON instead of a PNG */
char *dt_bridge_image_stats_json(const char *path, int imgid_in, int width, int height,
                                 void *stack_jsonarray, gboolean disable_tone_mappers,
                                 int history_end, char **err);

// --- library (catalog) tools ---

/** JSON array of { imgid, path } for images in the current library */
char *dt_bridge_list_images_json(int limit, const char *folder, int rating,
                                 const char *color, gboolean rejected_only,
                                 int film_roll, const char *tag, gboolean include_hidden, char **err);

/** import files into the library: an explicit list, a folder, or both */
char *dt_bridge_import_images_json(void *paths_jsonarray, const char *folder,
                                   gboolean recursive, char **err);

/** merge several library images into one new library image: mode "hdr" (exposure fusion of a bracket) or "panorama"
    (stitching). out_path is optional. {imgid, path, mode, inputs, width, height}, or NULL with *err set */
char *dt_bridge_merge_images_json(void *imgids_jsonarray, const char *mode, void *settings_jsonobject, gboolean hide_sources,
                                  const char *out_path, char **err);
/** the sources and settings a merged picture was made with: {mode, settings, hide_sources, sources:[{imgid, present}]} */
char *dt_bridge_get_merge_json(int imgid, char **err);
/** redo a merge keeping the same library picture; settings NULL keeps the stored ones, hide_sources -1 keeps the stored choice */
char *dt_bridge_remerge_json(int imgid, void *settings_jsonobject, int hide_sources, char **err);
/** the project's own tables (made when first needed) and its folder for merged pictures */
void dt_bridge_lh_tables(void);
/** Add the photos that have finished arriving in a watched folder. */
char *dt_bridge_watch_folder_json(const char *folder, char **err);
/** Move originals (with their sidecars and virtual copies) into another folder, keeping them in the library. */
char *dt_bridge_move_images_json(void *ids, const char *folder, char **err);
/** The originals with their edit files, copied into a folder that imports anywhere with the edits intact. */
char *dt_bridge_copy_with_edits_json(void *imgids_jsonarray, const char *destination, char **err);
/** How sharp each photo's sharpest parts are, to put the best of a burst first. */
char *dt_bridge_sharpness_json(void *imgids_jsonarray, char **err);
/** What a card or folder holds, before any of it is imported, and the picture inside one of those files. */
char *dt_bridge_source_files_json(const char *folder, gboolean recursive, char **err);
gboolean dt_bridge_source_thumbnail(const char *path, int size, uint8_t **out, size_t *out_len, char **err);
/** How far the picture as edited is from level, from its own near-level and near-upright edges. */
char *dt_bridge_detect_level_json(int imgid, void *stack_jsonarray, char **err);
/** Rename a keyword or collection and everything below it (merging into one that exists), or delete it (`to` NULL). */
char *dt_bridge_change_tag_json(const char *name, const char *to, char **err);
/** Stack photos under the first one, take stacks apart, or stack those taken within `burst_seconds` of each other. */
char *dt_bridge_stack_images_json(void *ids_jsonarray, gboolean remove, double burst_seconds, char **err);
char *dt_bridge_merged_dir(void);
/** A free file name there for a picture made from `imgid`, and adding the finished file to the library (its new id, or 0). */
char *dt_bridge_project_picture(int imgid, const char *suffix, const char *ext);
int dt_bridge_add_project_picture(const char *path, const char *roll_name, char **err);
/** Clean a raw photo of noise with a local model, in the background: action "start", "status" or "stop". */
char *dt_bridge_denoise_json(int imgid, double strength, gboolean enlarge, const char *action, char **err);
void dt_bridge_denoise_shutdown(void);

/** the library's film rolls (folders) with their image counts */
char *dt_bridge_list_film_rolls_json(void);
/** per film roll {film_roll, folder, images, state: "ok" | "missing" | "offline"}; never hangs on a dead share */
char *dt_bridge_folder_status_json(void);
char *dt_bridge_check_library_json(gboolean deep);
char *dt_bridge_list_library_backups_json(void);
char *dt_bridge_backup_library_json(double if_older_than_hours, int keep, char **err);
/** copy a card or folder to `destination` (renamed by `pattern`, optionally also to `backup`),
    import the copies, then apply a style and add keywords to the newly imported photos */
char *dt_bridge_ingest_images_json(const char *folder, void *paths_jsonarray, gboolean recursive,
                                   const char *destination, const char *pattern, const char *backup,
                                   const char *style, void *keywords_jsonarray, gboolean move, char **err);
/** the user's tags with how many photos carry each */
char *dt_bridge_list_tags_json(void);
/** title, caption, creator, copyright and keywords the photos share */
char *dt_bridge_get_info_json(void *imgids_jsonarray, char **err);
/** set those of title, caption, creator and copyright that `args` holds */
char *dt_bridge_set_info_json(void *imgids_jsonarray, void *args_jsonobject, char **err);
/** attach or detach tags (hierarchies use '|') on a list of photos */
char *dt_bridge_tag_images_json(void *imgids_jsonarray, void *tags_jsonarray, gboolean remove, char **err);
// take photos out of the library; with `trash` their files go to the system's trash too
struct _JsonArray;
char *dt_bridge_remove_images_json(struct _JsonArray *ids, gboolean trash, char **err);
char *dt_bridge_duplicate_image_json(int imgid, gboolean copy_edits, char **err);
char *dt_bridge_relink_film_roll_json(int film_roll, const char *folder, char **err);

/** JSON array of the decoded edit-history stack of `imgid` */
char *dt_bridge_get_history_json(int imgid, char **err);

/** saved styles as { total, styles: [{ name, description }] }, narrowed by a
    `filter` substring and cut off after `limit` entries (0 = no limit) */
char *dt_bridge_list_styles_json(const char *filter, int limit);

/** camera, exposure and sensor-range metadata for one image */
char *dt_bridge_get_metadata_json(int imgid, char **err);

/** one configuration key with its declared type, default and range */
char *dt_bridge_get_conf_json(const char *key, char **err);

/** every declared configuration key, optionally filtered by prefix */
char *dt_bridge_list_conf_json(const char *prefix);

/** refuse every tool that edits the library, and roll back the history
    darktable auto-applies the first time it renders an undeveloped image */
void dt_bridge_set_read_only(const gboolean on);
gboolean dt_bridge_read_only(void);

/** a 16-bit TIFF of the photo as edited, beside the original and added to the library, for another app */
char *dt_bridge_edit_copy_json(int imgid, char **err);

/** set each photo's exposure so it comes out as bright as `ref`, going by shutter, aperture and ISO */
char *dt_bridge_match_exposures_json(int ref, void *imgids_jsonarray, char **err);

/** the steps of a photo's history and its named saved versions; see the list_history and change_history tools */
char *dt_bridge_list_history_json(int imgid, char **err);
char *dt_bridge_change_history_json(int imgid, const char *action, int end, const char *name, char **err);

/** clear an image's edit history. `snapshot` and `history_end` get what dt_bridge_restore_history needs to take it back */
gboolean dt_bridge_reset_history(int imgid, int *snapshot, int *history_end, char **err);
// remember the edits of each photo as a reset would, without changing them: [{"imgid","snapshot","history_end"}] for
// dt_bridge_restore_history
char *dt_bridge_keep_history_json(void *imgids_jsonarray, char **err);
// [{imgid, mark}]: the mark of a photo changes when its edits do
char *dt_bridge_history_marks_json(void *imgids_jsonarray, char **err);

/** put back the edits a reset took away */
gboolean dt_bridge_restore_history(int imgid, int snapshot, int history_end, char **err);

gboolean dt_bridge_apply_style(const char *name, int imgid, gboolean overwrite,
                               void *imgids_jsonarray, char **err);

/** place photos along a GPX track by when they were taken; `utc_offset` NULL means this computer's time zone */
char *dt_bridge_geotag_gpx_json(void *imgids_jsonarray, const char *gpx_path, const double *utc_offset, char **err);

/** set a star rating, or the reject flag, on a list of images */
char *dt_bridge_list_locations_json(int film_roll);
// local AI (dt_bridge_ai.c); each returns NULL with *err set when it cannot
char *dt_bridge_ai_models_json(char **err);
char *dt_bridge_ai_download_json(const char *model_id, char **err);
/** the matte named `file` as it lies on the picture as edited, a see-through PNG of long edge `size` to draw over it */
gboolean dt_bridge_matte_preview_png(const int imgid, const char *file, int size, const gboolean invert,
                                     const gboolean edge, uint8_t **png_out, size_t *png_len, char **err);
/** a point of the view, as fractions of the photo a matte covers (without the sensor's border) */
void dt_bridge_view_to_matte(const int imgid, double *x, double *y);
/** and back */
void dt_bridge_matte_to_view(const int imgid, double *x, double *y);
/** `n` points of the view (x,y fractions), moved to the input of the AI remove module */
void dt_bridge_view_to_fill(const int imgid, float *xy, const int n);
/** the width over the height of the photo as edited now */
gboolean dt_bridge_view_aspect(const int imgid, double *aspect);
/** the file of the photo's AI removals (g_free it), or NULL when it has none */
char *dt_bridge_fill_file(const int imgid);
/** give the photo the removals in `file`, as a step of its history */
gboolean dt_bridge_set_fill(const int imgid, const char *file, char **err);
/** fill in what `strokes`, painted with a brush of `radius`, cover with an inpainting model */
char *dt_bridge_fill_json(const int imgid, void *strokes_jsonarray, const double radius, char **err);
char *dt_bridge_segment_json(int imgid, void *points_jsonarray, const char *model_id, const char *target,
                             const gboolean prepare, char **err);
/** whether the models kept for the next click have not been needed for a while, and letting go of them */
gboolean dt_bridge_ai_is_idle(void);
void dt_bridge_ai_release(void);
gboolean dt_bridge_set_location(void *imgids_jsonarray, double latitude, double longitude,
                                gboolean clear, char **err);
/** open-time housekeeping: pictures kept inside the project follow the project to a new location */
void dt_bridge_project_fixup(void);
/** give a film roll the name the sidebar shows; an empty name goes back to the folder's name */
char *dt_bridge_rename_film_roll_json(int film_roll, const char *name, char **err);

/** rename a film roll's folder on the disk, and follow it for this roll and the listed folders below it */
char *dt_bridge_rename_folder_json(int film_roll, const char *name, char **err);

/** move a film roll's photos to the system trash and take them out of the library; an emptied folder goes too */
char *dt_bridge_delete_folder_json(int film_roll, char **err);

/** the rotation and lens shift that make the lines of a photo upright (`full`: level too), or found false */
char *dt_bridge_auto_perspective_json(int imgid, void *stack_jsonarray, gboolean full, char **err);

/** proof the previews that follow with this ICC profile (see mcp_proof.h); NULL turns it off */
void dt_bridge_preview_set_proof(const char *profile, gboolean relative, gboolean warn);
/** draw the next previews for a screen: "p3", the path of its ICC profile, or NULL for sRGB */
void dt_bridge_preview_set_screen(const char *screen);

/** the picture as edited as 4 floats a pixel, for models; free with dt_free_align */
float *dt_bridge_render_rgba(int imgid, int size, int *width, int *height, char **err);

/** a cairo image as a JPEG (g_free) */
gboolean dt_bridge_jpeg(void *cairo_surface, int quality, uint8_t **out, size_t *out_len);

/** photos laid out on paper as a PDF; JSON {pages}, or NULL with `err` set */
char *dt_bridge_make_pages_json(void *imgids_jsonarray, const char *path, const char *layout, const char *paper,
                                gboolean captions, double margin_mm, char **err);

/** photos as a web page in `folder`; JSON {photos}, or NULL with `err` set */
char *dt_bridge_make_gallery_json(void *imgids_jsonarray, const char *folder, const char *title, gboolean captions,
                                  char **err);

/** keep (or drop) whole copies of photos on this computer; JSON {done, failed}, or NULL with `err` set */
char *dt_bridge_offline_copies_json(void *imgids_jsonarray, gboolean keep, char **err);

/** the videos beside the library's photos: [{path, size, modified}] */
char *dt_bridge_list_videos_json(void);

/** People: action status, scan (imgids), groups, name (faces, name) or download; JSON, or NULL with `err` set */
char *dt_bridge_faces_json(const char *action, void *imgids_jsonarray, void *faces_jsonarray, const char *name,
                           char **err);

/** specks of sensor dust on the smooth parts of a photo, as heal spots: [{target, source, radius}] */
char *dt_bridge_find_dust_json(int imgid, void *stack_jsonarray, char **err);

/** write .xmp sidecars beside the originals of these photos (never done otherwise); JSON {"written":[paths]} */
char *dt_bridge_write_sidecars_json(void *imgids_jsonarray, char **err);

gboolean dt_bridge_set_rating(void *imgids_jsonarray, int rating,
                              gboolean reject, char **err);

/** set or toggle a color label on a list of images */
gboolean dt_bridge_set_color_label(void *imgids_jsonarray, const char *color,
                                   gboolean toggle, char **err);
gboolean dt_bridge_save_style(const char *name, const char *description,
                              int imgid, char **err);
gboolean dt_bridge_import_style(const char *path, char **err);

/** develop (with optional stack) and write image files. with no out_path or
    out_dir each image goes where darktable's own export would put it.
    written_paths and skipped_paths are GPtrArray* of g_malloc'd strings: the
    files written, and the targets left alone by the configured conflict
    policy. either may be NULL */
/** what an export does besides developing and resizing; strings are borrowed for the call */
typedef struct dt_bridge_export_options_t
{
  /** AVIF or JPEG XL in HDR: PQ Rec2020, ordinary white at 203 nits and highlights above it */
  gboolean hdr;
  gboolean strip_metadata;     // leave out location, camera, times and keywords
  gboolean remove_location;    // leave out only where it was taken
  gboolean no_history;         // do not write the edits into the file: it is to be edited further
  const char *name_template;   // file names, as rename_images patterns
  const char *color_space;     // "srgb", "adobe_rgb", "p3", "prophoto"
  const char *sharpen_for;     // "screen", "matte", "glossy"
  const char *watermark;       // text to put on the picture
  int watermark_position;      // 0-8, row by row from the top left
  double watermark_opacity;    // percent
  double watermark_size;       // percent of the picture's width
  int max_kb;                  // lossy formats only: the largest file
  int sequence;                // the first {seq} of this request
} dt_bridge_export_options_t;
void dt_bridge_export_options(const dt_bridge_export_options_t *options);

gboolean dt_bridge_export_images(const char *in_path, int imgid_in,
                                 int width, int height,
                                 int history_end, const char *out_path,
                                 void *imgids_jsonarray, const char *out_dir,
                                 const char *format_name, int quality,
                                 gboolean upscale, gboolean high_quality,
                                 void *written_paths, void *skipped_paths,
                                 char **err);
