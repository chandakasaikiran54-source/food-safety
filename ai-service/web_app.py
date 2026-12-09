"""Lightweight production Flask server for FoodSafe AI (serves built React SPA + TFLite API)."""

import atexit
import gc
import io
import logging
import os
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS
from PIL import Image
from werkzeug.exceptions import RequestEntityTooLarge

from biryani_tflite_service import get_biryani_tflite_service
from food_validator import get_food_validator
from nutrition.calculator import estimate_dish_nutrition
from tflite_model_pool import get_multitask_model_pool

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

# Load verified Stage 1 + Stage 2 TFLite models and metadata once per backend process
food_validator = get_food_validator()
if food_validator.is_ready():
    logger.info(
        "Loaded Stage 1 %s using %s (accept=%.4f, reject=%.4f)",
        food_validator.model_path.name,
        food_validator.runtime_name,
        food_validator.accept_threshold,
        food_validator.reject_threshold,
    )
else:
    logger.warning("Stage 1 food validator artifact unavailable: %s", food_validator.load_error)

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

model_pool = get_multitask_model_pool()


@app.errorhandler(RequestEntityTooLarge)
def handle_file_too_large(_err):
    return jsonify({
        "success": False,
        "status": "FILE_TOO_LARGE",
        "message": "Uploaded image exceeds the 10 MB size limit.",
    }), 413


@app.route("/health", methods=["GET"])
@app.route("/api/health", methods=["GET"])
def api_health():
    b_payload, b_code = biryani_service.health_payload()
    fv_payload, fv_code = food_validator.health_payload()
    overall_ok = (b_code == 200) and (fv_code == 200)
    try:
        import cv2 as _cv2  # noqa: F401
        cv_ok = True
    except ImportError:
        cv_ok = False
    combined = {
        **b_payload,
        "success": overall_ok,
        "status": "healthy" if overall_ok else "SERVICE_UNAVAILABLE",
        "food_validator_loaded": food_validator.is_ready(),
        "food_validator": fv_payload,
        "opencv_available": cv_ok,
        "multitask_models": model_pool.health_summary(),
        "two_stage_pipeline": True,
    }
    if not overall_ok and b_code == 200:
        combined["message"] = fv_payload.get("message", "Stage 1 food validator unavailable.")
    return jsonify(combined), (200 if overall_ok else 503)


def _extract_uploaded_image():
    """Validate and extract multipart image bytes without duplicating checks across routes."""
    if "image" not in request.files:
        return None, None, (
            jsonify({
                "success": False,
                "status": "MISSING_FILE",
                "message": "No image file provided. Please upload a JPG, PNG, or WEBP food photo.",
            }),
            400,
        )

    file = request.files["image"]
    filename = request.form.get("filename") or getattr(file, "filename", "") or ""
    if not file or not filename.strip():
        return None, None, (
            jsonify({
                "success": False,
                "status": "EMPTY_FILENAME",
                "message": "No image selected. Please choose a valid JPG, PNG, or WEBP photo.",
            }),
            400,
        )

    return file.read(), filename, None


def _run_stage1_validation():
    """Run Stage 1 Food vs Non-Food validation before invoking any Stage 2 food analyzer."""
    file_bytes, filename, err_resp = _extract_uploaded_image()
    if err_resp is not None:
        return None, None, None, err_resp

    try:
        stage1 = food_validator.validate(file_bytes, filename=filename)
        return stage1, file_bytes, filename, None
    except ValueError as val_err:
        return None, None, None, (
            jsonify({
                "success": False,
                "status": "INVALID_IMAGE",
                "message": str(val_err),
            }),
            400,
        )
    except RuntimeError as rt_err:
        return None, None, None, (
            jsonify({
                "success": False,
                "status": "SERVICE_UNAVAILABLE",
                "message": str(rt_err),
            }),
            503,
        )
    except Exception as exc:
        logger.exception("Unexpected error during Stage 1 food validation: %s", exc)
        return None, None, None, (
            jsonify({
                "success": False,
                "status": "VALIDATION_ERROR",
                "message": "Unable to process this image right now. Please try again.",
            }),
            500,
        )


