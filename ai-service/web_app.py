"""Lightweight production Flask server for FoodSafe AI (serves built React SPA + TFLite API)."""

import atexit
import logging
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS
from werkzeug.exceptions import RequestEntityTooLarge

from biryani_tflite_service import get_biryani_tflite_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = REPO_ROOT / "backend"
FRONTEND_DIST_DIR = Path(
    os.environ.get("FRONTEND_DIST_DIR", str(REPO_ROOT / "frontend" / "dist"))
).resolve()

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
CORS(app)

_EXPRESS_LOCK = threading.Lock()
_EXPRESS_PROC: subprocess.Popen | None = None
_EXPRESS_PORT: str | None = None
_EXPRESS_INIT_ERROR: str | None = None
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _express_is_managed_externally() -> bool:
    return (
        os.environ.get("FOODSAFE_MANAGED_BY_LAUNCHER") == "1"
        or os.environ.get("ENABLE_EXPRESS_BRIDGE", "1") != "1"
    )


def _express_internal_port() -> str:
    configured = os.environ.get("EXPRESS_INTERNAL_PORT")
    if configured:
        return configured
    flask_port = os.environ.get("PORT", "8000")
    return "5051" if flask_port == "5050" else "5050"


def _stop_express_bridge() -> None:
    global _EXPRESS_PROC
    proc = _EXPRESS_PROC
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=4)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    _EXPRESS_PROC = None


atexit.register(_stop_express_bridge)


def _probe_express_port(port: str) -> bool:
    url = f"http://127.0.0.1:{port}/api/health/db"
    try:
        with _DIRECT_OPENER.open(url, timeout=1.5) as resp:
            return resp.status in (200, 503)
    except urllib.error.HTTPError as http_err:
        return http_err.code in (200, 503)
    except Exception:
        return False


def _ensure_express_bridge() -> tuple[str | None, str | None]:
    """Start Node Express backend locally when Gunicorn boots web_app:app without start_server.py."""
    global _EXPRESS_PROC, _EXPRESS_PORT, _EXPRESS_INIT_ERROR

    if _express_is_managed_externally():
        return None, "Express is managed outside web_app.py."

    with _EXPRESS_LOCK:
        if _EXPRESS_PROC is not None and _EXPRESS_PROC.poll() is None and _EXPRESS_PORT:
            return _EXPRESS_PORT, None

        server_js = BACKEND_DIR / "server.js"
        express_pkg = BACKEND_DIR / "node_modules" / "express"
        node_bin = shutil.which("node")
        if not server_js.is_file():
            _EXPRESS_INIT_ERROR = "Backend entrypoint backend/server.js is missing."
            return None, _EXPRESS_INIT_ERROR
        if not node_bin:
            _EXPRESS_INIT_ERROR = "Node.js binary ('node') is not installed in this runtime."
            return None, _EXPRESS_INIT_ERROR
        if not express_pkg.exists():
            _EXPRESS_INIT_ERROR = (
                "Express dependencies (backend/node_modules) are missing in this Render build. "
                "Update the Render Build Command to install backend dependencies (`cd backend && npm ci`) "
                "and Start Command to `python start_server.py`."
            )
            return None, _EXPRESS_INIT_ERROR

        port = _express_internal_port()
        env = os.environ.copy()
        env["HOST"] = "127.0.0.1"
        env["PORT"] = port
        flask_port = os.environ.get("PORT", "8000")
        env["AI_SERVICE_URL"] = f"http://127.0.0.1:{flask_port}/analyze"
        no_proxy = [x.strip() for x in env.get("NO_PROXY", "").split(",") if x.strip()]
        for host in ("127.0.0.1", "localhost"):
            if host not in no_proxy:
                no_proxy.append(host)
        env["NO_PROXY"] = ",".join(no_proxy)
        env["no_proxy"] = env["NO_PROXY"]

        logger.info("Starting Express auth/API bridge on 127.0.0.1:%s", port)
        _EXPRESS_PROC = subprocess.Popen([node_bin, "server.js"], cwd=str(BACKEND_DIR), env=env)
        _EXPRESS_PORT = port
        _EXPRESS_INIT_ERROR = None

        deadline = time.time() + 10.0
        while time.time() < deadline:
            if _EXPRESS_PROC.poll() is not None:
                _EXPRESS_INIT_ERROR = (
                    f"Express backend exited during startup with code {_EXPRESS_PROC.returncode}."
                )
                return None, _EXPRESS_INIT_ERROR
            if _probe_express_port(port):
                return port, None
            time.sleep(0.15)

        _EXPRESS_INIT_ERROR = f"Express backend did not respond on 127.0.0.1:{port} in time."
        return None, _EXPRESS_INIT_ERROR


def _proxy_to_express() -> Response:
    port, err = _ensure_express_bridge()
    if not port:
        return jsonify({
            "success": False,
            "status": "AUTH_BACKEND_UNAVAILABLE",
            "message": err or "Authentication backend is unavailable in this deployment.",
        }), 503

    target_url = f"http://127.0.0.1:{port}{request.path}"
    if request.query_string:
        target_url = f"{target_url}?{request.query_string.decode('utf-8', errors='replace')}"

    forward_headers = {}
    for hdr in ("Content-Type", "Authorization", "Accept", "Origin"):
        val = request.headers.get(hdr)
        if val:
            forward_headers[hdr] = val

    body = request.get_data() if request.method in ("POST", "PUT", "PATCH", "DELETE") else None
    req = urllib.request.Request(target_url, data=body, headers=forward_headers, method=request.method)

    try:
        with _DIRECT_OPENER.open(req, timeout=25) as resp:
            resp_body = resp.read()
            content_type = resp.headers.get("Content-Type", "application/json")
            return Response(resp_body, status=resp.status, content_type=content_type)
    except urllib.error.HTTPError as http_err:
        err_body = http_err.read()
        content_type = http_err.headers.get("Content-Type", "application/json")
        return Response(err_body, status=http_err.code, content_type=content_type)
    except Exception as exc:
        logger.error("Error forwarding %s %s to Express: %s", request.method, request.path, exc)
        return jsonify({
            "success": False,
            "status": "AUTH_BACKEND_UNAVAILABLE",
            "message": "Authentication backend is temporarily unavailable. Please try again.",
        }), 503


