# Release notes

The notes for each release also appear on its [GitHub release page](https://github.com/douggreenak/Lighthouse/releases). The first release, 0.1.0, was the unchanged fork.

## 1.0.92

- Fill with AI: tick it under Paint to remove and what you paint is filled in with new detail, on this
  computer (a 208 MB model, downloaded once after asking).
- Wide-gamut and profiled screens: the photo is drawn for the screen (on Linux, under X11), and the Proof menu names the
  profile in use.
- HDR export: JPEG XL or AVIF (AVIF is new in the format list) with highlights brighter than white.
- Linux AppImage: starts from a menu are logged to `~/.local/state/lighthouse/start.log`, as with the installer.
- Linux screen readers: section headers say just their name, and the color grading sliders say whether they are for
  shadows, midtones, highlights or everything.

## 1.0.91

- Windows: Paste settings and Reset edits from the filmstrip stay; updating works with accented user names; curve
  points can be nudged with the arrows; removing the open photo moves on; a second export no longer changes the
  running one; file names sort as people count them.
- Mac: the tablet follows the open photo and mask again; Undo in a text field undoes typing; Masks and Heal work on
  the next photo; Rotate, Flip, Apply Previous and Match Exposure can be undone in the editor; closing or quitting
  right after an edit keeps it; Paint to remove is placed right on upright and cropped photos; unusual characters in
  keywords no longer leave the library loading.
- Lightroom: a preset changes only the settings it mentions, brings its tone curve on Linux too, and sidecars
  rewritten by other tools are read on Mac and Windows. Mask settings from a catalog now have their full strength.
- Fixed a memory fault when applying a preset.
- Tablet: a save the connection lost is sent again, and Undo reaches photos the filter or folder hides.
- A change made on the tablet can be taken back on the computer.
- A mask added right after deleting another no longer keeps the deleted one's effect.
- With Auto sync on, Undo, Redo and tone curve changes reach the other photos too.
- Linux: closing during an export or a large paste now asks first, and can close when it is done.
- Linux: Update and restart waits for a network-share project to be saved back.
- Linux: Paste and Reset on the open photo show at once and are no longer undone by the next slider.
- Linux: "Open With" on photos offers to import them.
- Linux: restoring a backup or importing a Lightroom catalog works from folders with # or ? in their names.
- Linux: selecting a tiny dust spot no longer enlarges it, Undo while cropping updates the Angle slider, and update
  downloads are cleared away.
- Import with options brings along the ratings, labels, keywords and edits in XMP files, and Copy with edits takes AI
  selection masks with it.
- Rotating after going back in History turns the photo once, not twice.
- Closing Lighthouse while a tablet is saving no longer crashes the engine.
- Guessing the tablet PIN from many addresses is slowed to one try a second; the right PIN is never locked out by it.
- Sorting by Last edited works for photos edited from now on.
- Renaming a photo keeps its saved versions.
- Import with options keeps the file's extension whatever the rename pattern says, says how many could not be
  imported, and with Move keeps those originals.
- Move to trash leaves alone photos whose files cannot be reached, instead of dropping them from the library.
- A read-only engine now refuses every tool that changes the library.
- Windows and macOS: opening another project no longer lets undo, Auto Sync, "previous photo" or a watched folder from
  the last one change photos in it.
- macOS: Paste Only and Lightroom settings applied to the open photo are no longer thrown away.
- macOS: Export Again keeps Remove location.
- A project on a network share now takes its merged photos, saved versions and AI masks along.
- Reopening such a project while, or after, its catalog was only partly copied back no longer opens the share's older
  catalog over your work.
- Import with options no longer skips a different photo that happens to have the same name: it is copied as name_2.
- A preset saved from an edited photo holds what the photo looks like, not every step that led there. Presets saved
  before need saving again.
- Linux: the AppImage opens Lighthouse, not the classic editor (where libadwaita 1.6 or newer is installed).
- Linux: on systems that fall back to the classic editor, starting it again while it runs no longer does nothing.
- A mask's Blur below 7, or a calibration saturation at -100, no longer stops the photo's edits from being saved, and
  a save that fails now says so.
- Paste and Sync work again when the source photo has a vignette, spot removal or a tone curve. The tone curve is
  copied; spots stay with their own photo.
- Undo after a paste, sync, preset or reset no longer removes work done on a photo afterwards; that photo is left as
  it is, and you are told.
- Removing a merged picture brings back the source photos it had hidden.
- A folder imported after removing a merged picture is no longer taken for part of the project.
- Linux: uninstalling no longer deletes the local copy of projects on a network share, which could hold the only copy of
  an edit.

## 1.0.90

- Linux: a start from the applications menu is recorded in `~/.local/state/lighthouse/start.log`, so one that fails
  can be explained.
- **Depth blur** under Presets: click what should stay sharp, and the rest blurs more the farther away it is, using a
  depth model on your computer (99 MB, asked for on first use).
- Removing a large object looks much better: it is covered by one piece of the surroundings where that fits, and the
  object's own colors no longer bleed into the fill.
- Select subject shows what a click would take as you move the pointer over the photo.

## 1.0.89

- Crop, spot and mask tools work from the keyboard (Alt and the arrow keys).
- "Keep on this computer": edit and export photos while their drive or network share is away.
- A second-screen window, one edit section at a time, and hiding sections you do not use (right-click a header).
- Print layouts (contact sheets, picture packages and more, as a PDF) and web galleries.
- Videos: importing a card copies its videos too, and the new Videos window lists and plays them.
- People: Lighthouse finds the faces in your photos, groups them by person, and a name you give becomes a keyword you
  can filter by. It all runs on your computer.
- Super Resolution: a copy of a photo twice as wide and twice as high, made by a local model (Photo menu).
- Blur: a new mask slider throws what is under it out of focus, and **Blur background** under Presets does it for the
  background in one click.
- Windows: the mask sliders work again. Since 1.0.85 every one of them except Saturation was ignored.
- Adaptive presets: Deeper sky, Brighter subject, Soft background and Darker background find that part of the photo
  and adjust only it. Change any of it afterwards in Masks.
- Find dust: one button in Spot removal looks for sensor specks on skies and other smooth areas and heals them.
- A small spot now has a soft edge in proportion, so healing a speck no longer drags a ghost of it along.
- Looks: eight built-in ones (Vivid, Landscape, Portrait, black and white and more) at the top of Presets, with the
  Amount slider to set their strength.
- Soft proofing: a Proof menu in the editor shows the photo as a chosen printer or paper profile will print it, and can
  gray out colors it cannot print.
- Perspective: one click makes leaning verticals (and, if you like, horizontals) straight, and the empty corners that
  perspective correction leaves are now cropped away, for the sliders too.
- Import with options can move instead of copy. An original is only removed once its copy is checked.
- Folders: a folder inside another is indented under it, can be renamed on the disk, and can be deleted (its photos go
  to the trash; anything else in it stays).

## 1.0.87

- Losing a network share or drive no longer freezes or breaks anything. A bar says which folders are disconnected,
  thumbnails stay, ratings and flags keep working, and an edit made as it dropped is applied when it is back. The
  pictures reload by themselves.
- Moved photos are easier to point at: locate one folder and the others that moved with it are found too.
- A project kept on a share opens from this computer's copy while the share is away, and closing it never writes over
  what another computer changed there in the meantime.

## 1.0.86

- Masks: the red over a painted mask or a selection goes away while you move the mask's sliders, so you see what they
  change, and comes back when you stop. A selection is now red again afterwards, not just outlined.

## 1.0.85

- Highlights, Whites, Shadows and Blacks are four separate sliders again, next to each other, in the main panel, in
  masks and on the tablet page. Each one moves only its own setting. Photos you have already edited look the same.

## 1.0.84

- Heal: **Paint to remove** replaces AI Remove. Paint over an object and it is healed away when you let go. It needs no
  model download.
- Crop: the tool holds the photo's shape (or the crop's own) instead of starting free, with 16:9 next in the list.
- Crop: what is being cut off stays in view, also while straightening.
- Masks: a circle the size of the brush replaces the mouse pointer over the photo, and the pointer comes back outside it.
- Masks, Linux: a stray pointer reading can no longer draw a line to the top edge of the photo, and the brush size
  shown no longer sticks at one pixel.
- Tablet page: larger sliders that drag from wherever you put your finger, without the page scrolling by accident.
- Tablet page: working on a mask shows that mask's sliders.
- Undo takes back changes made from the tablet.

## 1.0.83

- Tablet page: it is now just the controls. The photo is gone from it and the sliders fill the screen; watch the photo
  on the computer. Picking or changing a photo on the tablet opens it there.
- Tablet page: a reset button on every slider. The whole-photo button is now Reset all.
- Tablet page: less delay when a slider moves. Slider values share one connection, and the computer no longer renders
  a second copy of the photo for the tablet.
- Tablet page: add it to the Home Screen to use it as an app. It signs in again by itself after Lighthouse restarts.
- Tablet page: swiping up or down over a slider scrolls instead of changing it.

## 1.0.82

- The editor's tools have names. Crop, Heal, Masks, Curve, Color and Grading are in a row under the histogram, with Auto,
  B&W and Presets below them and the eyedropper beside White balance; a dot shows which tools the photo was edited with.
  The bar at the top keeps undo, view and export, and the photo gets the room. The Clipping button is gone: click the
  histogram or press J.
