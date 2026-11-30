# Lighthouse for GNOME

A native GTK 4 + libadwaita client for the Lighthouse engine. It follows the
system dark mode, accent color and window controls. Written in Python
(PyGObject); the engine is the C program `lighthouse-engine`.

Status: early. It shows the library (film rolls, a thumbnail grid with ratings
and color labels) and imports folders. There is no viewer or editing yet; see
the v0.4 milestone.

## Run from a build tree

    # needs: python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1
    LIGHTHOUSE_ENGINE=build/bin/lighthouse-engine \
        clients/linux/lighthouse-gtk [--configdir DIR] [--import-dir FOLDER]

`--configdir` holds the library. The default, `~/.config/lighthouse-native`, is
separate from the classic app's, so the two never fight over a library lock.

## Layout

- `lighthouse_gtk/engine.py`: the engine connection. `Engine.call(tool, **args)`
  returns a Future, so many requests can be outstanding.
- `lighthouse_gtk/app.py`: the window.
- `test_engine.py`: tests the connection against a real engine
  (`test_engine.py /path/to/lighthouse-engine image.jpg`).

## Known gaps

- The engine is not restarted if it crashes; requests fail with an error.
- Headless machines without a session bus can stall for about 25 s at start on
  desktop-portal timeouts; run under `dbus-run-session` there.
