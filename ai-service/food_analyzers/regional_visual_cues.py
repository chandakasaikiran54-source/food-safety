"""Supporting OpenCV visual-feature extractor for Regional Biryani predictions.

Extracts multi-cue surface features (saffron/white layering, caramelized birista onions,
herb mint/green-masala infusion, fried potato / whole boiled egg candidates, reddish masala,
dark pepper specks, cashew/raisin garnish cues) presented solely as supporting visual
evidence alongside the TFLite classifier — never determining regional style from one cue.
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np


def extract_regional_visual_cues(cv_image: np.ndarray, rice_metrics: dict[str, Any] | None = None) -> list[str]:
    if cv_image is None or cv_image.size == 0:
        return []

    work = cv_image
    h, w = work.shape[:2]
    if max(h, w) > 480:
        sc = 480.0 / float(max(h, w))
        work = cv2.resize(work, (int(w * sc), int(h * sc)), interpolation=cv2.INTER_AREA)

    hsv = cv2.cvtColor(work, cv2.COLOR_BGR2HSV)
    lab = cv2.cvtColor(work, cv2.COLOR_BGR2LAB)
    total_px = float(work.shape[0] * work.shape[1])

    h_ch, s_ch, v_ch = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]

    # 1. White vs saffron rice layering
    white_ratio = float(np.sum((s_ch < 48) & (v_ch > 155))) / total_px
    saffron_ratio = float(np.sum((h_ch >= 12) & (h_ch <= 34) & (s_ch >= 65) & (v_ch >= 90))) / total_px

    # 2. Reddish-orange masala tone (Ambur / Sindhi style cue)
    red_masala_ratio = float(np.sum(((h_ch < 12) | (h_ch >= 165)) & (s_ch >= 85) & (v_ch >= 55))) / total_px

    # 3. Fresh green herb / ground green masala ratio (Donne herb matrix vs scattered garnish)
    green_ratio = float(np.sum((h_ch >= 35) & (h_ch <= 88) & (s_ch >= 45) & (v_ch >= 35))) / total_px

    # 4. Caramelized birista brown strands
    birista_ratio = float(np.sum((h_ch >= 8) & (h_ch <= 24) & (s_ch >= 55) & (v_ch >= 28) & (v_ch <= 95))) / total_px

    # 5. Smooth pale oval contour candidate (egg / halved boiled potato heuristic cue)
    a_ch, b_ch = lab[:, :, 1], lab[:, :, 2]
    smooth_pale = ((lab[:, :, 0] > 160) & (np.abs(a_ch.astype(np.int16) - 128) < 16) & (b_ch < 152)).astype(np.uint8) * 255
    smooth_pale = cv2.morphologyEx(smooth_pale, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    contours, _ = cv2.findContours(smooth_pale, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    large_pale_ovals = sum(
        1 for c in contours
        if (total_px * 0.015) <= cv2.contourArea(c) <= (total_px * 0.20)
        and (cv2.contourArea(c) / float(max(1.0, cv2.contourArea(cv2.convexHull(c))))) > 0.72
    )

    cues: list[str] = []
    if rice_metrics:
        g_shape = rice_metrics.get("grain_shape")
        med_ar = rice_metrics.get("median_aspect_ratio")
        if g_shape and med_ar:
            cues.append(f"Segmented visible rice grain shape aligns with {g_shape} (median L/W {med_ar}).")

    if white_ratio > 0.09 and saffron_ratio > 0.06:
        cues.append("Two-tone white and saffron-yellow rice distribution visible across plated surface.")
    elif saffron_ratio > 0.14:
        cues.append("Prominent golden saffron/turmeric rice coloration observed.")

    if green_ratio > 0.14:
        cues.append("Widespread herb-green coloration visible across rice matrix (consistent with fresh mint/coriander masala preparations).")
    elif green_ratio > 0.015:
        cues.append("Scattered green herb garnish (mint/coriander leaf pockets) visible.")

    if red_masala_ratio > 0.12:
        cues.append("Warm terracotta/red-orange chili-tomato spice coating visible across grains.")

    if birista_ratio > 0.04:
        cues.append("Dark caramelized strands/clusters consistent with fried onions (birista) or roasted whole spices detected.")

    if large_pale_ovals >= 1:
        cues.append("Smooth compact pale-cream oval object detected alongside grains (possible boiled egg half or peeled potato piece).")

    return cues[:6]