def _run_stage2_prediction(file_bytes: bytes, filename: str):
    if not biryani_service.is_ready():
        payload, code = biryani_service.health_payload()
        return None, (jsonify(payload), code)
    try:
        result = biryani_service.predict_bytes(file_bytes, filename=filename)
        return result, None
    except ValueError as val_err:
        return None, (
            jsonify({
                "success": False,
                "status": "INVALID_IMAGE",
                "message": str(val_err),
            }),
            400,
        )
    except RuntimeError as rt_err:
        return None, (
            jsonify({
                "success": False,
                "status": "SERVICE_UNAVAILABLE",
                "message": str(rt_err),
            }),
            503,
        )
    except Exception as exc:
        logger.exception("Unexpected error during TFLite Stage 2 inference: %s", exc)
        return None, (
            jsonify({
                "success": False,
                "status": "INFERENCE_ERROR",
                "message": "Unable to process this image right now. Please try again.",
            }),
            500,
        )


@app.route("/api/biryani/predict", methods=["POST"])
@app.route("/api/biryani/classify", methods=["POST"])
@app.route("/api/food-identification/biryani", methods=["POST"])
def api_biryani_predict():
    stage1, file_bytes, filename, err_resp = _run_stage1_validation()
    if err_resp is not None:
        return err_resp

    if not stage1.get("isFoodImage", False):
        return jsonify({
            "success": True,
            "isFood": False,
            "status": stage1["status"],
            "reasonCode": stage1.get("reasonCode"),
            "message": stage1["message"],
            "prediction": None,
            "is_biryani": False,
            "confidence": stage1.get("confidence", 0.0),
            "stage1": stage1,
            "stage2": None,
            "model_info": stage1.get("stage1_model_info"),
        }), 200

    result, err2 = _run_stage2_prediction(file_bytes, filename)
    if err2 is not None:
        return err2

    variant_res = None
    try:
        with Image.open(io.BytesIO(file_bytes)) as _im:
            rgb_u8 = np.asarray(_im.convert("RGB"), dtype=np.uint8)
        if model_pool.variant_slot.is_available():
            variant_res = model_pool.predict_variant(rgb_u8, binary_biryani_score=result["biryani_score"])
        del rgb_u8
    except Exception:
        variant_res = None

    return jsonify({
        **result,
        "isFood": True,
        "stage1": stage1,
        "stage2": {
            "prediction": result["prediction"],
            "biryani_score": result["biryani_score"],
            "other_food_score": result["other_food_score"],
            "confidence": result["confidence"],
            "decision_threshold": result["decision_threshold"],
            "variant": variant_res,
        },
        "biryaniVariant": variant_res,
        "model_info": {
            **result["model_info"],
            "separate_validation_model": True,
            "food_validator": stage1.get("stage1_model_info"),
        },
    }), 200


