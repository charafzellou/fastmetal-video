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

## Before you publish

`inputs/`, `outputs/`, `logs/`, `local/` and `models/` are ignored by git. Keep pictures of people out of commits and
issues unless they agreed.
