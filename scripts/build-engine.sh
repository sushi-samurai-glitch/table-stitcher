#!/usr/bin/env bash
# Build the Python extraction engine into the app's resources (Phase 4).
#
#   scripts/build-engine.sh
#
# Produces:
#   src-tauri/resources/engine/   PyInstaller folder; the program is engine/engine
#   src-tauri/resources/models/   Docling models, copied from the local Hugging Face cache
#
# Needs network only for the pip install below, never at runtime. Run it on
# the Mac you build the app on (PyInstaller can't cross-compile).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON="${PYTHON:-python3.13}"
VENV="${ROOT}/.venv-engine"
BUILD="${ROOT}/build/engine"
RES="${ROOT}/src-tauri/resources"
HF_HUB="${HF_HOME:-$HOME/.cache/huggingface}/hub"

# 1. Build venv with the engine's pinned requirements plus PyInstaller.
if [ ! -x "${VENV}/bin/python" ]; then
  "${PYTHON}" -m venv "${VENV}"
fi
"${VENV}/bin/pip" install --quiet --upgrade pip
"${VENV}/bin/pip" install --quiet -r "${ROOT}/engine/requirements.txt" "pyinstaller==6.*"

# 2. Copy the Docling models into the artifacts layout the engine reads
#    through TABLE_STITCHER_MODELS (see engine/README.md).
copy_model() {
  local repo="$1"                          # e.g. docling-project/docling-models
  local cache="${HF_HUB}/models--${repo//\//--}"
  local ref
  ref="$(cat "${cache}/refs/main" 2>/dev/null || true)"
  if [ -z "${ref}" ]; then
    # Docling pins some models to a tag (docling-models is fetched at refs/v2.3.0),
    # so fall back to the single ref the cache holds.
    local refs=("${cache}"/refs/*)
    if [ "${#refs[@]}" -eq 1 ] && [ -f "${refs[0]}" ]; then
      ref="$(cat "${refs[0]}")"
    fi
  fi
  if [ -z "${ref}" ] || [ ! -d "${cache}/snapshots/${ref}" ]; then
    echo "Model ${repo} is not in ${HF_HUB}. Run the engine once with network to fetch it." >&2
    exit 1
  fi
  local dest="${RES}/models/${repo//\//--}"
  rm -rf "${dest}"
  mkdir -p "${dest}"
  cp -RL "${cache}/snapshots/${ref}/." "${dest}/"   # -L: the cache stores files as symlinks
  chmod -R u+w "${dest}"   # cache blobs are read-only; the Tauri bundler must be able to strip xattrs
}
rm -rf "${RES}/models"
copy_model docling-project/docling-models
copy_model docling-project/docling-layout-heron
# The engine runs TableFormer in accurate mode only (engine/structure.py), and
# Docling reads only the folder for the chosen mode: drop the unused fast one.
rm -rf "${RES}/models/docling-project--docling-models/model_artifacts/tableformer/fast"

# 3. Freeze the engine. --onedir starts much faster than --onefile with PyTorch.
#    torchvision's ops (needed by the layout model's image processor) are
#    _C_stable.so / image_stable.so, which PyInstaller's torchvision hook misses.
TV_LIBS="$("${VENV}/bin/python" -c 'import os, torchvision; print(os.path.dirname(torchvision.__file__))')"
rm -rf "${BUILD}" "${RES}/engine"
mkdir -p "${BUILD}"
(
  cd "${ROOT}"
  "${VENV}/bin/pyinstaller" --noconfirm --clean --log-level WARN \
    --onedir --name engine \
    --distpath "${BUILD}/dist" --workpath "${BUILD}/work" --specpath "${BUILD}" \
    --paths "${ROOT}" \
    --collect-all engine \
    --collect-all docling \
    --collect-all docling_core \
    --collect-all docling_ibm_models \
    --collect-all pypdfium2 \
    --collect-all pypdfium2_raw \
    --collect-all ocrmac \
    --collect-data transformers \
    --collect-data latex2mathml \
    --collect-data rapidocr \
    --collect-data doclang \
    --collect-data markdown_it \
    --collect-data kernels \
    --add-binary "${TV_LIBS}/_C_stable.so:torchvision" \
    --add-binary "${TV_LIBS}/image_stable.so:torchvision" \
    --recursive-copy-metadata docling \
    "${ROOT}/scripts/engine_entry.py"
)
mkdir -p "${RES}"
cp -R "${BUILD}/dist/engine" "${RES}/engine"

echo "Engine: ${RES}/engine/engine"
echo "Models: ${RES}/models"
du -sh "${RES}/engine" "${RES}/models"
