"""Rice Intelligence Pipeline combining OpenCV Watershed Morphometry & Culinary/Nutrition Layers."""

from __future__ import annotations

import logging
from typing import Any

import cv2
import numpy as np
from PIL import Image

from .color_engine import analyze_rice_color
from .config import DEFAULT_RICE_CONTRIBUTION_WEIGHT
from .culinary_engine import evaluate_culinary_profile
from .hygiene_engine import evaluate_visual_hygiene
from .morphology_engine import check_image_quality, segment_and_analyze_grains
from .nutrition_engine import get_rice_nutrition_profile
from .quality_engine import assess_rice_quality
from .variety_classifier import classify_rice_variety

logger = logging.getLogger(__name__)


def analyze_rice_image(
    image_input: Any,
    rice_contribution_weight: float | None = None,
    mm_per_px: float | None = None,
    cooked_variety_override: dict[str, Any] | None = None,
    regional_style_hint: str | None = None,
) -> dict[str, Any]:
    """Main entrypoint for Rice Intelligence Analysis (Watershed CV + Culinary & Nutrition Layer)."""
    if rice_contribution_weight is None:
        rice_contribution_weight = DEFAULT_RICE_CONTRIBUTION_WEIGHT

    cv_img = None
    try:
        if isinstance(image_input, np.ndarray):
            cv_img = image_input
        elif isinstance(image_input, (bytes, bytearray)):
            nparr = np.frombuffer(image_input, np.uint8)
            cv_img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        elif isinstance(image_input, Image.Image):
            rgb = np.array(image_input.convert("RGB"))
            cv_img = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        elif isinstance(image_input, str):
            cv_img = cv2.imread(image_input)
    except Exception as exc:
        return {"success": False, "food": "biryani", "message": f"Error decoding image: {exc}", "rice": None}

    if cv_img is None or cv_img.size == 0:
        return {"success": False, "food": "biryani", "message": "Unable to read or decode image file.", "rice": None}

    is_good, quality_msg = check_image_quality(cv_img)
    if not is_good:
        return {"success": False, "food": "biryani", "message": quality_msg, "rice": None}

    morphology = segment_and_analyze_grains(cv_img, mm_per_px=mm_per_px)
    if not morphology.get("success", False) or not morphology.get("rice_detected", False):
        return {
            "success": False,
            "food": "unknown",
            "module": "rice_intelligence",
            "rice_contribution_weight": rice_contribution_weight,
            "message": morphology.get(
                "reason",
                "Rice analysis is only supported for rice dishes. No prominent rice grains detected in image.",
            ),
            "rice": {
                "type": "unknown",
                "confidence": 0.0,
                "scientific_label": "Unidentified / Non-Rice Image",
                "model_source": "optical_watershed_morphometry",
                "model_status": "No prominent rice grain geometry detected.",
                "variety_notice": "Image does not exhibit detectable rice grains. Rice analysis is restricted to supported rice dishes.",
                "grain_context": "no_rice_detected",
                "is_cooked_dish": False,
                "nutrition": None,
                "glycemic_information": None,
            },
        }

    color_res = analyze_rice_color(cv_img)

    if cooked_variety_override and cooked_variety_override.get("status") == "prediction_available":
        variety_res = cooked_variety_override
    else:
        variety_res = classify_rice_variety(morphology, color_res, cv_img=cv_img)

    quality_res = assess_rice_quality(morphology, color_res)
    culinary_res = evaluate_culinary_profile(variety_res, morphology, quality_res)

    # Integrate regional culinary suitability advisor cleanly
    suitability_detail = culinary_res["biryani_suitability"]
    try:
        from nutrition.culinary_advisor import evaluate_biryani_suitability

        adv = evaluate_biryani_suitability(
            morphology.get("metrics"),
            rice_variety=variety_res.get("type", "unknown"),
            regional_style=regional_style_hint,
            is_cooked_dish=bool(morphology.get("is_cooked_dish", False)),
        )
        suitability_detail = {
            **suitability_detail,
            "category": adv["category"],
            "simple_explanation": adv["simple_explanation"],
            "why_preferred": adv["why_preferred"],
            "advantages": adv["advantages"],
            "disadvantages": adv["disadvantages"],
            "alternatives": adv["alternatives"],
            "compatible_styles": adv["compatible_styles"],
            "observed_vs_documented_note": adv["observed_vs_documented_note"],
        }
    except Exception as exc:
        logger.debug("Extended culinary suitability helper skipped cleanly: %s", exc)

    nutrition_res = get_rice_nutrition_profile(variety_res.get("type", "unknown"))
    hygiene_res = evaluate_visual_hygiene(morphology, color_res, quality_res)
    metrics = morphology.get("metrics") or {}

    return {
        "success": True,
        "food": "biryani",
        "module": "rice_intelligence",
        "rice_contribution_weight": rice_contribution_weight,
        "design_hypothesis_note": (
            f"Rice quality contributes a configurable {int(rice_contribution_weight * 100)}% to the overall Biryani assessment design hypothesis."
        ),
        "rice": {
            "type": variety_res.get("type", "unknown"),
            "display_name": variety_res.get("display_name") or variety_res.get("type", "unknown").replace("_", " ").title(),
            "grain_description": variety_res.get("grain_description") or metrics.get("grain_shape"),
            "confidence": variety_res.get("confidence", 0.0),
            "scientific_label": variety_res.get("scientific_label", ""),
            "model_source": variety_res.get("model_source", "optical_watershed_morphometry"),
            "model_status": variety_res.get("model_status", ""),
            "variety_notice": variety_res.get("notice", ""),
            "evidence": variety_res.get("evidence", ""),
            "grain_context": morphology.get("grain_segmentation_mode", "individual_raw_watershed"),
            "is_cooked_dish": morphology.get("is_cooked_dish", False),
            "segmented_grains_count": morphology.get("segmented_grains_count", 0),
            "overlay_data_url": morphology.get("overlay_data_url"),
            "visual_characteristics": {
                "grain_length_px": metrics.get("median_length_px"),
                "grain_width_px": metrics.get("median_width_px"),
                "grain_length_mm": metrics.get("median_length_mm"),
                "grain_width_mm": metrics.get("median_width_mm"),
                "physical_scale_calibrated": metrics.get("physical_scale_calibrated", False),
                "aspect_ratio": metrics.get("median_aspect_ratio"),
                "p75_aspect_ratio": metrics.get("p75_aspect_ratio"),
                "max_aspect_ratio": metrics.get("max_aspect_ratio"),
                "grain_elongation": metrics.get("grain_elongation"),
                "elongation_label": metrics.get("elongation_label"),
                "grain_shape": metrics.get("grain_shape"),
                "uniformity": metrics.get("uniformity", "medium"),
                "grain_separation": metrics.get("grain_separation"),
                "separation_score": metrics.get("separation_score"),
                "clumping_level": metrics.get("clumping_level"),
                "apparent_stickiness": metrics.get("apparent_stickiness"),
                "colour": color_res.get("dominant_color", "Normal"),
                "colour_distribution": metrics.get("colour_distribution"),
                "visible_texture": metrics.get("visible_texture"),
                "brightness_score": color_res.get("brightness_score"),
                "visible_discoloration": color_res.get("visible_discoloration", False),
                "discoloration_details": color_res.get("discoloration_details", []),
                "calibration_note": metrics.get("calibration_note"),
            },
            "quality": {
                "indicator": quality_res.get("indicator", "medium"),
                "broken_grains": metrics.get("broken_grain_percentage"),
                "foreign_material": quality_res.get("foreign_material", False),
                "abnormal_grains": quality_res.get("abnormal_grains", False),
                "reason": quality_res.get("reason", ""),
                "scientific_disclaimer": quality_res.get("scientific_disclaimer", ""),
            },
            "biryani_suitability": suitability_detail,
            "culinary_profile": culinary_res["culinary_profile"],
            "nutrition": nutrition_res["nutrition"],
            "glycemic_information": nutrition_res["glycemic_information"],
            "hygiene_indicator": {
                "rating": hygiene_res.get("rating", "Good visible condition"),
                "visible_concerns": hygiene_res.get("visible_concerns", []),
                "limitations": hygiene_res.get("limitations", "Image-based visual assessment only."),
            },
        },
    }
