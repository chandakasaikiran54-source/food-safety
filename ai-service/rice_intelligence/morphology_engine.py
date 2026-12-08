"""Advanced Rice Grain Segmentation & Morphometry Engine (Phase 3).

Combines OpenCV gray-world illumination balancing, CIELAB + HSV grain masking,
distance-transform + marker-controlled Watershed segmentation, morphological
elongation & separation/clumping metrics, texture analysis, and optional grain
detection visual overlay generation. Millimeter dimensions are emitted ONLY when
a calibrated physical scale reference is explicitly provided.
"""

from __future__ import annotations

import base64
import io
import logging
from typing import Any

import cv2
import numpy as np
from PIL import Image

from .config import (
    BROKEN_GRAIN_LENGTH_RATIO,
    COOKED_DISH_MIN_SAFFRON_RATIO,
    COOKED_DISH_MIN_SATURATION,
    MIN_GRAINS_FOR_CONFIDENT_ASSESSMENT,
    MIN_IMAGE_HEIGHT,
    MIN_IMAGE_WIDTH,
    MIN_LAPLACIAN_VARIANCE,
    MIN_RICE_PIXEL_RATIO,
)

logger = logging.getLogger(__name__)


def _encode_overlay_data_url(bgr_img: np.ndarray, max_side: int = 480) -> str:
    h, w = bgr_img.shape[:2]
    if max(h, w) > max_side:
        sc = max_side / float(max(h, w))
        bgr_img = cv2.resize(bgr_img, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="JPEG", quality=82)
    return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"


