# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Describes a clip and makes it. Shared by animate.sh and the web page.

animate.sh calls main(); run ./animate.sh without arguments for its usage.
"""
import contextlib
import fcntl
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

import worker

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "models/Turbo-5B-mlx-int8"
OUTPUTS, LOGS, INPUTS = ROOT / "outputs", ROOT / "logs", ROOT / "inputs"
MIN_FREE_GB = 2
MAX_SECONDS = 120
RATES = (24, 32, 48, 60, 64)

USAGE = """\
Animate an image. Usage:
  ./animate.sh IMAGE "PROMPT" [fast|balanced|full|best] [landscape] [30s] [free] [48fps] [rife4] [xN]
               [extra flags, e.g. --seed 7]
  ./animate.sh web      open the web page
  ./animate.sh status   is the worker running?
  ./animate.sh stop     cancel what is running and free the memory (it frees itself after 15 idle minutes)

fast (default)  544x960, Apple-upscaled to 1088x1920, 2 steps, interpolated
balanced        same with 3 steps
full            native 704x1280, 2 steps, interpolated
best            native 704x1280, 4 steps, every frame generated
30s             5 to 120 seconds instead of 5; comes back to the image every 10 s, which keeps the face right
free            with a length: never comes back. Freer movement, more drift
"a | b"         with a length: changes the action midway
48fps           smoother movement at the same speed: 32, 48, 60 or 64 instead of 24
rife4           generates a quarter of the frames instead of half: faster, but movements get slower and smaller
xN              N takes with different seeds
--image-focus x0,y0,x1,y1   the area to keep when cropping, 0 to 1 (default: detected faces)

