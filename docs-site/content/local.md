# Masks: changing part of a photo

Press *Masks*. The masks take the place of the sliders on the right, under the histogram. *Done* keeps your work; *Cancel* puts it back as it was when you opened the panel. A photo can have six masks.

![The Masks panel before any mask is made.](assets/masks_panel.jpg)

## Kinds of mask

- **Linear gradient:** move and turn a soft-edged line. Good for skies.
- **Radial:** an oval with a feather.
- **Brush:** paint on the photo. Size, hardness, and *strengthen by overlapping*. Hold `Alt` (`Option`) to erase.
- **Subject, Sky or Background,** under *Find for me*: the computer outlines it; see [Select subject](subject.html).

![A linear gradient darkening the top of the photo. Drag the dots to move and turn it.](assets/mask_gradient.jpg)

![A radial brightening what is inside the oval.](assets/mask_radial.jpg)

![A brush stroke. Red shows where you have painted; the sliders follow in the same card.](assets/mask_brush.jpg)

## Sliders

Each mask has exposure, contrast, highlights / whites, shadows / blacks, saturation / vibrance, clarity and texture, plus **edge feather**, **mask strength** and **Invert the mask**. The adjustments come first; the
numbers of the shape are under *Mask*, below them.

## Moving a mask

Drag the handles on the photo, or use the keyboard with the mask selected:

| Keys | What it does |
|---|---|
| `Alt` + arrows (`Option` on macOS) | Move the mask. |
| `Alt` + `Shift` + arrows | Turn it, or make a radial mask bigger or smaller. |
| Add `Ctrl` (`Cmd`) | Smaller steps. |

Masks are drawn with the whole photo in view: zoom to Fit to see them.

## Luminance and color ranges

**Luminance range** adjusts only the tones between **Darkest** and **Brightest**. **Color range** adjusts only
colors near the chosen **Hue**. **Range softness** blends the edge of the selection.

![A luminance range: only the bright tones, here the sky and its reflection, are darkened.](assets/mask_luminance.jpg)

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

![A gradient with one radial taken out and one added. Each has its own row.](assets/mask_combine.jpg)

![The menu: each heading says what to do, and the shapes to do it with are below it.](assets/mask_combine_menu.jpg)

![The same brightening three ways: a gradient, the gradient with a radial over the trunk taken out, and only where the two overlap.](assets/pair_combine.jpg)

The button with two sheets at the top of a mask **duplicates** it with its shapes and sliders.

## Erasing part of a mask

Choose **Erase with brush** and paint over what the mask should not reach. It works on gradients, radials, combined masks and
what *Find for me* outlined. Red shows what is taken out; **Bring everything back** undoes all of it. A painted mask erases
with `Alt` (`Option` on a Mac), and you can go back and forth between painting and erasing as often as you like.

## Picking a range from the photo

For a luminance or color range, **Pick from the photo** and then click a spot: the range is set around its brightness
or its color.

## Glow

The **Glow** slider in a mask softens and blooms only what is under it: a window, a lamp, a sunset sky.
