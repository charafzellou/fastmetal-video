# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Usage: site_bench.py [--runs N]  -> benchmarks and example clips for the project page in site/.

Times every quality on examples/fox.jpg, each N times after one unmeasured warm-up, measures
movement and fidelity, and writes site/data.js and site/media/. Needs ./setup.sh and ffmpeg.
Takes about a quarter of an hour on an M5 Pro; plug in the Mac and close other apps.
"""
import argparse
import datetime
import json
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import clips  # noqa: E402

SITE = ROOT / "site"
MEDIA = SITE / "media"
IMAGE = ROOT / "examples/fox.jpg"
PROMPT = "The fox turns its head to the side, then looks back at the camera, its ears twitching. " \
         "Static camera, realistic video."
# key: (label, Clip options)
CASES = {
    "fast": ("fast", {}),
    "balanced": ("balanced", {"mode": "balanced"}),
    "full": ("full", {"mode": "full"}),
    "best": ("best", {"mode": "best"}),
    "rife4": ("fast rife4", {"factor": 4}),
    "48fps": ("fast 48fps", {"fps": 48}),
    "30s": ("fast 30s", {"seconds": 30}),
}


def run(options):
    start = time.monotonic()
    path = clips.make(clips.Clip(image=IMAGE, prompt=PROMPT, **options))
    return time.monotonic() - start, path


def script_output(name, *args):
    result = subprocess.run([sys.executable, ROOT / "tools" / name, *args], capture_output=True, text=True, check=True)
    return result.stdout.strip().splitlines()[-1].split()


def encode(source, key):
    """A small copy of the clip and its first frame, for the web."""
    scale = "scale=480:-2"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", source, "-vf", scale, "-c:v", "libx264", "-preset",
                    "slow", "-crf", "27", "-pix_fmt", "yuv420p", "-movflags", "+faststart", MEDIA / f"{key}.mp4"],
                   check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", source, "-vf", scale, "-frames:v", "1", "-q:v", "4",
                    MEDIA / f"{key}.jpg"], check=True)


def filmstrip():
    """Every fifth frame of the fast clip, side by side, for the timeline on the page."""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", MEDIA / "fast.mp4", "-vf",
                    "select='not(mod(n,5))',scale=160:284,tile=25x1", "-frames:v", "1", "-q:v", "5",
                    MEDIA / "strip.jpg"], check=True)


def sysctl(name):
    return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True).stdout.strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=3)
    runs = parser.parse_args().runs
    MEDIA.mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "examples/demo.webp", MEDIA / "demo.webp")

    print("warm-up", flush=True)
    run({})
    results = []
    for key, (label, options) in CASES.items():
        times, paths = [], []
        for number in range(1, runs + 1):
            seconds, path = run(options)
            times.append(round(seconds, 1))
            paths.append(path)
            print(f"{label}: run {number} {seconds:.1f} s  {path.name}", flush=True)
            time.sleep(5)
        path = paths[-1]
        metrics = json.loads(path.with_suffix(".json").read_text())
        movement = script_output("movement.py", path)
        fidelity = script_output("measure.py", IMAGE, path)
        encode(path, key)
        results.append({
            "key": key, "label": label, "runs": times, "median": statistics.median(times),
            "width": metrics.get("width"), "height": metrics.get("height"),
            **{name: metrics.get(name) for name in ("prompt_encode_s", "image_encode_s", "wall_total_s",
                                                   "generated_frames", "target_frames")},
            "denoise_s": metrics.get("denoise_s"), "decode_s": metrics.get("decode_s"),
            "rife_s": metrics.get("rife_s"), "peak_gib": metrics.get("peak_gib"),
            "movement_mean": float(movement[-3]), "movement_top": float(movement[-1]),
            "psnr0": float(fidelity[-5]),
        })

    filmstrip()
    data = {
        "date": datetime.date.today().isoformat(),
        "machine": {"chip": sysctl("machdep.cpu.brand_string"),
                    "memory_gb": round(int(sysctl("hw.memsize")) / 2**30)},
        "prompt": PROMPT, "seed": 1234, "runs": runs, "results": results,
    }
    (SITE / "data.js").write_text(f"// Written by tools/site_bench.py\nwindow.BENCH = {json.dumps(data, indent=2)};\n")
    print("done", flush=True)


if __name__ == "__main__":
    main()
