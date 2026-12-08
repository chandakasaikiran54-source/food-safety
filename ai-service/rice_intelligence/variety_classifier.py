import os
import sys
import logging
from pathlib import Path
from .config import (
    BASMATI_MIN_ASPECT_RATIO,
    SONA_MASURI_MIN_ASPECT_RATIO,
    SONA_MASURI_MAX_ASPECT_RATIO,
    SHORT_GRAIN_MAX_ASPECT_RATIO
)

logger = logging.getLogger(__name__)

# Search paths for trained PyTorch rice classifier checkpoint
CHECKPOINT_CANDIDATES = [
    Path(__file__).resolve().parent.parent / "models" / "rice_classifier.pth",
    Path(__file__).resolve().parent.parent.parent / "rice-classification" / "export" / "rice_classifier.pth"
]

_NEURAL_ENGINE = None

def get_neural_engine():
    global _NEURAL_ENGINE
    if _NEURAL_ENGINE is not None:
        return _NEURAL_ENGINE
    for ckpt in CHECKPOINT_CANDIDATES:
        if ckpt.exists():
            try:
                rice_mod_path = Path(__file__).resolve().parent.parent.parent / "rice-classification"
                if str(rice_mod_path) not in sys.path:
                    sys.path.insert(0, str(rice_mod_path))
                from inference.rice_inference import RiceClassifierInferenceEngine
                _NEURAL_ENGINE = RiceClassifierInferenceEngine(checkpoint_path=ckpt)
                if _NEURAL_ENGINE.is_loaded:
                    logger.info(f"Loaded Neural Rice Classifier from {ckpt}")
                    return _NEURAL_ENGINE
            except Exception as e:
                logger.warning(f"Could not load neural rice classifier: {e}")
    return None