@app.route("/analyze", methods=["POST"])
def api_analyze_food():
    """Full 11-stage FoodSafe AI analysis pipeline (Render Free 512 MB compatible)."""
    stage1, file_bytes, filename, err_resp = _run_stage1_validation()
    if err_resp is not None:
        return err_resp

    thumbnail = biryani_service.create_thumbnail_data_url(file_bytes)

    if not stage1.get("isFoodImage", False):
        return jsonify({
            "success": True,
            "isFood": False,
            "status": stage1["status"],
            "reasonCode": stage1.get("reasonCode"),
            "visualAssessmentStatus": stage1["status"],
            "message": stage1["message"],
            "prediction": None,
            "is_biryani": False,
            "thumbnail": thumbnail,
            "stage1": stage1,
            "stage2": None,
            "riceAnalysisEligible": False,
            "data": {
                "isFoodImage": False,
                "status": stage1["status"],
                "reasonCode": stage1.get("reasonCode"),
                "message": stage1["message"],
                "confidence": stage1.get("confidence", 0.0),
                "foodProbability": stage1.get("foodProbability"),
                "opticalQuality": stage1.get("opticalQuality"),
                "model_info": {
                    **(stage1.get("stage1_model_info") or {}),
                    "separate_validation_model": True,
                },
                "qualityScore": None,
                "defectScore": None,
                "hygieneConfidence": None,
                "visibleIssues": [],
                "irregularities": [],
                "positiveIndicators": [],
                "howToEat": [],
                "riceAnalysis": None,
                "riceChickenVisualCheck": None,
                "biryaniVariant": None,
                "regionalBiryani": None,
                "nutritionEstimate": None,
                "chickenAppearance": None,
            },
        }), 200

    result, err2 = _run_stage2_prediction(file_bytes, filename)
    if err2 is not None:
        return err2

    # Parse optional user parameters (serving weight in g, calibrated mm_per_px scale)
    try:
        serving_g = float(request.form.get("serving_weight_g") or 250.0)
    except Exception:
        serving_g = 250.0
    try:
        mm_raw = request.form.get("mm_per_px")
        mm_per_px = float(mm_raw) if mm_raw else None
    except Exception:
        mm_per_px = None

    label = result["prediction"]
    score_conf = result["confidence"]
    binary_is_biryani = bool(result["is_biryani"])
    opt_q = stage1.get("opticalQuality") or {}

    rgb_u8 = None
    cv_img = None
    variant_res = None
    regional_res = None
    rice_report = None
    chicken_res = None
    nutrition_res = None
    suitability_res = None
    pros_cons = None
    biryani_vis = None
    chicken_expected = False
    var_key = ""
    is_biryani = binary_is_biryani
    is_rice_candidate = binary_is_biryani
    stages_log = ["stage1_food_validator", "stage2_preserved_biryani_classifier"]

    try:
        with Image.open(io.BytesIO(file_bytes)) as _im:
            rgb_u8 = np.asarray(_im.convert("RGB"), dtype=np.uint8)

        # Stage 3: Multi-class Biryani Variant / Rice Dish Classification
        variant_res = model_pool.predict_variant(rgb_u8, binary_biryani_score=result["biryani_score"])
        if variant_res.get("available"):
            stages_log.append("stage3_biryani_variant_tflite")

        var_key = variant_res.get("variant") or ""
        is_biryani = binary_is_biryani or bool(variant_res.get("is_biryani"))
        is_rice_candidate = is_biryani or bool(variant_res.get("is_rice_dish")) or ("rice" in var_key)

        try:
            import cv2 as _cv2
            cv_img = _cv2.imdecode(np.frombuffer(file_bytes, np.uint8), _cv2.IMREAD_COLOR)
        except Exception:
            cv_img = None

        # Stage 5 & 6: Rice Grain Watershed Segmentation & Cooked Variety Classification
        if cv_img is not None and is_rice_candidate:
            try:
                from rice_intelligence import analyze_rice_image
                from rice_intelligence.morphology_engine import segment_and_analyze_grains

                morph_preview = segment_and_analyze_grains(cv_img, mm_per_px=mm_per_px)
                cooked_pred = None
                if morph_preview.get("rice_detected"):
                    cooked_pred = model_pool.predict_cooked_rice(rgb_u8, morphology_metrics=morph_preview.get("metrics"))
                    if cooked_pred:
                        stages_log.append("stage6_cooked_rice_variety_tflite")

                rice_full = analyze_rice_image(
                    cv_img,
                    mm_per_px=mm_per_px,
                    cooked_variety_override=cooked_pred,
                )
                if rice_full.get("success") and (rice_full.get("rice") or {}).get("grain_context") != "no_rice_detected":
                    rice_report = rice_full
                    stages_log.append("stage5_rice_watershed_cv")
            except Exception as exc:
                logger.warning("Extended rice analysis skipped: %s", exc)

        # Stage 4: 12-Class Regional Biryani Style Identification + Supporting Cues
        if is_biryani and cv_img is not None:
            try:
                from food_analyzers.regional_visual_cues import extract_regional_visual_cues
                from nutrition.culinary_advisor import evaluate_biryani_suitability

                r_metrics = ((rice_report or {}).get("rice") or {}).get("visual_characteristics")
                vis_cues = extract_regional_visual_cues(cv_img, rice_metrics=r_metrics)
                regional_res = model_pool.predict_regional_style(rgb_u8, visual_cues=vis_cues)
                stages_log.append("stage4_regional_biryani_tflite")

                # Stage 7: Update Biryani Suitability with Regional Preference Context
                suitability_res = evaluate_biryani_suitability(
                    r_metrics,
                    rice_variety=((rice_report or {}).get("rice") or {}).get("type", "unknown"),
                    regional_style=regional_res.get("regional_style"),
                    is_cooked_dish=True,
                )
                if rice_report and rice_report.get("rice"):
                    rice_report["rice"]["biryani_suitability"] = {
                        **(rice_report["rice"].get("biryani_suitability") or {}),
                        **suitability_res,
                    }
                stages_log.append("stage7_regional_suitability")
            except Exception as exc:
                logger.warning("Regional biryani / suitability stage skipped: %s", exc)
        elif rice_report and rice_report.get("rice"):
            suitability_res = rice_report["rice"].get("biryani_suitability")

        # Stage 8: Chicken Surface Appearance Analysis (confidence-gated)
        req_dish_type = str(request.form.get("dish_type") or "").strip().lower()
        explicit_chicken = req_dish_type in ("chicken_fry", "fried_chicken", "chicken")
        chicken_expected = explicit_chicken or var_key == "chicken_biryani"
        if cv_img is not None and (explicit_chicken or is_biryani):
            allow_chicken = explicit_chicken or var_key == "chicken_biryani" or (
                is_biryani and var_key not in (
                    "vegetable_biryani", "egg_biryani", "prawn_biryani", "mutton_biryani", "other_rice_dishes", "other_food"
                )
            )
            if allow_chicken:
                try:
                    from food_analyzers.chicken_analyzer import analyze_chicken_appearance

                    hint_lbl = "Chicken Fry" if explicit_chicken else (variant_res.get("display_name") if variant_res else label)
                    chicken_res = analyze_chicken_appearance(
                        cv_img,
                        dish_hint=hint_lbl,
                        confidence_hint=variant_res.get("confidence") if variant_res else None,
                    )
                    if chicken_res.get("analyzed"):
                        stages_log.append("stage8_chicken_surface_cv")
                    if chicken_res.get("chicken_detected"):
                        chicken_expected = True
                except Exception as exc:
                    logger.warning("Chicken appearance stage skipped: %s", exc)

        # Surface irregularity & visual check analysis (independent of dish confidence)
        if cv_img is not None and (is_rice_candidate or chicken_expected):
            try:
                from food_analyzers.biryani_analyzer import analyze_biryani_visual_quality

                biryani_vis = analyze_biryani_visual_quality(cv_img)
            except Exception as exc:
                logger.warning("Optical biryani visual inspection skipped: %s", exc)

        # Stage 9 & 10: Calorie / Nutrition Estimator & Dynamic Pros/Cons
        if is_biryani or is_rice_candidate or (chicken_res and chicken_res.get("chicken_detected")):
            nut_dish_hint = variant_res.get("display_name") if (variant_res and variant_res.get("is_confident")) else label
            if chicken_res and chicken_res.get("chicken_detected") and not is_rice_candidate:
                nut_dish_hint = "Chicken Fry"
            rice_var_name = ((rice_report or {}).get("rice") or {}).get("type")
            nutrition_res = estimate_dish_nutrition(
                dish_label=nut_dish_hint,
                serving_weight_g=serving_g,
                rice_variety=rice_var_name,
                has_egg_detected=(var_key == "egg_biryani"),
            )
            pros_cons = nutrition_res.get("advantages_disadvantages")
            stages_log.extend(["stage9_usda_ifct_nutrition", "stage10_dynamic_pros_cons"])
    finally:
        rgb_u8 = None
        cv_img = None
        gc.collect()

    rice_eligible = bool(is_biryani or is_rice_candidate or (rice_report is not None))
    from food_analyzers.visual_check_engine import (
        BACTERIA_LIMITATION_NOTE,
        build_rice_and_chicken_visual_check,
        compute_validated_optical_quality,
    )

    visual_check = build_rice_and_chicken_visual_check(
        opt_q=opt_q,
        rice_report=rice_report,
        rice_eligible=rice_eligible,
        var_key=var_key,
        chicken_res=chicken_res,
        chicken_expected=chicken_expected,
        biryani_vis=biryani_vis,
    )
    opt_qual = compute_validated_optical_quality(
        opt_q=opt_q,
        biryani_vis=biryani_vis,
        rice_report=rice_report,
        chicken_res=chicken_res,
        visual_check=visual_check,
    )
    if regional_res is not None:
        regional_res["compact_style"] = (
            regional_res.get("style_name") if regional_res.get("is_confident") else "Unknown"
        )
    if rice_report and rice_report.get("rice"):
        r_type_val = (rice_report["rice"].get("type") or "unknown").lower()
        rice_report["rice"]["compact_rice_type"] = (
            "Unknown" if r_type_val == "unknown" else (rice_report["rice"].get("display_name") or r_type_val.replace("_", " ").title())
        )
    model_info = {
        **result["model_info"],
        "confidence": score_conf,
        "separate_validation_model": True,
        "food_validator": stage1.get("stage1_model_info"),
        "multitask_models": {
            "biryani_variant": (variant_res or {}).get("model_info"),
            "regional_biryani": (regional_res or {}).get("model_info"),
            "cooked_rice_variety": ((rice_report or {}).get("rice") or {}).get("model_source"),
        },
    }

    variant_note = f" Dish variant: {variant_res['display_name']} ({variant_res['confidence']*100:.1f}%)." if variant_res and variant_res.get("available") else ""
    reg_note = f" Regional style: {regional_res['style_name']} ({regional_res['confidence']*100:.1f}%)." if regional_res and regional_res.get("is_confident") else ""
    reason = (
        f"Stage 1 confirmed food ({stage1.get('foodCategory')}, confidence {stage1.get('confidence', 0.0):.4f}). "
        f"Stage 2 classified {label} (Biryani score: {result['biryani_score']:.6f}).{variant_note}{reg_note}"
    )
    observations = [
        f"Stage 1 Food Validator confirmed food ({(stage1.get('foodProbability') or 0.0) * 100:.1f}% food probability).",
        f"Optical clarity passed ({opt_q.get('width', '?')}x{opt_q.get('height', '?')} px, sharpness {opt_q.get('sharpness_focus', 0.0):.1f}).",
        f"Stage 2 Preserved Gate predicted {label} ({score_conf * 100:.1f}% confidence).",
    ]
    if variant_res and variant_res.get("available"):
        observations.append(variant_res.get("message", ""))
    if regional_res and regional_res.get("supporting_visual_evidence"):
        observations.extend(regional_res["supporting_visual_evidence"][:3])

    rice_analysis = {
        "applicable": rice_eligible,
        "status": "SUPPORTED_RICE_DISH" if rice_eligible else "NOT_APPLICABLE_FOR_DISH",
        "message": (
            "Cooked rice segmentation, grain morphometry, variety, and suitability analyzed."
            if rice_report
            else (
                "Supported rice dish candidate detected; isolated individual rice grains could not be separated."
                if rice_eligible
                else "Rice analysis is restricted to supported rice dishes and is not applicable for this dish."
            )
        ),
        "rice": (rice_report or {}).get("rice"),
    }
    limitations = (
        "RGB photography cannot detect bacteria (e.g., Salmonella, Bacillus cereus), chemical toxins, exact weight, "
        "hidden oil/ghee, or internal meat temperature. Chicken internal safety requires 74°C measured by food thermometer. "
        "Regional style and varietal predictions are probabilistic visual estimates."
    )

    return jsonify({
        "success": True,
        "isFood": True,
        "status": "CLASSIFIED",
        "visualAssessmentStatus": "DISH_CLASSIFIED",
        "message": result["message"],
        "prediction": label,
        "biryani_score": result["biryani_score"],
        "other_food_score": result["other_food_score"],
        "decision_threshold": result["decision_threshold"],
        "is_biryani": is_biryani,
        "thumbnail": thumbnail,
        "stage1": stage1,
        "stage2": {
            "prediction": label,
            "biryani_score": result["biryani_score"],
            "other_food_score": result["other_food_score"],
            "confidence": score_conf,
            "decision_threshold": result["decision_threshold"],
        },
        "riceAnalysisEligible": rice_eligible,
        "data": {
            "isFoodImage": True,
            "foodName": label,
            "foodCategory": variant_res.get("display_name") if (variant_res and variant_res.get("is_confident")) else label,
            "foodConfidence": score_conf,
            "is_biryani": is_biryani,
            "biryani_score": result["biryani_score"],
            "other_food_score": result["other_food_score"],
            "decision_threshold": result["decision_threshold"],
            "opticalQuality": opt_q,
            "model_info": model_info,
            "status": "CLASSIFIED",
            "visualAssessmentStatus": "DISH_CLASSIFIED",
            "qualityLevel": "OPTICAL_VISUAL_ASSESSMENT" if opt_qual["quality_score"] is not None else "DISH_RECOGNITION_ONLY",
            "qualityScore": opt_qual["quality_score"],
            "defectScore": opt_qual["defect_score"],
            "hygieneConfidence": None,
            "microbialSafetyRisk": "RGB_CANNOT_CONFIRM_SAFETY",
            "hygieneNote": BACTERIA_LIMITATION_NOTE,
            "visibleIssues": (biryani_vis or {}).get("visibleIssues", []),
            "irregularities": (biryani_vis or {}).get("irregularities", []),
            "positiveIndicators": [o for o in observations if o],
            "reason": reason,
            "howToEat": (pros_cons or {}).get("portion_suggestions", []),
            "riceAnalysis": rice_analysis,
            "riceChickenVisualCheck": visual_check,
            "biryaniVariant": variant_res,
            "regionalBiryani": regional_res,
            "biryaniSuitability": suitability_res,
            "nutritionEstimate": nutrition_res,
            "chickenAppearance": chicken_res,
            "advantagesDisadvantages": pros_cons,
            "analysisStages": stages_log,
            "limitations": limitations,
        },
    }), 200


