# Releasing Lighthouse

1. Put the release's notes under `## X.Y.Z` in `CHANGELOG.md` (the release page and the in-app "update available" dialog
   show them) and commit and push to `main`.
2. Tag and push: `git tag vX.Y.Z && git push origin vX.Y.Z`. The "Release packages" workflow builds the Linux
   AppImage and installer, the Windows installer and the Apple Silicon app, stamps the tag's version into each, and
   refuses to continue if a Linux package carries another version (`tools/check-package-version.sh`). Its last step
   (`tools/verify-release.sh --ci`) fails the run if a package is missing from the release.
3. When the run has finished, add the universal macOS disk image: `tools/release-mac-dmg.sh vX.Y.Z RUN_ID`
   (RUN_ID from `gh run list`). It builds the Intel half on the Mac VM, merges it with the run's arm64 app, checks both
   architectures and the version, and uploads the image.
4. Run `tools/verify-release.sh vX.Y.Z`. It must end with "release vX.Y.Z is complete" (all four packages present and the
   Linux ones reporting the release's version).

On a slow or metered connection use `tools/release-mac-dmg.sh --low-data`: only the Intel programs are uploaded and
GitHub merges them with its arm64 build.

A push to `main` also starts "Release packages". It builds the packages, on an older Linux and compiler than CI's, so
let it finish before tagging when C code or packaging changed. A macOS job cancelled
with no steps means GitHub had no runner: `gh run rerun RUN_ID --failed`.

## How the in-app update works, and what protects it

- The app asks GitHub for the recent releases and offers the newest one **that has a package for this computer**. A
  release that is still missing its package (the macOS image comes last), a draft or a pre-release is passed over.
- The download is checked against GitHub's checksum.
- An installed copy runs the downloaded installer after saving and closing the library; the installer waits for the old
  app and its engine to exit, unpacks the new copy beside the old one, refuses it if the app inside reports another
  version than the installer, swaps it in (putting the old copy back if that fails) and starts it. Everything the
  installer prints goes to `update.log` in the install folder.
- Before handing over, the app records the version it is updating to (`~/.config/lighthouse/update-pending.json`).
  On the next start the app compares: it says "Updated to X", or, if it is still the old version, shows a dialog with the
  installer's last lines instead of silently offering the same update again.
