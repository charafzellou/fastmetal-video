# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the worker, clips.py and the web page. No models needed: .venv/bin/python -m pytest"""
import http.client
import io
import json
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import pytest
from PIL import Image

import clips
import web
import worker

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def folders(tmp_path, monkeypatch):
    for name in ("INPUTS", "OUTPUTS", "LOGS"):
        folder = tmp_path / name.lower()
        folder.mkdir()
        monkeypatch.setattr(clips, name, folder)
    monkeypatch.setattr(web, "POSTERS", tmp_path / "posters")
    monkeypatch.setattr(clips, "find_faces", lambda image: "")
    Image.new("RGB", (300, 400), "gray").save(clips.INPUTS / "photo.jpg")
    return tmp_path


def wait_for(condition, seconds=5):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


# ---------------------------------------------------------------- worker


class FakeGenerator:
    """Stands in for the real generator; behaves according to its first argument."""

    def __init__(self):
        self.ran = []
        self.gate = threading.Event()

    def main(self):
        import sys

        kind = sys.argv[1]
        self.ran.append(sys.argv[2])
        if kind == "refuse":
            print("usage: x\ngenerate.py: error: bad flag", file=sys.stderr)
            raise SystemExit(2)
        if kind == "crash":
            raise RuntimeError("GPU lost")
        for step in range(4):
            self.report_progress(step, 4)
            if kind == "slow":
                self.gate.wait(0.1)


@pytest.fixture
def running(monkeypatch):
    """A worker in this process. Socket paths must be short, so not in tmp_path."""
    folder = Path(tempfile.mkdtemp(prefix="fm", dir="/tmp"))
    monkeypatch.setattr(worker, "SOCKET", folder / "s")
    monkeypatch.setattr(worker, "load_generator", lambda: running.generator)
    running.generator = FakeGenerator()
    running.started = []

    def start():
        thread = threading.Thread(target=worker.serve, daemon=True)
        thread.start()
        running.started.append(thread)
        wait_for(worker.SOCKET.exists)

    monkeypatch.setattr(worker, "ensure_running", lambda: None if worker.ask("status") else start())
    running.folder = folder
    yield running
    running.generator.gate.set()
    worker.ask("stop")
    shutil.rmtree(folder)


def go(kind, name="a", **options):
    worker.run([kind, name], running.folder / f"{name}.log", **options)


def test_worker_reports_progress(running):
    events = []
    go("ok", on_event=events.append)
    assert events[0] == {"event": "started"}
    assert [e["done"] for e in events[1:]] == [0, 1, 2, 3]


def test_worker_explains_a_refused_flag_and_keeps_running(running):
    with pytest.raises(worker.ClipFailed, match="^bad flag$"):
        go("refuse")
    go("ok")
    assert len(running.started) == 1


def test_worker_is_replaced_after_a_crash(running):
    with pytest.raises(worker.ClipFailed, match="GPU lost"):
        go("crash")
    go("ok")
    assert len(running.started) == 2


def test_status_answers_during_a_clip_and_cancelling_stops_it(running):
    cancel, result = threading.Event(), []

    def client():
        try:
            go("slow", cancelled=cancel)
        except worker.Cancelled:
            result.append("cancelled")

    thread = threading.Thread(target=client)
    thread.start()
    wait_for(lambda: (worker.ask("status") or {}).get("busy"))
    cancel.set()
    thread.join(5)
    assert result == ["cancelled"]
    wait_for(lambda: not worker.ask("status")["busy"])
    go("ok", "b")


def test_stop_cancels_running_and_waiting_clips(running):
    results = []

    def client(name):
        try:
            go("slow", name)
            results.append("made")
        except worker.Cancelled:
            results.append("cancelled")

    threads = [threading.Thread(target=client, args=(n,)) for n in "ab"]
    for thread in threads:
        thread.start()
    wait_for(lambda: (worker.ask("status") or {}).get("waiting") == 1)
    worker.ask("stop")
    for thread in threads:
        thread.join(5)
    assert results == ["cancelled", "cancelled"]
    assert len(running.generator.ran) == 1


def test_code_change_restarts_the_worker_after_accepted_clips(running, monkeypatch):
    first = threading.Thread(target=go, args=("slow", "a"))
    first.start()
    wait_for(lambda: (worker.ask("status") or {}).get("busy"))
    monkeypatch.setattr(worker, "code_version", lambda: "new")
    go("ok", "b")
    first.join(5)
    assert running.generator.ran == ["a", "b"]
    assert len(running.started) == 2


def test_socket_path_fits_however_deep_the_folder_is():
    for root in (Path("/Users/me/fastmetal-video"), Path("/Users/me") / "deep folder" / ("x" * 200)):
        assert len(bytes(worker.socket_path(root))) < 104
    assert worker.socket_path(Path("/a" * 60)) != worker.socket_path(Path("/b" * 60))


