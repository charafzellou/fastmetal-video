# fastmetal-video

Turn a photo into a video on an Apple silicon Mac, locally. A 5-second clip takes about 10 seconds on an M5 Pro.

![A fox turns its head in a snowy forest](examples/demo.webp)

*Made from [examples/fox.jpg](examples/fox.jpg) in `fast landscape` quality, in 13 seconds. The start image is itself generated.*

It runs Wan2.2 5B through the MLX runtime of [FastVideo](https://github.com/hao-ai-lab/FastVideo), with changes that
make it faster and add image-to-video, longer clips and higher frame rates. This is an independent project, not an
official FastVideo release.

> **Non-commercial model.** The code here is Apache 2.0, but the model weights that `setup.sh` downloads are licensed
> CC BY-NC-SA 4.0. See [THIRD_PARTY.md](THIRD_PARTY.md).

## What you need

- An Apple silicon Mac with macOS 26 or later
- Plenty of memory: it uses about 28 GB, with peaks around 34 GB. Only tested with 64 GB
- 55 GB of free disk space during setup, about 21 GB afterwards
- The Command Line Tools (`xcode-select --install`) and [uv](https://docs.astral.sh/uv/) (`brew install uv`)

## Install

```bash
git clone https://github.com/charafzellou/fastmetal-video.git
cd fastmetal-video
./setup.sh
```

This downloads about 34 GB. Everything stays in this folder, so deleting the folder uninstalls it. If setup is
interrupted, run it again.

## Use it

**In the browser:** `./animate.sh web` opens a page where you drop an image, adjust the crop, describe the movement,
and compare takes side by side. It is reachable only from your Mac.

**In the terminal:**

```bash
./animate.sh photo.jpg "She turns to the camera and smiles. Static camera, realistic video."
./animate.sh photo.jpg "She smiles" full landscape
./animate.sh photo.jpg "She smiles | She waves" 20s
./animate.sh photo.jpg "She smiles" best 48fps
```

Clips are saved in `outputs/`. Combine the words in any order, then add any `--` options:

| Option | Effect |
|---|---|
| `fast` (default) | 544x960 enlarged to 1088x1920, 2 steps |
| `balanced` | Same with 3 steps |
| `full` | 704x1280, 2 steps |
| `best` | 704x1280, 4 steps, every frame generated. The most movement |
| `landscape` | Wide instead of tall |
| `30s` | Length, 5 to 120 seconds |
| `free` | For long clips: never return to the start image. Freer movement, more drift |
| `48fps` | 32, 48, 60 or 64 instead of 24. Smoother, same speed |
| `rife4` | Generate a quarter of the frames instead of half. Faster, much less movement |
| `x4` | Four takes with different seeds |
| `--seed 7` | Repeat a result |
| `--image-focus x0,y0,x1,y1` | The part to keep when cropping, from 0 to 1. By default, detected faces |

The model stays loaded between clips and frees its memory after 15 idle minutes. `./animate.sh stop` frees it now.

### Writing prompts

Describe one simple movement, then the camera and style: "The woman turns her head and smiles. Static camera,
realistic video." For several actions, use a longer clip and separate them with `|`.

## How fast is it?

Apple M5 Pro, 20 GPU cores, 64 GB, model already loaded, prompt already used once:

| Clip | Time |
|---|---|
| `fast`, 5 s | 10 s |
| `fast rife4`, 5 s | 6 s |
| `fast 48fps`, 5 s | 13 s |
| `full`, 5 s | 23 s |
| `best`, 5 s | about 105 s |
| `fast`, 30 s | 76 s |

Single runs, rounded. The first clip also loads the model, and a new prompt or image adds a few seconds.
[How it works](docs/how-it-works.md) explains where the time goes.

## Limits

- Movement is smaller than in clips that generate every frame: `fast` and `full` keep about 60-75% of it, `rife4`
  15-40%.
- Long clips return to the start image every 10 seconds to keep faces right. With `free`, faces drift.
- Cancelling waits for the current step: about 3 seconds in `fast`, up to 25 in `best`.
- There is no sound.
- Only animate pictures of people who agree to it.

## If something goes wrong

- **A clip fails:** the message says why, and the details are in `logs/`.
- **The Swift tools do not compile:** install the latest Command Line Tools from System Settings > Software Update.
- **Everything is slow:** close other apps that use a lot of memory, and plug in the Mac.

## More

- [How it works](docs/how-it-works.md): the parts, the measurements, and what did not help
- [Contributing](CONTRIBUTING.md): tests, and changing the FastVideo patch
- [Third-party code and models](THIRD_PARTY.md)

Licensed under [Apache 2.0](LICENSE).
