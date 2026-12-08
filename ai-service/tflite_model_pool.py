"""Thread-safe LiteRT Multi-Model Pool for Render Free 512 MB Deployment.

Manages lightweight float16-quantized TFLite classifiers lazily with zero duplicate
loading and strict threshold calibration:
  - biryani_variant/biryani_variant.tflite + metadata.json
  - ml/biryani/models/regional_biryani.tflite + metadata.json
  - rice_variety/cooked_model/cooked_rice_variety.tflite + metadata.json
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from nutrition.culinary_advisor import REGIONAL_BIRYANI_KNOWLEDGE

logger = logging.getLogger(__name__)
REPO_ROOT = Path(__file__).resolve().parent.parent

VARIANT_DISPLAY = {
    "chicken_biryani": "Chicken Biryani",
    "mutton_biryani": "Mutton Biryani",
    "vegetable_biryani": "Vegetable Biryani",
    "egg_biryani": "Egg Biryani",
    "prawn_biryani": "Prawn Biryani",
    "other_rice_dishes": "Other Rice Dishes",
    "other_food": "Other Food",
}

COOKED_RICE_DISPLAY = {
    "basmati_cooked": {
        "type": "basmati",
        "display_name": "Basmati Rice (Cooked Long-Grain Candidate)",
        "grain_description": "Long-grain extra-slender cooked rice",
        "scientific_label": "Oryza sativa L. (Aged Long-Grain Basmati visual profile)",
    },
    "seeraga_samba_cooked": {
        "type": "seeraga_samba",
        "display_name": "Seeraga Samba / Jeerakasala Rice (Short-Grain Biryani)",
        "grain_description": "Short aromatic oval-grain cooked biryani rice",
        "scientific_label": "Oryza sativa L. (Seeraga Samba / Jeerakasala visual profile)",
    },
    "jeera_rice": {
        "type": "jeera_rice",
        "display_name": "Jeera Rice (Cumin-Spiced Cooked Rice)",
        "grain_description": "Tempered long/medium-grain cumin rice",
        "scientific_label": "Oryza sativa L. (Cumin-tempered cooked rice)",
    },
    "sona_masoori_cooked": {
        "type": "sona_masoori",
        "display_name": "Sona Masoori Rice (Cooked Medium-Grain)",
        "grain_description": "Medium-slender cooked rice",
        "scientific_label": "Oryza sativa L. (Medium-slender grain profile)",
    },
    "ponni_cooked": {
        "type": "ponni",
        "display_name": "Ponni Rice (Cooked Medium-Short Grain)",
        "grain_description": "Medium-short cooked South Indian rice",
        "scientific_label": "Oryza sativa L. (Medium-short grain profile)",
    },
    "other_cooked_rice": {
        "type": "other_cooked_rice",
        "display_name": "Other Cooked Rice Dish",
        "grain_description": "Mixed cooked rice matrix (fried rice / pulao / steamed white rice)",
        "scientific_label": "Oryza sativa L. (Non-specific cooked white or spiced rice)",
    },
}


class LiteRTClassifierSlot:
    """Lazy thread-safe single-model LiteRT wrapper."""

    def __init__(self, name: str, model_path: Path, metadata_path: Path) -> None:
        self.name = name
        self.model_path = model_path
        self.metadata_path = metadata_path
        self._lock = threading.Lock()
        self._interpreter = None
        self._in_det = None
        self._out_det = None
        self._loaded = False
        self.load_error: str | None = None
        self.metadata: dict[str, Any] = {}
        self.classes: list[str] = []
        self.confidence_threshold: float = 0.45
        self.image_size = (224, 224)
        self._load_metadata()

    def _load_metadata(self) -> None:
        if self.metadata_path.is_file():
            try:
                self.metadata = json.loads(self.metadata_path.read_text(encoding="utf-8"))
                self.classes = list(self.metadata.get("classes") or [])
                self.confidence_threshold = float(self.metadata.get("confidence_threshold", 0.45))
                sz = self.metadata.get("image_size") or [224, 224]
                self.image_size = (int(sz[0]), int(sz[1]))
            except Exception as exc:
                self.load_error = f"Metadata error: {exc}"

    def is_available(self) -> bool:
        return self.model_path.is_file() and len(self.classes) > 0

    def _ensure_loaded(self) -> bool:
        if self._loaded:
            return True
        with self._lock:
            if self._loaded:
                return True
            if not self.model_path.is_file():
                self.load_error = f"Model file missing: {self.model_path}"
                return False
            try:
                from ai_edge_litert.interpreter import Interpreter

                interp = Interpreter(model_path=str(self.model_path))
                interp.allocate_tensors()
                self._in_det = interp.get_input_details()[0]
                self._out_det = interp.get_output_details()[0]
                self._interpreter = interp
                self._loaded = True
                self.load_error = None
                logger.info("Lazy-loaded %s (%s)", self.name, self.model_path.name)
                return True
            except Exception as exc:
                self.load_error = str(exc)
                logger.warning("Failed to load %s: %s", self.name, exc)
                return False

    def unload(self) -> None:
        with self._lock:
            self._interpreter = None
            self._in_det = None
            self._out_det = None
            self._loaded = False

    def predict_rgb(self, rgb_uint8: np.ndarray) -> dict[str, Any] | None:
        if not self._ensure_loaded():
            return None
        t0 = time.time()
        im = Image.fromarray(rgb_uint8).resize(self.image_size, Image.Resampling.BILINEAR)
        x = (np.asarray(im, dtype=np.float32) / 127.5) - 1.0
        inp = np.expand_dims(x, axis=0).astype(self._in_det["dtype"])
        with self._lock:
            self._interpreter.set_tensor(self._in_det["index"], inp)
            self._interpreter.invoke()
            probs = np.asarray(self._interpreter.get_tensor(self._out_det["index"])[0], dtype=np.float32)

        idx = int(np.argmax(probs))
        conf = float(probs[idx])
        top3_idxs = np.argsort(probs)[::-1][:3]
        candidates = [
            {"label": self.classes[i], "confidence": round(float(probs[i]), 4)}
            for i in top3_idxs
            if i < len(self.classes)
        ]
        return {
            "label": self.classes[idx],
            "confidence": round(conf, 4),
            "threshold": self.confidence_threshold,
            "is_confident": bool(conf >= self.confidence_threshold),
            "candidates": candidates,
            "latency_ms": round((time.time() - t0) * 1000.0, 2),
            "model_info": {
                "display_name": self.metadata.get("task", self.name),
                "architecture": self.metadata.get("architecture", "MobileNetV2 TFLite"),
                "checkpoint": self.model_path.name,
                "supported_classes": self.classes,
            },
        }


class MultiTaskModelPool:
    """Centralized singleton managing Stage 2b Variant, Regional Biryani, and Cooked Rice Variety."""

    def __init__(self) -> None:
        import gc as _gc
        self._gc = _gc
        self._pool_lock = threading.Lock()
        self._max_warm_slots = int(os.environ.get("FOODSAFE_MULTITASK_WARM_SLOTS", "1"))
        self._warm_lru: list[LiteRTClassifierSlot] = []
        self.variant_slot = LiteRTClassifierSlot(
            "biryani_variant",
            Path(os.environ.get("BIRYANI_VARIANT_TFLITE_PATH", REPO_ROOT / "biryani_variant" / "biryani_variant.tflite")),
            Path(os.environ.get("BIRYANI_VARIANT_METADATA_PATH", REPO_ROOT / "biryani_variant" / "metadata.json")),
        )
        self.regional_slot = LiteRTClassifierSlot(
            "regional_biryani",
            Path(os.environ.get("REGIONAL_BIRYANI_TFLITE_PATH", REPO_ROOT / "ml" / "biryani" / "models" / "regional_biryani.tflite")),
            Path(os.environ.get("REGIONAL_BIRYANI_METADATA_PATH", REPO_ROOT / "ml" / "biryani" / "models" / "metadata.json")),
        )
        self.rice_slot = LiteRTClassifierSlot(
            "cooked_rice_variety",
            Path(os.environ.get("RICE_VARIETY_TFLITE_PATH", REPO_ROOT / "rice_variety" / "cooked_model" / "cooked_rice_variety.tflite")),
            Path(os.environ.get("RICE_VARIETY_METADATA_PATH", REPO_ROOT / "rice_variety" / "cooked_model" / "metadata.json")),
        )

    def _run_slot(self, slot: LiteRTClassifierSlot, rgb_uint8: np.ndarray) -> dict[str, Any] | None:
        with self._pool_lock:
            if self._max_warm_slots > 0 and slot not in self._warm_lru:
                while len(self._warm_lru) >= self._max_warm_slots:
                    evict = self._warm_lru.pop(0)
                    if evict._loaded:
                        evict.unload()
                        self._gc.collect()
            res = slot.predict_rgb(rgb_uint8)
            if slot._loaded:
                if slot in self._warm_lru:
                    self._warm_lru.remove(slot)
                self._warm_lru.append(slot)
            return res

    def health_summary(self) -> dict[str, Any]:
        return {
            "biryani_variant_available": self.variant_slot.is_available(),
            "biryani_variant_loaded": self.variant_slot._loaded,
            "regional_biryani_available": self.regional_slot.is_available(),
            "regional_biryani_loaded": self.regional_slot._loaded,
            "cooked_rice_variety_available": self.rice_slot.is_available(),
            "cooked_rice_variety_loaded": self.rice_slot._loaded,
        }

    def predict_variant(self, rgb_uint8: np.ndarray, binary_biryani_score: float | None = None) -> dict[str, Any]:
        raw = self._run_slot(self.variant_slot, rgb_uint8)
        if not raw:
            return {
                "available": False,
                "variant": "biryani" if (binary_biryani_score or 0.0) >= 0.945 else "other_food",
                "display_name": "Biryani" if (binary_biryani_score or 0.0) >= 0.945 else "Other Food",
                "confidence": round(float(binary_biryani_score or 0.0), 4),
                "is_confident": False,
                "is_rice_dish": bool((binary_biryani_score or 0.0) >= 0.945),
                "is_biryani": bool((binary_biryani_score or 0.0) >= 0.945),
                "message": "Extended biryani variant model unavailable; showing preserved Stage-2 binary prediction.",
            }

        lbl = raw["label"]
        conf = raw["confidence"]
        if not raw["is_confident"]:
            # If preserved binary gate says Biryani >= 0.945, keep Biryani parent with uncertain variant note
            is_bir = bool((binary_biryani_score or 0.0) >= 0.945 or any("biryani" in c["label"] for c in raw["candidates"][:2]))
            return {
                "available": True,
                "variant": "uncertain_variant",
                "display_name": "Uncertain Biryani Variant" if is_bir else "Uncertain Dish Variant",
                "confidence": conf,
                "threshold": raw["threshold"],
                "is_confident": False,
                "is_rice_dish": is_bir,
                "is_biryani": is_bir,
                "candidates": [
                    {"variant": VARIANT_DISPLAY.get(c["label"], c["label"]), "key": c["label"], "confidence": c["confidence"]}
                    for c in raw["candidates"]
                ],
                "model_info": raw["model_info"],
                "message": f"Visual evidence ambiguous between dish variants (top score {conf:.1%} < {raw['threshold']:.1%}).",
            }

        disp = VARIANT_DISPLAY.get(lbl, lbl.replace("_", " ").title())
        is_bir = lbl.endswith("_biryani")
        is_rice = is_bir or lbl == "other_rice_dishes"
        return {
            "available": True,
            "variant": lbl,
            "display_name": disp,
            "confidence": conf,
            "threshold": raw["threshold"],
            "is_confident": True,
            "is_rice_dish": is_rice,
            "is_biryani": is_bir,
            "candidates": [
                {"variant": VARIANT_DISPLAY.get(c["label"], c["label"]), "key": c["label"], "confidence": c["confidence"]}
                for c in raw["candidates"]
            ],
            "model_info": raw["model_info"],
            "message": f"Identified {disp} ({conf * 100:.1f}% model confidence).",
        }

    def predict_regional_style(self, rgb_uint8: np.ndarray, visual_cues: list[str] | None = None) -> dict[str, Any]:
        raw = self._run_slot(self.regional_slot, rgb_uint8)
        disclaimer = "Regional biryani style is a visual culinary estimate only; geographic or restaurant origin cannot be certified from an image."
        if not raw:
            return {
                "available": False,
                "status": "MODEL_UNAVAILABLE",
                "regional_style": "unknown",
                "style_name": "Other / Unknown Biryani",
                "confidence": 0.0,
                "message": "Regional biryani style could not be confidently identified.",
                "supporting_visual_evidence": visual_cues or [],
                "origin_disclaimer": disclaimer,
            }

        lbl = raw["label"].lower()
        conf = raw["confidence"]
        alts = [
            {
                "key": c["label"],
                "style": (REGIONAL_BIRYANI_KNOWLEDGE.get(c["label"].lower()) or {}).get("style_name", c["label"].title()),
                "confidence": c["confidence"],
            }
            for c in raw["candidates"]
        ]

        if not raw["is_confident"]:
            return {
                "available": True,
                "status": "UNCERTAIN_REGIONAL_STYLE",
                "regional_style": "unknown",
                "style_name": "Other / Unknown Biryani",
                "confidence": conf,
                "threshold": raw["threshold"],
                "is_confident": False,
                "message": "Regional biryani style could not be confidently identified.",
                "alternatives": alts,
                "supporting_visual_evidence": visual_cues or [],
                "model_info": raw["model_info"],
                "origin_disclaimer": disclaimer,
            }

        kb = REGIONAL_BIRYANI_KNOWLEDGE.get(lbl, {})
        style_name = kb.get("style_name", lbl.title())
        return {
            "available": True,
            "status": "REGIONAL_IDENTIFIED",
            "regional_style": lbl,
            "style_name": style_name,
            "te_name": kb.get("te_name"),
            "confidence": conf,
            "threshold": raw["threshold"],
            "is_confident": True,
            "region": kb.get("region"),
            "preferred_rice": kb.get("preferred_rice"),
            "cooking_style": kb.get("cooking_style"),
            "visual_signature": kb.get("visual_signature"),
            "visual_signature_te": kb.get("visual_signature_te"),
            "traditional_accompaniments": kb.get("traditional_accompaniments"),
            "typical_kcal_per_100g": kb.get("typical_kcal_per_100g"),
            "alternatives": alts,
            "supporting_visual_evidence": visual_cues or [],
            "model_info": raw["model_info"],
            "message": f"Predicted regional style: {style_name} ({conf * 100:.1f}% visual match).",
            "origin_disclaimer": disclaimer,
        }

    def predict_cooked_rice(self, rgb_uint8: np.ndarray, morphology_metrics: dict[str, Any] | None = None) -> dict[str, Any] | None:
        raw = self._run_slot(self.rice_slot, rgb_uint8)
        if not raw:
            return None

        m = morphology_metrics or {}
        g_shape = m.get("grain_shape") or "Mixed cooked grain matrix"
        med_ar = m.get("median_aspect_ratio")
        ar_txt = f" (measured median L/W {med_ar})" if med_ar else ""

        lbl = raw["label"]
        conf = raw["confidence"]
        if not raw["is_confident"]:
            # Fallback honestly to morphological description rather than forcing an unverified cultivar
            if isinstance(med_ar, (int, float)) and med_ar >= 2.9:
                desc = f"Other long-grain rice (elongated cooked appearance{ar_txt})"
            elif isinstance(med_ar, (int, float)) and med_ar >= 2.2:
                desc = f"Other medium-grain rice{ar_txt}"
            else:
                desc = "Unknown rice variety (clustered cooked dish obscures exact cultivar)"
            return {
                "type": "unknown",
                "display_name": desc,
                "grain_description": g_shape,
                "confidence": conf,
                "status": "uncertain_fallback",
                "scientific_label": "Oryza sativa L. (Cooked Grain Morphological Group)",
                "model_source": "cooked_rice_tflite_with_morphology_fallback",
                "model_status": f"Cooked Rice TFLite confidence ({conf:.1%}) below {raw['threshold']:.1%}; reverted safely to grain morphology.",
                "notice": (
                    "Exact rice cultivar could not be verified reliably from cooked dish appearance alone. "
                    f"Morphological fallback indicates: {g_shape}{ar_txt}."
                ),
                "evidence": f"Top neural candidates below rejection threshold: {raw['candidates'][:2]}.",
                "candidates": raw["candidates"],
            }

        info = COOKED_RICE_DISPLAY.get(lbl, COOKED_RICE_DISPLAY["other_cooked_rice"])
        return {
            "type": info["type"],
            "display_name": info["display_name"],
            "grain_description": info["grain_description"],
            "confidence": conf,
            "status": "prediction_available",
            "scientific_label": info["scientific_label"],
            "model_source": "cooked_rice_variety_tflite",
            "model_status": f"Cooked Rice Variety TFLite ({raw['model_info']['architecture']}) active — evaluated strictly on cooked dishes.",
            "notice": (
                f"Visual evidence aligns with {info['display_name']} ({conf * 100:.1f}% confidence). "
                "Cultivar identification from cooked dishes carries higher uncertainty than raw spread kernels."
            ),
            "evidence": f"Visual profile matched {lbl}{ar_txt}. Grain shape: {g_shape}.",
            "candidates": raw["candidates"],
            "model_info": raw["model_info"],
        }


_POOL: MultiTaskModelPool | None = None
_POOL_LOCK = threading.Lock()


def get_multitask_model_pool() -> MultiTaskModelPool:
    global _POOL
    if _POOL is not None:
        return _POOL
    with _POOL_LOCK:
        if _POOL is None:
            _POOL = MultiTaskModelPool()
    return _POOL
