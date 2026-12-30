# Detail, effects and geometry

## Detail

- **Sharpening:** amount and radius.
- **Noise reduction:** luminance and color.

Zoom to 100% to judge both.

![Sharpening, seen at 100%.](assets/pair_sharpen.webp)

![Noise reduction on a night sky, seen at 100%: the speckle goes, the stars stay.](assets/pair_noise.webp)

## AI Denoise

For a photo so grainy that the sliders smear it. AI Denoise cleans the raw itself, before any of your edits, so it keeps far more detail than a slider can.

1. Open a raw photo and press **AI Denoise…** in Detail, under Noise reduction. For several photos at once, select them in the grid and choose **AI Denoise…** in the Photo menu.
2. Choose how much of the noise to take away, and press **Denoise**.
3. Keep working. A bar at the bottom shows how far it is, and **Stop** ends it.

The clean copy has the same edits as the original and is stacked with it. The original is not changed. The copy is a DNG file kept inside the project, about as big as an uncompressed raw.

## Super Resolution

Makes a photo twice as wide and twice as high, for a large print or a tight crop. Choose **Super Resolution…** in the
Photo menu or from a photo's right-click menu. The new copy is made from the picture as you edited it, so finish the
edits first. It is a 16-bit TIFF kept inside the project and stacked with the original.

- It works on raw photos in color. JPEGs and black and white sensors have to make do with the sliders.
- It takes from half a minute to a few minutes for each photo, depending on the computer and on how many megapixels there are.
- The first time, it downloads a 55 MB model. After that it needs no internet, and your photos never leave the computer.

## Effects

- **Vignette:** amount, midpoint and feather.
- **Grain:** amount and size.
- **Glow:** a soft bloom around bright parts.
- **Graduated filter:** density, rotation, position and feather.
- **Split toning:** see [Color](color.html).

![A vignette darkens the corners and leads the eye to the middle.](assets/pair_vignette.webp)

![Grain, seen at 100%.](assets/pair_grain.webp)

![Glow softens and blooms the bright parts.](assets/pair_glow.webp)

## Soft proofing

**Proof**, at the top of the editor, shows how the photo will come out on a particular printer, paper or screen: pick
its profile (the ones installed on this computer are listed). *Gray out colors it cannot print* marks what will be lost.
It only changes what you see. The proof starts from an sRGB export, which is what most print services take.

## Geometry

- **Crop:** left, top, right and bottom as numbers; see [Crop](crop.html) to do it on the photo.
- **Straighten:** angle, and vertical and horizontal perspective.

## Masking, detail size and defringe

- **Sharpening, Masking:** higher values sharpen only the stronger edges and leave skies and skin alone.
- **Noise reduction, Detail size:** how large a grain the noise reduction looks for.
- **Defringe:** raise **Amount** to remove colored fringes along high-contrast edges. **Radius** sets how wide a
  fringe it looks for.