- Mac: a Develop menu with every tool and view. From the library, it opens the selected photo with that tool.
- Mac: a new library has its presets. It showed none.
- Mac: B&W can be undone, and the sliders no longer move down when a photo's details arrive.
- Linux: changes to the tone curve can be undone.
- The masks tool is called Masks everywhere, and its buttons take one row for each kind.
- Every way to import is under Import, on all platforms.
- Windows: Import with options is easier to read.
- Linux: the QR button shows at the usual window size too.
- Mac: the export quality is a slider.
- Tablet page: every group of sliders is in view, and thumbnails fill their tiles.
- The histogram is there as soon as a photo is, not only when its full quality has loaded. On Linux it no longer
  flashes white between photos.
- Linux: the app uses no processor time while nobody touches it.
- Photos fill their tiles in the library, with less empty space between them, and the ends of the tone curve can be seen
  and grabbed.

## 1.0.81

New

- **AI Denoise** cleans noisy raw photos, one or many at once, while you keep working. It is under Noise reduction in the
  Detail panel and in the Photo menu. The clean copy keeps your edits and is stacked with the original. The first use
  downloads a 55 MB model; your photos never leave the computer.
- Rest the pointer on a preset to see what it does to your photo before you choose it.
- Heal: click a spot to select it, then move it, resize it or press Delete. Delete removes a selected mask too.
- Place a new gradient or radial by dragging across the photo.
- Pasting settings, syncing, presets and resets on several photos can be undone, with a button in the message or Ctrl+Z.
- Put a preset on all selected photos (Linux and Windows; the Mac could already).
- A bar shows how far an export is, with a Stop button. One bad photo no longer ends the whole export.
- JPEGs made for print (CMYK) open and export.
- Intel Macs now have Select subject, AI Remove and AI Denoise, and open JPEG XL, AVIF and OpenEXR files.

Faster

- Zoomed in, only the part you see is drawn: a slider move at 100% on a 45-megapixel photo takes 0.14 s instead of 3.4 s.
- Select subject starts working when you press the button, not when you click: the answer comes in about a second instead
  of five to nine, and a second click on the same photo as well. Works while zoomed in too.
- Windows: Select subject, sky and AI Denoise take half the time on PCs without a separate graphics card.
- JPEG, TIFF, HEIC and raw photos open sooner, HEIC phone pictures most of all: their thumbnails show at once.

Easier

- Double-click the photo to zoom in on that point, and work with masks and heal spots while zoomed.
- The sliders for temperature, tint and color show the colors they lead to.
- The photo menu has the same clear order on all three systems.
- An empty project offers Import, and an import says what it did. Folder choosers open where you last were.
- "Spot removal" is called Heal everywhere, and its circles only show while you use it.
- After moving a slider, keys such as Z, the star numbers and Escape work right away.
- Tablet page: presets and resets can be undone, and the ready-made looks are there.
- The documentation site shows the app on your own system: choose Linux, Mac or Windows, and light or dark, at the top of
  any page.

Fixed

- Select sky took dark rock for a night sky in a photo that has no sky.
- Select subject, sky, background and AI Remove picked the wrong part of the photo once it was cropped or straightened.
- Pressing Subject and then choosing something else left the next click on the photo spoken for. Esc or another tool calls
  it off now.
- On some raw files the red preview of a selection was drawn a little beside the subject.
- Linux: hints and messages show over the photo, where the next redraw used to wipe them from the corner, and the stack
  badge no longer covers a small thumbnail.
- Windows: one click on a photo in the filmstrip opens it, and hints such as "Click the subject" show on the photo.
  The Photo menu no longer runs off the right edge of a maximized window, and shortcuts such as Ctrl+A and the star
  numbers work after clicking beside the photos.
- The tablet companion starts even when its usual port is taken, by a second Lighthouse window for example.
- A denoised copy, a merge or a duplicate went to the end of the grid; it stays beside its original.
- An untouched raw photo looked darker in Before than it was.
- At 100%, cropped and straightened photos were not shown at true size.
- Windows and Linux: the colored bar of sliders such as Exposure grows from the middle, so you see what was changed and
  which way. On Windows they looked half filled when untouched.
- Windows: the current step in the History list was invisible in the light theme. It has a check mark now.
- Mac: a thumbnail in the library stayed as it was before the edit, and Cmd+Z did nothing there.
- Mac: the History list was cut off after its first step, and thumbnails showed through the edit panel.

Removed

- The "kind of line" choice in the tone curve, which nobody needs for a good curve.
- The Mac no longer asks before a reset, as it can be undone.

## 1.0.80

- Combine masks: add another shape to a mask, take one out of it, or keep only where they overlap. Works with gradients,
  radials, the brush, the subject and the sky. "Erase with brush" now works on the subject and the sky too.
- Duplicate a mask with its sliders.
- Painting and erasing can go back and forth as often as you like. After six turns the mask was refused.
- Much faster previews for photos with masks: moving a slider no longer draws the unchanged masked parts again.
- A photo no longer gets slower the longer it is edited. Each save repeated every mask and adjustment; one photo had
  61,000 stored mask shapes where 400 were in use. Photos edited before are put right when they are opened.
- The History list shows only steps that changed something.
- Fixed: going back in the History list lost the masks of the later steps.
- Fixed: ending the app during a save could lose the last edits of a photo.
- Fixed: the first preview or export of a photo that had never been drawn could look slightly different from later
  ones, and count a mask twice.
- Mac: adding a mask took over a second on older computers, and its sliders now fill from the middle like all others.
- Auto straighten is more exact: a photo tilted by 7 degrees was turned by only 6.4.
- Fixed on Linux: the current step in the History list was invisible in the light theme. It has a check mark now.
- Fixed on Mac and Windows: a photo opened at 100% showed small until its full size had loaded, and photos under 2400
  pixels showed larger than 100%.

## 1.0.79

- Windows: the app could close by itself when a second message wanted to open while one was already up. Messages now wait their turn, and an unexpected error no longer closes the window.
- Masks: a new mask comes into view right away, with Exposure and the other adjustments first and the numbers of its shape below them.
- Closing right after heavy edits no longer waits for every picture still being drawn; the last edit is saved first.

## 1.0.78

- Editor: Masks, Curve, Heal, Color and Grading now open in the panel on the right instead of covering the photo. The histogram stays in view, one tool is open at a time, and Esc goes back to the sliders.
- Editor: more room for the photo. The folder list steps aside in smaller windows, and the photo sits on a neutral gray.
- Tone curve: a grid and the photo's histogram behind the line, readable in light and dark.
- Presets: your own come first, then ready-made looks; the hundreds of camera styles are at the end.
- Mac: Undo covers masks, spots and the tone curve. Select All and Cmd+A select the photos. Pressing Return in the Remove dialog no longer removes photos. Messages no longer push the tools out of the toolbar.
- Windows: the Photo menu has title and keywords, virtual copies and stacks.
- Linux: Fix red or pet eye is back, showing clipping is much faster, and the window fits half a screen.
- Tablet page: turning the switch on and off quickly could make Lighthouse stop answering. Fixed. Phones show more sliders, and a swipe along the tabs no longer picks one.

## 1.0.77

- Watch a folder: photos saved there show up in the library by themselves, until Lighthouse is closed.

## 1.0.76

- The Photo menu on Linux and the Mac is grouped like the Windows one: Edit settings, Rotate and flip, Stacks, Merge, Files, View and Library.

## 1.0.75

- Photo menu: Move to another folder. The files move on disk and keep their edits; nothing is overwritten.

## 1.0.74

- Photo menu: Copy originals with edits, to move photos and their edits to another computer or project.

## 1.0.73

- Library: a Sharpest first sort order, to find the best shot of a burst.

## 1.0.72

- Masks: a Glow slider, to soften and bloom just part of a photo.
- Map: save a spot by name and give it to other photos from a list.

## 1.0.71

- Spot removal: Fix red or pet eye. Click a glowing pupil to darken it.
- Presets: an Amount slider appears after applying one, to make it weaker or up to twice as strong.

## 1.0.70

- Import: Choose photos shows what is on the card, so you can tick the ones to bring in.
- Crop: Auto level straightens a tilted horizon or upright in one click.
- Keywords and collections: right-click one in the sidebar to rename or delete it.

## 1.0.69

- Color mixer: Pick a color on the photo shows only that color's sliders.
- Range masks: Pick from the photo sets the range from a spot you click.
- Stacks: keep a burst or bracket under one thumbnail, by hand or all bursts at once.
- Information: one button fills in your usual creator and copyright.
- Export: save the settings under a name and pick them again next time.
- Spot removal: Make dust easy to see shows edges only, white on black.
- Masks: Erase with brush takes parts out of a gradient, radial or outlined mask.
- Edit in another app: a 16-bit TIFF copy of the photo as edited opens in the image editor you choose, and joins the library.

## 1.0.68

- Card import skips shots that are already in the library (same file name and capture time).
- Match exposure: make the selected photos as bright as the current one, from each shot's shutter, aperture and ISO.
- Crop: Level. Draw a line along the horizon or an upright edge and the photo is straightened to it.
- Export: remove only the location and keep the rest of the information.
- History: see every step of a photo's edit by name, go back to any of them, and keep versions by name (snapshots).
- Masks: temperature, tint, dehaze, sharpness and noise reduction inside a mask.
- Add locations from a GPS track (GPX): each photo is placed where you were when you took it.
- Saved filters: keep a filter by name and bring it back from the filter menu; new photos that match appear in it.

## 1.0.67

- Lens correction: fix a lens's distortion, dark corners and color fringes from the rotate menu or the right-click
  menu, for one photo or many.
- Filter the library by camera, lens or month taken, with counts.
- Sort the library by date taken, last edited or file type.
- Compare: before and after side by side with a line you drag (Y). "Before" now keeps your crop, rotation and
  lens correction, so the two line up.

