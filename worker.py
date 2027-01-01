# Copyright (C) 2027 Charaf Zellou
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Keeps the models loaded between clips.

  worker.py stop | status

Other programs call run(). The worker calls the generator's own main() with its model loaders
memoized, so a clip is the same as one from a fresh process. Clips run one at a time, in order.

A clip is cancelled when the program that asked for it goes away. The worker exits after
IDLE_MINUTES without work, which frees its memory, and is replaced when the code changes or
after an unexpected error.
"""
import contextlib
import fcntl
import gc
import hashlib
import json
import os
import pwd
import queue
import socket
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT / "FastVideo"
GENERATOR = REPO / "examples/inference/basic/mlx_wan22_generate.py"
IDLE_MINUTES = float(os.environ.get("FASTMETAL_IDLE_MINUTES", 15))


def socket_path(root):
    """In .cache, or in the user's Caches folder when that path is too long for macOS (104 bytes)."""
    path = root / ".cache/worker.sock"
    if len(os.fsencode(path)) < 100:
        return path
    name = hashlib.sha256(os.fsencode(root)).hexdigest()[:12]
    return Path(pwd.getpwuid(os.getuid()).pw_dir) / f"Library/Caches/fastmetal-{name}.sock"


SOCKET = socket_path(ROOT)


class ClipFailed(Exception):
    pass


class Cancelled(Exception):
    pass


def code_version():
    files = [Path(__file__).resolve(), *GENERATOR.parent.glob("mlx_wan*.py"),
             *(REPO / "fastvideo/mlx_runtime").glob("*.py")]
    return hashlib.sha256(repr([(str(f), f.stat().st_mtime_ns) for f in sorted(files)]).encode()).hexdigest()


def send(connection, message):
    connection.sendall(json.dumps(message).encode() + b"\n")


# ---------------------------------------------------------------- client


def request(message, on_event=None, cancelled=None):
    """Send ``message`` and return the final reply. Raises OSError if the worker is not there."""
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(SOCKET))
        send(s, message)
        s.settimeout(0.3)
        buffer, started = b"", False
        while True:
            if cancelled is not None and cancelled.is_set():
                raise Cancelled  # closing the connection tells the worker
            try:
                data = s.recv(65536)
            except TimeoutError:
                continue
            except ConnectionResetError:
                data = b""
            if not data:
                if started:
                    raise ClipFailed("The worker stopped during the clip, see logs/worker.log")
                return {"stale": True}
            buffer += data
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                event = json.loads(line)
                if "event" not in event:
                    return event
                started = True
                if on_event:
                    on_event(event)


