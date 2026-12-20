# Editing

## Panels

The panels on the right hold 81 sliders in seven panels. The Basic panel is first; the others cover the tone curve, color, detail (sharpening and noise reduction), lens and geometry, and effects.

- **Basic:** white balance, exposure, contrast, highlights, shadows, whites, blacks, texture, clarity, dehaze, vibrance, saturation.
- **Tone curve:** a combined curve and separate red, green and blue curves.
- **Color:** hue, saturation and luminance for eight colors (HSL), and color balance.
- **Detail:** sharpening and noise reduction.
- **Effects:** vignette and grain, among others.

The exact set differs a little by system, because each app is built with the system's own controls.

## Auto

The *Auto* button (`Ctrl+U`, `Cmd+U` on macOS) sets Exposure, Contrast, Highlights, Shadows, Whites and Blacks to values worked out from how the photo's tones are spread between black and white. It looks at the photo as it was imported, so pressing it again gives the same answer, and it is one undo step.

## Sliders

Each slider has a tick where "no change" is, and on macOS the bar fills from that tick to the thumb, with a small magnet that lands the thumb on it. A reset button appears beside the value once the slider has moved; double-clicking the name does the same. Hover a name to see what the slider does.

## Crop

Press *Crop* (or `C`) and a frame appears over the whole photo. Drag a corner or an edge to resize it, drag inside to move it, or drag outside it to draw a new one. A rule-of-thirds grid shows inside. The bar above the photo has the shape (Free, Original, 1:1, 4:5, 3:2, 16:9 and others) and a button to turn it between landscape and portrait. With a shape chosen the frame keeps it as you drag. The *Angle* slider straightens the photo. *Reset* puts the whole photo back, and *Done* (or `Enter`) applies the crop. The crop sliders in the Geometry panel stay in step with the frame.

## Undo and redo

Undo and redo step back through your changes, including applying a preset.

## Presets

*Presets* lists the built-in and your own. Search by name, apply one, or save the current settings as a new preset. Applying a preset can be undone.

## Copy and paste settings

Copy the settings of one photo and paste them on others from the Photo menu, or with `Ctrl+Shift+C` and `Ctrl+Shift+V` (`Cmd+Shift+C` and `Cmd+Shift+V` on macOS). You can paste only one panel.

**Auto sync:** turn it on and an edit to one of several selected photos follows onto the others.

## Zoom

Zoom to 100% and up to 1600%, and pan by dragging. Fit shows the whole photo again. Pinch on a trackpad, or hold Option (Command works too) and scroll on macOS, or hold Ctrl or Alt and scroll on Windows and GNOME, to zoom in and out. A plain scroll pans the zoomed photo.

## HDR merge and panoramas

Select two or more photos: in the library, or in the strip under the photo you are editing (`Ctrl+click` each one, or `Shift+click` a range; `Cmd+click` and `Shift+click` on macOS). Then press **HDR** or **Pano** in the editor's top bar, or choose *Merge selected to HDR* or *Stitch selected into a panorama* from the Photo menu (the Merge menu on macOS).

- **HDR** blends an exposure bracket (2 to 12 photos of the same scene at different exposures) into one picture that keeps the detail of the dark and the bright frames. Handheld shifts are lined up first.
- **Pano** stitches 2 to 30 photos that overlap by about a third into one wide picture, blends the seams and crops the empty edges.

Each photo is developed with its own edits first, and none of the originals is changed. The result is a new photo (`name-HDR.jpg` or `name-Pano.jpg`) next to the first one, and it opens for editing. If the photos cannot be joined, Lighthouse says why.

## Reset

*Reset* returns a photo to its unedited state.