@app.route("/api/rice-intelligence/analyze", methods=["POST"])
def api_rice_intelligence():
    """Run Rice Intelligence ONLY after Stage 1 food validation succeeds and rice morphology is confirmed."""
    stage1, file_bytes, _filename, err_resp = _run_stage1_validation()
    if err_resp is not None:
        return err_resp

    if not stage1.get("isFoodImage", False):
        return jsonify({
            "success": False,
            "isFood": False,
            "status": stage1["status"],
            "reasonCode": stage1.get("reasonCode"),
            "message": stage1["message"],
            "stage1": stage1,
            "rice": None,
        }), 422

    try:
        from rice_intelligence import analyze_rice_image  # lazy load to save Render Free RAM
    except ImportError:
        return jsonify({
            "success": False,
            "status": "RICE_ANALYSIS_UNAVAILABLE",
            "message": "Rice Intelligence vision pipeline requires OpenCV dependencies not included in this Render Free deployment.",
            "stage1": stage1,
        }), 503

    try:
        weight_param = request.form.get("weight")
        weight = float(weight_param) if weight_param else None
        mm_raw = request.form.get("mm_per_px")
        mm_per_px = float(mm_raw) if mm_raw else None

        with Image.open(io.BytesIO(file_bytes)) as _im:
            rgb_u8 = np.asarray(_im.convert("RGB"), dtype=np.uint8)

        cooked_override = model_pool.predict_cooked_rice(rgb_u8) if model_pool.rice_slot.is_available() else None
        result = analyze_rice_image(
            file_bytes,
            rice_contribution_weight=weight,
            mm_per_px=mm_per_px,
            cooked_variety_override=cooked_override,
        )
        if not result.get("success", False):
            return jsonify({"stage1": stage1, **result}), 400
        rice_obj = result.get("rice") or {}
        if rice_obj.get("grain_context") == "no_rice_detected":
            return jsonify({
                "success": False,
                "isFood": True,
                "status": "NOT_A_RICE_DISH",
                "message": "Rice analysis runs only for supported rice dishes (such as Biryani or Rice). No prominent rice grains detected.",
                "stage1": stage1,
                "rice": None,
            }), 422
        if rice_obj.get("is_cooked_dish", False) and model_pool.variant_slot.is_available():
            v_chk = model_pool.predict_variant(rgb_u8)
            if v_chk.get("is_confident") and v_chk.get("variant") == "other_food":
                return jsonify({
                    "success": False,
                    "isFood": True,
                    "status": "NOT_A_RICE_DISH",
                    "message": "Rice analysis runs only for supported rice dishes (such as Biryani, Pulao, or Fried Rice).",
                    "stage1": stage1,
                    "rice": None,
                }), 422
        return jsonify({"isFood": True, "stage1": stage1, **result}), 200
    except Exception as exc:
        logger.exception("Error in api_rice_intelligence: %s", exc)
        return jsonify({"success": False, "message": str(exc)}), 500