def test_worker_that_cannot_start_says_why(running, monkeypatch, tmp_path):
    (tmp_path / "logs").mkdir()
    (tmp_path / "logs/worker.log").write_text("Traceback\nImportError: no such module\n")
    monkeypatch.setattr(worker, "ROOT", tmp_path)
    monkeypatch.setattr(worker, "request", lambda *_: {"stale": True})
    with pytest.raises(worker.ClipFailed, match="ImportError: no such module"):
        go("ok")


def test_requirements_do_not_hide_fastvideo_examples():
    """Packages that install a top-level "examples" break the worker; FastVideo's folder has no __init__.py."""
    from importlib.metadata import distributions

    wanted = {line.split("==")[0] for line in (ROOT / "requirements.txt").read_text().splitlines() if "==" in line}
    guilty = [d.name for d in distributions() if d.name.lower().replace("_", "-") in wanted
              and any(str(f).startswith("examples/") for f in d.files or [])]
    assert guilty == []


def test_worker_survives_garbage(running):
    import socket

    go("ok")
    for junk in (b"not json\n", b"{}\n", b"[1]\n", b""):
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(worker.SOCKET))
            s.sendall(junk)
    go("ok", "b")
    assert len(running.started) == 1


# ---------------------------------------------------------------- clips


def test_parse_accepts_words_in_any_order(folders):
    clip, takes = clips.parse([str(clips.INPUTS / "photo.jpg"), "hi", "x3", "30s", "landscape", "full", "free", "--fps", "12", "--seed=9"])
    assert (clip.mode, clip.seconds, clip.landscape, clip.free, clip.seed, takes) == ("full", 30, True, True, 9, 3)
    assert clip.extra == ("--fps", "12")


@pytest.mark.parametrize("words, message", [
    (["", "10s"], "empty"), ([" | ", "10s"], "empty"), (["a | b"], "longer clip"), (["a", "3s"], "between 5 and"),
    (["a", "900s"], "between 5 and"), (["a", "fsat"], "Unknown option"), (["a", "--seed", "x"], "--seed"),
    (["a", "free"], "free needs"), (["a", "50fps"], "frame rate"), (["a", "best", "rife4"], "every frame"), (["a", "--image-focus", "1,1,0,0"], "area"),
])
def test_mistakes_are_explained(folders, words, message):
    with pytest.raises(clips.ClipError, match=message):
        clips.parse([str(clips.INPUTS / "photo.jpg"), *words])[0].check()


