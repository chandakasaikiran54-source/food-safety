"""Lightweight production Flask server for FoodSafe AI (serves built React SPA + TFLite API)."""

import logging
import os
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from werkzeug.exceptions import RequestEntityTooLarge

from biryani_tflite_service import get_biryani_tflite_service

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST_DIR = Path(
    os.environ.get("FRONTEND_DIST_DIR", str(REPO_ROOT / "frontend" / "dist"))
).resolve()

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024
CORS(app)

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