@app.route("/api/chicken/analyze", methods=["POST"])
def api_chicken_appearance():
    """Dedicated Chicken Fry / Roasted Chicken surface browning endpoint (after Stage 1 Food Gate)."""
    stage1, file_bytes, _filename, err_resp = _run_stage1_validation()
    if err_resp is not None:
        return err_resp
    if not stage1.get("isFoodImage", False):
        return jsonify({
            "success": False,
            "isFood": False,
            "status": stage1["status"],
            "message": stage1["message"],
            "stage1": stage1,
            "chickenAppearance": None,
        }), 422
    try:
        import cv2 as _cv2
        from food_analyzers.chicken_analyzer import analyze_chicken_appearance

        cv_img = _cv2.imdecode(np.frombuffer(file_bytes, np.uint8), _cv2.IMREAD_COLOR)
        dish_hint = request.form.get("dish_type") or "Chicken Fry"
        res = analyze_chicken_appearance(cv_img, dish_hint=dish_hint)
        return jsonify({"success": True, "isFood": True, "stage1": stage1, "chickenAppearance": res}), 200
    except ImportError:
        return jsonify({
            "success": False,
            "status": "SERVICE_UNAVAILABLE",
            "message": "OpenCV dependencies unavailable for chicken surface analysis.",
        }), 503
    except Exception as exc:
        logger.exception("Error in api_chicken_appearance: %s", exc)
        return jsonify({"success": False, "message": str(exc)}), 500


