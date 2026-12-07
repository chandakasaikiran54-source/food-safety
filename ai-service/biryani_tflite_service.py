"""Thread-safe TFLite inference service for FoodSafe AI Biryani vs Other Food classifier."""

import base64
import hashlib
import io
import json
import os
import threading
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL_PATH = REPO_ROOT / "biryani_classifier" / "biryani_classifier.tflite"
DEFAULT_METADATA_PATH = REPO_ROOT / "biryani_classifier" / "metadata.json"

DISPLAY_LABEL_MAP = {
    "biryani": "Biryani",
    "other_food": "Other Food",
}


def _resolve_repo_path(raw_path: str | None, default_path: Path) -> Path:
    if not raw_path:
        return default_path
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = REPO_ROOT / candidate
    return candidate


def _import_interpreter_class():
    try:
        from ai_edge_litert.interpreter import Interpreter  # type: ignore

        return Interpreter, "LiteRT (ai-edge-litert)"
    except ImportError:
        try:
            from tflite_runtime.interpreter import Interpreter  # type: ignore

            return Interpreter, "TFLite Runtime"
        except ImportError:
            os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
            import tensorflow as tf  # type: ignore

            return tf.lite.Interpreter, "TensorFlow Lite"


def _normalize_to_rgb(img: Image.Image) -> Image.Image:
    img = ImageOps.exif_transpose(img)
    if img.mode in ("P", "PA"):
        img = img.convert("RGBA")
    if img.mode in ("RGBA", "LA"):
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        return Image.alpha_composite(bg, img).convert("RGB")
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


