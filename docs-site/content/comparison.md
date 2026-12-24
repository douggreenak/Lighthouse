# Compared with Lightroom Classic

What Lighthouse has, has in part, or does not have, module by module. Each gap links to its issue. Checked in December 2026.

## Library

| Lightroom Classic feature | In Lighthouse | Issue |
|---|---|---|
| Import: add, copy, rename, keywords, preset, second copy | Yes |  |
| Import preview with checkboxes, watched folder, move | No | [#72](https://github.com/douggreenak/Lighthouse/issues/72) |
| Star ratings, color labels, pick and reject flags | Yes |  |
| Filter and sort | Partly: stars, label, rejected, undecided, name search. No camera, lens or date filter | [#68](https://github.com/douggreenak/Lighthouse/issues/68) |
| Collections and Quick Collection | Yes |  |
| Smart collections made in the app | No (simple ones are imported from Lightroom) | [#68](https://github.com/douggreenak/Lighthouse/issues/68) |
| Keywords | Partly: add and remove on any photos; no keyword list to reorganize | [#69](https://github.com/douggreenak/Lighthouse/issues/69) |
| Metadata panel, copyright templates | Partly: title, caption, creator and copyright; no saved templates | [#69](https://github.com/douggreenak/Lighthouse/issues/69) |
| Folders: move, rename, delete on disk | Partly: rename in Lighthouse, remove or trash photos | [#67](https://github.com/douggreenak/Lighthouse/issues/67) |
| Rename files, change capture time | Yes |  |
| Virtual copies and stacks | Partly: virtual copies yes; no stacks you make yourself | [#70](https://github.com/douggreenak/Lighthouse/issues/70) |
| Survey view | Yes |  |
| Compare view | No | [#149](https://github.com/douggreenak/Lighthouse/issues/149) |
| Face detection, People view | No | [#200](https://github.com/douggreenak/Lighthouse/issues/200) |
| Video files | No | [#151](https://github.com/douggreenak/Lighthouse/issues/151) |
| Catalog check and backup | Yes |  |
| Export as catalog, import another catalog | No | [#202](https://github.com/douggreenak/Lighthouse/issues/202) |

## Develop

| Lightroom Classic feature | In Lighthouse | Issue |
|---|---|---|
| Temp, Tint, eyedropper | Yes |  |
| White balance presets | Yes | [#196](https://github.com/douggreenak/Lighthouse/issues/196) |
| Exposure, contrast, highlights, shadows, whites, blacks | Yes (highlights with whites, shadows with blacks, on one slider each) |  |
| Texture, clarity, dehaze, vibrance, saturation | Yes |  |
| Auto tone | Yes |  |
| Point tone curve, red, green, blue | Yes |  |
| Parametric tone curve | Not planned: the Highlights, Shadows, Whites and Blacks sliders do its job |  |
| HSL, black and white mix, color grading | Yes |  |
| Point color, drag on the photo | No | [#143](https://github.com/douggreenak/Lighthouse/issues/143) |
| Sharpening and noise reduction | Yes | [#197](https://github.com/douggreenak/Lighthouse/issues/197) |
| Lens profile correction, chromatic aberration | Yes: "Correct for the lens", for one photo or many |  |
| Perspective correction (Upright) | Partly: straighten and perspective sliders, no automatic mode | [#62](https://github.com/douggreenak/Lighthouse/issues/62) |
| Calibration (camera primaries) | Yes | |
| Defringe | Yes | |
| Camera profiles and profile browser, DNG | No | [#74](https://github.com/douggreenak/Lighthouse/issues/74) |
| Vignette, grain | Yes |  |
| Crop, straighten, aspect ratios, guides | Yes | [#65](https://github.com/douggreenak/Lighthouse/issues/65) |
| Spot removal: heal and clone | Yes |  |
| Content-aware or generative remove | Partly: AI Remove copies from the same photo | [#75](https://github.com/douggreenak/Lighthouse/issues/75) |
| Red eye and pet eye | No | [#144](https://github.com/douggreenak/Lighthouse/issues/144) |
| Gradient, radial and brush masks | Yes, six per photo |  |
| Select subject, sky, background | Yes (subject selection not on Intel Macs) |  |
| Select objects and people | No | [#75](https://github.com/douggreenak/Lighthouse/issues/75) |
| Range masks (luminance, color, depth) | Partly: luminance and color; no depth, and no eyedropper | [#58](https://github.com/douggreenak/Lighthouse/issues/58) |
| Add, subtract, intersect masks | Partly: a range can be intersected or subtracted, and the brush erases | [#59](https://github.com/douggreenak/Lighthouse/issues/59) |
| Full slider set inside a mask | Partly | [#60](https://github.com/douggreenak/Lighthouse/issues/60) |
| History panel and snapshots | Partly: undo and redo | [#61](https://github.com/douggreenak/Lighthouse/issues/61) |
| Before and after side by side | Yes: a split with a line you drag |  |
| Reference view (another photo beside the one you edit) | Not planned: rarely used |  |
| Presets, copy, paste, sync, auto sync, previous | Yes |  |
| Soft proofing | No | [#63](https://github.com/douggreenak/Lighthouse/issues/63) |
| AI Denoise, Super Resolution | No | [#152](https://github.com/douggreenak/Lighthouse/issues/152) |
| Histogram and clipping | Yes |  |
| Navigator, color readout, grid overlay | No | [#64](https://github.com/douggreenak/Lighthouse/issues/64) |

## Output

| Lightroom Classic feature | In Lighthouse | Issue |
|---|---|---|
| Export JPEG, TIFF, PNG and more, resize | Yes (JPEG, PNG, TIFF, WebP, JPEG XL) |  |
| Export presets, watermark, naming, output sharpening | Partly: no saved presets or image watermarks | [#71](https://github.com/douggreenak/Lighthouse/issues/71) |
| Metadata choices on export, email | Partly: all information can be left out; no copyright-only choice or email | [#199](https://github.com/douggreenak/Lighthouse/issues/199) |
| HDR and panorama merge | Partly: no 32-bit DNG result, projections or HDR panorama | [#66](https://github.com/douggreenak/Lighthouse/issues/66) |
| Print | Partly: one photo, no layout templates | [#73](https://github.com/douggreenak/Lighthouse/issues/73) |
| Slideshow | Partly: no templates or video export | [#73](https://github.com/douggreenak/Lighthouse/issues/73) |
| Web galleries | No | [#73](https://github.com/douggreenak/Lighthouse/issues/73) |
| Book, publish services | Not planned: rarely used |  |
| Quick Develop panel, Painter tool, plug-ins | Not planned: rarely used, or one control already does it |  |
| Map | Partly: place photos; no track log sync | [#201](https://github.com/douggreenak/Lighthouse/issues/201) |

## Workspace

| Lightroom Classic feature | In Lighthouse | Issue |
|---|---|---|
| Keyboard shortcuts | Yes, fixed | [#76](https://github.com/douggreenak/Lighthouse/issues/76) |
| Customize panels, second window | No | [#76](https://github.com/douggreenak/Lighthouse/issues/76) |
| Smart previews (edit with the drive unplugged) | No | [#77](https://github.com/douggreenak/Lighthouse/issues/77) |
| Tethered capture | Not planned |  |
| Cloud sync and Lightroom mobile | Not planned; a [web page on your own network](tablet.html) controls the sliders |  |

Tethering and cloud sync are left out on purpose.
