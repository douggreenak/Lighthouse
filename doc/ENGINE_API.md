# Engine API

Lighthouse's engine runs as a headless process, `darktable-mcp`, speaking
JSON-RPC 2.0 over stdio. Native clients and AI agents use the same interface.
This file is generated from `data/mcp_tools.json` by `tools/gen_engine_api.py`;
do not edit it by hand. Behavior notes that do not fit a schema are in
`src/mcp/README.md`.

## Starting the engine

    darktable-mcp [--read-only] --core --configdir DIR --cachedir DIR/cache

Give the engine its own config directory so it never fights the GUI over the
library lock. Messages are newline-delimited JSON on stdin and stdout; logging
goes to stderr.

## Calling a tool

    -> {"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}
    -> {"jsonrpc":"2.0","id":2,"method":"tools/call",
        "params":{"name":"list_images","arguments":{"limit":10}}}
    <- {"jsonrpc":"2.0","id":2,"result":{"content":[{"type":"text","text":"..."}],"isError":false}}

Results are a `content` array. Text results hold JSON in `text`. Image results
hold `{type:"image", mimeType:"image/png", data:<base64>}`. On failure
`isError` is true and the text says why.

## Progress notifications

`"progress":true` beside `"changes"` in the same `initialize` asks for progress of long calls (`download_ai_model`,
`import_images`) while they run: `{"method":"notifications/lighthouse/progress","params":{"what":"import_images",
"id":"","progress":0.4}}`, `progress` from 0 to 1, sent before the call's reply.

## Change notifications

A client that wants them asks in `initialize` (a plain client that reads one line per request never gets one):

    -> {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"capabilities":{"lighthouse":{"changes":true}}}}

After a call that changed the library, the engine then sends a notification (no `id`, no reply expected):

    <- {"jsonrpc":"2.0","method":"notifications/lighthouse/changed",
        "params":{"what":["ratings"],"imgids":[12,13]}}

`what` lists the kinds of state that changed, so a window can refresh only that:
`images` (photos added or copied), `rolls` (film rolls), `ratings` (stars and rejects), `labels`
(colour labels), `tags`, `history` (edits, styles applied, history reset or committed by a render),
`styles`. `imgids` names the photos the call touched and is left out when it touched none. The
notification follows the reply to the call that caused it. A call that fails, and a call that only
reads, send none.

When the library is changed by another process (a second window or the desktop app opening the same
library), the engine notices within about a second and sends `{"what":["external"]}`: refresh
everything. Edits made through this engine are never announced as external.

A client that asked for notifications should ignore any message that has no `id` it does not handle.

## Tools

### `list_modules`

List all the engine processing modules with their current param version and whether they expose introspection.

No arguments.

### `module_schema`

Describe a module's parameter layout: each field's name, type, byte offset, and min/max/default (enum values listed).

| Argument | Type | Required | Description |
|---|---|---|---|
| `operation` | string | yes | module op name, e.g. 'exposure', 'agx' |

### `decode_params`

