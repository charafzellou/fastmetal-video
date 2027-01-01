#!/bin/bash
# Rewrites patches/fastvideo.patch from the changes in FastVideo/. Leaves that clone's index alone.
# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/FastVideo"
new="$ROOT/.cache/fastvideo.patch.new"
git diff --binary HEAD > "$new"
git ls-files --others --exclude-standard | while read -r file; do
  git diff --no-index --binary /dev/null "$file" >> "$new" || [ $? = 1 ]
done
mv "$new" "$ROOT/patches/fastvideo.patch"
cp "$ROOT/patches/fastvideo.patch" "$ROOT/.cache/fastvideo.applied.patch"
grep -c '^diff --git' "$ROOT/patches/fastvideo.patch" | xargs echo "files in the patch:"