## 1.0.66

- Fixed: the engine could crash while making thumbnails of photos that have masks.
- White balance presets: As shot, Daylight, Cloudy, Shade, Tungsten, Fluorescent and Flash (all platforms).
- Masks: luminance range and color range, on their own or limiting a gradient, radial, brush or selection (or
  keeping the range out of it). All platforms.
- Edit title, caption, creator, copyright and keywords of one photo or many (Ctrl+K). Exports now carry
  keywords.
- Export: file name patterns, color space, output sharpening, text watermark and a size limit (all platforms).
- Make virtual copies: another version of a photo with its own edits (right-click a photo, all platforms).
- New Calibration sliders (red, green and blue hue and saturation), Defringe, sharpening Masking and noise
  reduction detail size (all platforms and the web controls).

## 1.0.65

- iPad and web controls: sliders move on the tablet and the computer at the same time, and stepping to another photo
  on one steps the other. Before, the computer's sliders did not move and the page looked for changes every 4 seconds.
- iPad and web controls: layouts for phones, tablets held either way and computer screens.
- Export can leave out location, camera, dates and keywords.
- A full documentation site, with a guide for each feature and an honest comparison with Lightroom Classic.
- Big libraries no longer freeze the window on every refresh (all platforms); Windows no longer re-sorts the
  filmstrip on each arrow key.
- Editor tool bar: previous settings, sync, merge and reset are in a More menu (all platforms); on Linux the tools
  are named and fit one row on a laptop screen.

## 1.0.64

- Rename the files of imported photos (with their sidecars) from a pattern, and correct capture times.
- Windows: Undo now takes back masks, spots and the tone curve, not only sliders, and Masking has Cancel and Done.
- Windows: the whole library toolbar fits the window, the Photo menu is grouped into submenus, and sidebar counts are quiet numbers.
- Windows: the filmstrip can be dragged bigger or smaller and marks the photo on screen; the window remembers its size.
- Windows: Tab, F8, F11, F1 and Ctrl+Shift+A work as on Linux; arrows change the photo right after using a slider.
- Windows: copy a photo's file path, import a preset file, and an Import button in an empty library.
- Windows: the message bar closes by itself again, and counts and folders follow changes made from outside.

## 1.0.63

- Windows: in a narrower window the Masks, Curve, Heal, Color and Grading buttons move to a second row instead of
  going off the edge (broken in 1.0.62).
- Windows: keyboard shortcuts work again after clicking the photo.
- The update window joins wrapped lines of the release notes.

## 1.0.62

- Rotate left or right (Ctrl+[ and Ctrl+]) and flip photos; a crop turns with them.
- Crop: guides to choose from (O: thirds, golden ratio, diagonals, grid, none), X turns the crop between portrait and
  landscape, R also opens it, the size in pixels is shown, and the crop bar sits above the photo instead of on it.
- Previous (Ctrl+Alt+V) applies the last edited photo's settings; Sync (Ctrl+Shift+S) puts this photo's settings on the
  other selected photos.
- Reset buttons on the edit sections; click the histogram to show clipping; Home and End go to the first and last photo.
- Lights out (L), Export again with the last settings (Ctrl+Shift+E, on Mac Option+Command+E), and auto advance after
  rating (menu switch or Caps Lock).
- The update window shows the notes without formatting marks.

## 1.0.61

- The Angle slider no longer snaps to level when it is dragged close to it.

## 1.0.60

- Windows: opening a photo no longer closes the app (broken in 1.0.59).
- Cropping and straightening: turning a photo no longer leaves black corners (it is trimmed to the largest area of the
  same shape), the mouse wheel over Angle turns it in fine steps (no other slider takes the wheel), and lines appear over
  the photo to level the horizon against.
- A white balance eyedropper (W): click something grey or white and Temp and Tint are set for it.
- A Tint slider next to Temp on all platforms and the tablet page; Lightroom imports carry Tint over.
- A B&W button in the editor on all platforms; the HSL Luminance sliders are the black and white mix.

## 1.0.59

- Rating, labelling and tagging thousands of photos at once is faster.
- Linux: the histogram can be seen on the light theme for black and white photos.
- Collections: add photos to one of your own, or to the Quick Collection with B, and take them out again.
- Remove photos from the library, or move them and their sidecars to the trash (Delete key, or the Photo menu), on all platforms.
- Companion: a second tablet now gets pictures too; Reset and presets can no longer be undone by a save still on its way; edits made on the computer show on the tablet; previous/next keep their place after rating; wrong PINs lock out only the address that typed them.
- Linux: the editor's tools have their own row, so the sliders stay on screen on laptop displays.
- Windows: quick filters sit above the keyword list.
- Highlights and Whites are one slider now, and so are Shadows and Blacks. In
  masking, Saturation and Vibrance are one as well. Photos edited or imported
  with different values keep them until you move the slider.
- A middle click flags a photo reliably: anywhere on its tile, in the
  filmstrip and on the open photo, and now on macOS and Windows too.
- Thumbnails for the whole library are made in the background when a project
  opens, and made again after an edit, instead of only as you scroll to them.
- Precise selections: Select sky, subject and background now follow the edges
  in the picture down to the pixel (branches, fence posts, ridgelines) instead
  of drawing a rough outline around them. Night skies are found, and sky that
  runs off the frame is selected to the edge. The selection shows in red on the
  photo until you move a slider. Two more model files are downloaded once.

## 1.0.58

- **Filmstrip by date taken (all platforms).** The filmstrip, and stepping to the previous or next photo, run from the oldest picture to the newest. The grid keeps the order you chose; photos without a capture date come last.
- **Edited quick filter (all platforms).** "Edited" in the sidebar shows every photo that has edits. Photos that were only imported or viewed, or have been reset, are not in it.
- **Pictures you have seen stay ready (all platforms).** Going back to a photo you were just looking at, or back to a folder or view, shows its pictures at once instead of loading them again. The sharp render is still made again behind the kept one.
- **Gentler Auto (all platforms).** Auto no longer gives skies and other smooth scenes a heavy vignette look. It used to stretch them from black to white, which deepened the corners and pushed contrast far too hard. It now changes much less, leaves a bright sky bright, and tries its own result, holding back if highlights or shadows would clip or the corners would darken.

## 1.0.57

**Long brush strokes (all platforms).** Painting on and on in one stroke stopped taking new points after about 900 to 1,000 of them: on Linux a straight line followed the pointer, the mask was not applied, and painting stayed stuck until Undo. A long stroke now carries on for as long as you paint.

## 1.0.56

**Masks are fast now (all platforms).** Every preview of a photo with a mask rendered it from scratch: about 1 second on a 32 megapixel raw file, against 0.05 s for a slider. The engine now keeps its prepared pipeline for local adjustments too, so a brush drag updates in about 0.1 s. On Linux the red paint overlay also took up to 0.7 s to redraw after a few large strokes and now takes about 10 ms. While you paint or drag a mask, only small quick pictures are made; the full one and the save follow when you let go.

**Stray lines and wrong results in masks, fixed:**
- **Contrast, Saturation, Highlights, Shadows, Clarity and Texture inside a mask were saved and exported wrong** (every hidden setting of the tool was zero), for example as a flat gray band where Shadows was painted. Such photos are repaired the next time you edit them.
- The brush painted a narrower area than the red overlay and cursor showed on landscape photos.
- Dragging off the photo painted a line along its edge.
- On Linux a fast stroke could zigzag: points from the pointer's motion history were placed wrongly.

**Reset (all platforms).** A Reset button next to Undo and Redo puts every setting of the photo back to its default: sliders, crop, masks, spot removal, tone curve and presets. Undo brings it all back.

**QR code for the web sliders (all platforms).** A QR button in the library's and the editor's top bar switches the tablet companion on and shows a QR code and a link. Scanning it opens the sliders and signs in, with no address or PIN to type. The link contains the PIN, so treat it like the PIN.

## 1.0.55

**Masking no longer gets stuck (all platforms).** If a brush stroke lost its mouse release (the window manager took an Alt+drag, a touch or gesture was cancelled), the brush kept following the cursor with a line from the last point and no new stroke could start until the mask was cancelled. A stroke now ends when the button is no longer down, when the gesture is cancelled, and when a new press arrives. The same fix is in the Mac and Windows editors; on the Mac a cancelled slider drag also no longer leaves the slider "active" (which skipped the next undo step).

**Every slider audited (all platforms).** A new test drives all 81 develop sliders and the local-adjustment sliders through the real engine: neutral must change nothing, both ends must give a sound picture, the effect must grow and go the way its name says, and the value must read back exactly. It found and fixed:
- **Temp**: the first touch used to jump the picture (at the neutral 6500 K the picture shifted by several levels and 26% in saturation). 6500 K is now the picture as it was shot, on JPEGs and raw files. Lightroom's absolute Temperature in imported settings is applied as an absolute white balance.
- **Exposure on raw files**: the slider's 0 is now the picture as imported (raw files start with a +0.7 EV lift). Before, the first touch darkened the picture by 0.7 EV, and putting Exposure or Temp back at neutral switched the lift or the as-shot white balance off.
- **Vignette** drained color from the corners even with every slider at neutral; **Split toning** tinted toward grey at zero saturation (CPU and OpenCL); **Tone equalizer** bands rang into their neighbours (smoothing is now 0.6).
- A test compares the slider tables of the three clients and the tablet page, so a slider cannot differ on one platform.

**Mac and Windows**: import shows a percentage; the Windows brush overlay cuts erased strokes out of the red overlay.

## 1.0.54

