"""Lightweight thread-safe Stage 1 Food vs Non-Food Validator using LiteRT TFLite.

Runs optical clarity / blur checks (NumPy + PIL, zero OpenCV dependency) followed by
`food_validator.tflite` so non-food photos (people, vehicles, laptops, books, animals,
buildings, empty plates) and blurry/uncertain captures are stopped before Stage 2 runs.
"""

from __future__ import annotations

import io
import json
import logging
import os
import threading
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, UnidentifiedImageError

from biryani_tflite_service import (
    MAX_IMAGE_BYTES,
    REPO_ROOT,
    SUPPORTED_EXTENSIONS,
    _import_interpreter_class,
    _normalize_to_rgb,
    _resolve_repo_path,
)

logger = logging.getLogger(__name__)

DEFAULT_VALIDATOR_MODEL_PATH = REPO_ROOT / "food_detector" / "food_validator.tflite"
DEFAULT_VALIDATOR_METADATA_PATH = REPO_ROOT / "food_detector" / "metadata.json"

NON_FOOD_MESSAGE = "No food detected. Please upload a clear food image."
UNCERTAIN_MESSAGE = "Unable to identify food clearly. Please retake the photo."

DEFAULT_GROUPS = [
    "nonfood_person",
    "nonfood_vehicle",
    "nonfood_tech_book",
    "nonfood_animal_scene",
    "nonfood_empty_tableware",
    "food_dish",
    "food_with_person",
]