class BiryaniTFLiteService:
    """Loads biryani_classifier.tflite and metadata.json once per process."""

    def __init__(
        self,
        model_path: str | Path | None = None,
        metadata_path: str | Path | None = None,
        expected_sha256: str | None = None,
    ):
        self.model_path = _resolve_repo_path(
            str(model_path) if model_path is not None else os.environ.get("BIRYANI_TFLITE_PATH"),
            DEFAULT_MODEL_PATH,
        )
        self.metadata_path = _resolve_repo_path(
            str(metadata_path) if metadata_path is not None else os.environ.get("BIRYANI_METADATA_PATH"),
            DEFAULT_METADATA_PATH,
        )
        self.expected_sha256 = expected_sha256 or os.environ.get("BIRYANI_TFLITE_SHA256")
        self._infer_lock = threading.Lock()

        self.ready = False
        self.load_error: str | None = None
        self.metadata: dict[str, Any] = {}
        self.interpreter = None
        self.runtime_name = "unavailable"
        self.input_details: list[dict[str, Any]] = []
        self.output_details: list[dict[str, Any]] = []

        self.image_size: tuple[int, int] = (224, 224)
        self.channel_order: str = "RGB"
        self.input_dtype: np.dtype = np.dtype(np.float32)
        self.input_range: tuple[float, float] = (-1.0, 1.0)
        self._input_scale: float = 2.0 / 255.0
        self._input_offset: float = -1.0
        self.decision_threshold: float = 0.5
        self.id_to_label: dict[str, str] = {"0": "other_food", "1": "biryani"}

        self._load_once()

    def _load_once(self) -> None:
        try:
            if not self.metadata_path.exists() or not self.metadata_path.is_file():
                raise FileNotFoundError(f"Metadata file not found: {self.metadata_path}")
            if not self.model_path.exists() or not self.model_path.is_file():
                raise FileNotFoundError(f"TFLite model file not found: {self.model_path}")
            if self.model_path.stat().st_size == 0:
                raise ValueError(f"TFLite model file is empty: {self.model_path}")

            with open(self.metadata_path, "r", encoding="utf-8") as f:
                meta = json.load(f)

            required_keys = [
                "image_size",
                "channel_order",
                "input_dtype",
                "input_range",
                "label_mapping",
                "decision_threshold",
            ]
            missing = [k for k in required_keys if k not in meta]
            if missing:
                raise ValueError(f"metadata.json missing required keys: {missing}")

            img_size = meta["image_size"]
            if not isinstance(img_size, list) or len(img_size) != 2:
                raise ValueError(f"Invalid image_size in metadata.json: {img_size}")
            self.image_size = (int(img_size[0]), int(img_size[1]))

            self.channel_order = str(meta["channel_order"]).upper()
            if self.channel_order != "RGB":
                raise ValueError(f"Unsupported channel_order in metadata.json: {self.channel_order}")

            self.input_dtype = np.dtype(str(meta["input_dtype"]))
            input_range = meta["input_range"]
            if not isinstance(input_range, list) or len(input_range) != 2:
                raise ValueError(f"Invalid input_range in metadata.json: {input_range}")
            self.input_range = (float(input_range[0]), float(input_range[1]))
            self._input_scale = (self.input_range[1] - self.input_range[0]) / 255.0
            self._input_offset = self.input_range[0]

            self.decision_threshold = float(meta["decision_threshold"])
            if not (0.0 <= self.decision_threshold <= 1.0):
                raise ValueError(f"Invalid decision_threshold: {self.decision_threshold}")

            label_mapping = meta["label_mapping"]
            if "id_to_label" in meta and isinstance(meta["id_to_label"], dict):
                self.id_to_label = {str(k): str(v) for k, v in meta["id_to_label"].items()}
            else:
                self.id_to_label = {str(v): str(k) for k, v in label_mapping.items()}

            if self.expected_sha256:
                actual_sha = hashlib.sha256(self.model_path.read_bytes()).hexdigest()
                if actual_sha.lower() != self.expected_sha256.strip().lower():
                    raise ValueError(
                        f"Checksum mismatch for {self.model_path.name}: expected {self.expected_sha256}, got {actual_sha}"
                    )

            Interpreter, runtime_name = _import_interpreter_class()
            interpreter = Interpreter(model_path=str(self.model_path))
            interpreter.allocate_tensors()

            input_details = interpreter.get_input_details()
            output_details = interpreter.get_output_details()
            if not input_details or not output_details:
                raise ValueError("Invalid TFLite model: missing input or output tensors.")

            exp_shape = [1, self.image_size[1], self.image_size[0], 3]
            actual_shape = [int(d) for d in input_details[0]["shape"]]
            if actual_shape != exp_shape:
                raise ValueError(
                    f"TFLite input shape {actual_shape} does not match metadata {exp_shape}"
                )
            actual_dtype = np.dtype(input_details[0]["dtype"])
            if actual_dtype != self.input_dtype:
                raise ValueError(
                    f"TFLite input dtype {actual_dtype} does not match metadata {self.input_dtype}"
                )

            # Warm up XNNPACK kernels at startup so the first user request matches repeat latency
            warmup_tensor = np.zeros(actual_shape, dtype=actual_dtype)
            interpreter.set_tensor(input_details[0]["index"], warmup_tensor)
            interpreter.invoke()

            self.metadata = meta
            self.interpreter = interpreter
            self.runtime_name = runtime_name
            self.input_details = input_details
            self.output_details = output_details
            self.ready = True
            self.load_error = None
        except Exception as exc:
            self.ready = False
            self.load_error = str(exc)
            self.interpreter = None

    def is_ready(self) -> bool:
        return self.ready and self.interpreter is not None

    def health_payload(self) -> tuple[dict[str, Any], int]:
        if not self.is_ready():
            return (
                {
                    "success": False,
                    "status": "SERVICE_UNAVAILABLE",
                    "model_loaded": False,
                    "message": (
                        "Biryani classification model is currently unavailable. "
                        f"Artifact validation failed: {self.load_error}"
                    ),
                },
                503,
            )
        return (
            {
                "success": True,
                "status": "healthy",
                "model_loaded": True,
                "runtime": self.runtime_name,
                "model": self.model_path.name,
                "architecture": self.metadata.get("architecture", "MobileNetV2"),
                "decision_threshold": self.decision_threshold,
                "image_size": list(self.image_size),
                "channel_order": self.channel_order,
            },
            200,
        )

    def preprocess_bytes(self, image_bytes: bytes, filename: str | None = None) -> np.ndarray:
        if not image_bytes:
            raise ValueError("Uploaded file is empty. Please choose a valid JPG, PNG, or WEBP food photo.")

        if len(image_bytes) > MAX_IMAGE_BYTES:
            raise ValueError("Image size exceeds 10 MB limit. Please upload a smaller photo.")

        if filename:
            ext = Path(filename).suffix.lower()
            if ext and ext not in SUPPORTED_EXTENSIONS:
                raise ValueError(
                    f"Unsupported file format '{ext}'. Please upload a JPG, PNG, or WEBP food image."
                )

        try:
            with Image.open(io.BytesIO(image_bytes)) as raw_img:
                # Use libjpeg DCT downscaling on oversized mobile camera JPEGs to avoid large decode RAM spikes
                if raw_img.format == "JPEG" and max(raw_img.size) >= 1024:
                    draft_box = (max(self.image_size[0] * 2, 512), max(self.image_size[1] * 2, 512))
                    raw_img.draft("RGB", draft_box)
                raw_img.load()
                rgb_img = _normalize_to_rgb(raw_img)
                resized = rgb_img.resize(self.image_size, Image.Resampling.BILINEAR)
                arr = np.array(resized, dtype=np.float32, copy=True)
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise ValueError(
                "Invalid or unreadable image file. Please upload a valid JPG, PNG, or WEBP food photo."
            ) from exc

        # Map [0.0, 255.0] in-place into metadata input_range ([-1.0, 1.0] for MobileNetV2)
        arr *= self._input_scale
        arr += self._input_offset
        if self.input_dtype != np.float32:
            arr = arr.astype(self.input_dtype, copy=False)
        return np.expand_dims(arr, axis=0)

    def predict_bytes(self, image_bytes: bytes, filename: str | None = None) -> dict[str, Any]:
        if not self.is_ready():
            raise RuntimeError(
                "Biryani classification model is currently unavailable. "
                f"Verified artifact missing or invalid: {self.load_error}"
            )

        input_tensor = self.preprocess_bytes(image_bytes, filename=filename)

        with self._infer_lock:
            self.interpreter.set_tensor(self.input_details[0]["index"], input_tensor)
            self.interpreter.invoke()
            raw_output = self.interpreter.get_tensor(self.output_details[0]["index"])
            biryani_score = float(np.asarray(raw_output).reshape(-1)[0])

        class_id = 1 if biryani_score >= self.decision_threshold else 0
        raw_label = self.id_to_label.get(str(class_id), "biryani" if class_id == 1 else "other_food")
        display_label = DISPLAY_LABEL_MAP.get(
            raw_label.lower(), "Biryani" if class_id == 1 else "Other Food"
        )
        biryani_score_rounded = round(biryani_score, 6)
        other_score_rounded = round(1.0 - biryani_score, 6)

        return {
            "success": True,
            "prediction": display_label,
            "raw_label": raw_label,
            "class_id": class_id,
            "is_biryani": bool(class_id == 1),
            "biryani_score": biryani_score_rounded,
            "other_food_score": other_score_rounded,
            "score": biryani_score_rounded,
            "confidence": biryani_score_rounded if class_id == 1 else other_score_rounded,
            "decision_threshold": self.decision_threshold,
            "food": raw_label,
            "biryani_type": display_label,
            "status": "CLASSIFIED",
            "message": f"Predicted {display_label} (model score: {biryani_score_rounded:.6f})",
            "model_info": {
                "display_name": self.metadata.get("model_name", "FoodSafe AI Biryani Classifier"),
                "architecture": self.metadata.get("architecture", "MobileNetV2"),
                "framework": self.runtime_name,
                "checkpoint": self.model_path.name,
                "decision_threshold": self.decision_threshold,
                "input_size": list(self.image_size),
                "channel_order": self.channel_order,
                "supported_classes": ["Other Food", "Biryani"],
                "task": self.metadata.get("task", "Binary Dish Recognition (Biryani vs Other Food)"),
            },
        }

    def create_thumbnail_data_url(
        self,
        image_bytes: bytes,
        max_size: tuple[int, int] = (240, 240),
    ) -> str | None:
        """Build a compact JPEG data URI thumbnail so scan results survive ephemeral disk restarts."""
        try:
            with Image.open(io.BytesIO(image_bytes)) as raw_img:
                if raw_img.format == "JPEG" and max(raw_img.size) >= 512:
                    raw_img.draft("RGB", (max_size[0] * 2, max_size[1] * 2))
                raw_img.load()
                thumb = _normalize_to_rgb(raw_img)
                thumb.thumbnail(max_size, Image.Resampling.BILINEAR)
                buf = io.BytesIO()
                thumb.save(buf, format="JPEG", quality=72, optimize=True)
                encoded = base64.b64encode(buf.getvalue()).decode("ascii")
                return f"data:image/jpeg;base64,{encoded}"
        except Exception:
            return None


_SERVICE_LOCK = threading.Lock()
_SERVICE_INSTANCE: BiryaniTFLiteService | None = None


def get_biryani_tflite_service() -> BiryaniTFLiteService:
    """Return the process-wide singleton BiryaniTFLiteService instance."""
    global _SERVICE_INSTANCE
    if _SERVICE_INSTANCE is None:
        with _SERVICE_LOCK:
            if _SERVICE_INSTANCE is None:
                _SERVICE_INSTANCE = BiryaniTFLiteService()
    return _SERVICE_INSTANCE