**A tablet as a remote control (all platforms).** The engine can run a small web server, off until you switch it on (Photo menu, "iPad and tablet companion…" on Linux, macOS and Windows): it shows a PIN and the addresses to open. The page has the library grid, then a photo with all the develop sliders (Basic, Tone Equalizer, HSL, Color Grading, Detail, Effects, Geometry), previous and next, undo and redo, before and after, Auto, Reset, presets, stars, reject and color labels. Dragging a slider shows a small picture at once and the sharp one when you stop; the edit is saved in the project like one made on the computer. It is written for an iPad Air 1st generation (Safari 12, iOS 12.5): plain ES5 JavaScript, no frameworks, touch events. Only the allowed tools can be called (not export, import or file access), the PIN is needed to sign in, five wrong PINs lock sign-in for 30 s, and connections are cut off when they stall. It is plain HTTP on your own network: do not expose the port to the internet. I could not test on a real iPad here: the page was driven in Chromium with touch emulation, checked as ES5 by a parser and by a scan for newer features, and tried in portrait and landscape; if something is off on the iPad, tell me what you see. Engine tools: `remote_start`, `remote_stop`, `remote_status`.

**macOS and Windows catch up with Linux** (the audit is in `doc/PLATFORM_PARITY.md`):
- Merge settings window for HDR and panorama, "Merge settings…" on merged photos, make the merge again, keep or hide the sources.
- Photos not found: one window listing every folder, "Locate…" for each and "They are all in one folder…"; folders in the sidebar can be renamed (Lighthouse only) and, when missing, located.
- Write XMP files for the selected photos on request.
- Projects on a network share work from a copy on the local disk and are written back when the project is closed or the app quits; a change made on the share meanwhile is taken, and a change on both sides keeps the local version beside it.
- If the engine stops, it is started again on the same project with the same photo open (three times in ten minutes, then the error window with the crash details); the engine's exit status and last words go to `engine-crash.log` beside the library; each app keeps its own error log (`app-errors.log`).
- Undo of rating, flag and label changes in the grid, invert selection, a keyboard shortcuts window (and the P key in the Windows grid).
- AI Remove: click an object and it is healed away with heal spots you can adjust.
- Brush masks: each press is its own stroke with its own size; Option (Alt) erases; "Strengthen mask by overlapping"; edge feather for every mask kind.
- The camera's stored preview shows at once when a photo opens, and the next photos are made ready on the engine's disk (Windows).
- Windows: photo info on the photo (I), and "Import pictures…" for single files.

Not done: macOS and Windows do not show the percentage while a folder imports (a busy indicator only). The macOS and Windows changes were built and unit tested on the Intel Mac VM and the Windows PC; I did not drive each new window by hand.

## 1.0.53

Stability: the engine was crashed on purpose in many ways (new tools in `tools/chaos`), and what broke is fixed.
- **If the engine stops, Lighthouse starts it again.** The same project opens again with the same photo, and a note says what happened; a crash that keeps repeating (three in ten minutes) ends in the error window with its details instead of going round for ever. Ratings and edits made before are in the library.
- **A crash now says where it happened.** The engine writes the tool it was running and a stack trace to its log (`engine-crash.log` beside the library), and the window's Details show it, so a crash on one computer can be found from the log alone. The window's own errors and crashes are kept in `~/.local/state/lighthouse/gtk-errors.log`.
- **Damaged edits cannot take the engine down.** Edit parameters from a damaged library or file, or from another version, are checked against each module's own limits before the module sees them (not a number, out of range, an unknown choice): such a value is put back to a legal one. This fixed a crash in Color equalizer and hangs of hours in Rotate pixels and Color equalizer. Edits made in the program are untouched (the seven reference edits render pixel for pixel as before).
- **Out of memory is an error, not a crash.** A picture too big for the memory there is now fails with a message; a container or service memory limit is counted in how much work the engine does at once; an impossible output size from a module is refused.
- **No request is left waiting.** A request with text that cannot be sent (a file name that is not valid UTF-8) used to wait for ever; a missing photo with `thumbnail` and `quick` waited for ever; importing a folder that holds a named pipe, or a link to a device, waited for ever. All now answer with an error or skip the item.
- **The engine ends when its client is gone** (closed terminal, closed pipe) instead of staying with the library locked.
- Tested without a crash or a hang: 7,000 calls with bad arguments to every tool, 190 damaged files (cut off, bytes flipped, noise, headers claiming a gigantic size, broken sidecars, pipes, link loops, unreadable files), 5,000 renders of every module with damaged parameters, the engine killed 4 ways in the middle of work, a damaged or locked library (11 ways), a full disk, a memory limit, hostile bytes on the pipe, and ten threads at once. Memory use stays flat over 600 renders. Not run on Mac or Windows.

## 1.0.52

- **Brush masks: no more stray line into the corner while painting.** While a stroke is drawn, the window's record of the pointer's path within a frame can contain a reading that is wrong (zero, missing, not a number or far from the pointer). Brush points are kept inside the photo, so such a reading was clamped to a corner and drawn as a line from the stroke to it. Readings like that are now left out; the real positions are used as before. I could not make the fault happen on demand here, so this is the cause the code points to rather than one I watched; if a line still shows up, tell me what you were doing (pen, mouse, how fast, near an edge?).

## 1.0.51

- **Much faster imports from network shares.** Importing a folder asked the share about the whole folder once per photo (to look for sidecar files), and about several files that are not there (`.wav`, `.txt`, `.xmp`, `.XMP`), each a round trip, so a folder of n photos cost n times n. The folder is now listed once and every lookup is answered from the list. On a gigabit share: 1,000 photos import in 2.4 s instead of 47 s (as fast as a local disk); a folder of 3,000 photos that also holds 3,000 `.xmp` files (each of which has to be read) takes 53 s instead of more than 500 s. Sidecars and numbered versions (`name_01.jpg.xmp`) are read exactly as before.
- Renaming a folder in the sidebar is checked to change only the name Lighthouse shows: the folder on the disk, its name and its files are not touched.

## 1.0.50

Projects keep everything in the project (Linux client for the windows; the engine parts work for every client)
- **Edits are saved in the project, and no `.xmp` files are made.** Edits, ratings, labels and tags live in the project's library; the folder the photos are in is left exactly as it was (the originals were never written to). A new engine tool, `write_sidecars`, writes the `.xmp` file of chosen photos when you want one, and the Photo menu has "Write XMP files for selected photos". Existing `.xmp` files are still read when photos are imported.
- **Merges are one window, kept in the project.** HDR merges and panoramas ask for their settings in a window (HDR: line-up, detail, colour and exposure weights, quality; panorama: how eager to join, crop the edge, flat subject, quality) and what to do with the source photos: keep them in the filmstrip, or hide them (they stay in the project). The merged picture is kept inside the project (its `merged` folder, listed as "Merged photos"), never beside the photos, and moves with the project. A merged photo has a "Merge settings…" button in the editor and in the Photo menu that opens the same window again; making the merge again replaces the picture. New engine tools `get_merge` and `remerge`; `merge_images` takes `settings` and `hide_sources`; `list_images` takes `include_hidden`.
- **Photos not found.** When a project is opened where its photos are not (another computer, a moved folder) a window lists every folder that cannot be found, with "Locate…" for each and "They are all in one folder…" for the common case; the sidebar marks such folders with a warning, and the Photo menu has "Photos not found…" to open the window again. The edits are untouched while the photos are away.
- **Rename the folders in the sidebar.** Right-click a folder in the sidebar and choose Rename; the name is kept in the project (engine tool `rename_film_roll`), so it follows the project to other computers. A folder from a Windows project is now shown by its last folder name on Linux and macOS, not the whole path.
- Fixed: `relink_film_roll` answered with text that was not valid JSON for a Windows path.
- A merged picture that is made again gets fresh thumbnails (they were keyed only by the edit history).
- Not yet in the macOS and Windows clients: the merge window, the "photos not found" window and renaming folders (their engine parts are all there); they still merge with the default settings, and the result now goes into the project.

## 1.0.49

- **Linux: zoomed photos no longer stretch.** Portrait photos (stored sideways with an orientation flag), cropped photos, and raw photos whose sensor size differs a little from the final picture were sized from the sensor's width and height; they are now sized from the picture itself, and the picture is never stretched to fill its box. Landscape photos were affected too, only less visibly.
- **Linux: a sharper stand-in while a photo loads.** Opening a photo shows the preview the camera stored in the file (up to 1600 px, about a tenth of a second even for a big CR3) instead of the 256 px grid thumbnail, so you can look at it while the full render is made. The engine's `thumbnail` tool takes `quick: true` for it, so the other clients can do the same.
- **Linux: finished pictures are kept on the computer's disk between sessions.** A photo you have opened before shows its finished picture at once the next time, while the sharp render is made again behind it. The pictures are named for the file, its size and date, the edits and the version, so a changed photo or edit never shows an old picture; the folder (`~/.cache/lighthouse/previews`) is trimmed to a tenth of the free disk (256 MB to 4 GB).
- **Projects work on every platform, checked with real projects.** A project made on Linux, on macOS and on Windows was opened on each of the other two (photos at a different path, so the film roll was relinked with `relink_film_roll`) and every picture was rendered again. All nine combinations agree: no pixel differs by more than 2 of 255 (the average is 0 to 0.1, the raw file being the only one that is not exactly 0), and ratings, colour labels and edit history are identical. Nothing in a project depends on the computer it was made on except the folder the photos are in, which is what relinking changes. The check is in `tools/xplat/` so it can be run again. Not tested: Apple Silicon Macs (the engine is the same code, but no such computer was available).
- CR3 files: I could not reproduce the two-minute loads. Canon R, R5 and R7 files (16 to 59 MB, standard and compact) render a 1600 px picture in about 1.5 s on this computer, also from a network share mounted without caching. If a particular camera's files are still slow, send me one.