Ctrl-C cancels the clip."""


class ClipError(Exception):
    """A problem the user can fix; the message says how."""


class Mode(NamedTuple):
    width: int
    height: int
    steps: str
    interpolate: bool
    upscale: int


MODES = {
    "fast": Mode(544, 960, "1000,500", True, 2),
    "balanced": Mode(544, 960, "1000,750,500", True, 2),
    "full": Mode(704, 1280, "1000,500", True, 1),
    "best": Mode(704, 1280, "1000,750,500,250", False, 1),
}


def _load_crop():
    """The generator's crop rules, loaded without importing all of FastVideo."""
    path = ROOT / "FastVideo/fastvideo/mlx_runtime/image_crop.py"
    spec = importlib.util.spec_from_file_location("image_crop", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


crop = _load_crop()


@dataclass(frozen=True)
class Clip:
    image: Path
    prompt: str
    mode: str = "fast"
    landscape: bool = False
    seconds: int | None = None
    free: bool = False
    seed: int = 1234
    focus: str | None = None  # None: detect faces
    fps: int = 24
    factor: int = 2  # generate one frame in this many and interpolate the rest; "best" generates them all
    extra: tuple[str, ...] = field(default=())

    @property
    def size(self):
        mode = MODES[self.mode]
        return (mode.height, mode.width) if self.landscape else (mode.width, mode.height)

    @property
    def chained(self):
        return self.seconds is not None and self.seconds != 5

    def check(self):
        if self.mode not in MODES:
            raise ClipError(f"Unknown quality {self.mode!r}, choose from {', '.join(MODES)}")
        if not self.prompt.replace("|", "").strip():
            raise ClipError("The prompt is empty")
        if self.seconds is not None and not 5 <= self.seconds <= MAX_SECONDS:
            raise ClipError(f"The length must be between 5 and {MAX_SECONDS} seconds")
        if "|" in self.prompt and not self.chained:
            raise ClipError("Several actions need a longer clip: add a length such as 10s")
        if self.fps not in RATES:
            raise ClipError(f"The frame rate must be one of {', '.join(map(str, RATES))}")
        if self.factor not in (2, 4):
            raise ClipError("The interpolation must be 2 or 4")
        if self.factor == 4 and not MODES[self.mode].interpolate:
            raise ClipError(f"{self.mode} generates every frame, so rife4 does not apply; try full")
        if not 0 <= self.seed < 2**63:
            raise ClipError("The seed must be a positive whole number")
        if self.focus:
            try:
                crop.parse_boxes(self.focus)
            except ValueError as error:
                raise ClipError(f"Wrong area to keep: {error}") from error
        image_size(self.image)

    def arguments(self, name, focus):
        mode, (width, height) = MODES[self.mode], self.size
        flags = ["--dmd-denoising-steps", mode.steps]
        flags += ["--fast"] if mode.interpolate else []
        flags += ["--fast-factor", str(self.factor)] if self.factor != 2 else []
        flags += ["--output-fps", str(self.fps)] if self.fps != 24 else []
        flags += ["--upscale", str(mode.upscale)] if mode.upscale > 1 else []
        flags += ["--seconds", str(self.seconds)] if self.chained else []
        flags += ["--free"] if self.free and self.chained else []
        return [
            "--mlx-checkpoint", str(MODEL), "--image", str(self.image), f"--image-focus={focus}",
            f"--prompt={self.prompt}", "--width", str(width), "--height", str(height), "--num-frames", "121",
            "--seed", str(self.seed), "--lean", "--vtpost", str(tool("vtpost", "main.swift")), "--text-encoder-device",
            "mps", *flags, *self.extra, "--output-path", str(OUTPUTS / f"{name}.mp4"), "--metrics-json",
            str(OUTPUTS / f"{name}.json")
        ]


def image_size(path):
    """(width, height) as displayed. Raises ClipError when the file is not a usable image."""
    from PIL import Image

    if not Path(path).is_file():
        raise ClipError(f"No such image: {path}")
    try:
        with Image.open(path) as image:
            image.load()
            turned = image.getexif().get(0x0112, 1) >= 5
            width, height = image.size
    except Exception as error:  # Pillow raises many types on damaged files
        raise ClipError(f"Cannot read {Path(path).name} as an image. Try a JPEG or PNG") from error
    if min(width, height) < 64:
        raise ClipError(f"{Path(path).name} is too small ({width}x{height})")
    return (height, width) if turned else (width, height)


def tool(name, source):
    """Path of a Swift helper, compiled when missing or older than its source."""
    binary, code = ROOT / "vtpost" / name, ROOT / "vtpost" / source
    (ROOT / ".cache").mkdir(exist_ok=True)
    with open(ROOT / ".cache/build.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if binary.exists() and binary.stat().st_mtime >= code.stat().st_mtime:
            return binary
        partial = binary.with_name(f".{name}.new")
        try:
            result = subprocess.run(["swiftc", "-O", str(code), "-o", str(partial)], capture_output=True, text=True)
        except FileNotFoundError as error:
            raise ClipError("The Swift compiler is missing, install it with: xcode-select --install") from error
        if result.returncode != 0:
            raise ClipError(f"Could not compile {source}:\n{result.stderr[-2000:]}")
        partial.replace(binary)
    return binary


def find_faces(image):
    """Faces as "x0,y0,x1,y1;..." (largest first), "" when there are none or detection fails."""
    try:
        result = subprocess.run([tool("faces", "faces.swift"), str(image)], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return ";".join(result.stdout.split()) if result.returncode == 0 else ""


def reserve_name(clip):
    """A free name for the clip; its log file is created at once so that no other run can take it."""
    stem = re.sub(r"[^\w.-]+", "-", clip.image.stem).strip("-.")[:60] or "image"
    length = f"_{clip.seconds}s" if clip.chained else ""
    options = ("_rife4" if clip.factor == 4 else "") + (f"_{clip.fps}fps" if clip.fps != 24 else "")
    base = f"{stem}_{clip.mode}{length}{options}_{time.strftime('%Y%m%d_%H%M%S')}_seed{clip.seed}"
    LOGS.mkdir(exist_ok=True)
    OUTPUTS.mkdir(exist_ok=True)
    for attempt in range(1, 1000):
        name = base if attempt == 1 else f"{base}_{attempt}"
        with contextlib.suppress(FileExistsError):
            (LOGS / f"{name}.log").touch(exist_ok=False)
            return name
    raise ClipError("Could not find a free file name")


def make(clip, on_event=None, cancelled=None):
    """Make the clip and return its path. Raises ClipError, worker.ClipFailed or worker.Cancelled."""
    clip.check()
    if not (MODEL / "mlx_dit.safetensors").is_file():
        raise ClipError(f"The model is missing from {MODEL.relative_to(ROOT)}; run ./setup.sh")
    free = shutil.disk_usage(ROOT).free / 1e9
    if free < MIN_FREE_GB:
        raise ClipError(f"Only {free:.1f} GB of disk space left, {MIN_FREE_GB} GB are needed")
    focus = find_faces(clip.image) if clip.focus is None else clip.focus
    name = reserve_name(clip)
    worker.run(clip.arguments(name, focus), LOGS / f"{name}.log", on_event, cancelled)
    return OUTPUTS / f"{name}.mp4"


def parse(argv):
    """animate.sh arguments -> (Clip, number of takes)."""
    if len(argv) < 2:
        raise ClipError(USAGE)
    options = {"image": Path(argv[0]).expanduser().resolve(), "prompt": argv[1]}
    rest, takes = list(argv[2:]), 1
    while rest:
        word = rest[0]
        if word in MODES:
            options["mode"] = word
        elif word in ("landscape", "free"):
            options[word] = True
        elif match := re.fullmatch(r"([1-9]\d*)s", word):
            options["seconds"] = int(match[1])
        elif word == "rife4":
            options["factor"] = 4
        elif match := re.fullmatch(r"([1-9]\d*)fps", word):
            options["fps"] = int(match[1])
        elif match := re.fullmatch(r"x([1-9]\d?)", word):
            takes = int(match[1])
        else:
            break
        rest.pop(0)
    extra = []
    while rest:
        flag, _, value = rest.pop(0).partition("=")
        if flag in ("--seed", "--image-focus"):
            value = value or (rest.pop(0) if rest else "")
            if flag == "--seed":
                if not value.isdigit():
                    raise ClipError("--seed needs a positive whole number")
                options["seed"] = int(value)
            else:
                options["focus"] = value
        elif flag.startswith("--") or extra:
            extra.append(f"{flag}={value}" if value else flag)
        else:
            raise ClipError(f"Unknown option: {flag}\n\n{USAGE}")
    if options.get("free") and options.get("seconds", 5) == 5:
        raise ClipError("free needs a length above 5 seconds, such as 10s")
    return Clip(**options, extra=tuple(extra)), takes


def main(argv):
    if argv and argv[0] == "web":
        import web

        return web.main(argv[1:])
    if argv and argv[0] in ("stop", "status"):
        sys.argv = ["worker.py", argv[0]]
        return worker.main()
    try:
        clip, takes = parse(argv)
        clip.check()
        if clip.focus is None and not find_faces(clip.image):
            print("No face found, cropping from the center")
        live = sys.stderr.isatty()

        def show(event):
            if live and event["event"] == "progress":
                print(f"\r  step {min(event['done'] + 1, event['total'])} of {event['total']} ", end="", file=sys.stderr)

        for take in range(takes):
            start = time.monotonic()
            path = make(Clip(**{**clip.__dict__, "seed": clip.seed + take}), show)
            print(f"{chr(13) if live else ''}{path} ({time.monotonic() - start:.0f} s)", flush=True)
    except (ClipError, worker.ClipFailed) as error:
        sys.exit(f"{chr(13)}{error}" if sys.stderr.isatty() else str(error))
    except (KeyboardInterrupt, worker.Cancelled):
        sys.exit("\nCancelled")
    return None


if __name__ == "__main__":
    os.environ.pop("PYTHONPATH", None)
    main(sys.argv[1:])
