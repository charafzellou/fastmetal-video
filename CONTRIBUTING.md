# Contributing

## Run the tests

```bash
./setup.sh --no-models
.venv/bin/python -m pytest
```

They cover the worker, the options, the web server and the video exporter, and need no model. FastVideo's tests for the
patched parts run from its folder:

```bash
cd FastVideo
PYTHONPATH=$PWD ../.venv/bin/python -m pytest fastvideo/tests/mlx/test_wan22_i2v.py \
  fastvideo/tests/mlx/test_wan22_lean.py fastvideo/tests/mlx/test_wan22_long.py
```

After changing generation, also make a clip with a fixed `--seed` before and after, and look at both. Compare frames
rather than files: Apple's encoder can write slightly different videos from identical frames.

## Change FastVideo

`FastVideo/` is a separate clone that git ignores here. Edit it, then save your changes into the patch:

```bash
tools/make_patch.sh
```

To move to a newer FastVideo, change `FASTVIDEO_COMMIT` in `setup.sh`, adapt the patch, and run both test suites.

## The project page

`site/` is the static page that `.github/workflows/pages.yml` publishes to GitHub Pages. It has no build step: open
`site/index.html`. Refresh its benchmarks and clips with this, then check that the text still matches the numbers:

```bash
.venv/bin/python tools/site_bench.py
```

It needs the models and `ffmpeg`.

## Before you publish

`inputs/`, `outputs/`, `logs/`, `local/` and `models/` are ignored by git. Keep pictures of people out of commits and
issues unless they agreed.

## License of contributions

Contributions are accepted under the project's license, [AGPL 3.0 or later](LICENSE). Changes to
`patches/fastvideo.patch` are accepted under [Apache 2.0](LICENSES/Apache-2.0.txt), so they can also be offered to
FastVideo. Start new source files with a copyright line and the same `SPDX-License-Identifier` line as the others.