class FoodImageValidator:
    """Thread-safe Stage 1 Food vs Non-Food detector built on LiteRT and PIL/NumPy."""

    def __init__(
        self,
        model_path: str | Path | None = None,
        metadata_path: str | Path | None = None,
    ):
        self.model_path = _resolve_repo_path(
            str(model_path) if model_path is not None else os.environ.get("FOOD_VALIDATOR_TFLITE_PATH"),
            DEFAULT_VALIDATOR_MODEL_PATH,
        )
        self.metadata_path = _resolve_repo_path(
            str(metadata_path) if metadata_path is not None else os.environ.get("FOOD_VALIDATOR_METADATA_PATH"),
            DEFAULT_VALIDATOR_METADATA_PATH,
        )
        self._infer_lock = threading.Lock()

        self.ready = False
        self.load_error: str | None = None
        self.metadata: dict[str, Any] = {}
        self.interpreter = None
        self.runtime_name = "unavailable"
        self.input_details: list[dict[str, Any]] = []
        self.output_details: list[dict[str, Any]] = []

        self.image_size: tuple[int, int] = (224, 224)
        self.input_dtype: np.dtype = np.dtype(np.float32)
        self._input_scale: float = 2.0 / 255.0
        self._input_offset: float = -1.0
        self.group_names: list[str] = list(DEFAULT_GROUPS)
        self.food_group_indices: list[int] = [5, 6]
        self.accept_threshold: float = 0.55
        self.reject_threshold: float = 0.35
        self.blur_focus_threshold: float = 22.0
        self.min_resolution: tuple[int, int] = (150, 150)
        self.min_mean_luma: float = 20.0
        self.max_mean_luma: float = 248.0
        self.min_luma_std: float = 8.0

        self._load_once()

    def _load_once(self) -> None:
        try:
            if not self.metadata_path.is_file():
                raise FileNotFoundError(f"Food validator metadata missing: {self.metadata_path}")
            if not self.model_path.is_file() or self.model_path.stat().st_size == 0:
                raise FileNotFoundError(f"Food validator TFLite artifact missing/empty: {self.model_path}")

            with open(self.metadata_path, "r", encoding="utf-8") as f:
                meta = json.load(f)

            img_size = meta.get("image_size", [224, 224])
            self.image_size = (int(img_size[0]), int(img_size[1]))
            self.input_dtype = np.dtype(str(meta.get("input_dtype", "float32")))
            input_range = meta.get("input_range", [-1.0, 1.0])
            self._input_scale = (float(input_range[1]) - float(input_range[0])) / 255.0
            self._input_offset = float(input_range[0])

            self.group_names = list(meta.get("group_names", DEFAULT_GROUPS))
            self.food_group_indices = [int(i) for i in meta.get("food_group_indices", [5, 6])]
            self.accept_threshold = float(meta.get("accept_threshold", 0.55))
            self.reject_threshold = float(meta.get("reject_threshold", 0.35))
            self.blur_focus_threshold = float(meta.get("blur_focus_laplacian_threshold", 22.0))
            min_res = meta.get("min_resolution", [150, 150])
            self.min_resolution = (int(min_res[0]), int(min_res[1]))
            self.min_mean_luma = float(meta.get("min_mean_luma", 20.0))
            self.max_mean_luma = float(meta.get("max_mean_luma", 248.0))
            self.min_luma_std = float(meta.get("min_luma_std", 8.0))

            Interpreter, runtime_name = _import_interpreter_class()
            interpreter = Interpreter(model_path=str(self.model_path))
            interpreter.allocate_tensors()
            input_details = interpreter.get_input_details()
            output_details = interpreter.get_output_details()
            if not input_details or not output_details:
                raise ValueError("Invalid food validator TFLite graph: missing input/output tensors.")

            exp_shape = [1, self.image_size[1], self.image_size[0], 3]
            actual_shape = [int(d) for d in input_details[0]["shape"]]
            if actual_shape != exp_shape:
                raise ValueError(f"Food validator tensor shape {actual_shape} != expected {exp_shape}")

            warmup = np.zeros(actual_shape, dtype=np.dtype(input_details[0]["dtype"]))
            interpreter.set_tensor(input_details[0]["index"], warmup)
            interpreter.invoke()

            self.metadata = meta
            self.interpreter = interpreter
            self.runtime_name = runtime_name
            self.input_details = input_details
            self.output_details = output_details
            self.ready = True
            self.load_error = None
            logger.info(
                "Loaded Stage-1 food validator %s via %s (accept=%.4f, reject=%.4f, blur_thr=%.2f)",
                self.model_path.name,
                self.runtime_name,
                self.accept_threshold,
                self.reject_threshold,
                self.blur_focus_threshold,
            )
        except Exception as exc:
            self.ready = False
            self.load_error = str(exc)
            self.interpreter = None
            logger.error("Failed to initialize Stage-1 food validator: %s", exc)

    def is_ready(self) -> bool:
        return self.ready and self.interpreter is not None

    def health_payload(self) -> tuple[dict[str, Any], int]:
        if not self.is_ready():
            return (
                {
                    "success": False,
                    "status": "SERVICE_UNAVAILABLE",
                    "food_validator_loaded": False,
                    "message": f"Food detection validator model unavailable: {self.load_error}",
                },
                503,
            )
        return (
            {
                "success": True,
                "status": "healthy",
                "food_validator_loaded": True,
                "runtime": self.runtime_name,
                "model": self.model_path.name,
                "architecture": self.metadata.get("architecture", "MobileNetV2"),
                "accept_threshold": self.accept_threshold,
                "reject_threshold": self.reject_threshold,
                "blur_focus_threshold": self.blur_focus_threshold,
            },
            200,
        )

    def _decode_rgb_image(self, image_input: Any, filename: str | None = None) -> Image.Image:
        if filename:
            ext = Path(filename).suffix.lower()
            if ext and ext not in SUPPORTED_EXTENSIONS:
                raise ValueError(
                    f"Unsupported file format '{ext}'. Please upload a JPG, PNG, or WEBP food image."
                )

        if isinstance(image_input, (bytes, bytearray)):
            if not image_input:
                raise ValueError("Uploaded file is empty. Please choose a valid JPG, PNG, or WEBP food photo.")
            if len(image_input) > MAX_IMAGE_BYTES:
                raise ValueError("Image size exceeds 10 MB limit. Please upload a smaller photo.")
            try:
                with Image.open(io.BytesIO(image_input)) as raw_img:
                    if raw_img.format == "JPEG" and max(raw_img.size) >= 1200:
                        raw_img.draft("RGB", (640, 640))
                    raw_img.load()
                    return _normalize_to_rgb(raw_img)
            except (UnidentifiedImageError, OSError, ValueError) as exc:
                raise ValueError(
                    "Invalid or unreadable image file. Please upload a valid JPG, PNG, or WEBP food photo."
                ) from exc

        if isinstance(image_input, Image.Image):
            return _normalize_to_rgb(image_input)

        if isinstance(image_input, np.ndarray):
            if image_input.size == 0 or image_input.ndim != 3:
                raise ValueError("Invalid image array provided.")
            rgb_arr = image_input[:, :, ::-1] if image_input.shape[2] >= 3 else image_input
            return Image.fromarray(np.ascontiguousarray(rgb_arr[:, :, :3], dtype=np.uint8), mode="RGB")

        if isinstance(image_input, (str, Path)):
            p = Path(image_input)
            if not p.is_file():
                raise ValueError(f"Image file not found: {p}")
            with Image.open(p) as raw_img:
                return _normalize_to_rgb(raw_img)

        raise ValueError("Unsupported image input type.")

    def assess_basic_quality(self, rgb_img: Image.Image) -> tuple[bool, dict[str, Any], str, str]:
        """Compute pure PIL/NumPy optical clarity metrics without OpenCV."""
        w, h = rgb_img.size
        min_dim = min(w, h)
        if min_dim > 256:
            scale = 256.0 / float(min_dim)
            norm = rgb_img.resize(
                (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
                Image.Resampling.BILINEAR,
            )
        else:
            norm = rgb_img

        gray = np.asarray(norm.convert("L"), dtype=np.float32)
        lap = (
            -4.0 * gray[1:-1, 1:-1]
            + gray[:-2, 1:-1]
            + gray[2:, 1:-1]
            + gray[1:-1, :-2]
            + gray[1:-1, 2:]
        )
        global_var = float(np.var(lap))
        gh, gw = lap.shape
        tiles: list[float] = []
        bh, bw = max(16, gh // 4), max(16, gw // 4)
        for r in range(0, max(1, gh - bh + 1), bh):
            for c in range(0, max(1, gw - bw + 1), bw):
                tiles.append(float(np.var(lap[r : r + bh, c : c + bw])))
        tiles.sort(reverse=True)
        focus_top4_var = float(np.mean(tiles[:4])) if tiles else global_var
        mean_luma = float(np.mean(gray))
        std_luma = float(np.std(gray))

        metrics = {
            "width": int(w),
            "height": int(h),
            "sharpness_global": round(global_var, 2),
            "sharpness_focus": round(focus_top4_var, 2),
            "blur_threshold": self.blur_focus_threshold,
            "mean_luma": round(mean_luma, 2),
            "std_luma": round(std_luma, 2),
            "is_blurry": bool(focus_top4_var < self.blur_focus_threshold),
        }

        if w < self.min_resolution[0] or h < self.min_resolution[1]:
            return False, metrics, UNCERTAIN_MESSAGE, "LOW_RESOLUTION"
        if focus_top4_var < self.blur_focus_threshold:
            return False, metrics, UNCERTAIN_MESSAGE, "BLURRY_IMAGE"
        if mean_luma < self.min_mean_luma or mean_luma > self.max_mean_luma or std_luma < self.min_luma_std:
            return False, metrics, UNCERTAIN_MESSAGE, "IMPROPER_EXPOSURE"
        return True, metrics, "Good", "OPTICAL_QUALITY_OK"

    def _preprocess_rgb(self, rgb_img: Image.Image) -> np.ndarray:
        resized = rgb_img.resize(self.image_size, Image.Resampling.BILINEAR)
        arr = np.array(resized, dtype=np.float32, copy=True)
        arr *= self._input_scale
        arr += self._input_offset
        if self.input_dtype != np.float32:
            arr = arr.astype(self.input_dtype, copy=False)
        return np.expand_dims(arr, axis=0)

    def validate(
        self,
        image_input: Any,
        filename: str | None = None,
        check_biryani_fallback: bool = False,
    ) -> dict[str, Any]:
        del check_biryani_fallback  # Stage 1 decision relies solely on optical clarity + validated Stage 1 TFLite
        rgb_img = self._decode_rgb_image(image_input, filename=filename)

        quality_ok, optical_metrics, quality_msg, reason_code = self.assess_basic_quality(rgb_img)
        if not quality_ok:
            return {
                "isFoodImage": False,
                "foodCategory": None,
                "confidence": 0.0,
                "foodProbability": None,
                "nonFoodProbability": None,
                "status": "LOW_IMAGE_QUALITY",
                "reasonCode": reason_code,
                "isBlurry": bool(reason_code == "BLURRY_IMAGE"),
                "message": quality_msg,
                "opticalQuality": optical_metrics,
                "stage1_model_info": {
                    "display_name": self.metadata.get("model_name", "FoodSafe AI Stage 1 Food Validator"),
                    "architecture": self.metadata.get("architecture", "MobileNetV2"),
                    "framework": self.runtime_name,
                    "checkpoint": self.model_path.name,
                    "accept_threshold": self.accept_threshold,
                    "reject_threshold": self.reject_threshold,
                },
            }

        if not self.is_ready():
            raise RuntimeError(
                "Food validation model is currently unavailable. "
                f"Verified artifact missing or invalid: {self.load_error}"
            )

        tensor = self._preprocess_rgb(rgb_img)
        with self._infer_lock:
            self.interpreter.set_tensor(self.input_details[0]["index"], tensor)
            self.interpreter.invoke()
            raw_probs = np.asarray(self.interpreter.get_tensor(self.output_details[0]["index"])[0], dtype=np.float32)

        group_probs = {
            self.group_names[i] if i < len(self.group_names) else f"class_{i}": round(float(raw_probs[i]), 6)
            for i in range(len(raw_probs))
        }
        p_food = float(np.clip(sum(float(raw_probs[i]) for i in self.food_group_indices if i < len(raw_probs)), 0.0, 1.0))
        p_nonfood = float(np.clip(1.0 - p_food, 0.0, 1.0))
        top_idx = int(np.argmax(raw_probs))
        top_group = self.group_names[top_idx] if top_idx < len(self.group_names) else "unknown"

        model_meta = {
            "display_name": self.metadata.get("model_name", "FoodSafe AI Stage 1 Food Validator"),
            "architecture": self.metadata.get("architecture", "MobileNetV2"),
            "framework": self.runtime_name,
            "checkpoint": self.model_path.name,
            "accept_threshold": self.accept_threshold,
            "reject_threshold": self.reject_threshold,
            "predicted_group": top_group,
            "food_probability": round(p_food, 6),
            "nonfood_probability": round(p_nonfood, 6),
            "group_probabilities": group_probs,
        }

        if p_food >= self.accept_threshold:
            food_cat = "Person with Food" if top_group == "food_with_person" else "Food Dish"
            return {
                "isFoodImage": True,
                "foodCategory": food_cat,
                "confidence": round(p_food, 6),
                "foodProbability": round(p_food, 6),
                "nonFoodProbability": round(p_nonfood, 6),
                "status": "FOOD_DETECTED",
                "reasonCode": "FOOD_CONFIRMED",
                "isBlurry": False,
                "message": "Food detected cleanly in image.",
                "opticalQuality": optical_metrics,
                "stage1_model_info": model_meta,
            }

        if p_food >= self.reject_threshold:
            return {
                "isFoodImage": False,
                "foodCategory": None,
                "confidence": round(p_food, 6),
                "foodProbability": round(p_food, 6),
                "nonFoodProbability": round(p_nonfood, 6),
                "status": "UNCERTAIN",
                "reasonCode": "UNCERTAIN_FOOD_DETECTION",
                "isBlurry": False,
                "message": UNCERTAIN_MESSAGE,
                "opticalQuality": optical_metrics,
                "stage1_model_info": model_meta,
            }

        return {
            "isFoodImage": False,
            "foodCategory": None,
            "confidence": round(p_nonfood, 6),
            "foodProbability": round(p_food, 6),
            "nonFoodProbability": round(p_nonfood, 6),
            "status": "NOT_FOOD",
            "reasonCode": "NON_FOOD_SUBJECT",
            "isBlurry": False,
            "message": NON_FOOD_MESSAGE,
            "opticalQuality": optical_metrics,
            "stage1_model_info": model_meta,
        }


_VALIDATOR_LOCK = threading.Lock()
_VALIDATOR_INSTANCE: FoodImageValidator | None = None


def get_food_validator() -> FoodImageValidator:
    """Return process-wide singleton Stage 1 FoodImageValidator instance."""
    global _VALIDATOR_INSTANCE
    if _VALIDATOR_INSTANCE is None:
        with _VALIDATOR_LOCK:
            if _VALIDATOR_INSTANCE is None:
                _VALIDATOR_INSTANCE = FoodImageValidator()
    return _VALIDATOR_INSTANCE


def validate_food_image(
    image_input: Any,
    filename: str | None = None,
    check_biryani_fallback: bool = False,
) -> dict[str, Any]:
    return get_food_validator().validate(
        image_input,
        filename=filename,
        check_biryani_fallback=check_biryani_fallback,
    )
