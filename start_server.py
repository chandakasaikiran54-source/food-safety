"""Unified production launcher starting the Python TFLite service and Express web backend."""

import os
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
AI_SERVICE_DIR = REPO_ROOT / "ai-service"
BACKEND_DIR = REPO_ROOT / "backend"


def wait_for_ai_health(port: str, timeout_s: float = 20.0) -> None:
    url = f"http://127.0.0.1:{port}/api/health"
    deadline = time.time() + timeout_s
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.time() < deadline:
        try:
            with opener.open(url, timeout=2) as resp:
                if resp.status in (200, 503):
                    print(f"[launcher] AI service ready at {url} (HTTP {resp.status})", flush=True)
                    return
        except urllib.error.HTTPError as http_err:
            if http_err.code == 503:
                print(f"[launcher] AI service responded 503 at {url}; continuing startup", flush=True)
                return
        except Exception:
            pass
        time.sleep(0.3)
    print(f"[launcher] Warning: AI service did not answer {url} within {timeout_s}s", flush=True)


def build_ai_command(ai_port: str) -> tuple[list[str], dict[str, str]]:
    env = os.environ.copy()
    env["PORT"] = ai_port
    env["HOST"] = "127.0.0.1"
    env["FOODSAFE_MANAGED_BY_LAUNCHER"] = "1"
    env.setdefault(
        "BIRYANI_TFLITE_PATH",
        str(REPO_ROOT / "biryani_classifier" / "biryani_classifier.tflite"),
    )
    env.setdefault(
        "BIRYANI_METADATA_PATH",
        str(REPO_ROOT / "biryani_classifier" / "metadata.json"),
    )

    gunicorn_bin = shutil.which("gunicorn")
    if gunicorn_bin and os.name != "nt":
        cmd = [
            gunicorn_bin,
            "--chdir",
            str(AI_SERVICE_DIR),
            "--workers",
            "1",
            "--threads",
            "4",
            "--timeout",
            "120",
            "--bind",
            f"127.0.0.1:{ai_port}",
            "web_app:app",
        ]
    else:
        cmd = [sys.executable, "-u", str(AI_SERVICE_DIR / "web_app.py")]
    return cmd, env


def build_backend_command(public_port: str, ai_port: str) -> tuple[list[str], dict[str, str]]:
    node_bin = shutil.which("node")
    if not node_bin:
        raise RuntimeError("Node.js binary ('node') not found in PATH.")

    env = os.environ.copy()
    env["PORT"] = public_port
    env["HOST"] = "0.0.0.0"
    env["AI_SERVICE_URL"] = f"http://127.0.0.1:{ai_port}/analyze"
    no_proxy_entries = [x.strip() for x in env.get("NO_PROXY", "").split(",") if x.strip()]
    for host in ("127.0.0.1", "localhost"):
        if host not in no_proxy_entries:
            no_proxy_entries.append(host)
    env["NO_PROXY"] = ",".join(no_proxy_entries)
    env["no_proxy"] = env["NO_PROXY"]
    return [node_bin, "server.js"], env


def terminate_process(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=5)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def main() -> int:
    public_port = os.environ.get("PORT", "5000")
    ai_port = os.environ.get("AI_SERVICE_PORT", "8000")
    if ai_port == public_port:
        ai_port = str(int(public_port) + 1)

    ai_cmd, ai_env = build_ai_command(ai_port)
    backend_cmd, backend_env = build_backend_command(public_port, ai_port)

    print(f"[launcher] Starting Python TFLite service on 127.0.0.1:{ai_port}...", flush=True)
    ai_proc = subprocess.Popen(ai_cmd, cwd=str(REPO_ROOT), env=ai_env)
    wait_for_ai_health(ai_port)

    print(f"[launcher] Starting Node Express backend on 0.0.0.0:{public_port}...", flush=True)
    backend_proc = subprocess.Popen(backend_cmd, cwd=str(BACKEND_DIR), env=backend_env)

    stop_requested = False

    def handle_signal(_signum, _frame):
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    try:
        while not stop_requested:
            ai_code = ai_proc.poll()
            be_code = backend_proc.poll()
            if ai_code is not None:
                print(f"[launcher] AI service exited unexpectedly with code {ai_code}", flush=True)
                return ai_code or 1
            if be_code is not None:
                print(f"[launcher] Express backend exited unexpectedly with code {be_code}", flush=True)
                return be_code or 1
            time.sleep(0.5)
    finally:
        terminate_process(backend_proc)
        terminate_process(ai_proc)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
