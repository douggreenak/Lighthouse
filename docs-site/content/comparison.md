# Compared with Lightroom Classic

What Lighthouse has, has in part, or does not have, module by module. Each gap links to its issue. Checked in December 2026.

## Library

| Lightroom Classic feature | In Lighthouse | Issue |
|---|---|---|
| Import: add, copy, move, rename, keywords, preset, second copy | Yes |  |
| Import preview with checkboxes, watched folder, move | Partly: choose photos from thumbnails; watch a folder for new photos; imports copy or add, and photos can be moved afterwards | [#72](https://github.com/douggreenak/Lighthouse/issues/72) |
| Star ratings, color labels, pick and reject flags | Yes |  |
| Filter and sort | Yes: stars, label, rejected, undecided, name, camera, lens and month |  |
| Collections and Quick Collection | Yes |  |
| Smart collections made in the app | Yes: "Save this filter" |  |
| Keywords | Yes: add and remove on any photos; rename, merge or delete from the sidebar |  |
| Metadata panel, copyright templates | Partly: title, caption, creator and copyright, with your usual name and copyright one click away; no other templates | [#69](https://github.com/douggreenak/Lighthouse/issues/69) |
| Folders: move, rename, delete on disk | Partly: move photos to another folder, rename a folder in Lighthouse, remove or trash photos | [#67](https://github.com/douggreenak/Lighthouse/issues/67) |
| Rename files, change capture time | Yes |  |
| Virtual copies and stacks | Yes (right-click, Stacks) |  |
| Compare and Survey views | Yes: "Compare side by side", up to eight photos with linked zoom |  |
| Face detection, People view | Yes: faces are grouped on your computer and a name becomes a keyword |  |
| Video files | Imported with the photos, listed and played by your computer's player; no trimming or color edits | |
| Catalog check and backup | Yes |  |
| Export as catalog, import another catalog | Yes: copy originals with their edits, import them anywhere | [#202](https://github.com/douggreenak/Lighthouse/issues/202) |

## Develop

| Lightroom Classic feature | In Lighthouse | Issue |
|---|---|---|
| Temp, Tint, eyedropper | Yes |  |
| White balance presets | Yes | [#196](https://github.com/douggreenak/Lighthouse/issues/196) |
| Exposure, contrast, highlights, shadows, whites, blacks | Yes |  |
| Texture, clarity, dehaze, vibrance, saturation | Yes |  |
| Auto tone | Yes |  |
| Point tone curve, red, green, blue | Yes |  |
| Parametric tone curve | Not planned: the Highlights, Shadows, Whites and Blacks sliders do its job |  |
| HSL, black and white mix, color grading | Yes |  |
| Point color, drag on the photo | Partly: click a color to get its three sliders | [#143](https://github.com/douggreenak/Lighthouse/issues/143) |
| Sharpening and noise reduction | Yes | [#197](https://github.com/douggreenak/Lighthouse/issues/197) |
| Lens profile correction, chromatic aberration | Yes: "Correct for the lens", for one photo or many |  |
| Perspective correction (Upright) | Yes: Auto level, automatic perspective (verticals, or verticals and horizontals), sliders; no guided lines |  |
| Calibration (camera primaries) | Yes | |
| Defringe | Yes | |
| Find sensor dust | Yes: **Find dust** heals the specks on smooth areas | [#75](https://github.com/douggreenak/Lighthouse/issues/75) |
| Lens Blur | Partly: an even blur through any mask, and **Depth blur**, which grows with distance from what you click (a model on your computer). No bokeh shapes | [#205](https://github.com/douggreenak/Lighthouse/issues/205) |
| Camera profiles and profile browser | Yes: built-in looks and camera-matching styles under Presets, with an Amount slider |  |
| Convert to DNG | No, left out: photos are edited from the raw files as they are |  |
| Vignette, grain | Yes |  |
| Crop overlays and straighten tool | Yes: thirds, golden ratio, diagonals, grid, and Level by drawing a line. Spiral, triangle and saved custom shapes were left out |  |
| Spot removal: heal and clone | Yes |  |
| Content-aware or generative remove | Partly: Paint to remove copies from the same photo | [#75](https://github.com/douggreenak/Lighthouse/issues/75) |
| Red eye and pet eye | Yes: click the pupil | [#144](https://github.com/douggreenak/Lighthouse/issues/144) |
| Gradient, radial and brush masks | Yes, six per photo |  |
| Select subject, sky, background | Yes |  |
| Select objects and people | Partly: click an object (it is outlined as you point); no parts of a person | [#75](https://github.com/douggreenak/Lighthouse/issues/75) |
| Range masks (luminance, color, depth) | Luminance and color, with an eyedropper. No depth range | [#58](https://github.com/douggreenak/Lighthouse/issues/58) |
| Add, subtract and intersect masks | Yes: gradients, radials, the brush, the subject and the sky can be combined, erased from by hand and limited to a range |  |
| Full slider set inside a mask | Yes, except the tone curve and hue |  |
| History panel and snapshots | Yes: the History button lists each step and keeps versions by name |  |
| Before and after side by side | Yes: a split with a line you drag |  |
| Reference view (another photo beside the one you edit) | Not planned: rarely used |  |
| Presets, copy, paste, sync, auto sync, previous | Yes, with a preset Amount slider |  |
| Soft proofing | Yes: printer, paper and screen profiles, with a warning for colors that cannot be printed; proofs an sRGB export |  |
| AI Denoise | Yes | [#152](https://github.com/douggreenak/Lighthouse/issues/152) |
| Super Resolution | Yes: twice the width and height, with a model that runs on your computer |  |
| Histogram and clipping | Yes |  |
| Navigator, color readout under the pointer, loupe grid | Not planned: rarely used (the crop tool has its own grids) |  |

## Output

| Lightroom Classic feature | In Lighthouse | Issue |
|---|---|---|
| Export JPEG, TIFF, PNG and more, resize | Yes (JPEG, PNG, TIFF, WebP, JPEG XL) |  |
| Export presets, watermark, naming, output sharpening | Partly: saved presets, naming, text watermark, sharpening; no image watermark | [#71](https://github.com/douggreenak/Lighthouse/issues/71) |
| Metadata choices on export | Yes: remove the location, or all information. Emailing from the app was left out |  |
| HDR and panorama merge | Yes. Projection choices, boundary warp and a 32-bit DNG result were left out |  |
| Print | Yes: one photo to the printer, or layouts (1 to 9 a page, contact sheet, picture package) saved as a PDF; no free-form layout editor |  |
| Slideshow | Partly: plays full screen; no templates, music or video export |  |
| Web galleries | Yes: one plain design, as a folder ready to upload |  |
| Book, publish services | Not planned: rarely used |  |
| Quick Develop panel, Painter tool, plug-ins | Not planned: rarely used, or one control already does it |  |
| Map and GPS track logs | Yes: place photos by hand, from saved places or from a GPX track |  |

## Workspace

| Lightroom Classic feature | In Lighthouse | Issue |
|---|---|---|
| Keyboard shortcuts | Yes; they cannot be changed |  |
| Customize panels, second window | Yes: hide sections, one at a time, and a second-screen window; sections cannot be reordered |  |
| Smart previews (edit with the drive unplugged) | Yes: "Keep on this computer" keeps whole copies, so results are identical; they take more space than smart previews |  |
| Tethered capture | Not planned |  |
| Cloud sync and Lightroom mobile | Not planned; a [web page on your own network](tablet.html) controls the sliders |  |

Tethering and cloud sync are left out on purpose.
