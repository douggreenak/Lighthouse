# Lighthouse for Windows

A native WinUI 3 client for the Lighthouse engine: Mica backdrop, a
NavigationView sidebar of film rolls, a thumbnail grid, a viewer with 81
sliders in seven panels, local adjustments (Select subject, sky and background too), a histogram, undo, presets, 1:1 zoom, rating keys, filters, export and
Lightroom import. The look is Windows 11 Fluent; on Windows 10 the backdrop is plain.

**Status: run on one Windows 11 PC against the real engine (that PC has been offline since 1.0.24, so later changes are checked by CI only: it builds the client and runs its unit tests); see
[HANDOFF.md](HANDOFF.md) for what was seen and what was not.**

- `Lighthouse.Core`: plain C# (net8.0), no Windows APIs. `EngineClient` speaks
  JSON-RPC to the engine over stdio; `Develop.cs` and the generated
  `DevelopTable.g.cs` are the slider table, the same one the GTK client uses.
- `Lighthouse.Core.Tests`: xunit. Runs on any OS against a stand-in engine
  (`fake_engine.py`), so it needs python3 but no real engine.
- `Lighthouse.App`: the WinUI 3 app, unpackaged and self-contained.

The slider table is generated, not written: edit
`clients/linux/lighthouse_gtk/develop.py`, then `python3 tools/gen_develop_cs.py`.
CI fails if the generated file is stale.

    dotnet test Lighthouse.Core.Tests
    dotnet build Lighthouse.App -c Release -r win-x64 -p:Platform=x64

The app finds the engine through `LIGHTHOUSE_ENGINE`, then `lighthouse-engine.exe`
beside it or in an `engine` folder next to it. Options: `--configdir DIR`
(default `%APPDATA%\Lighthouse`), `--import-dir FOLDER`.

## Package

    pwsh clients/windows/package.ps1 -EngineDir C:\path\to\install -Out Lighthouse-windows.zip

publishes the app self-contained and puts an engine install tree (`bin`, `lib`, `share`) in an `engine`
folder beside it. Unzip anywhere and run `Lighthouse.exe`. The release installer (`Lighthouse-X.Y.Z-win64-setup.exe`) is built by the release workflow from this package. Signing is issue #30.

Screenshot options for checking the UI without a screen: `--screenshot FILE.png`, `--open-first`, `--zoom`,
`--set key=value`, `--section ID` (the panel to open, such as `hsl`), `--preset NAME`, `--undo`, `--cull KEYS`, `--filter-rating N`, `--filter-rejected`.
