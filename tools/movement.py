# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Usage: movement.py CLIP.mp4 [...]  -> how far things travel per second of video.

Optical flow on frames 1/6 s apart, in percent of the frame height per second.
mean   over the whole picture      top   average of the fastest 10% of pixels
"""
import sys

import cv2
import imageio.v3 as iio
import numpy as np

for path in sys.argv[1:]:
    fps = iio.immeta(path, plugin="pyav")["fps"]
    video = iio.imread(path, plugin="pyav")
    picks = [video[round(t * fps / 6)] for t in range(int((len(video) - 1) / fps * 6) + 1)]
    gray = [cv2.resize(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), None, fx=480 / f.shape[0], fy=480 / f.shape[0],
                       interpolation=cv2.INTER_AREA) for f in picks]
    flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
    size = [np.linalg.norm(flow.calc(a, b, None), axis=-1) / 480 * 600 for a, b in zip(gray, gray[1:])]
    top = [np.sort(s.ravel())[-s.size // 10:].mean() for s in size]
    print(f"{path.split('/')[-1]:40} {len(video):4d} frames {fps:5.1f} fps  mean {np.mean(size):6.2f}  top {np.mean(top):6.2f}")
