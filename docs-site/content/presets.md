# Presets, copying settings and syncing

## Looks

**Presets** starts with *Looks*: Vivid, Landscape, Portrait, Soft, Punchy, Muted and two black and whites. A look moves
ordinary sliders, so the **Amount** slider blends it in and you can adjust anything it did. Further down are the
*Camera styles*, which copy a camera maker's own rendering for your camera.

## Adaptive presets

*Blur background*, *Deeper sky*, *Brighter subject*, *Soft background* and *Darker background* find that part of the photo and adjust only
it. Each one becomes an ordinary mask, so its sliders and outline can be changed in **Masks**. The first use asks to
download the selection model. **Depth blur** asks what should stay sharp and blurs more the farther from it; see
[Blur](local.md#blur).

## Presets

*Presets* lists your own presets first, then ready-made looks, then styles that imitate cameras, with a search box. Rest the pointer on one to see what it would do to this photo, and click it to apply it. Type a name and choose *Save current* to keep this photo's settings. You can also import a darktable `.dtstyle` file.

![The Presets menu.](shot:presets)

Lightroom presets (`.xmp`, `.lrtemplate`) can be applied from the Photo menu, under *Edit settings*.

## Many photos at once

Select the photos in the grid, right-click one and choose **Apply a preset…**. It is in the Photo menu too, under Edit settings.

## Copy and paste

Copy the settings of one photo and paste them on others: Photo menu, or `Ctrl+Shift+C` and `Ctrl+Shift+V`.

## Previous and Sync

- **Previous** (`Ctrl+Alt+V`) applies the settings of the photo you edited before this one.
- **Sync** (`Ctrl+Shift+S`) puts this photo's settings on the other selected photos.
- **Auto sync** keeps the selected photos following while you edit.

Pasting, syncing, matching exposure and resetting show a message with an **Undo** button. `Ctrl+Z` in the photo grid does the same. It works until you close Lighthouse.

## Amount

After you apply a preset in the editor, an **Amount** slider appears under the photo. At 100% the preset is as saved;
turn it down to make it gentler or up to 200% to make it stronger. It scales the slider changes the preset made, not
masks, curves or crop. It goes away once you change something else, or press **Done**.