## 1.0.48

- **Linux: opening a project from a network share no longer freezes the window.** The catalog is prepared in the background with a window that says what it is doing ("Copying the catalog: 12 of 40 MB"), the project file is read in the background, the copy uses big reads (each one is a round trip on a share), and the list of recent projects no longer asks a share whether each project still exists (a share that is away could hold the welcome screen for half a minute). Thumbnails of photos on the share are still made by reading each original once; they are then kept on this computer's disk.

## 1.0.47

- **Linux: zooming out reliably returns to Fit.** Scrolling out from a zoomed photo could stop a little above the fit size (the scroll bars take room from the view, so the fit size moves while zoomed) and stay zoomed; the zoom now aims at the fit size as it is when it gets there.
- Progress notifications are sent only to clients that ask for them.
- The test suite passes: the map and slideshow tests make their own four photos, and the AI tests skip on an engine without AI or the model.

## 1.0.46

Masks (Linux client; the engine parts work for every client)
- **Alt erases.** Hold Alt while painting a brush stroke to take away from the mask instead of adding to it. The brush circles turn blue and dashed while Alt is held. Erasing works on the engine side too: any shape in a mask may carry `"op": "subtract"`.
- **One shade of red.** Strokes that overlap are shown as one flat red, not darker and darker.
- **Strengthen mask by overlapping** is a new checkbox, off by default. Off, overlapping strokes count as the strongest of them (as before); on, each pass makes the mask stronger. The engine takes `"strengthen": true` in the mask.
- **Feathering is visible.** The red indicator has a soft, fuzzy edge as wide as the feather (the space between the two brush circles).
- **Smooth strokes.** Strokes follow a smooth curve through all the pointer positions of a frame, not straight lines between a few of them.
- **Smaller brush.** The brush can be as small as 1 pixel (the engine accepts radii down to 0.02% of the picture width).
- **The brush keeps its size on screen when you zoom.** Its size is set in pixels, so zooming in lets you paint finer detail with the same brush.
- **Cancel** next to Done in Masking throws away everything done since Masking was opened.

AI
- **Select subject is much better with small objects.** When the first pass finds something small, the engine looks again at just that part of the picture at the photo's own resolution and outlines it from there. A 110 x 70 pixel object in a 4000 x 3000 photo is now outlined to within a pixel or two, not as a blob around it.
- **A progress bar for the model download.** The engine reports its progress (`notifications/lighthouse/progress`) and the app shows it in a dialog.

Network shares
- **Projects can be saved on a network share.** The catalog is a database, which does not work over SMB or NFS, so on a share Lighthouse works on a copy on this computer's disk and copies it back to the share when you close the project. Opening on another computer takes the share's version; if both sides changed, the share's is opened and yours is kept beside it, and you are told.
- **Import asks what to import:** a folder of pictures (with the folders inside it) or individual pictures, and shows its progress.
- **Importing from a share is faster.** Readers fetch the next files while the import works on the current one, and the path of each file is no longer resolved twice (each lookup is a round trip on a share).
- **Less memory, more speed over the network.** The pictures kept ready for the next photos are now files in a temporary cache on the local disk (a tenth of the free space, up to 4 GB, emptied when Lighthouse starts and quits), not memory, and the engine keeps thumbnails it pushes out of memory in its cache folder instead of making them again from the original.

Not in this release: the Mac and Windows apps do not have the new masking controls, the import choice or the progress bar yet (the engine behind them has everything).

## 1.0.45

- **Linux: an update button in the library header.** Click it to check for updates; when a newer release is known it turns orange and says "Update to X", and a click offers "Update and restart". The Help-style menu entry is still there.

## 1.0.44

- **Updates are checked at every step.** The app now offers the newest release *that has a package for your computer* (it used to look only at the single latest release, which could be one still missing its package), saves and closes the library before handing over, and the installer waits for the old app and its engine to exit, refuses a package whose app reports a different version than the installer, and puts the old copy back if the swap fails. What the installer prints is kept in `update.log` in the install folder.
- **An update that did not take is reported.** The next start says "Updated to X", or, if it is still the old version, shows what the installer said, instead of offering the same update again without a word.
- **Releases are verified.** The release build checks that the Linux packages carry the tag's version and that all packages reached the release (`tools/verify-release.sh`), and the macOS disk image is built, checked and uploaded by one script (`tools/release-mac-dmg.sh`). The steps are in `doc/RELEASING.md`.
- **Windows:** the updater chooses the release the same way.

## 1.0.43

- **Linux: flipping through photos is faster.** The editor now keeps the neighbouring photos rendered ahead of you, as many as the computer's free memory allows (a fifth of what is free, up to 3 GB and 40 photos; the old limit was 6), nearest first and a little further in the direction you are going. Memory runs out gracefully: the photos farthest from the one you are on are let go first. The kept pictures are the same lossless renders the editor would make itself, and any edit drops that photo's kept picture.
- **Linux: the loading indicator is out of the way.** It was a wheel in the middle of the photo; it is now a small "Loading full quality..." badge in the top corner, so you can see the picture while it loads and still know it is not the final quality.

## 1.0.42

- **Linux: Masking works like Lightroom Classic's.** The brush shows two circles around the pointer: the size, and an outer ring where the feathering ends. The mouse wheel makes the brush bigger or smaller, Shift+wheel changes the feather, and Ctrl+wheel zooms. A stroke keeps the size it was painted with, so resizing the brush changes the next stroke and not the ones already there.
- **Linux: the mask stays when you zoom.** The mask and its handles are drawn over the zoomed photo and follow it as it pans, and you can paint on the zoomed photo.
- **Linux: Masking takes the side panel.** The Masking button in the top bar replaces the edit sliders on the right with the masks until you press Done, so the sliders are out of the way while you paint.
- **Linux: Ctrl+Z covers masks.** Adding, moving, painting, removing and changing a mask or a spot is now an undo step (and redo); before, undo only knew about the sliders, so it undid something else.
- **Linux: a stopped engine is one full-window error.** The whole window is covered by a message with the reason (the exit status or signal and the engine's last words, also kept in `engine-crash.log` in the library's folder) and Restart and Close buttons. The small "engine not running" text in the corner no longer appears.
- **Linux: a steadier engine connection.** A reply the app cannot read no longer stops the reader thread and leaves requests waiting for ever.

## 1.0.41

- **Linux: the mouse wheel never edits a photo.** Scrolling a long develop panel changed every slider the pointer passed over, and so edited the photo without the user meaning to. A plain wheel turn over a slider now scrolls the panel; Ctrl+wheel nudges the slider.
- **Linux: library header and thumbnails.** The page title ("Photos") was squeezed to "Pho…" between the buttons and is gone; the picture in each thumbnail is centered above the stars bar instead of leaving a grey band over it.
- **macOS: the grey bar above each thumbnail.** In the library grid a photo that is wider than its cell sat at the bottom of the cell with all the empty space above it. It is now centered, and the stars and labels stay over the bottom edge.

## 1.0.40

- **macOS: readable pop-up messages.** The messages that appear at the bottom (and the Before label over the photo) were clear Liquid Glass, so a busy picture showed through the words. They now have a nearly solid background with an edge and a shadow.

## 1.0.39

- **HDR and panorama in the Mac and Windows apps:** **HDR** and **Pano** buttons in the editor's top bar (beside Auto and Presets), and *Merge selected to HDR* / *Stitch selected into a panorama* in the library (a Merge menu on the Mac, the Photo menu on Windows). Select the photos first: Ctrl+click each one (⌘-click on the Mac) or Shift+click a range, in the library grid or in the strip below the photo you are editing; the photo you have open counts as one of them. The Mac's editor strip now takes ⌘-click and ⇧-click to pick several photos; a plain click still opens one. The result is a new photo next to the first one, and it opens for editing. Same behavior as Linux.

## 1.0.38

- **HDR merge and panorama stitching on every platform's build:** 1.0.37's Mac and Windows packages did not include the merge helper (their OpenCV is version 5, which the build did not look for) and Windows could not link it. Fixed: all three packages now ship `lighthouse-merge` with its OpenCV libraries. The Linux editor has the HDR and Pano buttons; the Mac and Windows editors do not have buttons yet (the engine tool is there).

## 1.0.37

- **HDR merge and panorama stitching:** **HDR** and **Pano** buttons in the editor's top bar, next to Auto and the tool buttons, and *Merge selected to HDR* / *Stitch selected into a panorama* in the Photo menu. Select the photos in the filmstrip (Ctrl+click each one, or Shift+click a range; a plain click still opens a photo) and press the button. HDR fuses an exposure bracket (Mertens exposure fusion; handheld shifts are lined up first) into one picture with the detail of all of them, with no camera calibration needed. Pano stitches overlapping photos (about a third shared with the next one), blends the seams and crops the black edges. Each source is developed with its own edits first and is never changed; the result is a new photo beside the first one (`name-HDR.jpg`, `name-Pano.jpg`), opened for editing. If the photos cannot be joined it says why. New engine tool `merge_images` and a new program, `lighthouse-merge`, that ships beside the engine (built when OpenCV's photo and stitching modules are present; CI installs them). Linux has the buttons; Mac and Windows have the engine tool but no buttons yet.
- **Filmstrip selection:** in the editor's filmstrip Ctrl+click and Shift+click now select several photos; a plain click opens one.
- **Checked: the preview is the export.** The picture drawn while you drag a slider, the full-size picture it settles into, and the exported file are the same pixels (see doc/PREVIEW_ACCURACY.md). The editor's JPEG previews now keep full colour (quality 95), which removes a colour error of up to 10 on strongly saturated edits.

