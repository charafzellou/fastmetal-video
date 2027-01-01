#!/bin/bash
# Installs everything inside this folder. Safe to run again: finished steps are skipped.
#   ./setup.sh               full install (about 34 GB of downloads, 21 GB kept)
#   ./setup.sh --no-models   code and Python environment only, enough to run the tests
# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
unset PYTHONPATH PYTHONHOME VIRTUAL_ENV

FASTVIDEO_URL=https://github.com/hao-ai-lab/FastVideo.git
FASTVIDEO_COMMIT=4b54afe2434baa3811baf746a406174a5948e9ce
FASTMETAL_REVISION=5e4819ec9c8dd062443cf015bd9022c700eca458
TURBO_REVISION=c7cbd600f8ffa4a59bee2a3e742bdf58277a926c
RIFE_REVISION=6b650eaa5664aab280119511fe944861491aa15e
TAEHV_REVISION=043793f3b3a2ea8db7d0ed8b5a0e8134436d529b
MODEL=models/Turbo-5B-mlx-int8
DISK_GB=55

say() { printf '\n== %s\n' "$*"; }
stop() { printf '\nSetup stopped: %s\n' "$*" >&2; exit 1; }

models=yes
case "${1:-}" in
  "") ;;
  --no-models) models=no ;;
  *) sed -n '2,4p' "$0"; exit 1 ;;
esac

say "Checking this Mac"
[ "$(uname -s)-$(uname -m)" = Darwin-arm64 ] || stop "an Apple silicon Mac is needed"
[ "$(sw_vers -productVersion | cut -d. -f1)" -ge 26 ] || stop "macOS 26 or later is needed, for Apple's video upscaler"
xcode-select -p > /dev/null 2>&1 || stop "the Command Line Tools are missing. Run: xcode-select --install"
command -v uv > /dev/null || stop "uv is missing. Install it from https://docs.astral.sh/uv/ or with: brew install uv"
mkdir -p .cache/home inputs outputs logs models
if [ $models = yes ] && [ ! -f $MODEL/mlx_dit.safetensors ]; then
  free=$(($(df -k . | awk 'NR == 2 {print $4}') / 1000000))
  [ "$free" -ge $DISK_GB ] || stop "$DISK_GB GB of free disk space are needed during setup, $free GB are left"
fi
echo "macOS $(sw_vers -productVersion), $(($(sysctl -n hw.memsize) / 1073741824)) GB of memory"

say "FastVideo"
if [ ! -d FastVideo ]; then
  rm -rf .cache/FastVideo.partial .cache/fastvideo.applied.patch
  git init -q .cache/FastVideo.partial
  git -C .cache/FastVideo.partial remote add origin $FASTVIDEO_URL
  git -C .cache/FastVideo.partial fetch -q --depth 1 origin $FASTVIDEO_COMMIT
  git -C .cache/FastVideo.partial -c advice.detachedHead=false checkout -q FETCH_HEAD
  git -C .cache/FastVideo.partial apply --whitespace=nowarn "$ROOT/patches/fastvideo.patch"
  cp patches/fastvideo.patch .cache/fastvideo.applied.patch
  mv .cache/FastVideo.partial FastVideo
  echo "Downloaded and patched"
elif [ ! -f .cache/fastvideo.applied.patch ]; then
  stop "FastVideo/ exists but was not made by this script. Move it away, then run setup again"
elif ! cmp -s patches/fastvideo.patch .cache/fastvideo.applied.patch; then
  [ "$(git -C FastVideo rev-parse HEAD)" = $FASTVIDEO_COMMIT ] ||
    stop "this version needs another FastVideo commit. Move FastVideo/ away, then run setup again"
  git -C FastVideo apply -R --whitespace=nowarn "$ROOT/.cache/fastvideo.applied.patch" ||
    stop "FastVideo/ has other changes. Move it away, then run setup again"
  rm .cache/fastvideo.applied.patch
  git -C FastVideo apply --whitespace=nowarn "$ROOT/patches/fastvideo.patch"
  cp patches/fastvideo.patch .cache/fastvideo.applied.patch
  echo "Patch updated"
else
  echo "Already there"
fi

say "Python environment"
[ -x .venv/bin/python ] || uv venv -q --python 3.12 .venv
uv pip install -q --python .venv/bin/python -r requirements.txt
echo "Ready"

say "Apple video tools"
.venv/bin/python -c 'import clips; clips.tool("vtpost", "main.swift"); clips.tool("faces", "faces.swift")' ||
  stop "the Swift tools did not compile. Update the Command Line Tools in System Settings > Software Update"
echo "Ready"

if [ $models = no ]; then
  say "Done, without the models. Run the tests with: .venv/bin/python -m pytest"
  exit 0
fi

export HF_HOME="$ROOT/.cache/huggingface" HF_HUB_DISABLE_TELEMETRY=1
hf() { .venv/bin/hf download "$@" > /dev/null; }

say "Models"
cat <<'TEXT'
The Wan2.2 TI2V 5B Turbo weights are licensed CC BY-NC-SA 4.0: non-commercial use only.
Details and the other licenses: THIRD_PARTY.md
TEXT
hf mlx-community/RIFE-4.25 --revision $RIFE_REVISION
hf lightx2v/Autoencoders taew2_2.safetensors --revision $TAEHV_REVISION
echo "Text encoder and VAE, 14 GB"
hf FastVideo/FastMetal-5B-QAD --revision $FASTMETAL_REVISION --local-dir models/FastMetal-5B-QAD \
  --include "text_encoder/*" --include "tokenizer/*" --include "vae/*" --include mlx_dit.json
if [ ! -f $MODEL/mlx_dit.safetensors ]; then
  echo "Wan2.2 TI2V 5B Turbo, 20 GB"
  hf quanhaol/Wan2.2-TI2V-5B-Turbo model.pt --revision $TURBO_REVISION --local-dir models/Wan2.2-TI2V-5B-Turbo
  echo "Converting it to MLX"
fi
HOME="$ROOT/.cache/home" PYTHONPATH="$ROOT/FastVideo" .venv/bin/python tools/convert_turbo.py
rm -rf models/Wan2.2-TI2V-5B-Turbo
find models -name "*.incomplete" -delete  # left by interrupted downloads

say "Done. Try it:"
echo '  ./animate.sh examples/fox.jpg "The fox turns its head and looks around. Static camera, realistic video."'
echo '  ./animate.sh web'
