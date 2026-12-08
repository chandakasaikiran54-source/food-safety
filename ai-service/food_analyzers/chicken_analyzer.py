"""Computer-vision Chicken Surface Appearance Analyzer (Phase 8).

Uses lighting-corrected RGB, HSV, and CIELAB segmentation, browning distribution
histograms, marinade/turmeric/chilli-coating compensation, texture energy, and
specular surface sheen analysis. Never infers internal doneness or bacterial
safety from surface color alone; always recommends a 74C food thermometer check.
"""

from __future__ import annotations

import base64
import io
from typing import Any

import cv2
import numpy as np
from PIL import Image


def _gray_world_blend(bgr: np.ndarray, strength: float = 0.55) -> np.ndarray:
    b, g, r = cv2.split(bgr.astype(np.float32))
    mb, mg, mr = max(1.0, float(b.mean())), max(1.0, float(g.mean())), max(1.0, float(r.mean()))
    gray_avg = (mb + mg + mr) / 3.0
    balanced = cv2.merge([
        np.clip(b * (gray_avg / mb), 0, 255),
        np.clip(g * (gray_avg / mg), 0, 255),
        np.clip(r * (gray_avg / mr), 0, 255),
    ])
    out = np.clip((1.0 - strength) * bgr.astype(np.float32) + strength * balanced, 0, 255).astype(np.uint8)
    return out


def _encode_overlay_data_url(bgr_overlay: np.ndarray, max_side: int = 480) -> str:
    h, w = bgr_overlay.shape[:2]
    if max(h, w) > max_side:
        sc = max_side / float(max(h, w))
        bgr_overlay = cv2.resize(bgr_overlay, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
    rgb = cv2.cvtColor(bgr_overlay, cv2.COLOR_BGR2RGB)
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="JPEG", quality=82)
    return f"data:image/jpeg;base64,{base64.b64encode(buf.getvalue()).decode('ascii')}"


