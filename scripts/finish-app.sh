#!/usr/bin/env bash
# Run after `pnpm tauri build`: shrink and re-sign the .app.
#
#   scripts/finish-app.sh [path/to/TableStitcher.app]
#
# Tauri copies resources by following symlinks, so each symlink PyInstaller
# made in the engine folder (libtorch_cpu.dylib and others) ends up stored
# twice in the bundle, about 420 MB in all. This puts those symlinks back
# (all are relative and point inside the engine folder) and then re-signs the
# app ad hoc, because changing files breaks the bundle's signature.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP="${1:-${ROOT}/src-tauri/target/release/bundle/macos/TableStitcher.app}"
SRC="${ROOT}/src-tauri/resources/engine"
DST="${APP}/Contents/Resources/engine"

[ -d "${DST}" ] || { echo "No engine in ${APP}" >&2; exit 1; }

before="$(du -sh "${APP}" | cut -f1)"
LINKS=()
while IFS= read -r -d '' link; do LINKS+=("${link#"${SRC}"/}"); done < <(find "${SRC}" -type l -print0)

# Pass 1: recreate every symlink. Tauri copies file symlinks as files and
# leaves out directory symlinks (Python.framework/Versions/Current) entirely.
for rel in "${LINKS[@]}"; do
  target="$(readlink "${SRC}/${rel}")"
  case "${target}" in /*) echo "Absolute symlink ${rel} -> ${target}" >&2; exit 1 ;; esac
  rm -rf "${DST:?}/${rel}"
  mkdir -p "$(dirname "${DST}/${rel}")"
  ln -s "${target}" "${DST}/${rel}"
done
# Pass 2: every link must resolve inside the bundle (links can chain).
for rel in "${LINKS[@]}"; do
  [ -e "${DST}/${rel}" ] || { echo "Broken symlink ${rel}" >&2; exit 1; }
done
n="${#LINKS[@]}"

codesign --force --deep --sign - "${APP}"
codesign --verify --deep --strict "${APP}"
echo "Restored ${n} symlinks; ${before} -> $(du -sh "${APP}" | cut -f1); signature OK"
