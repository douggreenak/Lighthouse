# The library

The library is the grid of every photo in the project.

![The library: folders and quick filters on the left, the photos on the right.](shot:library_grid)

## The sidebar

- **All Photos** and one entry for each imported folder. A folder inside another is indented under it. Right-click a folder to rename it: the name shown in Lighthouse, or, with *Rename the folder on the disk too* ticked, the real folder. **Delete from disk** moves its photos to the trash; other files in it, and folders inside it, stay.
- **Collections and keywords:** choose one to see its photos.
- **Quick filters:** Edited, Flagged, Rejected, each color label and each star rating, with counts.

{mac: The sidebar button at the top left hides the sidebar. // else: `Tab` hides the sidebar.}

## Finding and ordering

- Type part of a file name in the search box.
- {mac: The **bar above the photos** narrows by minimum stars, color label or rejected; **Cull** shows only undecided photos. // else: **Filter** narrows by minimum stars, color label, rejected, or undecided photos.}
- {mac: **Sort**, at the right end of that bar, orders the photos. // else: **Sort by**, in the same menu, orders the photos.}
- The size slider changes the thumbnails.

![{linux: The filter menu, at the right end of the toolbar. // mac: The filter bar, with Camera and date open. // windows: The filter menu, opened from the toolbar.}](shot:library_filter)

## Selecting

Click a photo, `Ctrl+click` to add one, `Shift+click` for a range. `Ctrl+A` selects all, `Ctrl+Shift+A` selects none and `Ctrl+I` inverts the selection.

## Right-click a photo

Open, rate and label, rotate, rename, change capture time, copy and paste settings, reset edits, export, show in folder, copy the file path, add to a collection, remove.

![The Photo menu{mac: , in the menu bar, // else: } has the same actions for the selected photos.](shot:photo_menu)

## People

**Photo > View > People…** (on Mac and Windows, **People…** in the Photo menu) finds the faces in your photos and
groups them by who they look like. The first use downloads two small models; everything happens on your computer.

Type a name under a group and press Enter. The name is added to those photos as the keyword *people|name*, so the
person appears in the sidebar's keywords, and **Show** lists their photos. Clear the name to take it away. Two groups
given the same name become one person. Groups can be wrong for children, strong profiles and sunglasses; name only
the ones that are right.

## Videos

Videos are kept beside your photos and played by your computer's own video player; Lighthouse does not edit them.
**Import with copy** brings a card's videos over with its photos when you take everything on it (not when you pick
photos one by one). **Photo > View > Videos…** (on Mac and Windows, **Videos…** in the Photo menu) lists the videos
in your photo folders, newest first, with a **Play** button.

## Print layouts and web galleries

Both use the selected photos, or everything in view when none is selected. **Print layouts…** in the Photo menu puts
photos on pages: one, two, four or nine a page, a contact sheet, or a picture package with each photo repeated. It
saves a PDF and opens it, so you can look before you print. **Web gallery…** writes a web page with your photos into an
empty folder; upload the folder to any web host. The gallery's pictures carry no camera or location data.

## Without a mouse

While the crop, spot or mask tool is open, **Alt** and the arrow keys (**Option** on a Mac) move the crop frame, the
selected spot or the selected mask, and with **Shift** they change its size. Add **Ctrl** (**Command**) for fine steps.
**Alt+Enter** places a new spot in the middle of the photo, ready to be moved.

## Screen space and a second screen

Right-click the header of a section in the edit panel to show **one section at a time**, or to **hide** a section you
never use; the same menu brings hidden ones back. **Second screen** in the Photo menu opens a window with only the
photo, which follows what you select and how you edit it. Put it on another display and press F11 (on a Mac, the green
button) to fill it.

## Collections

- *Add to collection* (Photo menu or right-click) puts the selected photos in a collection you name.
- `B` adds them to the **Quick Collection**, a scratch set for later.
- While a collection is shown, *Remove from this collection* takes photos out. The photos themselves are not touched.

## Rename files and change capture times

Both are in the Photo menu.

- **Rename files** renames the real files, with their `.xmp` sidecars, from a pattern: `{name}`, `{ext}`, `{seq}`, `{date}`, `{year}`, `{month}`, `{day}`.
- **Change capture time** corrects the time a photo was taken, for example after a camera with a wrong clock.

## Remove photos

Press {mac: `Delete` (`Cmd+Delete` from the menu) // else: `Delete`} or choose *Remove or move to {windows: the Recycle Bin // else: trash}*. You choose whether to take the photos out of the library only, or also move the files and their sidecars to the {windows: Recycle Bin // else: trash}.

## Rotate and flip

`Ctrl+[` and `Ctrl+]` turn the selected photos left and right. The menu also flips them. Original files are not rewritten.

## Working away from your drive or share

Select photos and choose **Keep on this computer** (Photo menu, under Files). Lighthouse copies the whole files here,
so you can still view, edit and export them when the drive is unplugged or the share is gone, with exactly the same
result. Your edits are written back to the photos' side files when the originals return. **Remove the kept copy** frees
the space; your originals are never touched. A copy takes as much room as the photo, and it does not notice if another
program changes the original later.

## Missing photos and XMP

- *Photos not found* asks where each missing folder went, or one folder that holds them all. Folders that moved together
  are found together. See [Network shares and drives](projects.html).
- *Write XMP files* saves ratings, labels, keywords and edits beside the selected photos.

See also [Culling photos](culling.html) and [Backups and projects](projects.html).

## Virtual copies

Right-click a photo and choose **Make virtual copy** (`Ctrl+'`) to get another version of it. The copy starts
with the same edits and is edited on its own; the file on disk is not duplicated. Copies show a number in the corner.

## Title, caption and keywords

Select one or more photos, then right-click and choose **Title, caption and keywords** (`Ctrl+K`). Edit the
title, caption, creator, copyright and keywords, then **Save**. With several photos selected, a field you leave alone
stays as each photo has it. Separate keywords with commas; use `|` for a hierarchy, such as `Places|Alaska`. Exports
carry all of it, unless you choose to remove information.

![Title, caption and keywords.](shot:info)

**Fill in my creator and copyright** puts in the two you saved last, so you type your name once.

## Sorting

{mac: The **Sort** menu // else: **Sort by** in the filter menu} orders the grid by import order, date taken (oldest first), last edited (latest
first), file name, file type or rating. The filmstrip in the editor always runs by date taken.

## Camera, lens and date

{mac: **Camera and date**, above the photos, // else: The filter menu also} narrows the grid to one camera, lens or month, showing how many photos each has.

## Saved filters

Set up a filter, choose {mac: **Saved filters**, **Save This Filter** // else: **Save this filter**} and give it a name. Choosing it again from {mac: **Saved filters** // else: the filter menu} shows every photo
that matches now, including ones imported since: what Lightroom Classic calls a smart collection.

## Locations from a GPS track

If a phone or GPS recorded a track while you were shooting, select the photos, choose **Add locations from a GPS
track** and pick the GPX file. Each photo is placed where the track was when it was taken; photos taken outside the
track are left alone. The camera clock is taken to be set to this computer's time zone.

## Stacks

Select the shots of a burst or bracket, right-click and choose **Stacks, Stack the selected photos**. They become one
thumbnail with a count on it; click the count to open or close the stack. **Stack bursts** does this for every group of
shots taken within 2 seconds of each other. **Unstack** puts them back. A search or filter always shows every match,
inside a stack or not. Stacks live in the library; they are not written to sidecar files.

## Tidying keywords

Right-click a keyword or collection in the sidebar to **Rename** or **Delete** it. Renaming to a name already in use
joins the two. Anything filed under it (written as `Places|Alaska`) moves or goes with it. Photos are never deleted.

## Moving photos

Select photos and choose **Move to another folder** from the **Photo** menu, under *Files*. The files move on disk and their edits,
ratings and virtual copies stay with them. A file is never overwritten: if the folder already has one of the same name,
that photo stays where it is and Lighthouse says so.

## Watching a folder

Choose **Watch a folder for new photos** from {mac: the *File* menu // windows: *Import* // linux: the import menu} and pick a folder, such as the one
another program or a wireless card saves into. Photos that arrive there are added to the library where they are, a few
seconds after they have finished being written. Watching stops when you choose the item again or close Lighthouse.
