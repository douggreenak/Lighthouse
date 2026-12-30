# Masks: changing part of a photo

Press *Masks*. The masks take the place of the sliders on the right, under the histogram. *Done* keeps your work; *Cancel* puts it back as it was when you opened the panel. A photo can have six masks.

![The Masks panel before any mask is made.](shot:masks_panel)

## Kinds of mask

- **Linear:** a gradient. Move and turn its soft edge. Good for skies.
- **Radial:** an oval with a feather.
- **Brush:** paint on the photo. Size, hardness, and *strengthen by overlapping*. Hold `Alt` to erase. A circle the size of the brush takes the place of the pointer over the photo.
- **Subject, Sky or Background,** under *Find for me*: the computer outlines it; see [Select subject](subject.html).

![A linear gradient darkening the top of the photo. Drag the dots to move and turn it.](shot:mask_gradient)

![A radial brightening what is inside the oval.](shot:mask_radial)

![A brush stroke. Red shows where you have painted; the sliders follow in the same card.](shot:mask_brush)

## Sliders

Each mask has exposure, contrast, highlights, whites, shadows, blacks, saturation / vibrance, clarity and texture, plus **edge feather**, **mask strength** and **Invert the mask**. The adjustments come first; the
numbers of the shape are under *Mask*, below them.

## Moving a mask

Drag the handles on the photo, or use the keyboard with the mask selected:

| Keys | What it does |
|---|---|
| `Alt` + arrows | Move the mask. |
| `Alt` + `Shift` + arrows | Turn it, or make a radial mask bigger or smaller. |
| Add `Ctrl` | Smaller steps. |

Masks are drawn with the whole photo in view: zoom to Fit to see them.

## Luminance and color ranges

**Luminance range** adjusts only the tones between **Darkest** and **Brightest**. **Color range** adjusts only
colors near the chosen **Hue**. **Range softness** blends the edge of the selection.

![A luminance range: only the bright tones, here the sky and its reflection, are darkened.](shot:mask_luminance)

On a gradient, radial, brush or selection, **Limit the mask to** keeps the adjustment to a range inside that shape, for
example only the bright clouds under a sky gradient. Tick **Leave that range out instead** to do the opposite.

## Combining masks

A mask can be made of several shapes. Under the mask's own numbers, open **Combine with another mask** and choose:

- **Add to the mask:** the adjustment also reaches the new shape. *Two windows with one mask: a radial on the first, add a radial for the second.*
- **Take out of the mask:** the adjustment stays off the new shape. *Darken a sky with a linear gradient, then take out the subject, so the person in front of it keeps their brightness.*
- **Keep only the overlap:** the adjustment stays where both are. *Find the sky, then keep only the overlap with a linear gradient: the sky gets darker toward the top and the trees are left alone.*

Then pick the shape: a linear gradient, a radial, the brush, the subject or the sky. The brush is there for adding; to take
something out by hand, use **Erase with brush**.

Each added shape gets a row, such as **Plus radial**, **Without subject** or **Only inside linear gradient**. Press the row to
show the shape on the photo and move it, and press it again to go back to the first one. The bin beside it removes that shape
only. A mask can have four shapes besides its first. They work from top to bottom, so a shape added after another was
taken out is adjusted in full.

![A gradient with one radial taken out and one added. Each has its own row.](shot:mask_combine)

![The menu: each heading says what to do, and the shapes to do it with are below it.](shot:mask_combine_menu)

![The same brightening three ways: a gradient, the gradient with a radial over the trunk taken out, and only where the two overlap.](assets/pair_combine.webp)

The button with two sheets at the top of a mask **duplicates** it with its shapes and sliders.

## Erasing part of a mask

Choose **Erase with brush** and paint over what the mask should not reach. It works on gradients, radials, combined masks and
what *Find for me* outlined. Red shows what is taken out; **Bring everything back** undoes all of it. A painted mask erases
with `Alt`, and you can go back and forth between painting and erasing as often as you like.

## Picking a range from the photo

For a luminance or color range, **Pick from the photo** and then click a spot: the range is set around its brightness
or its color.

## Blur

The **Blur** slider in a mask throws what is under it out of focus, like a wide lens opening. To blur a background,
choose **Blur background** under Presets, then set the strength in **Masks**. That blur is the same everywhere under the
mask.

**Depth blur**, also under Presets, grows with distance, as a wide lens opening does: click what should stay sharp, and
what is nearer or farther than that blurs more the farther off it is. It makes two masks, one for what is a little off
and one for what is far off, so each has its own strength in **Masks**. The first use asks to download a depth model
(99 MB); it runs on your computer.

## Glow

The **Glow** slider in a mask softens and blooms only what is under it: a window, a lamp, a sunset sky.
