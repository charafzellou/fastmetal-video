# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The FastMetal web page: ./animate.sh web

Standard library server, reachable from this Mac only. Clips are made by clips.py, one at a time.
"""
import contextlib
import hashlib
import io
import itertools
import json
import mimetypes
import random
import re
import subprocess
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import median
from urllib.parse import parse_qs, unquote, urlsplit

import clips
import worker

ROOT = Path(__file__).resolve().parent
PAGE = ROOT / "web/index.html"
POSTERS = ROOT / ".cache/posters"
PORT = 8765
MAX_UPLOAD = 60 * 1024 * 1024
MAX_TAKES = 8
IMAGE_TYPES = {".jpg", ".jpeg", ".png", ".webp", ".avif"}
CLIP_NAME = re.compile(r"_(fast|balanced|full|best)(?:_(\d+)s)?(?:_rife4)?(?:_\d+fps)?_\d{8}_\d{6}_seed\d+(?:_\d+)?$")
# Seconds per 5 s of video, until there are finished clips to learn from.
FIRST_GUESS = {"fast": 10, "balanced": 14, "full": 22, "best": 105}
FRAME_COST = 0.0235  # seconds to interpolate, upscale and save one more frame


class Refused(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- queue


class Queue:
    """Clips waiting, running and recently finished. One thread makes them in order."""

    def __init__(self, make=clips.make):
        self.make = make
        self.jobs = []
        self.changed = threading.Condition()
        self.ids = itertools.count(1)
        threading.Thread(target=self.loop, daemon=True).start()

    def add(self, clip_list):
        with self.changed:
            for clip in clip_list:
                self.jobs.append({"id": next(self.ids), "clip": clip, "state": "waiting", "done": 0, "total": 0,
                                  "started": None, "error": None, "cancel": threading.Event()})
            self.changed.notify_all()

    def cancel(self, number):
        """Cancel a job, or dismiss it if it already failed."""
        with self.changed:
            for job in self.jobs:
                if job["id"] == number:
                    job["cancel"].set()
                    if job["state"] in ("waiting", "failed"):
                        self.jobs.remove(job)
                    return
        raise Refused("That clip is no longer in the queue", 404)

    def cancel_all(self):
        with self.changed:
            for job in self.jobs:
                job["cancel"].set()
            self.jobs = [job for job in self.jobs if job["state"] == "running"]

    def loop(self):
        while True:
            with self.changed:
                job = next((j for j in self.jobs if j["state"] == "waiting"), None)
                if job is None:
                    self.changed.wait()
                    continue
                job["state"] = "running"
                job["started"] = time.time()

            def follow(event, job=job):
                if event["event"] == "started":
                    job["started"] = time.time()  # do not count waiting for a clip started in the terminal
                else:
                    job["done"], job["total"] = event["done"], event["total"]

            error = None
            try:
                self.make(job["clip"], follow, job["cancel"])
            except worker.Cancelled:
                pass
            except Exception as problem:  # anything else must not stop the queue
                error = str(problem) or type(problem).__name__
            with self.changed:
                if error:
                    job["state"], job["error"] = "failed", error
                elif job in self.jobs:
                    self.jobs.remove(job)

    def view(self, finished):
        now = time.time()
        with self.changed:
            return [{
                "id": j["id"], "state": j["state"], "done": j["done"], "total": j["total"], "error": j["error"],
                "elapsed": round(now - j["started"], 1) if j["started"] else 0, "prompt": j["clip"].prompt,
                "mode": j["clip"].mode, "seconds": j["clip"].seconds or 5, "seed": j["clip"].seed,
                "image": j["clip"].image.name, "landscape": j["clip"].landscape,
                "fps": j["clip"].fps, "factor": j["clip"].factor, "cancelling": j["cancel"].is_set(),
                "estimate": estimate(j["clip"].mode, j["clip"].seconds or 5, j["clip"].factor, j["clip"].fps, finished),
            } for j in self.jobs]


# ---------------------------------------------------------------- files

_metrics = {}


def gallery():
    """Finished clips, newest first."""
    found = []
    for video in clips.OUTPUTS.glob("*.mp4"):
        match = CLIP_NAME.search(video.stem)
        if not match:
            continue
        try:
            stat = video.stat()
            key = (video.name, stat.st_mtime_ns)
            if key not in _metrics:
                data = json.loads(video.with_suffix(".json").read_text())
                image = Path(data["image"])
                _metrics[key] = {
                    "name": video.name, "time": stat.st_mtime, "prompt": data["prompt"], "mode": match[1],
                    "seconds": int(match[2] or 5), "free": bool(data.get("free")), "seed": data["seed"],
                    "fps": data.get("output_fps") or 24, "factor": data.get("fast_factor") or 2,
                    "landscape": data["width"] > data["height"], "width": data["width"], "height": data["height"],
                    "focus": data.get("image_focus", ""), "took": data["wall_total_s"], "bytes": stat.st_size,
                    "image": image.name if image.parent == clips.INPUTS else None,
                }
            found.append(_metrics[key])
        except (OSError, ValueError, KeyError, TypeError):
            continue  # being written, or its details are missing
    return sorted(found, key=lambda clip: -clip["time"])


def estimate(mode, seconds, factor, fps, finished):
    """Expected seconds of work, from recent clips of the same kind when there are any."""
    def typical(*kind):
        recent = [c["took"] for c in finished if (c["mode"], c["seconds"], c["factor"], c["fps"]) == kind][:5]
        return median(recent) if recent else None

    known = typical(mode, seconds, factor, fps)
    if known is None:
        known = typical(mode, seconds, factor, 24)
        if known is None:
            known = typical(mode, seconds, 2, 24) or FIRST_GUESS[mode] * seconds / 5 * (1.3 if seconds > 5 else 1)
            known *= 0.62 if factor == 4 else 1
        known += (fps - 24) * seconds * FRAME_COST
    return round(known)


def read_number(text, default):
    return int(text) if text and text.isdigit() and len(text) < 5 else default


def images():
    files = [f for f in clips.INPUTS.glob("*") if f.suffix.lower() in IMAGE_TYPES and not f.name.startswith(".")]
    return [f.name for f in sorted(files, key=lambda f: -f.stat().st_mtime)]


def inside(folder, name, listing=None):
    """The file called ``name`` directly inside ``folder``; refuses anything else."""
    path = folder / name
    if not name or "/" in name or "\\" in name or name.startswith(".") or not path.is_file() or path.is_symlink():
        raise Refused("No such file", 404)
    if listing is not None and name not in listing():
        raise Refused("No such file", 404)
    return path


def clip_file(name):
    path = inside(clips.OUTPUTS, name)
    if path.suffix != ".mp4" or not CLIP_NAME.search(path.stem):
        raise Refused("No such clip", 404)
    return path


def save_upload(name, data):
    """Store an uploaded image in inputs/ and return its name. HEIC and TIFF become JPEG."""
    if not data:
        raise Refused("The file is empty")
    digest = hashlib.sha256(data).hexdigest()
    clips.INPUTS.mkdir(exist_ok=True)
    for existing in images():
        path = clips.INPUTS / existing
        if path.stat().st_size == len(data) and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            return existing
    stem = re.sub(r"[^\w-]+", "-", Path(name).stem).strip("-")[:50] or "image"
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as image:
            kind = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "AVIF": ".avif"}.get(image.format)
    except Exception:  # Pillow raises many types on files it cannot read
        kind = None
    target = clips.INPUTS / f"{stem}-{digest[:8]}{kind or '.jpg'}"
    partial = clips.INPUTS / f".{digest[:16]}{kind or '.jpg'}"
    try:
        if kind:
            partial.write_bytes(data)
        else:
            original = partial.with_suffix(".upload")
            original.write_bytes(data)
            try:
                done = subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "95", str(original),
                                       "--out", str(partial)], capture_output=True, timeout=60)
            finally:
                original.unlink()
            if done.returncode != 0 or not partial.exists():
                raise Refused("That file is not an image this Mac can read")
        try:
            clips.image_size(partial)
        except clips.ClipError as error:
            raise Refused(str(error).replace(partial.name, name)) from error
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    return target.name


def poster(name):
    """First frame of a clip as a small JPEG."""
    video = clip_file(name)
    target = POSTERS / f"{video.stem}.jpg"
    if not target.exists() or target.stat().st_mtime < video.stat().st_mtime:
        import cv2

        capture = cv2.VideoCapture(str(video))
        good, frame = capture.read()
        capture.release()
        if not good:
            raise Refused("Cannot read that clip", 404)
        scale = 640 / max(frame.shape[:2])
        frame = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        POSTERS.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(f".{threading.get_ident()}-{target.name}")
        cv2.imwrite(str(partial), frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        partial.replace(target)
    return target


_faces = {}


def crop_info(name, mode, landscape):
    """Where the crop falls on an image, with the generator's own rules."""
    path = inside(clips.INPUTS, name, images)
    size = clips.image_size(path)
    key = (name, path.stat().st_mtime_ns)
    if key not in _faces:
        _faces[key] = clips.find_faces(path)
    target = clips.Clip(path, "-", mode, landscape).size
    window = clips.crop.crop_window(size, target, clips.crop.parse_boxes(_faces[key]))
    return {"width": size[0], "height": size[1], "window": window, "faces": len(_faces[key].split(";")) if _faces[key] else 0}


