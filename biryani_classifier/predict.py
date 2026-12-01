"""Standalone TFLite inference helper for FoodSafe AI Biryani vs Other Food classifier."""

import json
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png"}
BASE_DIR = Path(__file__).resolve().parent
DEFAULT_MODEL_PATH = BASE_DIR / "biryani_classifier.tflite"
DEFAULT_METADATA_PATH = BASE_DIR / "metadata.json"

_INTERPRETER_CACHE: dict[str, Any] = {}


def _ensure_accessible_keras_home() -> None:
    """Ensure KERAS_HOME points to an accessible directory before importing tensorflow."""
    if "KERAS_HOME" in os.environ:
        return
    default_cfg = Path.home() / ".keras" / "keras.json"
    try:
        if default_cfg.exists():
            with open(default_cfg, "r", encoding="utf-8"):
                pass
    except OSError:
        fallback_dir = Path(tempfile.gettempdir()) / "foodsafe_keras_cache"
        fallback_dir.mkdir(parents=True, exist_ok=True)
        os.environ["KERAS_HOME"] = str(fallback_dir)


def _load_tflite_interpreter(model_path: Path):
    """Load and cache a TFLite/LiteRT interpreter for CPU inference."""
    key = str(model_path.resolve())
    if key in _INTERPRETER_CACHE:
        return _INTERPRETER_CACHE[key]

    try:
        from ai_edge_litert.interpreter import Interpreter  # type: ignore
    except ImportError:
        try:
            from tflite_runtime.interpreter import Interpreter  # type: ignore
        except ImportError:
            os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
            _ensure_accessible_keras_home()
            import tensorflow as tf  # type: ignore

            Interpreter = tf.lite.Interpreter

    interpreter = Interpreter(model_path=str(model_path))
    interpreter.allocate_tensors()
    _INTERPRETER_CACHE[key] = interpreter
    return interpreter


def _normalize_to_rgb(img: Image.Image) -> Image.Image:
    """Convert any PIL image mode (including palette/alpha) cleanly to RGB."""
    if img.mode in ("P", "PA"):
        img = img.convert("RGBA")
    if img.mode in ("RGBA", "LA"):
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        return Image.alpha_composite(bg, img).convert("RGB")
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def load_metadata(metadata_path: Path | str = DEFAULT_METADATA_PATH) -> dict:
    """Load model preprocessing and decision-threshold metadata."""
    with open(metadata_path, "r", encoding="utf-8") as f:
        return json.load(f)


def preprocess_image_file(path: str | Path, image_size: tuple[int, int] = (224, 224)) -> np.ndarray:
    """Load a JPG or PNG file and apply MobileNetV2 preprocessing -> (1, H, W, 3) float32 in [-1, 1]."""
    img_path = Path(path)
    if not img_path.exists():
        raise FileNotFoundError(f"Image file not found: {img_path}")
    if img_path.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported image extension '{img_path.suffix}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
        )

    with Image.open(img_path) as raw_img:
        rgb_img = _normalize_to_rgb(raw_img)
        resized = rgb_img.resize(image_size, Image.Resampling.BILINEAR)
        arr = np.asarray(resized, dtype=np.float32)

    # MobileNetV2 ImageNet preprocessing: scale [0, 255] -> [-1.0, 1.0]
    arr = (arr / 127.5) - 1.0
    return np.expand_dims(arr, axis=0)


def predict_image(
    path: str | Path,
    model_path: str | Path = DEFAULT_MODEL_PATH,
    metadata_path: str | Path = DEFAULT_METADATA_PATH,
) -> dict:
    """Predict whether a JPG or PNG image shows Biryani (1) or Other Food (0) using TFLite."""
    meta = load_metadata(metadata_path)
    img_size = tuple(meta.get("image_size", [224, 224]))
    threshold = float(meta["decision_threshold"])
    id_to_label = meta.get("id_to_label", {"0": "other_food", "1": "biryani"})

    input_tensor = preprocess_image_file(path, image_size=(int(img_size[0]), int(img_size[1])))
    interpreter = _load_tflite_interpreter(Path(model_path))
    input_details = interpreter.get_input_details()
    output_details = interpreter.get_output_details()

    interpreter.set_tensor(input_details[0]["index"], input_tensor.astype(input_details[0]["dtype"]))
    interpreter.invoke()
    raw_output = interpreter.get_tensor(output_details[0]["index"])
    biryani_prob = float(np.asarray(raw_output).reshape(-1)[0])

    class_id = 1 if biryani_prob >= threshold else 0
    label = id_to_label.get(str(class_id), "biryani" if class_id == 1 else "other_food")

    return {
        "path": str(Path(path).resolve()),
        "label": label,
        "class_id": class_id,
        "is_biryani": bool(class_id == 1),
        "biryani_probability": round(biryani_prob, 6),
        "other_food_probability": round(1.0 - biryani_prob, 6),
        "decision_threshold": threshold,
    }


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python predict.py <image.jpg|image.png>")
        raise SystemExit(1)
    result = predict_image(sys.argv[1])
    print(json.dumps(result, indent=2))
