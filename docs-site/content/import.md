# Importing photos

## Add a folder

Choose *Import*{windows: , then *Import a folder*, // else: } and pick a folder, or drag folders or files onto the window. Subfolders are included. You can also import individual pictures. The photos stay where they are.

## Import with options

{linux: The arrow beside *Import* has more choices. Choose *Import with copy, rename and preset*. // mac: The arrow beside *Import*, and the *File* menu, have more choices. Choose *Import with Copy, Rename and Preset*. // windows: The *Import* menu has more choices. Choose *Import with copy, rename and preset*.}

![{mac: The File menu. // else: The import menu.}](shot:import_menu)

| Option | What it does |
|---|---|
| Copy from | The folder or card to read. |
| Copy to | Where the photos are copied before they are added. |
| Second copy | A backup copy on another drive, made at the same time. |
| Move instead of copy | Removes each original (and its .xmp) once its copy is checked byte for byte. Anything skipped, or already at the destination, stays. It is off every time. |
| Rename as | A pattern using `{name}`, `{ext}`, `{seq}`, `{date}`, `{year}`, `{month}`, `{day}`. |
| Keywords | Added to every imported photo, separated by commas. |
| Develop preset | Applied to every imported photo. |

![Import with options.](shot:import_options)

The save button keeps the combination as a **named import preset**.

## Camera cards

Put a card with a `DCIM` folder in the computer. Lighthouse shows how many photos it holds and offers to import them with your last preset. Photos already in the destination are skipped.

## Network drives

A project or folder on a network share works. It opens in the background{linux: , and Lighthouse shows the progress // else: }.

## From Lightroom

See [Moving from Lightroom](lightroom.html) for catalogs, sidecars and presets.

## Shots you already have

When importing from a card, a file with the same name and capture time as a photo already in the library is not
copied again. The message after the import says how many were skipped.

## Choosing which photos

In **Import with options**, after choosing where to copy from, {mac: **Choose Photos** // linux: **Choose photos** // windows: **Choose** beside *Photos*} shows what is there. Photos already in
your library are dimmed and unticked. Untick any you do not want, then import.

![Choosing photos: the ticked ones are imported.](shot:import_choose)
