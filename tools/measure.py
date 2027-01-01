# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Usage: measure.py IMAGE CLIP.mp4 [CLIP.mp4 ...]  -> one line per clip.

psnr0   first frame vs the cropped start image (dB, higher = closer)
jump    mean abs change frame 0->1 divided by the median later change (1 = no jump)
contrast/sat   mean of the last 3/4 of the clip relative to the start image (1 = unchanged)
motion  median mean-abs change between consecutive frames (0-255 scale)
"""
import sys

import imageio.v3 as iio
import numpy as np
from PIL import Image, ImageOps


def stats(f):
    luma = f @ np.array([0.299, 0.587, 0.114])
    return luma.std(), (f.max(-1) - f.min(-1)).mean()


source = ImageOps.exif_transpose(Image.open(sys.argv[1])).convert("RGB")
print(f"{'clip':58} {'frames':>6} {'psnr0':>6} {'jump':>6} {'contrast':>8} {'sat':>6} {'motion':>6}")
for path in sys.argv[2:]:
    v = iio.imread(path, plugin="pyav").astype(np.float32)
    n, h, w, _ = v.shape
    ref = np.asarray(ImageOps.fit(source, (w, h), method=Image.Resampling.LANCZOS), dtype=np.float32)
    psnr = 10 * np.log10(255**2 / np.mean((v[0] - ref) ** 2))
    d = np.array([np.abs(v[i + 1] - v[i]).mean() for i in range(n - 1)])
    c0, s0 = stats(ref)
    late = np.array([stats(f) for f in v[n // 4:]]).mean(0)
    print(f"{path.split('/')[-1]:58} {n:6d} {psnr:6.1f} {d[0] / np.median(d[4:]):6.2f} "
          f"{late[0] / c0:8.3f} {late[1] / s0:6.3f} {np.median(d):6.2f}")
