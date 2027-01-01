# How it works

```text
animate.sh ─ clips.py ─┐
                       ├─ worker.py ─ FastVideo generator ─ vtpost ─ outputs/*.mp4
browser ─── web.py ────┘   (keeps the model loaded)
```

| File | Role |
|---|---|
| `clips.py` | Checks the options and turns them into generator flags. Used by the terminal and the page |
| `worker.py` | Background process that keeps the models loaded and makes one clip at a time |
| `web.py`, `web/index.html` | Local web page. Python standard library only, no build step |
| `vtpost/main.swift` | Reads raw frames, enlarges them with Apple's video upscaler, writes H.264 |
| `vtpost/faces.swift` | Finds faces with Apple Vision, so the crop keeps them |
| `patches/fastvideo.patch` | Our changes to FastVideo, applied by `setup.sh` to one exact commit |
| `tools/convert_turbo.py` | Converts the Turbo weights to 8-bit MLX |
| `tools/measure.py`, `tools/movement.py` | Compare clips: fidelity to the image, color, amount of movement |

## Where the speed comes from

Measured on an M5 Pro with 20 GPU cores and 64 GB. The starting point was a 704x1280, 121-frame clip in 4 steps, which
took 134-146 s.

| Change | Effect |
|---|---|
| 2 steps instead of 4 | About half the denoising time, less movement |
| Generate half the frames, interpolate the rest (RIFE) | Denoising falls by more than half, less movement |
| Generate at 544x960, enlarge 2x with Apple's upscaler | About 2x faster, softer fine detail |
| Leaner transformer code | 20-30% less time per step, same result |
| Metal kernels for RIFE | 2-3x faster interpolation |
| Streaming decoder in 16-bit | Peak MLX memory from 20.7 to 2.3 GiB for that stage |
| Keeping the model loaded | Saves loading and startup time on every clip after the first |

## Fewer frames mean less movement

The model always generates as if at 24 frames per second. Generating half the frames and stretching them over the same
duration therefore slows the action down. Measured with optical flow on three portraits, against generating every
frame: half the frames keep 60-75% of the movement, a quarter keep 15-40%.

Higher output rates (`48fps`) only add frames in between. They make movement smoother, not larger.

## Long clips

One pass gives 5 seconds, so longer clips chain passes. Chaining alone drifts: within 20 seconds, colors shift and faces
turn into someone else. Three things prevent it: later passes also see the start image, every second pass ends on it,
and colors are matched to the first frame.

## What did not help

- **Spacing frames further apart in time**, to recover the movement: colored debris on the subject.
- **8-bit attention kernels:** 1.6-3.3x slower than MLX's own attention on this chip.
- **Apple's frame interpolation:** less accurate than RIFE on removed real frames.
- **FastMetal-5B-QAD weights** for image-to-video: colors became clearly oversaturated. The Turbo weights stay closer to
  the image, which is why they are used despite their non-commercial license.