def check_image_quality(cv_image: np.ndarray) -> tuple[bool, str]:
    """Evaluates resolution, blur (Laplacian variance), and exposure."""
    if cv_image is None or cv_image.size == 0:
        return False, "Invalid or empty image file."

    h, w = cv_image.shape[:2]
    if w < MIN_IMAGE_WIDTH or h < MIN_IMAGE_HEIGHT:
        return False, f"Image resolution too low ({w}x{h}). Minimum required is {MIN_IMAGE_WIDTH}x{MIN_IMAGE_HEIGHT}."

    gray = cv2.cvtColor(cv_image, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if lap_var < MIN_LAPLACIAN_VARIANCE:
        return False, f"Image is too blurry (sharpness score: {lap_var:.1f}). Please capture a sharper image."

    mean_brightness = float(np.mean(gray))
    if mean_brightness < 25:
        return False, "Image is underexposed / too dark. Please capture with better lighting."
    if mean_brightness > 245:
        return False, "Image is overexposed / too bright. Please reduce glare or direct flash."

    return True, "Quality check passed."


def _classify_grain_shape(aspect_ratio: float | None) -> str:
    if aspect_ratio is None:
        return "Unresolved / Clustered"
    if aspect_ratio >= 3.20:
        return "Extra-Long Slender"
    if aspect_ratio >= 2.75:
        return "Long Slender"
    if aspect_ratio >= 2.15:
        return "Medium-Grain Slender"
    return "Short / Bold / Oval"


def _compute_color_distribution(hsv: np.ndarray) -> dict[str, float]:
    h, w = hsv.shape[:2]
    total = float(h * w)
    h_ch, s_ch, v_ch = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

    white_ivory = float(np.sum((s_ch < 52) & (v_ch >= 145))) / total
    saffron_gold = float(np.sum((h_ch >= 14) & (h_ch <= 34) & (s_ch >= 52) & (v_ch >= 95))) / total
    masala_amber = float(np.sum(((h_ch < 14) | (h_ch >= 165)) & (s_ch >= 65) & (v_ch >= 55))) / total
    herb_green = float(np.sum((h_ch >= 35) & (h_ch <= 88) & (s_ch >= 45) & (v_ch >= 35))) / total
    dark_spice = float(np.sum(v_ch < 55)) / total

    return {
        "white_ivory_pct": round(white_ivory * 100.0, 1),
        "saffron_gold_pct": round(saffron_gold * 100.0, 1),
        "masala_amber_pct": round(masala_amber * 100.0, 1),
        "herb_green_pct": round(herb_green * 100.0, 1),
        "dark_spice_shadow_pct": round(dark_spice * 100.0, 1),
    }


def segment_and_analyze_grains(
    cv_image: np.ndarray,
    mm_per_px: float | None = None,
) -> dict[str, Any]:
    """Segments cooked or raw rice grains via Watershed + adaptive multi-space masking."""
    orig_h, orig_w = cv_image.shape[:2]
    scale = 1.0
    work = cv_image
    if max(orig_h, orig_w) > 560:
        scale = 560.0 / float(max(orig_h, orig_w))
        work = cv2.resize(cv_image, (int(orig_w * scale), int(orig_h * scale)), interpolation=cv2.INTER_AREA)

    h, w = work.shape[:2]
    total_area = float(h * w)

    gray = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(work, cv2.COLOR_BGR2HSV)
    lab = cv2.cvtColor(work, cv2.COLOR_BGR2LAB)

    mean_saturation = float(np.mean(hsv[:, :, 1]))
    saffron_mask = cv2.inRange(hsv, np.array([12, 40, 60]), np.array([35, 255, 255]))
    saffron_ratio = float(cv2.countNonZero(saffron_mask)) / total_area
    is_cooked_dish = bool(
        mean_saturation >= COOKED_DISH_MIN_SATURATION or saffron_ratio >= COOKED_DISH_MIN_SAFFRON_RATIO
    )

    color_dist = _compute_color_distribution(hsv)

    # Lighting-normalized L* CLAHE + Otsu foreground separation
    clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    enhanced_l = clahe.apply(lab[:, :, 0])
    _, otsu_thresh = cv2.threshold(enhanced_l, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # HSV grain envelope: pale white rice, yellow/saffron dum rice, green-tinted donne rice
    hsv_rice_std = cv2.inRange(hsv, np.array([0, 0, 65]), np.array([42, 235, 255]))
    hsv_rice_herbal = cv2.inRange(hsv, np.array([35, 28, 70]), np.array([85, 210, 240]))
    hsv_mask = cv2.bitwise_or(hsv_rice_std, hsv_rice_herbal)

    combined_mask = cv2.bitwise_and(otsu_thresh, hsv_mask)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    cleaned_mask = cv2.morphologyEx(combined_mask, cv2.MORPH_OPEN, kernel, iterations=1)

    rice_pixel_count = int(cv2.countNonZero(cleaned_mask))
    rice_ratio = rice_pixel_count / total_area

    if rice_ratio < MIN_RICE_PIXEL_RATIO:
        return {
            "success": False,
            "rice_detected": False,
            "is_cooked_dish": is_cooked_dish,
            "reason": "No prominent rice grains detected in image.",
            "metrics": None,
        }

    # Distance transform + Marker-controlled Watershed to split touching rice kernels
    sure_bg = cv2.dilate(cleaned_mask, kernel, iterations=2)
    dist = cv2.distanceTransform(cleaned_mask, cv2.DIST_L2, 5)
    # Local ridge peaks highlight individual kernel cores even in clustered cooked beds
    peak_dil = cv2.dilate(dist, np.ones((3, 3), np.uint8))
    min_ridge = min(2.4, max(1.2, float(dist.max()) * 0.12))
    local_peaks = (dist >= peak_dil - 1e-3) & (dist >= min_ridge)
    sure_fg = (local_peaks | (dist >= max(2.2, float(dist.max()) * 0.42))).astype(np.uint8) * 255

    unknown = cv2.subtract(sure_bg, sure_fg)
    num_labels, markers = cv2.connectedComponents(sure_fg)
    markers = markers + 1
    markers[unknown == 255] = 0
    ws_markers = cv2.watershed(work.copy(), markers)

    # Extract separated grains from Watershed labels first, fallback/supplement with external contours
    min_grain_area = max(22.0, total_area * 0.00018)
    max_single_area = total_area * 0.025
    max_clump_area = total_area * 0.08

    grains: list[dict[str, float]] = []
    lengths: list[float] = []
    widths: list[float] = []
    aspect_ratios: list[float] = []
    grain_contours_draw: list[np.ndarray] = []
    clump_area_px = 0.0
    single_area_px = 0.0

    max_lbl = int(ws_markers.max())
    for lbl in range(2, max_lbl + 1):
        region_mask = (ws_markers == lbl).astype(np.uint8) * 255
        cnts, _ = cv2.findContours(region_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not cnts:
            continue
        cnt = max(cnts, key=cv2.contourArea)
        area = float(cv2.contourArea(cnt))
        if area < min_grain_area or area > max_clump_area:
            continue
        if area > max_single_area:
            clump_area_px += area
            continue
        perimeter = float(cv2.arcLength(cnt, True))
        if perimeter <= 0:
            continue
        rect = cv2.minAreaRect(cnt)
        dim1, dim2 = rect[1]
        if dim1 <= 0 or dim2 <= 0:
            continue
        major_len = max(dim1, dim2)
        minor_wid = min(dim1, dim2)
        ar = major_len / float(minor_wid)
        solidity = area / float(max(1.0, cv2.contourArea(cv2.convexHull(cnt))))
        if 1.25 <= ar <= 7.5 and (major_len / scale) >= 10.0 and minor_wid >= 2.2:
            if solidity < 0.58 and area > total_area * 0.005:
                clump_area_px += area
                continue
            single_area_px += area
            grain_contours_draw.append(cnt)
            orig_len = major_len / scale
            orig_wid = minor_wid / scale
            grains.append({
                "length_px": round(float(orig_len), 1),
                "width_px": round(float(orig_wid), 1),
                "aspect_ratio": round(float(ar), 2),
                "area_px": round(float(area / (scale * scale)), 1),
                "circularity": round(float((4 * np.pi * area) / (perimeter * perimeter)), 3),
            })
            lengths.append(orig_len)
            widths.append(orig_wid)
            aspect_ratios.append(ar)

    # Fallback contour extraction if watershed over-merged into background
    if len(grains) < MIN_GRAINS_FOR_CONFIDENT_ASSESSMENT:
        ext_cnts, _ = cv2.findContours(cleaned_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for cnt in ext_cnts:
            area = float(cv2.contourArea(cnt))
            if area > max_single_area and area <= max_clump_area:
                clump_area_px += area
                continue
            if min_grain_area <= area <= max_single_area:
                perimeter = float(cv2.arcLength(cnt, True))
                if perimeter <= 0:
                    continue
                rect = cv2.minAreaRect(cnt)
                dim1, dim2 = rect[1]
                if dim1 <= 0 or dim2 <= 0:
                    continue
                major_len = max(dim1, dim2)
                minor_wid = min(dim1, dim2)
                ar = major_len / float(minor_wid)
                if 1.25 <= ar <= 7.5 and (major_len / scale) >= 11.0 and minor_wid >= 2.5:
                    single_area_px += area
                    grain_contours_draw.append(cnt)
                    orig_len = major_len / scale
                    orig_wid = minor_wid / scale
                    grains.append({
                        "length_px": round(float(orig_len), 1),
                        "width_px": round(float(orig_wid), 1),
                        "aspect_ratio": round(float(ar), 2),
                    })
                    lengths.append(orig_len)
                    widths.append(orig_wid)
                    aspect_ratios.append(ar)

    # Separation & clumping / apparent stickiness estimation
    rice_mask_area = float(max(1, rice_pixel_count))
    clump_fraction = min(1.0, clump_area_px / rice_mask_area)
    separated_fraction = min(1.0, single_area_px / rice_mask_area)
    lap_energy = float(np.mean(np.abs(cv2.Laplacian(gray, cv2.CV_32F))[cleaned_mask > 0])) if rice_pixel_count > 0 else 0.0

    # High separation means high edge definition + many resolved distinct grain kernels relative to clumps
    separation_score = round(
        max(0.0, min(1.0, 0.55 * separated_fraction + 0.30 * min(1.0, lap_energy / 22.0) + 0.15 * (1.0 - clump_fraction))),
        3,
    )
    if separation_score >= 0.58:
        grain_separation = "high"
        clumping_level = "low"
        apparent_stickiness = "low (distinct separated grains)"
    elif separation_score >= 0.34:
        grain_separation = "moderate"
        clumping_level = "moderate"
        apparent_stickiness = "moderate (light grain clustering)"
    else:
        grain_separation = "poor"
        clumping_level = "high"
        apparent_stickiness = "elevated apparent stickiness / dense clumping"

    if lap_energy >= 18.0:
        texture_label = "Distinct, lightly fluffy separated grain edges"
    elif lap_energy >= 10.5:
        texture_label = "Moderate spice/oil surface coating"
    else:
        texture_label = "Soft, moist, or smooth clustered matrix"

    # Build clean Watershed / Grain Detection Overlay
    overlay = work.copy()
    mask_tint = overlay.copy()
    mask_tint[cleaned_mask > 0] = (40, 180, 95)
    overlay = cv2.addWeighted(overlay, 0.80, mask_tint, 0.20, 0)
    if grain_contours_draw:
        cv2.drawContours(overlay, grain_contours_draw, -1, (0, 235, 255), thickness=1)
    overlay_data_url = _encode_overlay_data_url(overlay)

    has_scale = bool(mm_per_px is not None and float(mm_per_px) > 0)
    mm_factor = float(mm_per_px) if has_scale else None

    total_grains = len(grains)
    if total_grains < MIN_GRAINS_FOR_CONFIDENT_ASSESSMENT:
        if rice_ratio >= 0.12:
            return {
                "success": True,
                "rice_detected": True,
                "is_cooked_dish": is_cooked_dish,
                "grain_segmentation_mode": "bulk_cluster",
                "segmented_grains_count": total_grains,
                "overlay_data_url": overlay_data_url,
                "reason": (
                    "Rice grains are densely packed in a cooked dish or bulk cluster. "
                    "Watershed segmentation found fewer than 5 isolated grains for exact dimensional measurement."
                ),
                "metrics": {
                    "median_length_px": None,
                    "median_width_px": None,
                    "median_length_mm": None,
                    "median_width_mm": None,
                    "physical_scale_calibrated": has_scale,
                    "median_aspect_ratio": None,
                    "mean_aspect_ratio": None,
                    "p75_aspect_ratio": None,
                    "max_aspect_ratio": None,
                    "grain_elongation": None,
                    "elongation_label": "Clustered / Occluded",
                    "grain_shape": "Clustered cooked bed",
                    "uniformity": "undetermined_cluster",
                    "broken_grain_percentage": None,
                    "grain_separation": grain_separation,
                    "separation_score": separation_score,
                    "clumping_level": clumping_level,
                    "apparent_stickiness": apparent_stickiness,
                    "colour_distribution": color_dist,
                    "visible_texture": {"laplacian_energy": round(lap_energy, 2), "label": texture_label},
                    "calibration_note": "Pixel and dimensionless ratio measurements only. Physical millimeter measurements require an explicit calibration target.",
                },
            }
        return {
            "success": False,
            "rice_detected": False,
            "is_cooked_dish": is_cooked_dish,
            "reason": "Insufficient visual evidence. No prominent rice grains could be resolved in the image.",
            "metrics": None,
        }

    median_length = float(np.median(lengths))
    median_width = float(np.median(widths))
    median_ar = float(np.median(aspect_ratios))
    mean_ar = float(np.mean(aspect_ratios))
    p75_ar = float(np.percentile(aspect_ratios, 75))
    max_ar = float(np.max(aspect_ratios))

    std_length = float(np.std(lengths))
    mean_length = float(np.mean(lengths))
    cv_length = (std_length / mean_length) if mean_length > 0 else 1.0

    if cv_length < 0.22:
        uniformity = "high"
    elif cv_length < 0.36:
        uniformity = "medium"
    else:
        uniformity = "low"

    if is_cooked_dish:
        broken_percentage = None
        mode_str = "cooked_watershed_segmented"
    else:
        broken_count = sum(1 for lg in lengths if lg < (median_length * BROKEN_GRAIN_LENGTH_RATIO))
        broken_percentage = (broken_count / float(total_grains)) * 100.0
        mode_str = "individual_raw_watershed"

    shape_desc = _classify_grain_shape(p75_ar if is_cooked_dish else median_ar)

    return {
        "success": True,
        "rice_detected": True,
        "is_cooked_dish": is_cooked_dish,
        "grain_segmentation_mode": mode_str,
        "segmented_grains_count": total_grains,
        "overlay_data_url": overlay_data_url,
        "metrics": {
            "median_length_px": round(median_length, 1),
            "median_width_px": round(median_width, 1),
            "median_length_mm": round(median_length * mm_factor, 2) if mm_factor else None,
            "median_width_mm": round(median_width * mm_factor, 2) if mm_factor else None,
            "physical_scale_calibrated": has_scale,
            "median_aspect_ratio": round(median_ar, 2),
            "mean_aspect_ratio": round(mean_ar, 2),
            "p75_aspect_ratio": round(p75_ar, 2),
            "max_aspect_ratio": round(max_ar, 2),
            "grain_elongation": round(p75_ar / 2.0, 2),
            "elongation_label": shape_desc,
            "grain_shape": shape_desc,
            "uniformity": uniformity,
            "broken_grain_percentage": round(broken_percentage, 1) if broken_percentage is not None else None,
            "grain_separation": grain_separation,
            "separation_score": separation_score,
            "clumping_level": clumping_level,
            "apparent_stickiness": apparent_stickiness,
            "colour_distribution": color_dist,
            "visible_texture": {"laplacian_energy": round(lap_energy, 2), "label": texture_label},
            "calibration_note": (
                f"Scaled via provided calibration factor ({mm_factor:.4f} mm/px)."
                if mm_factor
                else "Measurements reported cleanly in pixels and dimensionless ratios. Physical millimetres require a calibrated scale reference."
            ),
        },
    }