# Pre-start Express bridge in background when Gunicorn loads web_app:app directly
if not _express_is_managed_externally() and (BACKEND_DIR / "node_modules" / "express").exists():
    threading.Thread(target=_ensure_express_bridge, daemon=True).start()

# Load verified TFLite model and metadata once per backend process
biryani_service = get_biryani_tflite_service()
if biryani_service.is_ready():
    logger.info(
        "Loaded %s using %s (threshold=%.4f)",
        biryani_service.model_path.name,
        biryani_service.runtime_name,
        biryani_service.decision_threshold,
    )
else:
    logger.error("Failed to load Biryani TFLite artifact: %s", biryani_service.load_error)


@app.errorhandler(RequestEntityTooLarge)
def handle_file_too_large(_err):
    return jsonify({
        "success": False,
        "status": "FILE_TOO_LARGE",
        "message": "Uploaded image exceeds the 10 MB size limit.",
    }), 413


@app.route("/api/health", methods=["GET"])
def api_health():
    payload, code = biryani_service.health_payload()
    return jsonify(payload), code


def _handle_biryani_prediction():
    if not biryani_service.is_ready():
        payload, code = biryani_service.health_payload()
        return jsonify(payload), code

    if "image" not in request.files:
        return jsonify({
            "success": False,
            "status": "MISSING_FILE",
            "message": "No image file provided. Please upload a JPG, PNG, or WEBP food photo.",
        }), 400

    file = request.files["image"]
    if not file or not file.filename:
        return jsonify({
            "success": False,
            "status": "EMPTY_FILENAME",
            "message": "No image selected. Please choose a valid JPG, PNG, or WEBP photo.",
        }), 400

    try:
        file_bytes = file.read()
        result = biryani_service.predict_bytes(file_bytes, filename=file.filename)
        return jsonify(result), 200
    except ValueError as val_err:
        return jsonify({
            "success": False,
            "status": "INVALID_IMAGE",
            "message": str(val_err),
        }), 400
    except RuntimeError as rt_err:
        return jsonify({
            "success": False,
            "status": "SERVICE_UNAVAILABLE",
            "message": str(rt_err),
        }), 503
    except Exception as exc:
        logger.exception("Unexpected error during biryani inference: %s", exc)
        return jsonify({
            "success": False,
            "status": "INFERENCE_ERROR",
            "message": "Unable to process this image right now. Please try again.",
        }), 500


@app.route("/api/biryani/predict", methods=["POST"])
@app.route("/api/biryani/classify", methods=["POST"])
@app.route("/api/food-identification/biryani", methods=["POST"])
def api_biryani_predict():
    return _handle_biryani_prediction()


@app.route("/api/auth", defaults={"_subpath": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/auth/<path:_subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/health/db", methods=["GET"])
@app.route("/api/scans", defaults={"_subpath": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/scans/<path:_subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/restaurants", defaults={"_subpath": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/restaurants/<path:_subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/officers", defaults={"_subpath": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/officers/<path:_subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/complaints", defaults={"_subpath": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/complaints/<path:_subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/raw-food", defaults={"_subpath": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/raw-food/<path:_subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/microbial", defaults={"_subpath": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/microbial/<path:_subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/rice", defaults={"_subpath": ""}, methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
@app.route("/api/rice/<path:_subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def api_express_bridge(_subpath: str = ""):
    if not _express_is_managed_externally():
        return _proxy_to_express()
    return jsonify({
        "success": False,
        "status": "NOT_FOUND",
        "message": "Requested API endpoint is not available in this deployment.",
    }), 404


@app.route("/api/<path:_subpath>", methods=["GET", "POST", "PUT", "DELETE", "PATCH"])
def api_not_found(_subpath):
    return jsonify({
        "success": False,
        "status": "NOT_FOUND",
        "message": "Requested API endpoint is not available in this deployment.",
    }), 404


@app.route("/", defaults={"path": ""})
@app.route("/<path:path>")
def serve_frontend(path: str):
    if not FRONTEND_DIST_DIR.exists():
        return jsonify({
            "success": False,
            "status": "FRONTEND_NOT_BUILT",
            "message": "Frontend production build not found. Run 'cd frontend && npm run build'.",
        }), 503

    if path:
        candidate = (FRONTEND_DIST_DIR / path).resolve()
        if candidate.is_relative_to(FRONTEND_DIST_DIR) and candidate.is_file():
            return send_from_directory(FRONTEND_DIST_DIR, path)

    index_file = FRONTEND_DIST_DIR / "index.html"
    if not index_file.is_file():
        return jsonify({
            "success": False,
            "status": "FRONTEND_NOT_BUILT",
            "message": "Frontend index.html missing in dist directory.",
        }), 503
    return send_from_directory(FRONTEND_DIST_DIR, "index.html")


if __name__ == "__main__":
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    app.run(host=host, port=port, debug=False)