def analyze_chicken_appearance(
    cv_image: np.ndarray,
    dish_hint: str | None = None,
    confidence_hint: float | None = None,
) -> dict[str, Any]:
    """Segments confident cooked chicken regions and characterizes visible surface browning."""
    safety_msg = (
        "Colour cannot verify internal doneness or microbiological safety. "
        "Always check that chicken reaches an internal temperature of 74°C (165°F) with a food thermometer."
    )

    if cv_image is None or cv_image.size == 0:
        return {
            "analyzed": False,
            "chicken_detected": False,
            "confidence": 0.0,
            "summary": "Chicken appearance analysis unavailable for empty or invalid image.",
            "thermometer_safety_message": safety_msg,
        }

    hint = str(dish_hint or "").lower()
    excluded = any(x in hint for x in ("vegetable biryani", "veg biryani", "egg biryani", "prawn biryani", "dosa", "idli", "jeera rice", "curd rice", "lemon rice", "plain cooked rice"))
    if excluded and "chicken" not in hint:
        return {
            "analyzed": False,
            "chicken_detected": False,
            "confidence": 0.0,
            "reason_code": "DISH_NOT_CHICKEN",
            "summary": "Chicken appearance analysis skipped because this dish does not indicate chicken.",
            "thermometer_safety_message": safety_msg,
        }

    h, w = cv_image.shape[:2]
    work = cv_image
    if max(h, w) > 560:
        sc = 560.0 / float(max(h, w))
        work = cv2.resize(cv_image, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)
    wh, ww = work.shape[:2]
    total_px = float(wh * ww)

    # Subtle lighting correction so warm kitchen bulbs don't skew Maillard browns
    corr = _gray_world_blend(work, strength=0.50)
    hsv = cv2.cvtColor(corr, cv2.COLOR_BGR2HSV)
    lab = cv2.cvtColor(corr, cv2.COLOR_BGR2LAB)
    gray = cv2.cvtColor(corr, cv2.COLOR_BGR2GRAY)

    # Candidate meat/roasted/fried chicken color envelope in HSV + CIELAB:
    # Cohesive warm amber, reddish marinade, or roasted dark-brown chunks with mid/high chroma,
    # excluding bright pale rice (L > 185 & S < 70) and herb green (H in [38, 90]).
    l_ch = lab[:, :, 0]
    a_ch = lab[:, :, 1]  # >128 leans red/warm meat/chilli
    b_ch = lab[:, :, 2]  # >128 leans yellow/golden brown
    h_ch = hsv[:, :, 0]
    s_ch = hsv[:, :, 1]
    v_ch = hsv[:, :, 2]

    warm_hue = (h_ch <= 26) | (h_ch >= 165)
    not_bright_white_rice = ~((l_ch > 182) & (s_ch < 75))
    not_green_herb = ~((h_ch >= 35) & (h_ch <= 92) & (s_ch > 45))
    meat_chroma = (a_ch >= 131) & (b_ch >= 132) & (s_ch >= 42) & (v_ch >= 28) & (v_ch <= 235)
    # Include deep charred brown crust pockets adjacent to warm regions
    dark_roast = (v_ch >= 18) & (v_ch < 75) & (a_ch >= 126) & (b_ch >= 124)

    raw_mask = (warm_hue & meat_chroma & not_bright_white_rice & not_green_herb) | dark_roast
    mask_u8 = raw_mask.astype(np.uint8) * 255

    # Morphological closing & opening to isolate cohesive meat pieces rather than thin single rice grains
    k_open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    k_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    cleaned = cv2.morphologyEx(mask_u8, cv2.MORPH_OPEN, k_open)
    cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, k_close)

    contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_piece_area = total_px * 0.012
    is_dedicated_chicken_dish = "chicken" in hint or "fry" in hint

    valid_regions = []
    final_mask = np.zeros((wh, ww), dtype=np.uint8)
    for cnt in contours:
        area = float(cv2.contourArea(cnt))
        if area < min_piece_area:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        # Meat chunks are more compact/solid than scattered masala sprinkles
        solidity = area / float(max(1.0, cv2.contourArea(cv2.convexHull(cnt))))
        if solidity < 0.45:
            continue
        cv2.drawContours(final_mask, [cnt], -1, 255, thickness=-1)
        valid_regions.append((x, y, bw, bh, area, cnt))

    meat_area_ratio = float(cv2.countNonZero(final_mask)) / total_px

    # Confidence gate: never claim chicken appearance unless evidence is credible
    explicit_chicken_model = ("chicken fry" in hint or "chicken_biryani" in hint or "chicken biryani" in hint)
    if (not valid_regions) or meat_area_ratio < (0.025 if explicit_chicken_model else 0.065):
        return {
            "analyzed": False,
            "chicken_detected": False,
            "confidence": round(float(confidence_hint or 0.0), 3) if explicit_chicken_model else round(min(0.45, meat_area_ratio * 6.0), 3),
            "reason_code": "CHICKEN_NOT_CONFIDENTLY_VISIBLE",
            "summary": "Chicken pieces could not be confidently segmented from surrounding rice, spices, or container.",
            "thermometer_safety_message": safety_msg,
        }

    # Pixel measurements inside detected chicken regions
    idx = final_mask > 0
    roi_l = l_ch[idx].astype(np.float32) * (100.0 / 255.0)  # true L* approx [0..100]
    roi_a = a_ch[idx].astype(np.float32) - 128.0             # positive = red/chilli
    roi_b = b_ch[idx].astype(np.float32) - 128.0             # positive = yellow/turmeric
    roi_v = v_ch[idx].astype(np.float32)
    roi_s = s_ch[idx].astype(np.float32)

    mean_l = float(np.mean(roi_l))
    std_l = float(np.std(roi_l))
    mean_a = float(np.mean(roi_a))
    mean_b = float(np.mean(roi_b))

    # Browning zones calibrated against L* luminance and chroma within meat segments
    # Very dark/charred: dark L* (< 22) and low chroma saturation (true carbonized dark vs red marinade)
    charred_mask = (roi_l < 22.0) & (np.sqrt(roi_a**2 + roi_b**2) < 28.0)
    dark_brown_mask = (~charred_mask) & (roi_l < 38.0)
    golden_brown_mask = (roi_l >= 38.0) & (roi_l <= 66.0)
    light_surface_mask = roi_l > 66.0

    n_px = float(len(roi_l))
    char_pct = round(100.0 * float(np.sum(charred_mask)) / n_px, 1)
    dark_pct = round(100.0 * float(np.sum(dark_brown_mask)) / n_px, 1)
    golden_pct = round(100.0 * float(np.sum(golden_brown_mask)) / n_px, 1)
    light_pct = round(100.0 * float(np.sum(light_surface_mask)) / n_px, 1)

    # Marinade / spice coating assessment (high +a* chilli / high +b* turmeric shifts apparent hue)
    heavy_spice_coating = bool((mean_a > 24.0 or mean_b > 28.0) and float(np.mean(roi_s)) > 115.0)
    poor_lighting = bool(mean_l < 24.0 or float(np.mean(l_ch)) < 55.0 or float(np.mean(l_ch)) > 235.0)

    # Texture crispness inside bounding meat region via Laplacian gradient energy
    lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F))
    texture_energy = float(np.mean(lap[idx]))
    if texture_energy >= 18.0:
        texture_label = "Textured or crisp fried/roasted exterior"
    elif texture_energy >= 10.0:
        texture_label = "Moderately textured spice-crusted surface"
    else:
        texture_label = "Smooth, moist, or gravy/marinade-glazed surface"

    # Specular sheen -> apparent surface oiliness
    specular_ratio = float(np.sum((roi_v > 215.0) & (roi_s < 85.0))) / n_px
    if specular_ratio > 0.08:
        oiliness_label = "Pronounced glossy surface sheen (apparent oiliness)"
    elif specular_ratio > 0.025:
        oiliness_label = "Moderate surface sheen"
    else:
        oiliness_label = "Matte / low visible surface oil"

    if heavy_spice_coating:
        coating_label = "Noticeable turmeric / chilli masala spice coating"
    elif light_pct > 25.0 and texture_energy > 14.0:
        coating_label = "Light crust or dry-sear surface coating"
    else:
        coating_label = "Standard roasted/braised meat surface coating"

    # Unevenness across lightness standard deviation
    evenness_label = "relatively even browning" if std_l < 14.5 else "uneven browning variation"
    uneven_browning = bool(std_l >= 14.5)

    # Controlled prompt descriptive summaries & flags
    browning_labels: list[str] = []
    if light_pct >= 28.0:
        browning_labels.append("Light surface browning")
    if golden_pct >= 35.0:
        browning_labels.append("Golden-brown appearance")
    if dark_pct >= 25.0:
        browning_labels.append("Dark brown appearance")
    if uneven_browning:
        browning_labels.append("Uneven browning")
    if char_pct >= 8.0:
        browning_labels.append("Visible charred areas")

    if poor_lighting or (heavy_spice_coating and char_pct < 12.0 and golden_pct < 25.0):
        descriptive_summary = "Surface browning is difficult to assess because of lighting or spice coating."
    elif char_pct >= 9.0:
        descriptive_summary = "Some visible dark or charred surface areas."
    elif golden_pct >= 38.0 and not uneven_browning:
        descriptive_summary = "Golden-brown surface with relatively even browning."
    elif dark_pct >= 35.0:
        descriptive_summary = f"Rich dark-brown roasted/fried surface with {evenness_label}."
    elif light_pct >= 45.0:
        descriptive_summary = f"Light golden surface tones with {evenness_label}; spice coat or braising method may limit browning."
    else:
        descriptive_summary = f"Mixed golden and spiced-brown surface appearance with {evenness_label}."

    # Create clean segmentation overlay showing analyzed meat contours
    overlay = work.copy()
    tinted = overlay.copy()
    cv2.drawContours(tinted, [r[5] for r in valid_regions], -1, (0, 185, 255), thickness=-1)
    overlay = cv2.addWeighted(overlay, 0.72, tinted, 0.28, 0)
    for (x, y, bw, bh, _a, cnt) in valid_regions:
        cv2.drawContours(overlay, [cnt], -1, (255, 215, 0), thickness=2)
        cv2.rectangle(overlay, (x, y), (x + bw, y + bh), (0, 220, 255), 1)
    overlay_data_url = _encode_overlay_data_url(overlay)

    conf = min(0.95, 0.55 + min(0.35, meat_area_ratio * 2.2) + (0.10 if is_dedicated_chicken_dish else 0.0))

    return {
        "analyzed": True,
        "chicken_detected": True,
        "confidence": round(conf, 3),
        "detected_region_count": len(valid_regions),
        "meat_area_ratio": round(meat_area_ratio, 4),
        "summary": descriptive_summary,
        "observed_characteristics": browning_labels,
        "browning_distribution_pct": {
            "light_surface_pct": light_pct,
            "golden_brown_pct": golden_pct,
            "dark_brown_pct": dark_pct,
            "very_dark_charred_pct": char_pct,
        },
        "evenness": evenness_label,
        "uneven_browning": uneven_browning,
        "surface_texture": texture_label,
        "visible_coating": coating_label,
        "apparent_oiliness": oiliness_label,
        "marinade_or_lighting_caveat": (
            "Strong turmeric/chilli pigment or uneven ambient lighting detected; spice colour shifts RGB hue and cannot indicate thermal doneness."
            if (heavy_spice_coating or poor_lighting)
            else "Browning evaluated after lighting compensation; spice marinades still affect visible hue."
        ),
        "overlay_data_url": overlay_data_url,
        "thermometer_safety_message": safety_msg,
    }
