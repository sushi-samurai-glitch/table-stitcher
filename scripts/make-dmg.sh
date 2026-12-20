#!/usr/bin/env bash
# Package the finished .app into a .dmg for release (Phase 6).
#
#   scripts/make-dmg.sh [path/to/TableStitcher.app]
#
# Run after `pnpm build:app`, which builds the .app and runs finish-app.sh.
# Tauri's own dmg bundler is not used: it would package the app before
# finish-app.sh restores the engine's symlinks and re-signs it. hdiutil keeps
# the symlinks, so the .dmg stays about as small as the .app.
#
# The .dmg holds the app, a link to /Applications and RELEASE_README.txt with
# the first-launch steps for an ad-hoc-signed app.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="${1:-${ROOT}/src-tauri/target/release/bundle/macos/TableStitcher.app}"
VERSION="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "${ROOT}/src-tauri/tauri.conf.json")"
ARCH="$(uname -m)"   # arm64 on Apple Silicon
[ "${ARCH}" = "arm64" ] && ARCH="aarch64"
OUT_DIR="${ROOT}/src-tauri/target/release/bundle/dmg"
DMG="${OUT_DIR}/TableStitcher_${VERSION}_${ARCH}.dmg"

[ -d "${APP}" ] || { echo "No app at ${APP}. Run pnpm build:app first." >&2; exit 1; }
codesign --verify --deep --strict "${APP}"

STAGE="$(mktemp -d)"
trap 'rm -rf "${STAGE}"' EXIT
ditto "${APP}" "${STAGE}/TableStitcher.app"   # ditto keeps symlinks and signatures
ln -s /Applications "${STAGE}/Applications"
cp "${ROOT}/RELEASE_README.txt" "${STAGE}/Read Me First.txt"

mkdir -p "${OUT_DIR}"
rm -f "${DMG}"
# ULMO = LZMA compression (macOS 10.15+): the smallest download for PyTorch.
# hdiutil on GitHub's macOS runners sometimes fails with "Resource busy"; retry, and keep its errors visible.
for attempt in 1 2 3 4 5; do
  if hdiutil create -volname "TableStitcher" -srcfolder "${STAGE}" -ov -format ULMO "${DMG}"; then break; fi
  [ "${attempt}" -eq 5 ] && { echo "hdiutil create failed ${attempt} times" >&2; exit 1; }
  echo "hdiutil create failed (attempt ${attempt}), retrying in 15 s" >&2
  rm -f "${DMG}"; sleep 15
done
hdiutil verify -quiet "${DMG}"

(cd "${OUT_DIR}" && shasum -a 256 "$(basename "${DMG}")") | tee "${DMG}.sha256"
echo "DMG: ${DMG} ($(du -h "${DMG}" | cut -f1))"