@app.route("/raw-analyze", methods=["POST"])
@app.route("/microbial-analyze", methods=["POST"])
def api_optional_pipeline_unavailable():
    return jsonify({
        "success": False,
        "status": "SERVICE_UNAVAILABLE",
        "message": "This specialized analysis module requires OpenCV/PyTorch dependencies not included in this lightweight deployment.",
    }), 503


def api_express_bridge(_subpath: str = ""):
    if not _express_is_managed_externally():
        return _proxy_to_express()
    return jsonify({
        "success": False,
        "status": "NOT_FOUND",
        "message": "Requested API endpoint is not available in this deployment.",
    }), 404


_EXPRESS_PROXY_METHODS = ["GET", "POST", "PUT", "DELETE", "PATCH"]
_EXPRESS_PROXY_PREFIXES = (
    "/api/auth",
    "/api/scans",
    "/api/restaurants",
    "/api/officers",
    "/api/complaints",
    "/api/raw-food",
    "/api/microbial",
    "/api/rice",
)
app.add_url_rule(
    "/api/health/db",
    endpoint="express_bridge_health_db",
    view_func=api_express_bridge,
    methods=["GET"],
)
for _prefix in _EXPRESS_PROXY_PREFIXES:
    _ep = _prefix.strip("/").replace("/", "_").replace("-", "_")
    app.add_url_rule(
        _prefix,
        endpoint=f"express_bridge_{_ep}_root",
        view_func=api_express_bridge,
        methods=_EXPRESS_PROXY_METHODS,
    )
    app.add_url_rule(
        f"{_prefix}/<path:_subpath>",
        endpoint=f"express_bridge_{_ep}_subpath",
        view_func=api_express_bridge,
        methods=_EXPRESS_PROXY_METHODS,
    )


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
