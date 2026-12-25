#!/usr/bin/env python3
"""Temporary stock-Mirai process duty limiter; not a hardware GPU or TPS cap."""
import argparse
import http.client
import math
import os
import shutil
import signal
import socket
import subprocess
import sys
import time


def serve(args):
    if not shutil.which(args.mirai):
        raise RuntimeError("Mirai CLI not found; pass --mirai /path/to/mirai")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.25)
        if sock.connect_ex(("127.0.0.1", args.port)) == 0:
            raise RuntimeError(f"Port {args.port} is already in use; stop the existing server first")

    stopping = False

    def stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    child = subprocess.Popen(
        [args.mirai, "server", "--model", args.model, "--host", "127.0.0.1",
         "--port", str(args.port)], start_new_session=True
    )
    paused = False

    def send(sig):
        try:
            os.kill(child.pid, sig)
        except ProcessLookupError:
            pass

    def sleep_until(deadline):
        while not stopping and child.poll() is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            time.sleep(min(remaining, 0.05))

    try:
        # Do not interrupt model loading. Only pace this newly spawned child.
        deadline = time.monotonic() + args.startup_timeout
        while not stopping and child.poll() is None:
            conn = http.client.HTTPConnection("127.0.0.1", args.port, timeout=0.5)
            try:
                conn.request("GET", "/v1/models")
                if conn.getresponse().status == 200:
                    break
            except (OSError, http.client.HTTPException):
                pass
            finally:
                conn.close()
            if time.monotonic() >= deadline:
                raise RuntimeError("Mirai server did not become ready before timeout")
            sleep_until(time.monotonic() + 0.2)

        print(f"Mirai duty limiter: PID {child.pid}; {args.duty:g}% runnable; "
              f"period {args.period_ms:g} ms. Ctrl-C stops Mirai.", flush=True)
        period = args.period_ms / 1000.0
        on = period * args.duty / 100.0
        off = period - on
        while not stopping and child.poll() is None:
            sleep_until(time.monotonic() + on)
            if stopping or child.poll() is not None:
                break
            if off > 0:
                send(signal.SIGSTOP)
                paused = True
                sleep_until(time.monotonic() + off)
                send(signal.SIGCONT)
                paused = False
        if child.poll() is not None:
            return child.returncode
        return 0
    finally:
        # Never intentionally leave a stopped child behind during normal exit.
        if paused:
            send(signal.SIGCONT)
        if child.poll() is None:
            send(signal.SIGTERM)
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", default="trymirai/Qwen4-35B-A3B-S")
    p.add_argument("--port", type=int, default=8001)
    p.add_argument("--mirai", default="mirai")
    p.add_argument("--duty", type=float, default=40, help="Runnable time percentage (1–100; default 40)")
    p.add_argument("--period-ms", type=float, default=200)
    p.add_argument("--startup-timeout", type=float, default=600)
    a = p.parse_args()
    if not (1 <= a.port <= 65535 and math.isfinite(a.duty) and 1 <= a.duty <= 100
            and math.isfinite(a.period_ms) and 50 <= a.period_ms <= 1000
            and math.isfinite(a.startup_timeout) and 0 < a.startup_timeout <= 3600):
        p.error("Invalid port, duty, period, or startup timeout")
    try:
        return serve(a)
    except (OSError, RuntimeError) as exc:
        print(f"mirai-duty: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
