#!/usr/bin/env bash
# Builds the universal macOS disk image for a release and attaches it. CI builds only the Apple Silicon half, so the
# Intel half is built on the Intel Mac VM (ssh host $MAC_HOST, default mac-vm; the repo is in ~/lighthouse-dev/Lighthouse
# and its build tree in build/) and merged with the CI's arm64 app by packaging/macosx/make_universal.sh.
#
# usage: tools/release-mac-dmg.sh [--low-data] vX.Y.Z RELEASE_RUN_ID
# --low-data is for a slow or metered connection: only the Intel build's programs are uploaded, GitHub merges them with
# its own arm64 build (.github/workflows/mac-universal.yml), and nothing is downloaded to check the result.
# Run it after the tag's "Release packages" run has finished. It checks the result (both architectures in the app and its
# helpers, the right version) before uploading, uploads with --clobber, and runs verify-release.sh at the end.
set -euo pipefail
low=; if [ "${1:-}" = --low-data ]; then low=1; shift; fi
tag=$1; run=$2; v=${tag#v}
host=${MAC_HOST:-mac-vm}
repo=${GITHUB_REPOSITORY:-douggreenak/Lighthouse}
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "${TMPDIR:=$HOME/.cache/lighthouse-release}"; export TMPDIR   # /tmp can be a small tmpfs
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
ssh_() { ssh "$host" "export PATH=/usr/local/bin:\$PATH; $*"; }

if [ -z "$low" ]; then
echo "== arm64 app from run $run"
id=$(gh api "repos/$repo/actions/runs/$run/artifacts" -q '.artifacts[]|select(.name=="artifact-macos-ARM64")|.id')
[ -n "$id" ] || { echo "that run has no artifact-macos-ARM64 (is it finished?)" >&2; exit 1; }
gh api "repos/$repo/actions/artifacts/$id/zip" > "$work/arm.zip"
scp -q "$work/arm.zip" "$host:lighthouse-dev/arm.zip"
fi

echo "== Intel build on $host (this takes a while)"
ssh_ "cd ~/lighthouse-dev/Lighthouse && git checkout -q -- . && git clean -fdq clients/macos && git checkout -q main && git pull -q && git fetch -q --tags && git checkout -q $tag"
ssh_ "cd ~/lighthouse-dev/Lighthouse/build && rm -f pkg.status && (PKG_CONFIG_PATH=\$HOME/lighthouse-dev/jxl/install/lib/pkgconfig LIGHTHOUSE_SKIP_VERSION_CHECK=1 LIGHTHOUSE_EXTRA_LIBS=\$HOME/lighthouse-dev/ocv/install/lib:\$HOME/lighthouse-dev/jxl/install/lib:\$HOME/lighthouse-dev/Lighthouse/src/external/onnxruntime/lib nohup bash -c 'cmake . >/dev/null && cmake --build . -- -j6 > build.log 2>&1 && cmake --install . --prefix ~/lighthouse-dev/install > inst.log 2>&1 && ../packaging/macosx/6_make_lighthouse_app_from_install.sh ~/lighthouse-dev/install ~/lighthouse-dev/out > pkg.log 2>&1; echo \$? > pkg.status' >/dev/null 2>&1 &)"
while [ -z "$(ssh_ 'cat ~/lighthouse-dev/Lighthouse/build/pkg.status 2>/dev/null')" ]; do sleep 20; done
[ "$(ssh_ 'cat ~/lighthouse-dev/Lighthouse/build/pkg.status')" = 0 ] || { echo "the Intel build failed; see build.log and pkg.log on $host" >&2; exit 1; }

if [ -n "$low" ]; then
  echo "== send only the Intel programs"
  ssh_ 'set -e; cd ~/lighthouse-dev; rm -rf slice intel-slice.tar.xz; mkdir -p slice/Lighthouse.app
    cd out/Lighthouse.app
    find . \( -type f -o -type l \) -not -path "*/_CodeSignature/*" > ../../slice/manifest.txt
    while IFS= read -r f; do
      if [ -L "$f" ] || lipo -archs "$f" >/dev/null 2>&1; then echo "$f"; fi
    done < ../../slice/manifest.txt > ../../slice.list
    tar -cf - -T ../../slice.list | tar -xf - -C ../../slice/Lighthouse.app
    cd ~/lighthouse-dev; tar -cJf intel-slice.tar.xz -C slice .'
  scp -q "$host:lighthouse-dev/intel-slice.tar.xz" "$work/"
  ls -l "$work/intel-slice.tar.xz"
  gh release upload "$tag" -R "$repo" --clobber "$work/intel-slice.tar.xz"
  ssh_ "cd ~/lighthouse-dev && rm -rf slice slice.list intel-slice.tar.xz out install"
  gh workflow run mac-universal.yml -R "$repo" -f tag="$tag" -f run_id="$run"
  sleep 20
  id=$(gh run list -R "$repo" -w mac-universal.yml -L 1 --json databaseId -q '.[0].databaseId')
  gh run watch "$id" -R "$repo" --exit-status >/dev/null || { echo "the merge run $id failed: gh run rerun $id --failed" >&2; exit 1; }
  gh release view "$tag" -R "$repo" --json assets -q '.assets[]|.name+" "+(.size|tostring)'
  exit 0
fi

echo "== universal image"
ssh_ "cd ~/lighthouse-dev && rm -rf armapp univ && mkdir armapp && ditto -x -k arm.zip armapp && (cd armapp && ditto -x -k Lighthouse-*-arm64.app.zip .)"
ssh_ "cd ~/lighthouse-dev && (nohup bash -c 'Lighthouse/packaging/macosx/make_universal.sh armapp/Lighthouse.app out/Lighthouse.app univ $v > univ.log 2>&1' >/dev/null 2>&1 &)"
while ! ssh_ "grep -q '2 images written' ~/lighthouse-dev/univ.log 2>/dev/null && test -f ~/lighthouse-dev/univ/Lighthouse-$v-macos.dmg"; do sleep 15; done
sleep 5
for f in Contents/MacOS/Lighthouse Contents/MacOS/lighthouse-engine Contents/MacOS/lighthouse-merge; do
  a=$(ssh_ "lipo -archs ~/lighthouse-dev/univ/Lighthouse.app/$f")
  case "$a" in *x86_64*arm64*|*arm64*x86_64*) echo "ok  $f: $a" ;; *) echo "$f is only $a" >&2; exit 1 ;; esac
done
pv=$(ssh_ "plutil -extract CFBundleShortVersionString raw ~/lighthouse-dev/univ/Lighthouse.app/Contents/Info.plist")
[ "$pv" = "$v" ] || { echo "the app says $pv, expected $v" >&2; exit 1; }

echo "== upload"
scp -q "$host:lighthouse-dev/univ/Lighthouse-$v-macos.dmg" "$work/"
gh release upload "$tag" -R "$repo" --clobber "$work/Lighthouse-$v-macos.dmg"
ssh_ "cd ~/lighthouse-dev && for p in \$(ps -eo pid,comm | awk '/Lighthouse|lighthouse-engine/ {print \$1}'); do kill \$p; done; rm -rf univ armapp arm.zip out install"
"$here/verify-release.sh" "$tag"