Decode a hex op_params blob into named field values for the given module (blob must match the module's current param size).

| Argument | Type | Required | Description |
|---|---|---|---|
| `operation` | string | yes |  |
| `blob_hex` | string | yes |  |

### `encode_params`

Seed a module's default params, apply the given fields (numbers, or symbolic names for enums), and return a hex op_params blob. A number outside the field's introspected min/max is rejected rather than clamped; module_schema publishes those bounds.

| Argument | Type | Required | Description |
|---|---|---|---|
| `operation` | string | yes |  |
| `fields` | object | no | field name -> value. a number must sit within the min/max module_schema reports for that field, or the call is rejected; enums take their symbolic name or their integer value |

### `render`

Develop a raw (by input.path or input.imgid) through the base pipeline plus an optional module stack, returning a PNG preview. Each stack entry is {operation, params{} or blob_hex, multi_priority?, enabled?, before?, after?}. A stack is written to the image's history and is how an edit is committed; use --read-only or an in-memory library to render without persisting.

| Argument | Type | Required | Description |
|---|---|---|---|
| `input` | object | yes |  |
| `width` | integer | no | bounding box in pixels, not a target size: the image is fitted inside width x height keeping aspect ratio, so the smaller constraint wins. omit or pass 0 to leave a dimension unconstrained, which then limits by the other alone but never enlarges past the image's own size; give both to upscale. with neither given, defaults to 1024x1024 |
| `height` | integer | no | bounding box in pixels, not a target size: the image is fitted inside width x height keeping aspect ratio, so the smaller constraint wins. omit or pass 0 to leave a dimension unconstrained, which then limits by the other alone but never enlarges past the image's own size; give both to upscale. with neither given, defaults to 1024x1024 |
| `stack` | array of object | no | edits layered on top of the base state and written to the image's own history, so they persist; run the server with --read-only, or against an in-memory library, to render without committing |
| `disable_tone_mappers` | boolean | no | switch off whichever tone mapper the engine auto-applies, as set by plugins/darkroom/workflow, so that a tone mapper you add in the stack owns the tone curve. WARNING: this is written to the image's history and its sidecar like any other edit, so it outlives the request; reset_history undoes it |
| `unedited` | boolean | no | with input.imgid: the photo without any edits but framed as it is now (crop, rotation, lens), for before and after. other edit arguments are ignored |
| `history_end` | integer | no | how many entries of the image's existing history to apply, counted from the start; -1 or omitted uses all of it. applied before `stack`, so the two compose: history_end picks the base state and stack adds edits on top of it. WARNING: combined with a stack this rewrites the image's history -- entries past history_end are dropped for good. on its own it changes nothing |

### `thumbnail`

A small PNG of a library image for grids and lists. Cached on disk by image, size and edit history, so repeat calls are fast and an edit refreshes it. The result carries `cached`: true when the cache answered. Unlike render it never changes the image.

| Argument | Type | Required | Description |
|---|---|---|---|
| `build` | boolean | no | only make and keep the thumbnail if it is not made yet, and send no picture: for preparing a whole library in the background |
| `imgid` | integer | yes | library image id |
| `size` | integer | no | longest side in pixels, 16 to 1024, default 256 (with quick: 64 to 2048, default 1600) |
| `quick` | boolean | no | answer with the preview the camera stored in the file, unedited and up to 2048 px, whatever the photo's edits: a quick stand-in to show while a render is made. Not cached by the tool; darktable keeps it |

### `pick_white_balance`

The white balance that turns one point of a photo gray (an eyedropper): returns rel_temperature and rel_tint for channelmixerrgb. x and y are fractions of the previewed picture's width and height; stack is the edit as previewed. Nothing is saved.

| Argument | Type | Required | Description |
|---|---|---|---|
| `kelvin` | number | no | instead of x and y: a preset light color temperature, 0 for as shot |
| `tint` | integer | no | with kelvin: the preset's tint |
| `imgid` | integer | yes |  |
| `x` | number | no |  |
| `y` | number | no |  |
| `stack` | array of object | no |  |

### `view`

A library photo as it looks with its saved edits, as a JPEG, from the engine's cache when it has one (much faster than preview after the first time). `no_image` only builds the cache.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |
| `size` | integer | no | longest side in pixels, 16 to 8192; default 1600 |
| `no_image` | boolean | no | answer {ok} with no picture |

### `commit_edit`

Save a module stack onto a library photo's history without rendering it; entries as for render. While the photo's drive is away the edit is kept and applied when it is back.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |
| `stack` | array of object | yes | {operation, params{} or blob_hex, multi_priority?, enabled?} entries |

### `auto_settings`

Suggest exposure, contrast and color settings for a photo from what it holds, as the Auto button does. Changes nothing.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |

### `preview`

Render a library image with a stack of edits applied on top of its current history, without keeping anything: the stack goes to a throwaway duplicate, so the image, its history and its sidecar are untouched. Built for slider dragging. If newer preview requests for the same image are already queued, this one is skipped and answered with `cancelled: true`, so a client can send every slider tick and only the newest is rendered. Use render to commit an edit.

| Argument | Type | Required | Description |
|---|---|---|---|
| `screen` | string | no | the screen the picture is for, when it shows more colors than sRGB or has its own profile: 'p3' (a Display P3 JPEG tagged as such, for a system that converts it) or the path of the screen's ICC profile (the pixels are converted to it, untagged). left out: sRGB |
| `proof` | object | no | soft proof: {profile: a path from list_proof_profiles, intent: perceptual (default) or relative, warn: paint colors the profile cannot reproduce gray}. shows how an sRGB export would come out; changes nothing |
| `imgid` | integer | yes | library image id |
| `size` | integer | no | longest side in pixels, 64 to 2048, default 1024 |
| `format` | string | no | image encoding, default png. jpeg (quality 90) is several times faster to produce at large sizes: a 1600 px PNG takes about 0.6 s to compress, a JPEG a few ms |
| `style` | string | no | draw the image as it would look with this style applied on top of its saved edits, without applying it |
| `show_dust` | boolean | no | draw only fine detail, white on black, so sensor dust and small blemishes stand out |
| `stack` | array of object | no | same entries as render: {operation, params or blob_hex, multi_priority?, enabled?, before?, after?} |

### `image_stats`

Like render, but returns per-channel statistics (min/max/mean/p1/p50/p99 + clip counts) of the developed preview instead of a PNG. Useful for measuring the tonal effect of a param change.

| Argument | Type | Required | Description |
|---|---|---|---|
| `input` | object | yes |  |
| `width` | integer | no | bounding box in pixels, not a target size: the image is fitted inside width x height keeping aspect ratio, so the smaller constraint wins. omit or pass 0 to leave a dimension unconstrained, which then limits by the other alone but never enlarges past the image's own size; give both to upscale. with neither given, defaults to 512x512 |
| `height` | integer | no | bounding box in pixels, not a target size: the image is fitted inside width x height keeping aspect ratio, so the smaller constraint wins. omit or pass 0 to leave a dimension unconstrained, which then limits by the other alone but never enlarges past the image's own size; give both to upscale. with neither given, defaults to 512x512 |
| `stack` | array of object | no | edits layered on top of the base state and written to the image's own history, so they persist; run the server with --read-only, or against an in-memory library, to render without committing |
| `disable_tone_mappers` | boolean | no | switch off whichever tone mapper the engine auto-applies, as set by plugins/darkroom/workflow, so that a tone mapper you add in the stack owns the tone curve. WARNING: this is written to the image's history and its sidecar like any other edit, so it outlives the request; reset_history undoes it |
| `history_end` | integer | no | how many entries of the image's existing history to apply, counted from the start; -1 or omitted uses all of it. applied before `stack`, so the two compose: history_end picks the base state and stack adds edits on top of it. WARNING: combined with a stack this rewrites the image's history -- entries past history_end are dropped for good. on its own it changes nothing |

### `import_images`

add files to the library so they can be edited, rated and exported by imgid. this is the way images should enter the engine: rendering by input.path instead imports the file only for that one request and then removes it again, keeping nothing. give 'paths', or a 'folder' to add a whole shoot

| Argument | Type | Required | Description |
|---|---|---|---|
| `paths` | array of string | no | files to import |
| `folder` | string | no | import every file in this directory |
| `recursive` | boolean | no | with 'folder', descend into subdirectories too |

### `list_locations`

The photos that have a GPS position (from the file, or set with set_location): imgid, filename, latitude and longitude in degrees. Pass `film_roll` to limit it to one roll. A client draws these on a map.

| Argument | Type | Required | Description |
|---|---|---|---|
| `film_roll` | integer | no | only this film roll (see list_film_rolls); omit for the whole library |

### `stack_images`

Stack photos so a list can show them as one: the first id goes on top. list_images gives stacked photos a `stack` field holding the top photo's id. With remove, take apart every stack the photos belong to. With burst_seconds, stack those of the photos (not yet stacked) taken within that many seconds of the one before.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes | library image ids |
| `remove` | boolean | no |  |
| `burst_seconds` | number | no |  |

### `set_location`

Give photos a GPS position (a pin dropped on a map), or with `clear` remove it. Written to the library and to each photo's XMP sidecar; the file itself is not touched.

| Argument | Type | Required | Description |
|---|---|---|---|
| `gpx` | string | no | instead of latitude and longitude: a GPX track file; each photo is placed where the track was when it was taken. answers {located, outside} |
| `utc_offset` | number | no | with gpx: hours the camera clock was ahead of UTC; default is this computer's time zone |
| `imgids` | array of integer | yes | the photos |
| `latitude` | number | no | degrees, -90 to 90 (north is positive) |
| `longitude` | number | no | degrees, -180 to 180 (east is positive) |
| `clear` | boolean | no | remove the position instead of setting one |

### `list_ai_models`

The local AI models this engine can use (task `mask` for subject selection, `denoise`, `upscale`...) with their `status`: downloaded or not. Models run on this machine; nothing is uploaded. Needs an engine built with AI support.

No arguments.

### `download_ai_model`

Download an AI model (from the project's GitHub release assets) so it can be used; does nothing when it is already there. Can take a minute or more: the engine answers when it is done. This is the only thing in the engine that uses the network, and only when called.

| Argument | Type | Required | Description |
|---|---|---|---|
| `model` | string | yes | an id from list_ai_models, such as mask-object-sam21-small |

### `denoise_photo`

Clean a raw photo of noise with a local AI model, on the sensor data. The result is a new raw (DNG) kept inside the project, with the edits of the original, stacked with it; the original is not changed. Runs in the background and takes from seconds to many minutes: `start` answers at once with {state: running}, then call with action `status` about once a second for {state: running, progress 0..1}, {state: done, imgid: the new photo}, {state: stopped} or {state: idle}. One photo at a time. Needs download_ai_model rawdenoise-nind first.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | no | the raw photo to clean; only needed to start |
| `amount` | number | no | how much of the noise to take away, in percent |
| `action` | string | no |  |

### `enlarge_photo`

Super Resolution: make a photo twice as wide and twice as high with a local AI model, from the picture as edited. The result is a new 16-bit TIFF kept inside the project, stacked with the original, which is not changed. Runs like denoise_photo: `start`, then `status` until {state: done, imgid}. One at a time, shared with denoise_photo. Needs download_ai_model upscale-realplksr first.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | no | only needed to start |
| `action` | string | no |  |

### `matte_preview`

A precise selection (the `matte` that segment returns, used by a mask shape {type: raster, matte}) as it lies on the picture as edited: a see-through PNG to draw over a view, red where selected.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |
| `matte` | string | yes |  |
| `size` | integer | no | long edge in pixels |
| `invert` | boolean | no | show what is not selected |
| `edge` | boolean | no | only a white line around the selection |

### `ai_remove`

Remove something from a photo by filling it in with an inpainting model that runs on this computer. Give what to remove as painted `strokes` with the brush `radius`. The fill is a step of the photo's history and follows its other edits. Needs download_ai_model with lighthouse-inpaint first. Takes a few seconds.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes | the photo |
| `strokes` | array of array | yes | painted lines, each a list of [x, y] points as fractions of the image as it is shown |
| `radius` | number | no | the brush, as a fraction of the shorter side (default 0.02) |

### `segment`

Select the sky, or a subject by clicking on it (label 0 clicks say what to leave out). Returns `matte`, a pixel-precise selection to use in a local adjustment's mask `shapes` as {type: raster, matte}, and `shape`, a traced `path` outline of it. Runs local models on the photo (a few seconds). Needs download_ai_model first. For the sky pass target `sky`: no points are needed. For the background, select the subject and set `invert` on the local adjustment.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes | the photo |
| `points` | array of object | no | what you clicked: x and y as fractions of the image (0..1, y down); label 1 for the subject (default), 0 for what to leave out |
| `model` | string | no | a mask model id; the active one when omitted |
| `target` | string | no | subject (default) selects what the points mark and needs points; sky needs no points and errors when the photo has none; outline traces what the points mark without making a matte; hover is a quicker, rougher outline, to show what a click would select as the pointer moves; depth, for a blur that grows with distance, needs one point on what stays sharp and answers {matte, far (when something is farther still), area}: give a mild blur to `matte` and a strong one to `far`. It needs download_ai_model lighthouse-depth; with prepare it only answers {ready: whether that model is here} |
| `prepare` | boolean | no | do the slow part now, in the background, and answer at once: a click is coming. The next `segment` of this photo needs a fraction of the time. No points are needed (default false) |

### `list_film_rolls`

the library's film rolls: `name` as the engine displays it, the full `folder` path, and the image count. a film roll is the engine's unit for an imported folder. list them to discover what list_images can filter on -- `film_roll` for an exact id, or `folder` for a substring that also spans a parent directory holding several rolls

No arguments.

### `folder_status`

For each film roll that has photos: film_roll, folder, images and state, 'ok', 'missing' (the folder is not where it was) or 'offline' (its network share or drive cannot be reached). Answers within a few seconds even when a share has stopped answering, so it can be polled.

No arguments.

### `check_library`

Check the library's health: lists the photos whose files cannot be found (imgid, film_roll, expected path, and offline=true when the share or drive they are on is away) and the result of the database's own quick check ('ok' when sound). Run it after moving or deleting folders, then use relink_film_roll for a folder that moved.

| Argument | Type | Required | Description |
|---|---|---|---|
| `deep` | boolean | no | run the database's full integrity_check instead of the quick one (slower on a big library) |

### `list_library_backups`

The library's backup snapshots (made by backup_library), newest first, with size and modification time, and the library file a restore would replace. Restoring is done by the client with the engine stopped: copy a snapshot over the library file, then start the engine again.

No arguments.

### `relink_film_roll`

Point a film roll at the folder its photos moved to. Refuses unless the new folder holds at least one of the roll's files. Returns how many of the roll's photos were found there, and in `also` the other film rolls that had moved the same way and were relinked with it.

| Argument | Type | Required | Description |
|---|---|---|---|
| `film_roll` | integer | yes | film roll id from list_film_rolls |
| `folder` | string | yes | the folder the photos are in now |

### `ingest_images`

Copy photos from a card or folder into a destination folder, then import the copies: the ingest step of a Lightroom-style workflow. `rename` is a pattern using {name} {ext} {seq} {date} {year} {month} {day} and may contain folders, e.g. "{date}/{date}_{seq}_{name}.{ext}" (the date is the file's modification time; {seq} counts from 1 in file-name order). Files already in the destination are not copied again, so running it twice on the same card only ingests what is new. A file whose name and capture time match a photo already in the library is skipped and counted in already_in_library. `backup` copies each file to a second folder too. `style` (a saved style name) and `keywords` apply to the newly imported photos only. With 'folder', the video files in it are copied too (counted in `videos`); they are listed by list_videos, not imported. Returns what was copied and the import result.

| Argument | Type | Required | Description |
|---|---|---|---|
| `folder` | string | no | the card or folder to read |
| `paths` | array of string | no | or an explicit list of files |
| `recursive` | boolean | no | with 'folder', descend into subfolders (cards keep files in DCIM/NNN folders) |
| `destination` | string | yes | the folder to copy into |
| `rename` | string | no | rename pattern, default {name}.{ext} |
| `backup` | string | no | a second folder that gets the same copies |
| `move` | boolean | no | remove each original (with its .xmp) after its copy is made, checked byte for byte and imported. originals that were skipped or already at the destination stay. the result's `moved` counts those removed |
| `style` | string | no | a saved style (develop preset) to apply to new photos |
| `keywords` | array of string | no | tags to attach to new photos |

### `list_tags`

The tags (keywords) in the library with how many photos carry each. A hierarchy is written with '|' ("Lightroom|Collections|Trips"); the internal tags are left out.

No arguments.

### `change_tag`

Rename a keyword or collection, with everything below it in its hierarchy; a name already in use merges the two. Without `to`, delete it from the library (the photos stay).

| Argument | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `to` | string | no | the new name; leave out to delete |

### `make_pages`

Lay photos out on paper and write a PDF, at 300 dots to the inch. layout: full (one a page), two, four, nine, contact (4 by 5 small ones) or package (each photo repeated over its own page). paper: letter, a4, 4x6, 5x7, 8x10 or 11x17. captions puts file names under the photos. Returns {pages}.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |
| `path` | string | yes | the .pdf to write |
| `layout` | string | no |  |
| `paper` | string | no |  |
| `captions` | boolean | no |  |
| `margin_mm` | number | no |  |

### `make_gallery`

Write a web gallery into a folder: index.html, photos/ (2048 pixels) and thumbs/, ready to upload to any web host. The pictures carry no camera or location data. A folder that holds some other index.html is refused. Returns {photos}.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |
| `folder` | string | yes |  |
| `title` | string | no |  |
| `captions` | boolean | no | show file names |

### `offline_copies`

Keep whole copies of photos on this computer (keep: true), so they can be viewed, edited and exported while their drive or share is away, with the same result; edits reach the XMP files once it is back. keep: false removes the copies (the originals must be reachable). The originals are never touched. Returns {done, failed}.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |
| `keep` | boolean | no |  |

### `list_videos`

The video files in the folders of the library's photos, and in folders videos were copied into with ingest_images: [{path, size, modified}]. Videos are not developed; open them with a player.

No arguments.

### `faces`

People: find the faces in photos and group them by who they look like, on this computer. action `status` answers {ready: whether the two models are here}; `download` fetches them (37 MB); `scan` looks for faces in `imgids` (each photo is looked at once; send a few at a time) and answers {found}; `groups` answers [{name, faces: [{face, imgid, thumb (PNG, base64)}]}], most photographed first; `name` gives the listed `faces` a name, which is also added to their photos as the keyword people|name (an empty name takes it away).

| Argument | Type | Required | Description |
|---|---|---|---|
| `action` | string | no |  |
| `imgids` | array of integer | no |  |
| `faces` | array of integer | no |  |
| `name` | string | no |  |

### `find_dust`

Look for sensor dust: small dark specks on smooth parts of the picture as the stack draws it. Returns [{target, source, radius}], ready to use as heal spots in a retouch stack entry (give them algo "heal"). Textured areas are left alone.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |
| `stack` | array of object | no | as for preview |

### `list_proof_profiles`

The color profiles a preview can be soft proofed with: the installed ICC files plus sRGB and Adobe RGB, as [{name, path}]. Pass a path as preview's proof.profile.

No arguments.

### `auto_perspective`

The perspective correction that makes a photo's lines upright, fitted as darktable's perspective module does. Answers {found, rotation, lensshift_v, lensshift_h}: parameters for the ashift module, where (here, in stacks and in get_history) vertical and horizontal mean the photo as shown, also when it is turned on its side. With full, horizontal lines are made level too. The engine crops the empty corners itself when these are applied.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |
| `stack` | array of object | no | as for preview |
| `full` | boolean | no | correct horizontal convergence as well |

### `detect_level`

How far the picture, with the stack applied, is from level, judged by its near-level and near-upright edges. Answers {found, tilt}: tilt in degrees to add to the straightening angle.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |
| `stack` | array of object | no | as for preview |

### `source_thumbnail`

The small picture inside a file that is not in the library, upright, as a JPEG.

| Argument | Type | Required | Description |
|---|---|---|---|
| `path` | string | yes |  |
| `size` | integer | no | longest side, default 240 |

### `source_files`

List the photos on a card or folder without importing them: path, and in_library when a photo of that name and capture time is already there.

| Argument | Type | Required | Description |
|---|---|---|---|
| `folder` | string | yes |  |
| `recursive` | boolean | no | descend into subfolders, default true |

### `score_sharpness`

Measure how much fine detail the sharpest parts of each photo hold, to order a burst best first. Returns [{imgid, sharpness}]; higher is sharper, -1 when the file cannot be read.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |

### `copy_with_edits`

Copy photos' original files into a folder, each with an .xmp file holding its edits, rating, labels and keywords (virtual copies too), so that importing the folder anywhere brings them along. Files are never overwritten. Returns {photos, edit_files, missing}.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |
| `destination` | string | yes | full path of the folder |

### `move_images`

Move photos' original files (with their sidecars and virtual copies) into another folder, keeping their edits and place in the library. Never writes over a file. Returns {moved, failed}.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |
| `folder` | string | yes | full path; made if missing |

### `watch_folder`

One look at a watched folder: add photos that have finished arriving (unchanged for a few seconds) and are not already in the library. Call every few seconds. Returns {imported:[imgid], waiting}.

| Argument | Type | Required | Description |
|---|---|---|---|
| `folder` | string | yes | full path |

### `tag_images`

Add tags to photos, or with `remove` take them off. Use '|' for a hierarchy. list_images can then filter on `tag`, which also matches everything below it. Returns how many photo/tag pairs changed.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes | the photos |
| `tags` | array of string | yes | tag names |
| `remove` | boolean | no | detach instead of attach |

### `transform_images`

Rotate photos 90 degrees or mirror them, as they are shown. The change is saved in each photo's edits and a crop turns with the photo.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |
| `op` | string | yes |  |

### `rename_images`

Rename photo files and their sidecars. `pattern` is a file name without extension using {name} {seq} {date} {year} {month} {day} (date is the capture date; {seq} counts from 1 in the order given). The extension is kept. Nothing is renamed if any new name is already taken.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |
| `pattern` | string | yes |  |

### `set_capture_time`

Correct capture times: the first photo gets `to` (YYYY-MM-DD HH:MM:SS) and the others move by the same amount.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |
| `to` | string | yes |  |

### `remove_images`

Take photos out of the library. The files on disk are left alone unless `trash` is true, which moves them (and their .xmp sidecars) to the system trash; nothing is ever deleted outright. A file is kept while another version of it stays in the library. A photo whose file cannot be trashed stays and is listed under `failed`.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes | the photos |
| `trash` | boolean | no | also move the files to the trash (default false) |

### `get_info`

The title, caption, creator, copyright and keywords the given photos share. Fields that differ between them are empty and listed in 'mixed'.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |

### `set_info`

Set the title, caption, creator or copyright of photos; a field left out stays as it is, an empty string clears it. Keywords are set with tag_images.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes |  |
| `title` | string | no |  |
| `caption` | string | no |  |
| `creator` | string | no |  |
| `copyright` | string | no |  |

### `duplicate_image`

Make a new version (a virtual copy) of a library photo: the same file with its own edit history (empty unless copy_edits). Returns the new imgid and its version number. list_images reports `version` for such copies; the original has none.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes | the photo to copy |
| `copy_edits` | boolean | no | start the copy with the source's edits instead of an empty history |

### `backup_library`

Copy the library database to a backups folder beside it (a consistent snapshot, safe while the engine runs) and keep only the newest `keep` copies. With `if_older_than_hours` it does nothing when the newest backup is that recent, so a client can call it on every start. Returns the backup's path, whether a new one was made, and how many are kept.

| Argument | Type | Required | Description |
|---|---|---|---|
| `if_older_than_hours` | number | no | skip when the newest backup is younger than this; 0 or omitted always copies |
| `keep` | integer | no | how many backups to keep, default 10 |

### `list_images`

List images in the library with their rating, color labels `flagged` (a photo tagged Lighthouse|Flagged, the pick flag), `edited` (it has edits beyond the automatic processing) and `taken` (when it was taken, a number that only orders: absent when the file does not say), optionally filtered by folder, minimum rating, color label or rejected flag. Point the server at a catalog with --core --library <db> or --core --configdir <dir>.

| Argument | Type | Required | Description |
|---|---|---|---|
| `limit` | integer | no | maximum images to return; omit for all |
| `tag` | string | no | only photos with this tag or one below it in its "\|" hierarchy |
| `film_roll` | integer | no | exact film roll id from list_film_rolls |
| `folder` | string | no | substring of the film roll's folder path, e.g. "2026-02"; use film_roll for an exact match |
| `rating` | integer | no | minimum star rating, 0-5. omit for any |
| `color` | string | no | only images carrying this color label: red, yellow, green, blue or purple |
| `rejected` | boolean | no | only images flagged as rejected |
| `include_hidden` | boolean | no | also list the sources of merges made with hide_sources, which are otherwise left out (they stay in the project) |

### `edit_copy`

For editing in another app: write a 16-bit ProPhoto TIFF of the photo as edited beside the original, add it to the library and answer {imgid, path}. Thumbnails of a file changed by another program are redrawn.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |

### `match_exposures`

Set each photo's Exposure so it comes out as bright as the reference photo, going by the shutter speed, aperture and ISO each was taken with. Answers {matched, skipped}; photos that do not record all three are skipped.

| Argument | Type | Required | Description |
|---|---|---|---|
| `reference` | integer | yes | the photo to match |
| `imgids` | array of integer | yes |  |

### `list_history`

The steps of a photo's edit history by plain name, which one is current, and its named saved versions: {steps: [{name, end}], current, versions: [name]}.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |

### `change_history`

Go back (or forward) to a history step, or save, restore or delete a named version of a photo's edits. go and restore answer with snapshot and history_end, which reset_history takes to put back what was there.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |
| `action` | string | yes |  |
| `end` | integer | no | with go: a step's end from list_history |
| `name` | string | no | with save, restore and delete |

### `get_history`

Return the current edit-history stack of a library image, decoded per module (num, operation, version, enabled, multi_priority, fields; an rgbcurve also lists its `curves`). A retouch instance also lists its `spots`. An instance with a drawn gradient, ellipse or brush mask also has `mask` in the same shape a render stack entry takes.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes |  |

### `get_metadata`

camera, lens, exposure and sensor data for one image: ISO, shutter, aperture, focal length, exposure bias, capture time, and the raw black level and white point. the `raw` block gives the sensor's actual black level and white point, which is the shadow and highlight headroom available; it appears only once the image has been through the pipeline at least once, since rawprepare is what reads those values, so render it before relying on them

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes | image to describe |

### `list_conf`

list the engine's declared configuration settings with their current value, type, default and allowed range. read-only: a setting is changed by restarting the server with --conf key=value, which keeps every result within one session comparable

| Argument | Type | Required | Description |
|---|---|---|---|
| `prefix` | string | no | only keys starting with this, e.g. "plugins/darkroom/". the full namespace is large and mostly unrelated to rendering |

### `get_conf`

one configuration setting with its current value, type, default and allowed range. settings such as plugins/darkroom/workflow and write_sidecar_files change what render and export produce, so reading them explains results that otherwise look wrong

| Argument | Type | Required | Description |
|---|---|---|---|
| `key` | string | yes | configuration key, e.g. "plugins/darkroom/workflow" |

### `rename_film_roll`

Give a film roll (what the sidebar lists as a folder) the name it is shown by. The name is kept in the project's library, so it follows the project to other computers; the folder itself is not touched. An empty name goes back to the folder's name.

| Argument | Type | Required | Description |
|---|---|---|---|
| `film_roll` | integer | yes | film roll id from list_film_rolls |
| `name` | string | yes | the name to show; empty to go back to the folder's name |

### `rename_folder`

Rename the folder of a film roll on the disk itself. The photos keep their edits and place in the library, and listed folders below it follow. Refuses a name that is already taken. (rename_film_roll only changes the name the sidebar shows.)

| Argument | Type | Required | Description |
|---|---|---|---|
| `film_roll` | integer | yes | film roll id from list_film_rolls |
| `name` | string | yes | the folder's new name, without a path |

### `delete_folder`

Move every photo of a film roll (and its .xmp sidecar) to the system trash and take it out of the library. The folder is removed only if that leaves it empty; other files in it stay. Returns {removed, failed}.

| Argument | Type | Required | Description |
|---|---|---|---|
| `film_roll` | integer | yes | film roll id from list_film_rolls |

### `write_sidecars`

Write the .xmp sidecar of each photo next to its original file. The engine never does this by itself: edits, ratings, labels and tags are kept in the project's library, and the folder the photos are in is left alone. Photos whose original cannot be found are skipped. Returns the paths written.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes | the photos |

### `set_rating`

set the star rating on one or more images, or reject them. reject is a flag beside the stars rather than a rating value, so a rejected frame keeps the rating it had. takes a list because rating is how a shoot is culled

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes | images to rate |
| `rating` | integer | no | 0-5 stars; required unless reject is set |
| `reject` | boolean | no | flag these as rejected instead of setting stars |

### `set_color_label`

set or toggle a color label on one or more images

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes | images to label |
| `color` | string | yes | red, yellow, green, blue or purple |
| `toggle` | boolean | no | remove the label from images that already carry it, rather than setting it everywhere |

### `list_styles`

List saved the engine styles as { total, styles: [{name, description}] }. total counts every match, so a 'limit' that cut the list short is visible.

| Argument | Type | Required | Description |
|---|---|---|---|
| `filter` | string | no | substring, matched against both the style name and its description; omit for every style |
| `limit` | integer | no | return at most this many styles; omit or 0 for all of them. a catalog of several hundred runs to tens of kilobytes |

### `apply_style`

Apply a saved style to the history of one image (imgid) or several (imgids).

| Argument | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `imgid` | integer | no | single image; use imgids for several |
| `imgids` | array of integer | no | apply to every one of these; saves a round trip per image when delivering a shoot |
| `overwrite` | boolean | no |  |

### `save_style`

Create a new saved style from a library image's current history.

| Argument | Type | Required | Description |
|---|---|---|---|
| `name` | string | yes |  |
| `description` | string | no |  |
| `imgid` | integer | yes |  |

### `history_marks`

a mark for each image's edits as they are now: a JSON array of {imgid, mark}. The mark changes when the edits do, so an undo of a change to several images can leave out those edited since

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes | images to look at |

### `keep_history`

remember the edits of some images before changing them, so the change can be undone: a JSON array of {imgid, snapshot, history_end}. Pass one image's three values to reset_history to put its edits back (for as long as this engine runs). refused when the server runs with --read-only

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes | images to remember |

### `reset_history`

clear an image's edit history, returning it to the state it had on import. The answer carries `snapshot` and `history_end`: pass both back to put the edits back (for as long as this engine runs). refused when the server runs with --read-only

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes | image to clear |
| `snapshot` | integer | no | from an earlier reset: restore those edits instead of clearing |
| `history_end` | integer | no | from the same earlier reset |

### `import_style`

Import a .dtstyle file into the styles database.

| Argument | Type | Required | Description |
|---|---|---|---|
| `path` | string | yes |  |

### `merge_images`

Combine several library pictures into one new library picture: mode `hdr` fuses an exposure bracket (the same scene shot darker and lighter, handheld shifts are lined up) into one picture with the detail of all of them, mode `panorama` stitches overlapping pictures taken as the camera turned (each should share about a third of its view with the next; the black edges are cropped). Each source is developed with its own edits first and the sources are never changed. The result is a JPEG kept inside the project (its merged/ folder, shown as the film roll "Merged photos"), never beside the photos; the recipe (sources and settings) is stored so get_merge can read it and remerge can redo the merge with other settings. With hide_sources the source pictures stay in the project but are left out of list_images. Takes a second or two per picture. Fails with a sentence saying why when the pictures cannot be combined, or when this build has no merge support (it needs the lighthouse-merge program that ships beside the engine).

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgids` | array of integer | yes | the pictures: 2 to 12 for hdr, 2 to 30 for panorama, in order for a panorama |
| `mode` | string | yes |  |
| `out_path` | string | no | where to write the merged JPEG instead of the project's merged folder (it is then not kept inside the project) |
| `settings` | object | no | hdr: align (0/1, default 1), contrast, saturation, exposure (weights 0 to 2; defaults 1, 1, 0), quality (JPEG, 50 to 100, default 95). panorama: confidence (0.1 to 1, default 0.6, lower joins more), crop (0/1, default 1), scans (0/1: a flat subject rather than a turning camera), quality. Numbers or true/false. |
| `hide_sources` | boolean | no | leave the source pictures out of list_images (they stay in the project), default false |

### `get_merge`

The recipe of a picture made by merge_images: its mode, the settings it was made with, whether its sources are hidden, and the sources (each with whether it is still in the library). Fails if the picture was not made by a merge.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes | the merged picture |

### `remerge`

Redo a merged picture with other settings (or another choice about hiding its sources), keeping the same picture in the library: the file is replaced, its size and thumbnails refreshed, and the new settings stored. Without settings the stored ones are used again. Fails if a source is no longer in the library.

| Argument | Type | Required | Description |
|---|---|---|---|
| `imgid` | integer | yes | the merged picture |
| `settings` | object | no | the settings, as for merge_images; they replace the stored ones |
| `hide_sources` | boolean | no | change whether the sources are left out of list_images |

### `export_images`

Develop and write image files: one image via input, or several via imgids. names a target with out_path/out_dir, or leaves it to the engine's configured export location. reports the paths written, and under skipped/skipped_paths any target left alone because a file was already there and the engine's conflict policy says to skip.

| Argument | Type | Required | Description |
|---|---|---|---|
| `input` | object | no |  |
| `out_path` | string | no | destination file for a single image. omit out_path and out_dir to let the engine choose, which by default is $(FILE_FOLDER)/darktable_exported/ beside each source file |
| `format` | string | no | output format: jpeg, png, tiff, webp, jxl, avif, exr, pfm, ppm, j2k (whichever your build has). inferred from out_path's extension when omitted, else the engine's configured export format, which ships as jpeg |
| `quality` | integer | no | encoder quality for the lossy formats (jpeg, webp, jxl, avif); the format's configured default is used when omitted |
| `upscale` | boolean | no | allow the export to be larger than the source image |
| `high_quality` | boolean | no | high quality resampling: slower, better on big downscales |
| `imgids` | array of integer | no | export every one of these instead of a single input; pair with out_dir, or omit it to use the engine's configured export location |
| `out_dir` | string | no | destination directory for imgids; each file is named after its source. omit it and every image goes where the engine's own export would put it |
| `width` | integer | no | bounding box in pixels, not a target size: the image is fitted inside width x height keeping aspect ratio, so the smaller constraint wins. omit or pass 0 to leave a dimension unconstrained; omit both and the image is exported at full resolution, as the engine's own export does |
| `height` | integer | no | bounding box in pixels, not a target size: the image is fitted inside width x height keeping aspect ratio, so the smaller constraint wins. omit or pass 0 to leave a dimension unconstrained; omit both and the image is exported at full resolution, as the engine's own export does |
| `name_template` | string | no | file names for out_dir, with {name} {seq} {date} {year} {month} {day}; the source's name when omitted |
| `color_space` | string | no | color space of the written files |
| `hdr` | boolean | no | write HDR files: avif or jxl in PQ Rec2020, ordinary white at 203 nits, and highlights of a photo that uses the sigmoid tone mapper up to four times brighter. color_space is not used |
| `sharpen_for` | string | no | output sharpening for where the file will be seen |
| `watermark` | string | no | text to put on the written files |
| `watermark_position` | integer | no | 0-8, row by row from the top left; 8 is bottom right |
| `watermark_opacity` | integer | no | percent, default 70 |
| `watermark_size` | integer | no | percent of the picture, default 30 |
| `sequence` | integer | no | the number {seq} starts at, for a batch sent one photo at a time |
| `max_kb` | integer | no | lower the quality of a lossy format until the file is no larger |
| `remove_location` | boolean | no | leave only the location out of the written files |
| `strip_metadata` | boolean | no | leave all metadata (location, camera, times, keywords) out of the written files |
| `history_end` | integer | no | how many entries of the image's existing history to apply, counted from the start; -1 or omitted uses all of it. this only selects what to render and never alters the image |

### `remote_start`

Start the companion web server: a page for a tablet's browser (made to work on an iPad Air 1 with iOS 12) with the sliders, ratings, back and forward, and no picture of the photo (that is watched in the app); it can be added to the Home Screen as an app. It answers on the local network, only to a browser that has signed in with the PIN, and only runs the tools for looking, rating and editing. Returns { running, port, pin, urls[], clients }. Starting it twice returns the running one.

| Argument | Type | Required | Description |
|---|---|---|---|
| `port` | integer | no | TCP port; omit or 0 for a free one, which is also taken when this one is in use |
| `pin` | string | no | 4 to 12 characters the browser must give; omit for a new six digit PIN |

### `remote_stop`

Stop the companion web server. Every browser has to sign in again if it is started again.

No arguments.

### `remote_status`

Whether the companion web server runs, on which port, with which PIN, at which addresses, and how many browsers are signed in.

No arguments.