def read_order(data):
    """The page's request -> a list of checked clips."""
    try:
        takes, seconds = int(data.get("takes", 1)), int(data.get("seconds", 5))
        fps, factor = int(data.get("fps", 24)), int(data.get("factor", 2))
        seed = data.get("seed")
        seed = random.randrange(1, 1_000_000) if seed in (None, "") else int(seed)
        mode, prompt, focus = str(data["mode"]), str(data["prompt"]).strip(), data.get("focus")
        image = inside(clips.INPUTS, str(data["image"]), images)
    except (KeyError, TypeError, ValueError) as error:
        raise Refused("Something is missing or not a number in the form") from error
    if not 1 <= takes <= MAX_TAKES:
        raise Refused(f"Choose between 1 and {MAX_TAKES} takes")
    if len(prompt) > 4000:
        raise Refused("The prompt is too long")
    order = [clips.Clip(image, prompt, mode, bool(data.get("landscape")), seconds if seconds != 5 else None,
                        bool(data.get("free")) and seconds != 5, seed + take, str(focus) if focus else None, fps, factor)
             for take in range(takes)]
    order[0].check()
    return order


# ---------------------------------------------------------------- server


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60
    queue = None

    def log_message(self, *_):
        pass

    def reply(self, body, status=200, kind="application/json", headers=()):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in headers:
            self.send_header(name, value)
        if not any(name == "Cache-Control" for name, _ in headers):
            self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def send_file(self, path, download=False):
        """Send a file, honoring Range requests (Safari needs them to play video)."""
        size = path.stat().st_size
        start, end, status = 0, size - 1, 200
        match = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
        if match and (match[1] or match[2]):
            if match[1]:
                start, end = int(match[1]), min(int(match[2] or end), end)
            else:
                start = max(0, size - int(match[2]))
            if start > end:
                self.reply(b"", 416, "text/plain", headers=[("Content-Range", f"bytes */{size}")])
                return
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{path.name.encode("ascii", "ignore").decode()}"')
        self.end_headers()
        if self.command == "HEAD":
            return
        with path.open("rb") as file:
            file.seek(start)
            left = end - start + 1
            while left > 0 and (chunk := file.read(min(left, 1 << 18))):
                self.wfile.write(chunk)
                left -= len(chunk)

    def guard(self, action):
        """Run ``action``; only this Mac's own page may talk to the server."""
        try:
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"localhost:{port}", f"127.0.0.1:{port}"):
                raise Refused("Open this page at http://localhost", 403)
            if self.command == "POST" and self.headers.get("X-FastMetal") != "1":
                raise Refused("Not allowed from another site", 403)
            action()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True  # the browser moved on, for example while seeking
        except (Refused, clips.ClipError) as error:
            self.close_connection = True
            self.reply({"error": str(error)}, getattr(error, "status", 400))
        except Exception as error:
            self.close_connection = True
            print(f"{self.path}: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
            with contextlib.suppress(OSError):
                self.reply({"error": "Something went wrong, see the terminal"}, 500)

    def do_GET(self):
        self.guard(self.get)

    do_HEAD = do_GET

    def do_POST(self):
        self.guard(self.post)

    def get(self):
        url = urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        first, _, name = unquote(url.path).lstrip("/").partition("/")
        if first == "" and not name:
            policy = "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; img-src 'self' blob:"
            self.reply(PAGE.read_bytes(), kind="text/html; charset=utf-8",
                       headers=[("Content-Security-Policy", policy), ("X-Frame-Options", "DENY")])
        elif first == "ping":
            self.reply({"app": "fastmetal"})
        elif first == "state":
            seconds, finished = read_number(query.get("seconds"), 5), gallery()
            kinds = itertools.product(clips.MODES, {5, 10, 15, 20, 30, 60, seconds}, (2, 4), clips.RATES)
            self.reply({"jobs": self.queue.view(finished), "clips": finished, "images": images(),
                        "estimates": {"-".join(map(str, kind)): estimate(*kind, finished) for kind in kinds}})
        elif first == "crop":
            if query.get("mode") not in clips.MODES:
                raise Refused("Unknown quality")
            self.reply(crop_info(query.get("image", ""), query["mode"], query.get("landscape") == "1"))
        elif first == "image":
            self.send_file(inside(clips.INPUTS, name, images))
        elif first == "video":
            self.send_file(clip_file(name), download="download" in url.query)
        elif first == "poster":
            self.send_file(poster(name))
        else:
            raise Refused("No such page", 404)

    def body(self, limit):
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError as error:
            raise Refused("Missing length", 411) from error
        if not 0 <= length <= limit:
            raise Refused(f"The file is larger than {limit // 1024 // 1024} MB", 413)
        return self.rfile.read(length)

    def post(self):
        url = urlsplit(self.path)
        parts = unquote(url.path).strip("/").split("/")
        if parts == ["upload"]:
            name = parse_qs(url.query).get("name", ["image"])[0]
            self.reply({"image": save_upload(name, self.body(MAX_UPLOAD))})
            return
        data = self.body(100_000)
        if parts == ["clips"]:
            try:
                order = read_order(json.loads(data))
            except (ValueError, AttributeError) as error:
                raise Refused("The form could not be read") from error
            self.queue.add(order)
        elif len(parts) == 2 and parts[0] == "cancel" and parts[1].isdigit():
            self.queue.cancel(int(parts[1]))
        elif len(parts) == 2 and parts[0] == "reveal":
            subprocess.run(["open", "-R", str(clip_file(parts[1]))], check=False)
        elif len(parts) == 2 and parts[0] == "trash":
            video = clip_file(parts[1])
            files = [f for f in (video, video.with_suffix(".json")) if f.exists()]
            if subprocess.run(["/usr/bin/trash", *map(str, files)], capture_output=True).returncode != 0:
                raise Refused("The clip could not be moved to the Trash", 500)
            (POSTERS / f"{video.stem}.jpg").unlink(missing_ok=True)
        else:
            raise Refused("No such page", 404)
        self.reply({"ok": True})


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exception(), OSError):  # OSError: the browser closed the connection
            super().handle_error(request, client_address)


def already_running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1) as answer:
            return json.load(answer).get("app") == "fastmetal"
    except (OSError, ValueError):
        return False


def main(argv):
    show = "--no-open" not in argv
    for port in range(PORT, PORT + 10):
        url = f"http://localhost:{port}"
        if already_running(port):
            print(f"Already running at {url}")
            break
        try:
            server = Server(("127.0.0.1", port), Handler)
        except OSError:
            continue  # taken by another program
        Handler.queue = Queue()
        print(f"FastMetal is at {url} (Ctrl-C to quit)", flush=True)
        if show:
            subprocess.run(["open", url], check=False)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            Handler.queue.cancel_all()
            time.sleep(0.5)  # lets the running clip's connection close, which cancels it
            print("\nStopped")
        return
    else:
        sys.exit(f"Ports {PORT} to {PORT + 9} are all in use")
    if show:
        subprocess.run(["open", url], check=False)