## 1.0.36

- **Edge feather:** every mask in Masking (gradient, radial, brush and subject) has an **Edge feather** slider that softens its edge so the change fades in. The engine takes `feather` (0-1) in a mask and reports it back in the history.
- **Brush strokes stay apart:** painting a spot, then another elsewhere, no longer draws a line of mask between them; each press starts a new stroke.
- **Scroll wheel zoom:** the wheel zooms the photo in the editor, about the pointer (Shift and the wheel, or dragging, pans). Linux.
- **AI Remove:** in Spot removal, **AI Remove** outlines the object you click with the subject selection model and heals it away, choosing for each heal circle the nearby patch whose surroundings match best. It is a patch-based heal, not a generative fill: it removes what the rest of the picture can rebuild (a person on a beach, a bird in the sky) and refuses an outline that covers more than an eighth of the photo. The spots stay editable. Linux (needs the subject selection model).
- **Auto leaves a good photo alone:** when the middle tones, the spread from black to white and the clipping are already good, Auto changes nothing and says so (`auto_settings` returns `good: true`). Linux, Mac and Windows.
- **Arrow keys always change the picture:** in the editor Left, Right, Up and Down go to the previous or next photo wherever the keyboard focus is, a slider included (they used to move the slider). Linux.
- **Faster to the next photo:** once a photo is on screen, the next and the previous are rendered in the background at full size, so moving to one shows it at once. Linux.

## 1.0.35

- **No wheel over the photo while you edit:** the loading wheel on the picture now shows only while the first picture of a photo loads, not on every slider move.
- **Crisper while dragging:** the picture drawn while a slider moves is now as sharp as this computer renders in about 90 ms (it was a fixed 640 pixels stretched to fit), so it stays much closer to the final look; the full-size picture still settles in afterwards. Linux.

## 1.0.34

- **Updates on Linux:** fixed the update check never finding anything in the AppImage and the installed copy. The bundled OpenSSL can be older than the one the system Python wants, so `import ssl` failed and the check gave up without a word. The check and the download now go through a child process (curl, or Python without the bundled library paths) when that happens. The check also repeats every four hours while the app is open, and a failure is logged. Copies older than 1.0.34 still have the broken check, so update those by hand once (download from the releases page).

## 1.0.33

- **Arrow keys in the editor:** Left and Right (and the rating, zoom and Esc keys) now work the moment a photo opens, and from the filmstrip, wherever the keyboard focus happens to be. Before, the first photo you opened ignored the arrows until you had clicked another one. Linux.
- **Filmstrip highlight:** the strip marks the photo that is open and scrolls it into view, however you opened it.

## 1.0.32

- **Filmstrip:** one click on a picture in the strip below the editor now opens it (it used to need a double-click, so clicking through the strip seemed not to work). Linux.
- **Before / After:** the Before button now reads "After" while the unedited photo is showing, so it says what a click will show next. Linux, Mac and Windows.
- **Faster thumbnails:** a first look at a folder makes thumbnails about seven times faster (300 thumbnails: 46 ms each before, 6 ms each now). The engine makes four at a time, shrinks them with an exact area average, writes the PNG at a fast compression level and decodes a camera JPEG at a reduced size when the thumbnail is small. Pictures are the same size and colour (mean difference about 2 in 255 from the new shrinking filter).
- **Faster start:** the engine starts in about 0.46 s instead of 0.73 s, because the white balance presets, noise profiles and lens database are read when first needed. A first open of a JPEG is about 15 ms faster (tone curve and color zones no longer rebuild their curves while switched off).
- **Linux grid:** fixed loading wheels that stayed up forever on a large library (900 or more photos), when the grid was rebuilt while thumbnails were still waiting. Thumbnails are also decoded off the main thread, so scrolling is smoother.
- Documentation brought up to date: the engine API (`segment` takes `target: sky`), the docs site, README, roadmap, client READMEs and handoff notes.

## 1.0.31

- **Select sky and Select background** on Linux, Mac and Windows, next to Select subject. Sky needs no click: Lighthouse finds the smooth blue or overcast area at the top of the photo and outlines it. Background asks for a click on the subject and applies the adjustment to everything else. Both use the same on-device model as Select subject, so nothing more is downloaded.
- Accessibility: on Linux the search box and the sidebar section headings now have names a screen reader reads (checked by walking the real accessibility tree, as Orca sees it: 0 unnamed controls in the library and in the editor). On the Mac a photo's thumbnail is read as "name, 3 stars, red label, flagged", the label dots are read as labels, and with Differentiate Without Color on, each dot shows its colour's initial.

## 1.0.30

- New app icon: a lighthouse on dark hills, with a soft beam, under a night sky. It replaces the old icon on Linux (menu, dock, installer), the Mac (app and dmg) and Windows (exe, window and installer).

## 1.0.29

- A spinner now shows for the slow things that used to leave you wondering: checking the library, relinking missing photos, restoring a backup, pasting or resetting edits on many photos, applying a preset, Auto, selecting a subject (and downloading its model), import with options, applying Lightroom edits, printing, and the manual check for updates. On Linux and Windows it is the busy indicator in the header or over the library; on the Mac it is the spinner in the toolbar, or over the picture in the viewer. When two jobs run at once it stays until both are done.

## 1.0.28

- New: put a camera card in and Lighthouse offers to import it (Linux, Mac and Windows). A disk with a DCIM folder of pictures shows "EOS_DIGITAL inserted: 214 photos" with an Import button, which opens Import with options with the card as the source and your last preset. Only photos not already in the destination are copied, so putting the same card in again offers only the new ones. Other external drives are ignored. Windows checks for a new drive every few seconds; Linux and Mac use the system's notice.

## 1.0.27

- Fixed: 1.0.26 went out without its AppImage, so an AppImage could not update itself. The AppImage is attached again. Nothing else changed from 1.0.26.

## 1.0.26

- Fixed (Mac): while the app prepared a screen-size picture of every photo in the background, it grew by about 13 MB per photo (1.7 GB after 1,500 photos on an Intel Mac). The pictures now stay in the engine's cache and are not sent to the app, which stays at about 170 MB and uses a fifth of the CPU.
- Fixed (Mac): if the engine had just stopped, the next write to it could close the whole app. It is ignored now, and the app says once that the engine stopped (as the Linux app does since 1.0.25). The Windows app says so too.
- Fixed: a file named .jpg, .png or .tif that is not a picture (a text file, an empty file, a failed download) was imported as a photo that never showed. The import now reports it as failed and leaves it out of the library.
- Fixed: asking the engine for a picture of size 0 or less gave a tiny blank image. Sizes are kept between 16 and 8192.

## 1.0.25

Found in a full audit of speed, stability and data safety (Linux and the Intel Mac; the Windows PC could not be reached):

- Fixed: the engine crashed every time an app closed it, which ran the crash handler on each quit. It now exits cleanly in a fraction of a second. This was in all three platforms.
- Faster: a 3,000-photo library opens in about 2 seconds of CPU instead of 20, and uses 300 MB instead of 450 MB. The Linux app now asks for thumbnails only for the photos on screen.
- Lighter: the engine's worker threads no longer spin while waiting. Making a thumbnail used about a third of the CPU on Linux and the Mac (223 ms down to 64 ms on the Mac) and took no longer. This is now set in the Linux, Mac and Windows apps.
- Linux: if the engine stops on its own, the app says so once and offers Restart, instead of a pile of "engine is not running" dialogs. Home and End jump to the first and last photo.
- Checked and unchanged: after kill -9 during heavy rating and editing, the library passed its integrity check, no acknowledged rating was lost and no original file was touched.

## 1.0.24

New in the Linux app:

- Ctrl+Z in the grid undoes the last rating, flag, reject or label change. Ctrl+I inverts the selection and Ctrl+Shift+A clears it.
- Tab hides the library sidebar, and in the viewer the edit panel (F8 too). I shows the photo's file, size, camera and exposure over the picture. F11 is full screen. F1 or Ctrl+? lists the shortcuts.
- The window reopens at the size you left it, and Export remembers its format, quality, size and folder. After an export, the notice offers Show folder. The right-click menu can copy a photo's file path.

Fixed:

- The numbers beside the sidebar's quick filters (Flagged, stars, labels) now follow ratings, flags and labels as you change them; they were stale until the next restart.
- The update dialog showed raw formatting and the install steps; it now lists what is new in plain text.
- The viewer bar showed a cut-off "Pho..." where the file name belongs.
- Sorting by file name puts IMG_2 before IMG_10.
- Two exports started together could leave "Exporting..." in the header for good.
- The import dialog now refuses a rename pattern with an unknown word (a typo such as {nmae} was written into the file names) or with neither {name} nor {seq} (photos of one day overwrote each other).
- A project file whose version is text no longer crashes the app, and the recent-projects list can no longer be left half written.
- Restoring a library backup kept a safety copy of the old library without the changes still in its journal; it now keeps all of them.
- A download for an update that broke off left a partial file of a couple of hundred MB behind.
- Lightroom settings written with single quotes or as elements in an XMP file were ignored.
- The internal "Lighthouse > Flagged" tag no longer appears as a keyword in the sidebar.
- The message shown when the library is already open was cut off to a few words.

## 1.0.23

