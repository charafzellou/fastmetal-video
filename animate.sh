#!/bin/bash
# Animate an image from the terminal; run without arguments for the options. The work happens in clips.py.
# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
ROOT="$(cd "$(dirname "$0")" && pwd)"
unset PYTHONPATH PYTHONHOME
[ -x "$ROOT/.venv/bin/python" ] && [ -d "$ROOT/FastVideo" ] || { echo "Not installed yet, run ./setup.sh first"; exit 1; }
exec "$ROOT/.venv/bin/python" "$ROOT/clips.py" "$@"