def classify_rice_variety(morphology_result, color_result=None, cv_img=None):
    """
    Classifies rice variety combining Deep Learning computer vision (when trained weights are present)
    with empirical morphological evidence and verified standards:
    - Basmati (Extra Long Slender, aspect ratio >= 3.2)
    - Sona Masuri (Medium Slender, aspect ratio 2.4 - 3.1; note: HMT is a distinct cultivar)
    - Other rice (Short, bold, round, or non-slender grains)
    - Unknown (When visual evidence is insufficient or confidence is low)
    """
    # 1. Attempt Deep Learning Classifier if image is provided and checkpoint exists
    if cv_img is not None:
        engine = get_neural_engine()
        if engine and engine.is_loaded:
            try:
                dl_res = engine.predict(cv_img)
                if dl_res.get("status") == "prediction_available" and dl_res.get("rice_type") in ("basmati", "sona_masuri", "other_rice"):
                    p_type = dl_res["rice_type"]
                    conf = dl_res["confidence"]
                    metrics = (morphology_result or {}).get("metrics") or {}
                    ar_str = f" Aspect ratio: {metrics.get('median_aspect_ratio'):.2f}." if metrics.get("median_aspect_ratio") else ""
                    
                    scientific_map = {
                        "basmati": "Oryza sativa L. (Basmati extra-long slender)",
                        "sona_masuri": "Oryza sativa L. (Medium slender / Sona Masuri candidate)",
                        "other_rice": "Oryza sativa L. (Non-slender / other variety)"
                    }
                    return {
                        "type": p_type,
                        "confidence": conf,
                        "scientific_label": scientific_map.get(p_type, "Oryza sativa L."),
                        "model_source": "deep_learning_vision_classifier",
                        "model_status": "Trained neural classifier active.",
                        "notice": f"Deep-learning vision model confirmed {p_type.replace('_', ' ').title()}.",
                        "evidence": f"Deep visual feature extraction matched {p_type.replace('_', ' ').title()} with {conf*100:.1f}% confidence.{ar_str}",
                        "neural_details": dl_res.get("evidence", {})
                    }
            except Exception as e:
                logger.warning(f"Neural rice prediction error: {e}, falling back to morphology.")

    # 2. Morphology Fallback Handling
    if not morphology_result or not morphology_result.get("success", False):
        return {
            "type": "unknown",
            "confidence": 0.0,
            "scientific_label": "Unidentified / Non-Rice",
            "model_source": "optical_morphology_calibrated_engine",
            "model_status": "Neural model checkpoint not loaded; evaluated via optical morphology.",
            "notice": "Insufficient visual evidence to identify rice variety.",
            "evidence": "No clear rice grain segmentation possible."
        }

    metrics = morphology_result.get("metrics")
    if not metrics:
        return {
            "type": "unknown",
            "confidence": 0.0,
            "scientific_label": "Unknown",
            "model_source": "optical_morphology_calibrated_engine",
            "model_status": "Neural model checkpoint not loaded; evaluated via optical morphology.",
            "notice": "Insufficient visual evidence.",
            "evidence": "Grain morphology metrics could not be extracted."
        }

    median_ar = metrics.get("median_aspect_ratio")
    p75_ar = metrics.get("p75_aspect_ratio") or median_ar
    is_cooked = morphology_result.get("is_cooked_dish", False)
    grain_count = morphology_result.get("segmented_grains_count", 0)

    # 3. Dense Bulk Cluster / Indivisible Rice Bed
    if median_ar is None:
        if morphology_result.get("rice_detected", False):
            return {
                "type": "unknown",
                "confidence": 0.40,
                "scientific_label": "Cooked Rice / Clustered Rice Bed",
                "model_source": "optical_morphology_calibrated_engine",
                "model_status": "Neural model checkpoint not loaded; evaluated via optical morphology.",
                "notice": (
                    "Rice grains are densely clustered in a cooked dish or bulk pile. "
                    "Individual grain boundaries cannot be isolated to definitively determine variety without separate single grains."
                ),
                "evidence": "Clustered cooked rice grains detected without individual grain boundary isolation."
            }
        return {
            "type": "unknown",
            "confidence": 0.0,
            "scientific_label": "Unknown",
            "model_source": "optical_morphology_calibrated_engine",
            "model_status": "Neural model checkpoint not loaded; evaluated via optical morphology.",
            "notice": "Insufficient visual evidence.",
            "evidence": "Grain boundaries could not be resolved."
        }

    # 4. Cooked Dish Specific Handling (e.g. Biryani / Pulao)
    if is_cooked:
        # In a cooked dish, grains swell longitudinally and in girth, curve, overlap, and are partially occluded.
        # Check whether upper-tier exposed grains show clear elongated slenderness typical of Basmati
        if p75_ar >= 2.9 or median_ar >= 2.8:
            return {
                "type": "basmati",
                "confidence": 0.65,
                "scientific_label": "Oryza sativa L. (Basmati extra-long slender candidate - cooked dish observation)",
                "model_source": "optical_morphology_calibrated_engine",
                "model_status": "Neural model checkpoint not loaded; evaluated via optical morphology.",
                "notice": (
                    "Visible cooked grains exhibit elongated slenderness consistent with Basmati rice. "
                    "However, starch gelatinization and grain overlap in cooked dishes prevent definitive varietal certification. "
                    "For physical grading, inspect isolated raw grains on a contrasting surface."
                ),
                "evidence": f"Upper-quartile exposed grain aspect ratio of {p75_ar:.2f} aligns with cooked Basmati elongation."
            }
        else:
            return {
                "type": "unknown",
                "confidence": 0.45,
                "scientific_label": "Cooked Rice / Mixed Food Matrix",
                "model_source": "optical_morphology_calibrated_engine",
                "model_status": "Neural model checkpoint not loaded; evaluated via optical morphology.",
                "notice": (
                    "Rice grains in this cooked dish are clustered, curved, or partially covered by gravy and spices. "
                    "Exposed grain fragments do not provide sufficient optical evidence to confirm variety conclusively. "
                    "To verify variety, capture a clear close-up of separated raw grains on a dark background."
                ),
                "evidence": f"Measured exposed contour aspect ratio (median {median_ar:.2f}) is inconclusive in a cooked mixed matrix."
            }

    # 5. Raw Grain Inspection (Grains spread on contrasting surface)
    # High aspect ratio: Basmati (Extra-Long Slender)
    if median_ar >= BASMATI_MIN_ASPECT_RATIO:
        confidence = min(0.95, 0.72 + (grain_count * 0.01) + ((median_ar - 3.2) * 0.08))
        return {
            "type": "basmati",
            "confidence": round(float(confidence), 2),
            "scientific_label": "Oryza sativa L. (Basmati extra-long slender)",
            "model_source": "optical_morphology_calibrated_engine",
            "model_status": "Neural model checkpoint not loaded; evaluated via optical morphology.",
            "notice": "Morphological slenderness ratio is consistent with certified Basmati grain standards (L/B >= 3.20).",
            "evidence": f"Measured median aspect ratio of {median_ar:.2f} satisfies extra-long slender Basmati morphological criteria."
        }

    # Medium aspect ratio: Sona Masuri candidate (Medium Slender)
    elif SONA_MASURI_MIN_ASPECT_RATIO <= median_ar <= SONA_MASURI_MAX_ASPECT_RATIO:
        confidence = 0.75
        return {
            "type": "sona_masuri",
            "confidence": round(float(confidence), 2),
            "scientific_label": "Oryza sativa L. (Medium slender / Sona Masuri candidate)",
            "model_source": "optical_morphology_calibrated_engine",
            "model_status": "Neural model checkpoint not loaded; evaluated via optical morphology.",
            "notice": (
                "Measured grain dimensions align with Medium Slender standards (2.4 - 3.1). "
                "Identified provisionally as Sona Masuri candidate. "
                "Note: HMT is a distinct cultivar with separate pedigree and cannot be assumed interchangeable without genetic or origin testing."
            ),
            "evidence": f"Measured median aspect ratio of {median_ar:.2f} aligns with medium-slender grain profiles (2.4 - 3.1)."
        }

    # Short / Bold grain: Other rice (Arborio, Ponni, IR64, short grain, etc.)
    elif median_ar < SHORT_GRAIN_MAX_ASPECT_RATIO:
        confidence = 0.85
        return {
            "type": "other_rice",
            "confidence": round(float(confidence), 2),
            "scientific_label": "Oryza sativa L. (Short / Bold / Round grain)",
            "model_source": "optical_morphology_calibrated_engine",
            "model_status": "Neural model checkpoint not loaded; evaluated via optical morphology.",
            "notice": "Grain morphology indicates non-slender (short or bold) raw rice variety, unsuited for traditional dum biryani.",
            "evidence": f"Measured median aspect ratio of {median_ar:.2f} indicates a short/plump grain rather than long-grain biryani rice."
        }

    # Ambiguous intermediate band
    else:
        return {
            "type": "unknown",
            "confidence": 0.45,
            "scientific_label": "Undetermined Rice Variety",
            "model_source": "optical_morphology_calibrated_engine",
            "model_status": "Neural model checkpoint not loaded; evaluated via optical morphology.",
            "notice": "Grain dimensions fall into an intermediate morphological band between slender and bold standards.",
            "evidence": f"Aspect ratio {median_ar:.2f} is inconclusive without laboratory DNA or certified seed testing."
        }