- Linux: a real installer, `Lighthouse-X.Y.Z-linux-x86_64.run`. It opens a Lighthouse-styled setup window (or installs from the terminal), puts the app in your home folder with an applications-menu entry and an Uninstall action, and starts the native interface when your system has libadwaita 1.6 or newer. A copy made this way updates itself by running the newer installer. The AppImage stays as the portable option.
- Mac: the disk image has its own window, background and icon places.
- Mac and Windows: an edit still waiting for its short delay is saved when you quit the Mac app or close the Windows window.
- Release pages now carry step-by-step install instructions for each system.

## 1.0.22

- One download per platform: `Lighthouse-X.Y.Z-x86_64.AppImage` for Linux, `Lighthouse-X.Y.Z-win64-setup.exe` for Windows and `Lighthouse-X.Y.Z-macos.dmg` for macOS, which is one app for both Apple Silicon and Intel Macs. The .deb, the Windows zip and the separate Mac images are gone.
- Updating: the Mac app updates from that one image, and the Windows app runs the installer quietly over the existing install. **Copies older than 1.0.22 on macOS and Windows look for the old file names, so install 1.0.22 from the release page once by hand; updates work from there.**
- macOS: if an update cannot be installed the old app is kept (a failed swap could remove it before) and an alert says so.

## 1.0.21

- GNOME: the Home button (back to your projects) no longer freezes the window while the engine shuts down; the window closes at once and the engine finishes in the background (opening the same library again waits for it).
- GNOME: a big library loads into the grid in one step instead of one photo at a time, and the editor's filmstrip loads its thumbnails from the photo you are editing outward, left to right.

## 1.0.20

- GNOME: the middle button flags a photo every time, wherever on the photo cell the pointer is (it worked only now and then before), in the grid and in the editor.
- macOS: when Lighthouse cannot replace itself during an update (it runs from a read-only copy or a folder your account cannot change) it now says so and tells you what to do, and shows an alert if the swap fails; before it quietly reopened the old version.

## 1.0.19

