# Developing a photo

Double-click a photo to open it. `Esc` or the back arrow returns to the library. The strip below shows the photos by the date they were taken; `Left` and `Right` step through them, `Home` and `End` jump to the ends.

![The editor: {mac: tools and sliders on the right // else: tools at the top, sliders on the right}, the filmstrip below.](shot:editor)

Edits are saved as you go. The original file is never changed.

## {mac: The tools // else: The tool bar}

{mac: The tools are in a row under the histogram, with *Auto*, *B&W* and *Presets* below them. A dot beside a tool says that the photo has edits made with it. How you see the photo is chosen in the toolbar. All of it is in the *Develop* menu as well. // else: }

| Tool | What it does |
|---|---|
| Presets | Apply or save a [preset](presets.html). |
| Auto | Set the tone sliders from the photo. |
| B&W | Black and white, and back. |
| {mac: Pick, beside White balance // else: Eyedropper} | [White balance](tone.html#white-balance) from a gray point. |
| Crop, Rotate | [Crop and straighten](crop.html), turn and flip.{mac:  *Rotate* is in the toolbar. // else: } |
| Fit | Fit or 100% zoom. |
| Before | The photo without your edits (backslash key). Your crop and rotation are kept. |
| Compare | Before on the left, after on the right; drag the line (Y). |
| {mac: The histogram: click it // else: Clipping} | Show blown highlights and crushed shadows (`J`). |
| Masks, Curve, Heal, Color, Grading | [Masks](local.html), [tone curve](tone.html), [spot removal](spots.html), [color](color.html). |
| More | Previous settings, sync, HDR and panorama merge, QR code. |

![{mac: The tools. The framed ones // else: The tool bar. The framed buttons} each open a panel in place of the sliders.](shot:editor_tools)

{windows: In a small window, the tools take a second row. // else: }

### Before and after, and clipping

![Compare: before on the left of the line, after on the right. Drag the line.](shot:compare)

![Clipping: red covers what is too bright to hold any detail. Lower Exposure or Highlights until most of it goes.](shot:clipping)

## The panels

- **Basic:** [white balance, tone and presence](tone.html).
- **Tone Equalizer:** brightness by zone, from deep blacks to speculars.
- **HSL** and **Color Grading:** [color](color.html).
- **Detail**, **Effects** and **Geometry:** [detail, effects and geometry](detail.html).

The histogram is at the top; click it to show clipping. {mac: The button at the right end of the toolbar, or `Option+Cmd+I`, hides the panel. // else: `Tab` or `F8` hides the panel.}

## Sliders

- {linux: A dot marks a section with edits. // else: }Each section has its own reset.
- A changed slider shows a reset arrow. Double-clicking its name does the same.
- `Ctrl+U` runs Auto. Running it again gives the same answer.

## Tools

*Masks*, *Curve*, *Heal*, *Color* and *Grading* open in the panel on the right, in place of the sliders. One is open at a
time, and the histogram stays above it. Press *Done* or `Esc` to go back to the sliders. *Crop* works on the photo itself.

In a small window the folder list steps aside while you edit, to leave more room for the photo.

## Undo, redo, reset

`Ctrl+Z` and `Ctrl+Shift+Z` step back and forward, including presets and Auto. *Reset all* puts every setting back to its default and can be undone.

![{linux: A dot marks a section with edits, and an arrow beside a slider puts that one back. // else: The arrow beside a slider puts that one back; the one beside a section puts back all of it.}](shot:slider_reset)

## Zoom

`Z` or a double-click switches between fit and 100%. Zoom up to 1600% by scrolling over the photo, or by pinching. Drag to pan.

## Photo information

Press `I` to show the file name, size, camera, lens, exposure and capture time over the photo.

## Lens correction

**Correct for the lens**, in the rotate and flip menu (and the right-click menu), undoes the distortion, dark corners
and color fringes of the lens the photo was taken with. It works on a selection too. Nothing changes if the lens is
not in the lens database. **Remove lens correction** turns it off.

## History and saved versions

The **History** button (a clock, beside Undo and Redo) lists every step of this photo's edit, newest first. Choose one
to see the photo as it was then; the later steps stay, dimmed, until you change something. **As imported** resets the
photo. Undo takes you back from either.

![The History list. The tick marks the photo as it is now.](shot:history)

To keep a look you may want again, type a name under **Saved versions** and press Enter (Lightroom Classic calls these
snapshots). Saved versions stay with the library on this computer.

## Match exposure

Shots of one scene taken with different settings can be brought to the same brightness: select them, starting with the
one that looks right, and choose **Match exposure across the selection**. Each photo's Exposure is set from its
shutter speed, aperture and ISO (Lightroom Classic calls this Match Total Exposures).

## Edit in another app

For work Lighthouse does not do, such as compositing, choose **Edit in another app** and pick the program. It gets a
16-bit TIFF of the photo as you have edited it, saved beside the original; the original is not touched. The copy is in
the library too, and its thumbnail follows what you save.