def ensure_running():
    (ROOT / "logs").mkdir(exist_ok=True)
    home = ROOT / ".cache/home"
    home.mkdir(parents=True, exist_ok=True)
    with open(ROOT / ".cache/worker.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with contextlib.suppress(OSError), socket.socket(socket.AF_UNIX) as s:
            s.connect(str(SOCKET))
            return
        env = {**os.environ, "HOME": str(home), "HF_HOME": str(ROOT / ".cache/huggingface"), "PYTHONPATH": str(REPO)}
        with open(ROOT / "logs/worker.log", "w") as log:
            process = subprocess.Popen([ROOT / ".venv/bin/python", __file__, "serve"], cwd=REPO, env=env, stdout=log,
                                       stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and process.poll() is None:
            with contextlib.suppress(OSError), socket.socket(socket.AF_UNIX) as s:
                s.connect(str(SOCKET))
                return
            time.sleep(0.1)
        raise ClipFailed("The worker did not start, see logs/worker.log")


def run(args, log, on_event=None, cancelled=None):
    """Make one clip with the generator's ``args``. Raises ClipFailed or Cancelled.

    ``on_event`` receives {"event": "started"} and {"event": "progress", "done": n, "total": n}.
    """
    for _ in range(5):
        ensure_running()
        try:
            reply = request({"op": "run", "version": code_version(), "log": str(log), "args": args}, on_event, cancelled)
        except OSError:  # the worker was just shutting down
            continue
        if reply.get("stale"):
            continue
        if reply.get("cancelled"):
            raise Cancelled
        if not reply["ok"]:
            raise ClipFailed(reply.get("error") or "The clip failed")
        return
    lines = (ROOT / "logs/worker.log").read_text(errors="replace").strip().splitlines()
    raise ClipFailed(f"The worker cannot start, see logs/worker.log. It ends with: {lines[-1] if lines else 'nothing'}")


def ask(op):
    """``status`` or ``stop``; None when no worker is running."""
    try:
        reply = request({"op": op})
    except OSError:
        return None
    return None if reply.get("stale") else reply


# ---------------------------------------------------------------- server


class Job:
    def __init__(self, args, log):
        self.args, self.log = args, log
        self.events = queue.Queue()
        self.cancel = threading.Event()


def memoize(function):
    cache = {}

    def wrapper(*args, **kwargs):
        key = repr((args, sorted(kwargs.items())))
        if key not in cache:
            cache[key] = function(*args, **kwargs)
        return cache[key]

    return wrapper


def load_generator():
    from diffusers import AutoencoderKLWan
    from transformers import AutoTokenizer, UMT5EncoderModel

    import examples.inference.basic.mlx_wan22_generate as generator
    from fastvideo.mlx_runtime import wan22

    for cls in (AutoTokenizer, UMT5EncoderModel, AutoencoderKLWan):
        cls.from_pretrained = staticmethod(memoize(cls.from_pretrained))
    wan22.mlx_wan22_dit_from_mlx_checkpoint = memoize(wan22.mlx_wan22_dit_from_mlx_checkpoint)
    return generator


def last_error(log):
    """The argparse message at the end of a log, if there is one."""
    lines = [line for line in Path(log).read_text(errors="replace").splitlines() if "error:" in line]
    return lines[-1].split("error:", 1)[1].strip() if lines else ""


class Worker:
    """One thread per connection; the clips themselves run in the main thread, as Metal work must stay in one."""

    def __init__(self, generator):
        self.generator = generator
        self.version = code_version()
        self.jobs = queue.Queue()
        self.lock = threading.Lock()
        self.closing = False
        self.drained = threading.Event()
        self.current = None
        self.finished = 0

    def accept(self, listener):
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=self.handle, args=(connection,)).start()

    def handle(self, connection):
        with connection, contextlib.suppress(OSError):  # OSError: the client went away
            connection.settimeout(10)
            try:
                message = json.loads(connection.makefile().readline())
                op = message["op"]
            except (ValueError, KeyError, TypeError):
                return
            connection.settimeout(None)
            if op == "status":
                waiting = self.jobs.qsize()
                send(connection, {"ok": True, "pid": os.getpid(), "jobs": self.finished, "waiting": waiting,
                                  "busy": self.current is not None})
            elif op == "stop":
                with self.lock:
                    self.closing = True
                    for job in [self.current, *self.jobs.queue]:
                        if job:
                            job.cancel.set()
                    self.jobs.put(None)
                self.drained.wait()
                send(connection, {"ok": True})
            elif op == "run":
                job = Job(message["args"], message["log"])
                with self.lock:
                    if message["version"] != self.version and not self.closing:
                        self.closing = True  # finish the clips already accepted, then make way
                        self.jobs.put(None)
                    accepted = not self.closing
                    if accepted:
                        self.jobs.put(job)
                if accepted:
                    self.follow(connection, job)
                else:
                    self.drained.wait()
                    send(connection, {"stale": True})

    def follow(self, connection, job):
        """Pass a job's events to its client; cancel the job if the client disappears."""
        try:
            while True:
                try:
                    event = job.events.get(timeout=0.3)
                except queue.Empty:
                    with contextlib.suppress(BlockingIOError):
                        if connection.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT) == b"":
                            raise ConnectionResetError from None
                    continue
                send(connection, event)
                if "event" not in event:
                    return
        except OSError:
            job.cancel.set()

    def execute(self, job):
        """Run one clip. Returns the final reply and whether the worker is still healthy."""

        def progress(done, total):
            if job.cancel.is_set():
                raise Cancelled
            job.events.put({"event": "progress", "done": done, "total": total})

        self.generator.report_progress = progress
        sys.argv = [str(GENERATOR), *job.args]
        with open(job.log, "a") as log, contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            try:
                self.generator.main()
                return {"ok": True}, True
            except Cancelled:
                print("cancelled")
                return {"cancelled": True}, True
            except SystemExit as error:
                log.flush()
                message = error.code if isinstance(error.code, str) else last_error(job.log)
                return {"ok": error.code in (None, 0), "error": message}, True
            except BaseException as error:
                traceback.print_exc()
                return {"ok": False, "error": f"{type(error).__name__}: {error}"}, False

    def loop(self):
        while True:
            try:
                job = self.jobs.get(timeout=IDLE_MINUTES * 60)
            except queue.Empty:
                with self.lock:
                    if not self.jobs.empty():
                        continue
                    self.closing = True
                return
            if job is None:
                return
            if job.cancel.is_set():
                job.events.put({"cancelled": True})
                continue
            self.current = job
            job.events.put({"event": "started"})
            awake = subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())])
            try:
                reply, healthy = self.execute(job)
            finally:
                awake.terminate()
                awake.wait()
            self.current = None
            self.finished += 1
            if not healthy:
                # Leftover GPU state could spoil later clips, so hand them to a new process.
                with self.lock:
                    self.closing = True
                    while not self.jobs.empty():
                        waiting = self.jobs.get()
                        if waiting:
                            waiting.events.put({"stale": True})
                job.events.put(reply)
                return
            job.events.put(reply)
            gc.collect()


def serve():
    SOCKET.unlink(missing_ok=True)
    listener = socket.socket(socket.AF_UNIX)
    listener.bind(str(SOCKET))
    listener.listen(64)
    worker = Worker(load_generator())
    threading.Thread(target=worker.accept, args=(listener,), daemon=True).start()
    try:
        worker.loop()
    finally:
        worker.closing = True
        SOCKET.unlink(missing_ok=True)  # before the replies, so clients can start a new worker right away
        listener.close()
        worker.drained.set()


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "serve":
        serve()
    elif command == "stop":
        print("stopped" if ask("stop") else "not running")
    elif command == "status":
        reply = ask("status")
        if reply:
            state = f"making a clip, {reply['waiting']} waiting" if reply["busy"] else "idle"
            print(f"running, {state}, pid {reply['pid']}, {reply['jobs']} clips made")
        else:
            print("not running")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