- Masks act where they are drawn. On a cropped, straightened or rotated photo the outline of a mask (and a spot's target and source) did not match the area that was edited, because the engine keeps masks in the photo as it was read and the apps draw them on the picture shown. The engine now converts both ways, so every platform is fixed, for gradients, ellipses, brush strokes, subject outlines and spots.
- The Mac update dialog says the size is the full package and that only changed files are downloaded when possible.

## 1.0.18

- Holding an arrow key flips through the photos (one photo per press, a held key at about seven a second). It only moved one photo on macOS before.
- macOS: zooming (Option or Command and scroll, or a pinch) keeps the point under the pointer in place instead of jumping to the top-left corner. It also drags like a hand tool at 100% and above.
- The side panel is shorter: Masking, Tone Curve, Spot Removal, Color Mixer and Color Grading open from buttons in the top bar as panels over the photo, which stay open while you work on the photo (Esc closes them). On macOS, GNOME and Windows.

## 1.0.17

- A new Lighthouse icon on every platform: a cleaner lighthouse with a warm beam on a deep navy tile, drawn to stay readable down to 16 px.
- The README screenshots show more of the app: they are taken with a larger window (new `--window WxH` option, also usable for your own screenshots).

## 1.0.16

- GNOME: the in-app updater works. Releases never stamped their version into the client, so it always believed it was 1.0.1: the About text and the "newest version" check were wrong, and an update could be offered over and over. The release build now writes the real version, and the restart after an update starts the new AppImage with a clean environment instead of re-executing into the old, unmounted one.
- GNOME: middle-click (the wheel button) flags or unflags the photo under the pointer, in the grid and in the editor.
- GNOME: the right-click photo menu opens where you clicked, on the photo you clicked (a photo outside the selection becomes the selection), and no longer leaves a hidden popover behind each time.

## 1.0.15

- GNOME: the filmstrip under the photo is about half as tall (112 px instead of 211), so the photo gets the room. A bar above it can be dragged up or down to resize the strip from small thumbnails to large ones, and the size is remembered.

## 1.0.14

- Crop on the picture, as in Lightroom, on every system: press Crop (or C) and a frame appears over the whole photo with a rule-of-thirds grid. Drag a corner or an edge to resize it, drag inside to move it, drag outside to draw a new one. Pick a shape (Free, Original, 1:1, 4:5, 3:2, 16:9 and more) and the frame keeps it as you drag, turn it between landscape and portrait, straighten with the Angle slider, Reset, and Done (Enter) to apply. The crop sliders in the Geometry panel follow the frame.
- GNOME and Windows: sliders snap to their default when dragged near it, and a drag asks for one preview per frame instead of one per movement.
- macOS: Presets has its own toolbar icon, apart from Auto.
- Docs: Auto, the slider resets and hints, zoom with the scroll wheel and pinch, and the crop tool.

## 1.0.13

- Dragging a slider on macOS no longer stutters. The picture is drawn by a layer that is handed each new image directly, and each slider watches its own value, so a new picture or a moved slider redraws only itself. On the test Mac the interface waits about 40 % less for the main thread while a slider is dragged, and it shows about a third more pictures.
- Auto: a button (Cmd/Ctrl+U) that sets Exposure, Contrast, Highlights, Shadows, Whites and Blacks to values the engine recommends from how the picture's tones are spread. It judges the picture as imported, so pressing it again gives the same answer, and it is one undo step. On every system.
- Every slider has its own reset button, which shows once the slider has moved, and a tool-tip saying what it does. Double-click the name still resets it.
- macOS sliders show where the default is: a tick, a fill that runs from the default to the thumb, and a small magnet that lands the thumb on it.
- Temp is centered on its default (6500 K) on every system.
- Zoom: pinch on a trackpad, or hold Option or Command (Ctrl or Alt on Windows and GNOME) and scroll. A plain scroll now pans the zoomed photo instead of zooming it.
- Windows: the toolbar says Crop, so Auto fits.

## 1.0.12

- The filmstrip under the photo in the editor scrolls sideways on every system, in one row of small tiles. On GNOME it was the whole grid squeezed into a third of the window and scrolled up and down; the mouse wheel now moves it sideways there and on macOS, as it already did on Windows.
- Windows: the strip's tiles are smaller, so the photo gets about 45 px more height, and the strip lines up with the photo panel above it.

## 1.0.11

- macOS: the picture no longer gets fuzzier a second after a photo opens. The screen-size picture shown first is 2560 px wide on a large screen, and the sharp picture that replaced it was asked for at 1600 px, because the photo's size is not known yet when it is requested. It is now never smaller than the first picture.

## 1.0.10

- The picture in the viewer is now visually lossless once it has loaded. It was a quality 90 JPEG with half the color resolution, which softened edges and fine color detail and looked like a step down from the original. The sharp picture and the screen-size picture shown first are now quality 98 with every color sample (48.6 dB against the lossless picture, 43.6 dB before; above about 45 dB the eye cannot tell), and the sharp one is never smaller than the first. The picture while a slider moves stays a fast, lower-quality draft until you let go. The pictures kept on disk are about 3 times bigger; quality 100 was tried and decoded twice as slowly for no visible gain.
- Fixed thumbnails with red and blue swapped (blue sky orange, ice yellow) on pictures that had not been edited yet. They came from darktable's thumbnail cache, whose pixels are laid out in the other order, and were written to the library's thumbnail files as they were. Those files are made again.

## 1.0.9

- Dragging a slider no longer queues behind the save of the last move. The app saved each change by asking for a small render, which decodes the whole photo (1.7 s at 45 megapixels) and held up the next preview. The engine has a new `commit_edit` call that only saves (12 ms), and every client edit on macOS uses it. The saved history and the pictures are identical to the render path.
- macOS: pictures and thumbnails are turned into bitmaps off the main thread, so drawing a preview no longer decodes a JPEG on the thread that handles the mouse.

## 1.0.8

- Much faster sliders and photo switching, found by measuring the app instead of guessing:
  - The engine no longer recommits every module's settings for each preview. A slider move used to rebuild lookup tables for the tone curve, tone equalizer and others on every frame, a third of the time of a draft. A draft now takes 3 to 12 ms where it took 27 to 34 ms on the same computer; the pictures are identical.
  - macOS: the viewer kept its panels and sliders and only the photo behind them changes. Opening each photo used to rebuild about 40 sliders, which cost about half a second of the main thread whatever the engine did; switching to a photo already seen now takes about 0.1 s (it was 0.65 s).
  - macOS: a picture of every photo at screen size is made in the background while the library is showing, and for the neighbours of the open photo, so flipping through them is a file read. It waits until you have stopped moving a slider so it never gets in the way of one.
  - macOS: a slider sends its changes every 16 ms, two previews are kept in flight, and the draft size follows how fast the computer is (it was always 800 px, one at a time). On a slow Intel Mac a drag went from about 4 to 8 pictures a second to over 20.
  - When a slider is grabbed again while the sharp full-size picture is still being made, the big render is dropped instead of making the small drafts wait.
- Updates on macOS and Windows download only the files that changed, each checked before it is installed (the whole package when that is not possible). Windows packages no longer include debug symbols. macOS releases carry the app as a `.app.zip` beside the disk image for this; the Linux AppImage is still replaced whole.
- macOS: one filmstrip in the viewer instead of two.

## 1.0.7

- The kept preview pipeline is no longer thrown away by other work. A thumbnail, a history or metadata read, the save that follows a slider move, or an export used to cost the next slider move a full rebuild (about half a second on a 45-megapixel photo, much more on a raw file), which is the lurch at the start of a drag after a pause. They now leave it alone, and a save hands its edits to the kept pipeline so the next drag starts warm.

## 1.0.6

- Faster slider previews on every system: the engine keeps the picture's pipeline between previews instead of building it again for each one, so only the steps from the changed slider onwards run. On a 4K JPEG a draft preview went from about 240 ms to about 65 ms and a full-screen one from about 470 ms to about 190 ms; a raw file, which used to be decoded again each time, should gain much more. Sliders that add a layer (local adjustments, spot removal) and sizes above 3600 px still take the old way.
- macOS: a slider in motion now sends its changes every 33 ms (it was 60 ms), since each preview is quick enough to keep up.

## 1.0.5

- The loading wheel now sits in the middle of the library view on the Mac and Linux apps.
- The Mac and Linux editors have a visible Back to the library button, and both libraries have a Projects button to return to the project list.

## 1.0.4

- Background work no longer holds up the app: an export closes its dialog at once and runs in the background with its progress ("Exporting 3 of 20…") while you keep working, and the engine answers a preview, a list or an edit ahead of queued thumbnails and exports, so it waits for one photo at most, not the whole batch.
- Previews at 100% zoom are now truly full resolution (the engine used to cap them at 2048 px), and the whole-photo view uses as many pixels as the screen gives it.
- Windows: while editing, the photo strip below the picture is one row that scrolls sideways (the mouse wheel moves it too), not a grid that scrolls down. A Projects button in the library toolbar closes the project and goes back to the project list.
- A loading wheel ("Loading your photos") shows while the library is first being read, instead of "No photos yet" (Mac, Windows and Linux). On the Mac the library is read before the daily backup, not after it.
- Filmstrip and grid: an edited photo keeps its old thumbnail until the new one is ready instead of going blank; a thumbnail that fails to render is tried again, and a cell that is still blank asks again.
- macOS: the slider you are dragging no longer waits for the editor. Its thumb follows your hand directly, changes reach the editor about every 60 ms instead of on every movement, only the slider you are moving is redrawn, and the picture renders one preview at a time (always the newest) instead of queuing one per movement.

## 1.0.3

- Responsiveness: reading the library list (and sorting it) no longer happens on the window's own thread on Linux, Mac and Windows, so a large library or a render in progress cannot freeze the window. Picture previews and edits already ran off it.
- Faster thumbnails: a picture you have not edited gets its library thumbnail from darktable's own thumbnail cache instead of a full render. On a 4K JPEG that took about 300 ms and now takes about 80 ms; a raw file uses its embedded preview, which should help more. Edited pictures are unchanged.

## 1.0.2

- JPEG XL: `.jxl` files open in the library and the editor, and Export can write JPEG XL. (The Intel Mac download does not read JPEG XL yet.)
- Loading wheels: a thumbnail that has not arrived yet shows a spinning wheel on the Mac, Windows and Linux apps, and the library shows one while photos are being imported.
- macOS: moving a slider is smoother. While a slider moves the picture is redrawn at a smaller size, decoded off the main thread, and the sharp full-size picture and histogram follow once the slider stops.
- Lightroom catalog import: local adjustments now come across. A brush (with its strokes) or a radial filter that moves exposure, contrast, highlights, shadows, saturation, clarity or texture becomes a local adjustment with the same mask. The brush size and radial feather are mapped approximately; other mask kinds (linear gradients, AI masks, range masks) are named in the import summary.

## 1.0.1

- Lightroom import: a photo converted to black and white in Lightroom now arrives with its color taken out (before, the switch was ignored and it arrived in color). The black and white mixer is named in the import summary, not applied.

## 1.0.0

**Lighthouse 1.0** is a free photo library and non-destructive raw editor for Linux, Windows and macOS, with a native app on each system.

- Import, cull (ratings, reject, pick flag, color labels, survey), edit (81 sliders, tone curve, color, local adjustments, spot removal, subject selection), export, map, slideshow and print.
- Moving from Lightroom Classic: ratings, labels, flags, keywords, collections, simple smart collections, virtual copies, crops, curves, color grading and the basic sliders come across. New in this release: smart collections with simple rules (rating, color label, flag, keywords, file type, capture and modification date) become collections holding the photos that match when you import; they are a snapshot and do not update afterwards.
- Installers: `.deb` and AppImage (Linux), `.dmg` for Apple Silicon and Intel (macOS), setup program (Windows). None is signed.
- Documentation: https://douggreenak.github.io/Lighthouse/

Known limits, stated up front: Lightroom local adjustments, healing, black and white and AI masks do not import; there is no sky or background selection; the picture-area tools need a pointer and no screen reader pass has been done; raw previews are slower than JPEG ones. See [Known limits](https://douggreenak.github.io/Lighthouse/limits.html).

## 0.9.3

- **Linux installer**: a `.deb` package that installs Lighthouse (application menu entry, icon, `lighthouse` command, clean removal with `apt remove lighthouse`). It starts the new GTK 4 interface when the system has libadwaita 1.6 or newer and the classic editor otherwise. The AppImage remains for other distributions.

## 0.9.2

- **Pick flag**: press P to flag a photo, as in Lightroom. A flag mark shows on the thumbnail, the right-click menu has Flag as pick, and the sidebar has a Flagged filter. The flag is saved as the tag `Lighthouse|Flagged`, so it travels with the XMP sidecar.
- macOS: a freshly downloaded app no longer says an update is available when it is already the newest. The app had its version number typed in and still said 0.8.0; it now reads the version from the app itself.
- macOS: a new disk image background (it still said darktable). The Apple Silicon app now starts its engine: the engine could not find its main library inside the app and stopped at once ("Lighthouse could not start its engine"). The build now checks that the engine in the finished app answers.
- Lightroom import: color grading (shadows, midtones, highlights, global) comes across; the catalog importer also writes the keyword tree as a hierarchy, the caption, the copyright and the GPS position.
- A documentation site at https://douggreenak.github.io/Lighthouse/ (install, getting started, culling, editing, local adjustments, Select subject, moving from Lightroom, shortcuts, troubleshooting).
- Lightroom import: photos picked in Lightroom become flagged. Settings that were never touched (empty tables, defaults, off switches) are no longer listed as having no equivalent. Tested against real Lightroom Classic 15 catalogs.

## 0.9.1

- The editor window, its About box, `--version` text and links say Lighthouse; the documentation no longer explains darktable or the name beyond a credit line in the README.

## 0.9.0

- **Select subject**: click the subject and Lighthouse outlines it as a mask for a local adjustment. It runs on your own computer; the model (a few hundred MB) is downloaded once from GitHub, after you agree. Not in the Intel Mac build.
- **Map** of the photos that have a GPS position, and place photos by clicking the map (Apple Maps on macOS, OpenStreetMap elsewhere).
- **Slideshow** (full screen, shuffle, speed) and **print** (Linux, macOS, Windows).
- Named import presets: destination, rename pattern, second copy, develop preset and keywords.
- Move, turn and size the selected mask from the keyboard.
- A change made to the library by another program shows up in the open window.

## 0.8.0

- **Brush masks**: paint a stroke on the photo, with size, hardness and flow.
- **Spot removal**: click a blemish to heal or clone it, and drag the source circle.
- Much faster previews: JPEG previews, 1600 px in 165 ms instead of 750 ms.
- Linux: quick filters (rejected, labels, stars) with counts, and a thumbnail size slider.

## 0.7.1

- Windows: a real installer (per user, or all users with a permission prompt) beside the zip.

## 0.7.0

- A new Lighthouse icon replaces the old one everywhere.
- Lightroom tone curves (combined and per channel) come across on import; red, green and blue curves beside the combined one.
- Search, thumbnail size, drag-and-drop import, photo menu, before and after, clipping overlay and crop shapes on Linux and Windows.
- The macOS disk image holds the native Lighthouse app (Apple Silicon and Intel).

## 0.6.0

- Welcome screen with recent projects; a project is a file with its library beside it.
- Cull mode: show only undecided photos; decided ones leave and the editor moves on.
- Windows: a more modern look (rounded cards, page header, photo tiles).
- Drag the selected mask on the photo, in all three apps.

## 0.5.0

- **Local adjustments**: linear gradients and radial masks with sliders for exposure, contrast, highlights, shadows, saturation, clarity and texture; drag the mask on the photo.
- **Tone curve** panel in all three apps, and Lightroom crop edges map to the crop sliders.
- **Import with options**: copy, rename, a second copy, a preset and keywords.
- **Survey view** to compare a few photos side by side, zoomed and panned together.
- Auto sync: edits to one selected photo follow onto the rest; paste only one panel of copied settings.
- Lightroom: collections become tags, virtual copies become versions, presets (.xmp and .lrtemplate) apply.
- In-app updates from GitHub releases with a checksum.
- Library backups (daily) and restore; accessible names for photos, sliders and buttons.
- One view: the open photo sits above the library strip.

## 0.4.0

- HSL panel: hue, saturation and luminance for eight colors, in all three apps.
- Copy and paste settings between photos.
- Check the library for photos whose files went missing, and relink a folder that moved.
- Faster color conversion in the engine.

## 0.3.0

**Native apps for all three systems.** Linux (GTK 4 and libadwaita), macOS (SwiftUI) and Windows (WinUI 3), each on top of the same engine.

- Library grid with ratings, color labels, filters and sorting; rate, reject and label from the keyboard.
- Viewer with the Basic panel, a live histogram, undo and redo, zoom to 100% and panning, presets (apply, search, save).
- Export, and import of Lightroom develop settings and collections from XMP sidecars or a catalog.
- A Lighthouse icon and name throughout.
- Windows: a run-anywhere folder with the engine beside it.

## 0.2.0

First release under the Lighthouse name: a new icon and name, the editor with a Lightroom-style Basic panel, and the headless engine (`lighthouse-engine`) that the native apps are built on.