def test_unreadable_images_are_explained(folders):
    good = (clips.INPUTS / "photo.jpg").read_bytes()
    (clips.INPUTS / "cut.jpg").write_bytes(good[:len(good) // 2])
    for name, message in (("cut.jpg", "Cannot read"), ("missing.jpg", "No such image")):
        with pytest.raises(clips.ClipError, match=message):
            clips.image_size(clips.INPUTS / name)


def test_prompts_that_look_like_flags_reach_the_generator(folders, monkeypatch):
    monkeypatch.setattr(clips, "tool", lambda *_: Path("vtpost"))
    arguments = clips.Clip(clips.INPUTS / "photo.jpg", "--help me").arguments("n", "")
    assert "--prompt=--help me" in arguments and "--image-focus=" in arguments


def test_names_are_never_shared(folders):
    clip, names = clips.Clip(clips.INPUTS / "photo.jpg", "x"), []
    threads = [threading.Thread(target=lambda: names.append(clips.reserve_name(clip))) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(set(names)) == 20
    assert all(web.CLIP_NAME.search(name) for name in names)


def test_dragging_the_crop_gives_exactly_that_area():
    for size, target in (((2560, 3840), (960, 544)), ((4000, 1000), (544, 960)), ((1280, 1664), (544, 960))):
        x0, y0, x1, y1 = clips.crop.crop_window(size, target, [])
        for share in (0, 0.3, 1):
            left, top = share * (1 - (x1 - x0)), share * (1 - (y1 - y0))
            box = (left, top, left + x1 - x0, top + y1 - y0)
            text = ",".join(f"{v:.5f}" for v in box)
            assert clips.crop.crop_window(size, target, clips.crop.parse_boxes(text)) == pytest.approx(box, abs=2e-4)


# ---------------------------------------------------------------- vtpost


@pytest.mark.parametrize("scale, size", [(1, (544, 960)), (2, (1088, 1920))])
def test_vtpost_writes_every_frame(tmp_path, scale, size):
    import av
    import numpy as np

    frames = np.random.default_rng(0).integers(0, 255, (1, 960, 544, 4), np.uint8).repeat(10, 0)
    command = [clips.tool("vtpost", "main.swift"), 544, 960, 48, scale, *size, tmp_path / "a.mp4", 16]
    subprocess.run([str(c) for c in command], input=frames.tobytes(), check=True, capture_output=True)
    with av.open(str(tmp_path / "a.mp4")) as video:
        stream = video.streams.video[0]
        assert (stream.codec_context.width, stream.codec_context.height, stream.base_rate) == (*size, 48)
        assert sum(1 for _ in video.decode(stream)) == 10


@pytest.mark.parametrize("data, message", [(b"", "no frames"), (bytes(544 * 960 * 4 + 5), "inside a frame")])
def test_vtpost_refuses_incomplete_input(tmp_path, data, message):
    command = [clips.tool("vtpost", "main.swift"), 544, 960, 24, 1, 544, 960, tmp_path / "a.mp4"]
    result = subprocess.run([str(c) for c in command], input=data, capture_output=True)
    assert result.returncode != 0 and message in result.stderr.decode()


# ---------------------------------------------------------------- web page


@pytest.fixture
def site(folders):
    """The web server with a fake clips.make()."""
    site.made, site.gate, site.fail = [], threading.Event(), False

    def make(clip, on_event, cancelled):
        on_event({"event": "started"})
        on_event({"event": "progress", "done": 1, "total": 2})
        while not site.gate.wait(0.01):
            if cancelled.is_set():
                raise worker.Cancelled
        if site.fail:
            raise worker.ClipFailed("GPU lost")
        site.made.append(clip)

    server = web.Server(("127.0.0.1", 0), web.Handler)
    web.Handler.queue = web.Queue(make)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
        connection.request(method, path, body, {"X-FastMetal": "1", **(headers or {})})
        answer = connection.getresponse()
        data = answer.read()
        connection.close()
        return answer, json.loads(data) if answer.getheader("Content-Type") == "application/json" else data

    site.ask = ask
    site.state = lambda: ask("GET", "/state")[1]
    yield site
    site.gate.set()
    server.shutdown()
    server.server_close()


ORDER = {"image": "photo.jpg", "prompt": "hi", "mode": "fast", "seconds": 5, "takes": 1, "seed": 5, "focus": None}


def add_clip(name="photo_fast_20260101_000000_seed5", **changes):
    (clips.OUTPUTS / f"{name}.mp4").write_bytes(bytes(range(200)))
    details = {"image": str(clips.INPUTS / "photo.jpg"), "prompt": "hi", "seed": 5, "width": 544, "height": 960,
               "wall_total_s": 12.0} | changes
    (clips.OUTPUTS / f"{name}.json").write_text(json.dumps(details))
    return f"{name}.mp4"


def test_order_runs_every_take_with_its_own_seed(site):
    assert site.ask("POST", "/clips", json.dumps(ORDER | {"takes": 3}))[0].status == 200
    assert [j["state"] for j in site.state()["jobs"]] == ["running", "waiting", "waiting"]
    site.gate.set()
    wait_for(lambda: len(site.made) == 3 and not site.state()["jobs"])
    assert [clip.seed for clip in site.made] == [5, 6, 7]


def test_failed_clip_is_shown_and_does_not_block_the_next(site):
    site.fail = True
    site.gate.set()
    site.ask("POST", "/clips", json.dumps(ORDER | {"takes": 2}))
    wait_for(lambda: [j["state"] for j in site.state()["jobs"]] == ["failed", "failed"])
    job = site.state()["jobs"][0]
    assert job["error"] == "GPU lost"
    site.ask("POST", f"/cancel/{job['id']}")
    assert len(site.state()["jobs"]) == 1


def test_cancel_running_and_waiting(site):
    site.ask("POST", "/clips", json.dumps(ORDER | {"takes": 2}))
    for job in reversed(site.state()["jobs"]):
        assert site.ask("POST", f"/cancel/{job['id']}")[0].status == 200
    wait_for(lambda: not site.state()["jobs"])
    assert site.made == []
    assert site.ask("POST", "/cancel/999")[0].status == 404


@pytest.mark.parametrize("change", [
    {"image": "../secret.jpg"}, {"image": "none.jpg"}, {"prompt": " "}, {"mode": "x"}, {"seconds": 4}, {"seconds": "x"},
    {"fps": 25}, {"fps": "x"}, {"factor": 3}, {"factor": 4, "mode": "best"}, {"takes": 0}, {"takes": 99}, {"seed": -1}, {"seed": "x"}, {"prompt": "a | b"}, {"focus": "1,2"}, {"focus": "a,b,c,d"},
])
def test_bad_orders_are_refused_with_a_reason(site, change):
    answer, data = site.ask("POST", "/clips", json.dumps(ORDER | change))
    assert answer.status in (400, 404) and data["error"]
    assert site.state()["jobs"] == []


@pytest.mark.parametrize("body", ["", "[]", "null", "{", "3"])
def test_broken_requests_are_refused(site, body):
    assert site.ask("POST", "/clips", body)[0].status == 400


def test_other_sites_cannot_use_the_server(site):
    assert site.ask("GET", "/state", headers={"Host": "evil.example"})[0].status == 403
    assert site.ask("POST", "/clips", json.dumps(ORDER), headers={"X-FastMetal": ""})[0].status == 403


def test_only_clips_and_inputs_are_served(site):
    (clips.OUTPUTS / "other.mp4").write_bytes(b"x")
    (clips.INPUTS / "notes.txt").write_text("private")
    (clips.INPUTS / "link.jpg").symlink_to("/etc/hosts")
    for path in ("/video/other.mp4", "/video/..%2finputs%2fphoto.jpg", "/image/notes.txt", "/image/link.jpg",
                 "/image/..%2f..%2fweb.py", "/image/", "/video/.x", "/web.py"):
        assert site.ask("GET", path)[0].status == 404, path


def test_video_ranges(site):
    name = add_clip()
    whole = bytes(range(200))
    for header, status, expected in ((None, 200, whole), ("bytes=0-", 206, whole), ("bytes=10-19", 206, whole[10:20]),
                                     ("bytes=-5", 206, whole[-5:]), ("bytes=190-900", 206, whole[190:]),
                                     ("bytes=200-", 416, b""), ("junk", 200, whole)):
        answer, data = site.ask("GET", f"/video/{name}", headers={"Range": header} if header else None)
        assert (answer.status, data if status != 416 else b"") == (status, expected), header


def test_gallery_skips_unfinished_and_unrelated_files(site):
    good = add_clip()
    add_clip("bench_other")
    (clips.OUTPUTS / "photo_fast_20260101_000001_seed5.mp4").write_bytes(b"x")
    add_clip("photo_fast_20260101_000002_seed5")
    (clips.OUTPUTS / "photo_fast_20260101_000002_seed5.json").write_text('{"half')
    state = site.state()
    assert [clip["name"] for clip in state["clips"]] == [good]
    assert state["estimates"]["fast-5-2-24"] == 12
    assert state["estimates"]["fast-5-4-24"] < 12 < state["estimates"]["fast-5-2-64"]


def test_rate_and_interpolation_reach_the_generator_and_the_gallery(site, monkeypatch):
    monkeypatch.setattr(clips, "tool", lambda *_: Path("vtpost"))
    site.gate.set()
    site.ask("POST", "/clips", json.dumps(ORDER | {"fps": 48, "factor": 4, "seconds": 10}))
    wait_for(lambda: site.made)
    name = clips.reserve_name(site.made[0])
    arguments = site.made[0].arguments(name, "")
    assert arguments[arguments.index("--fast-factor") + 1] == "4" and arguments[arguments.index("--output-fps") + 1] == "48"
    add_clip(name, output_fps=48, fast_factor=4)
    clip = site.state()["clips"][0]
    assert (clip["mode"], clip["seconds"], clip["fps"], clip["factor"]) == ("fast", 10, 48, 4)
    plain = clips.Clip(clips.INPUTS / "photo.jpg", "x").arguments("n", "")
    assert "--fast-factor" not in plain and "--output-fps" not in plain


def test_upload(site):
    def send(name, data):
        return site.ask("POST", f"/upload?name={name}", data)

    buffer = io.BytesIO()
    Image.new("RGB", (200, 200), "red").save(buffer, "PNG")
    first = send("..%2F..%2Fmy%20pic.png", buffer.getvalue())[1]["image"]
    assert first.startswith("my-pic-") and (clips.INPUTS / first).is_file()
    assert send("again.png", buffer.getvalue())[1]["image"] == first
    buffer = io.BytesIO()
    Image.new("RGB", (200, 200), "blue").save(buffer, "TIFF")
    assert send("scan.tiff", buffer.getvalue())[1]["image"].endswith(".jpg")
    for data in (b"", b"not an image", b"GIF89a"):
        answer, reply = send("x.jpg", data)
        assert answer.status == 400 and reply["error"]
    assert not [f for f in clips.INPUTS.iterdir() if f.name.startswith(".")]


def test_upload_limit(site, monkeypatch):
    monkeypatch.setattr(web, "MAX_UPLOAD", 10)
    assert site.ask("POST", "/upload?name=x.jpg", b"12345678901")[0].status == 413


def test_crop_uses_the_generators_rules(site):
    data = site.ask("GET", "/crop?image=photo.jpg&mode=fast&landscape=1")[1]
    assert data["window"] == pytest.approx(clips.crop.crop_window((300, 400), (960, 544), []))
    assert site.ask("GET", "/crop?image=photo.jpg&mode=x")[0].status == 400
