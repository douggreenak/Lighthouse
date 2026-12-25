# Culling photos

Select photos in the grid and press a key. It works on the open photo too.

| Key | What it does |
|---|---|
| `0` to `5` | Set the star rating (`0` clears it). |
| `X` | Reject. Press again to take the reject off; the photo gets its stars back. |
| `P` | Flag as a pick. Press again to unflag. |
| `6` `7` `8` `9` | Color label red, yellow, green, blue. Pressing again takes it off. |

The right-click menu has the same actions.

## Flags

The pick flag is stored as the tag `Lighthouse|Flagged`, so it is kept with the photo's sidecar. The **Flagged** entry in the sidebar shows only flagged photos. A flag mark shows on the thumbnail.

![Stars and flags show under each photo. A rejected photo is faded.](shot:library_grid)

## Cull mode

Turn on {mac: *Cull*, above the photos // else: *Cull mode (undecided only)* in the filter menu}. Only photos with no star rating and not rejected are shown. When you rate or reject one it leaves the list, and an open photo moves on to the next undecided one, so you can work through a shoot with the keyboard.

## Side by side

Select a few photos and press `N`, or choose *Compare side by side* from the menu (Lightroom Classic calls these Compare and Survey). Zoom and pan apply to all of them together, so you can compare sharpness or detail. Rate, reject and label from here too.

![Three photos side by side.](shot:side_by_side)

## Finding the sharpest shot

Set {mac: **Sort** // else: **Sort by**} to **Sharpest first** to see the crispest photos at the top, and the blurry ones at the bottom. It
measures the sharpest part of each picture, so a sharp subject counts even when the background is soft. It is a guide
for shots of the same scene, not between different ones.
