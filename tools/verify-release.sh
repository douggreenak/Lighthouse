#!/usr/bin/env bash
# Checks a published release the way a user's updater will see it: every package is there and not empty, and the Linux
# packages carry the release's own version. Run it after every release (the CI release job runs it with --ci, before the
# macOS disk image is added by hand; without --ci that image is required too).
#
# usage: tools/verify-release.sh vX.Y.Z [--ci]
set -euo pipefail
tag=$1; ci=${2:-}
v=${tag#v}
here=$(cd "$(dirname "$0")" && pwd)
repo=${GITHUB_REPOSITORY:-douggreenak/Lighthouse}
want=("Lighthouse-$v-linux-x86_64.run" "Lighthouse-$v-x86_64.AppImage" "Lighthouse-$v-win64-setup.exe")
[ "$ci" = "--ci" ] || want+=("Lighthouse-$v-macos.dmg")
json=$(gh release view "$tag" -R "$repo" --json assets,isDraft,isPrerelease)
bad=0
for n in "${want[@]}"; do
  size=$(echo "$json" | python3 -c 'import json,sys; n=sys.argv[1]; a=[x for x in json.load(sys.stdin)["assets"] if x["name"]==n]; print(a[0]["size"] if a else 0)' "$n")
  if [ "$size" -gt 1000000 ]; then echo "ok       $n ($((size / 1048576)) MB)"; else echo "MISSING  $n" >&2; bad=1; fi
done
[ "$bad" = 0 ] || exit 1
mkdir -p "${TMPDIR:=$HOME/.cache/lighthouse-release}"; export TMPDIR
dir=$(mktemp -d); trap 'rm -rf "$dir"' EXIT
gh release download "$tag" -R "$repo" -D "$dir" -p '*.run' -p '*.AppImage'
chmod +x "$dir"/*.AppImage 2>/dev/null || true
"$here/check-package-version.sh" "$v" "$dir"/*.run "$dir"/*.AppImage
echo "release $tag is complete"
