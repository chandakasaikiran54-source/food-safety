import cv2
import numpy as np
import logging

logger = logging.getLogger(__name__)

def detect_biryani_irregularities(cv_image):
    """
    Identifies visible surface anomalies or irregularities on the food surface:
    - Unusual dark or discolored areas that contrast sharply with the rice matrix
    - Potential scorched portions or foreign-object-like clusters
    Returns a list of irregularity dictionaries:
        [{ 'x': int, 'y': int, 'w': int, 'h': int, 'area_ratio': float, 'description': str }]
    """
    if cv_image is None or cv_image.size == 0:
        return []

    height, width = cv_image.shape[:2]
    total_area = float(height * width)

    # Convert to HSV and grayscale
    hsv = cv2.cvtColor(cv_image, cv2.COLOR_BGR2HSV)
    v = hsv[:, :, 2]
    mean_v = float(np.mean(v))

    # Dark / discolored threshold relative to the overall dish illumination
    # Standard biryani rice has high value (120-220). Anomalously dark regions have low V.
    dark_threshold = min(80, max(40, int(mean_v * 0.52)))

    dark_mask = (v < dark_threshold).astype(np.uint8) * 255

    # Small opening to eliminate single-pixel noise (e.g. tiny spice flakes / pepper dots)
    kernel = np.ones((3, 3), np.uint8)
    cleaned = cv2.morphologyEx(dark_mask, cv2.MORPH_OPEN, kernel)

    contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    irregularities = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        # Significant cluster: area >= 0.3% of the dish
        if area >= (total_area * 0.003):
            x, y, bw, bh = cv2.boundingRect(cnt)
            area_ratio = float(area / total_area)

            # Analyze the region of interest
            roi_v = v[y:y+bh, x:x+bw]
            deep_dark_ratio = float((roi_v < 50).sum() / float(bw * bh + 1e-5))

            # If it has noticeable darkness or notable size
            if deep_dark_ratio > 0.08 or area_ratio >= 0.007:
                irregularities.append({
                    "x": int(x),
                    "y": int(y),
                    "w": int(bw),
                    "h": int(bh),
                    "area_ratio": round(area_ratio, 4),
                    "description": "Noticeable dark or discolored region observed on dish surface"
                })

    return irregularities

def analyze_biryani_visual_quality(cv_image):
    """
    Analyzes an OpenCV image of Biryani for visible appearance, presentation,
    and visible quality indicators.

    Strict Scientific Safety Compliance:
    - Never equates food category recognition with hygiene or safety.
    - Never returns fabricated 95/100 or 'FRESH & APPETIZING' labels by default.
    - Uses controlled statuses:
        'POTENTIAL_VISUAL_CONCERN' | 'NO_OBVIOUS_VISUAL_CONCERN' | 'LOW_IMAGE_QUALITY' | 'UNCERTAIN'
    - Expresses uncertainty when suspicious areas cannot be confirmed from RGB photography.
    - Explicitly marks that RGB photos cannot measure bacteria, pathogens, toxins, or internal temperature.
    """
    if cv_image is None or cv_image.size == 0:
        return {
            "success": False,
            "visualAssessmentStatus": "LOW_IMAGE_QUALITY",
            "message": "Invalid or empty image"
        }

    height, width = cv_image.shape[:2]
    total_pixels = height * width

    # Check minimum resolution
    if width < 180 or height < 180:
        return {
            "success": False,
            "visualAssessmentStatus": "LOW_IMAGE_QUALITY",
            "message": "Image resolution is too low. Please upload a clearer image."
        }

    # Convert to HSV & RGB
    hsv = cv2.cvtColor(cv_image, cv2.COLOR_BGR2HSV)
    v_channel = hsv[:, :, 2]
    mean_v = float(np.mean(v_channel))

    # Basic lighting check
    if mean_v < 25 or mean_v > 245:
        return {
            "success": False,
            "visualAssessmentStatus": "LOW_IMAGE_QUALITY",
            "message": "Image lighting is improper. Please capture a clearer image in balanced lighting."
        }

    # 1. Color Palette Analysis
    # Yellow/Orange hues (Hue: 10 - 35)
    mask_saffron = cv2.inRange(hsv, np.array([10, 50, 70]), np.array([35, 255, 255]))
    saffron_pixels = cv2.countNonZero(mask_saffron)
    saffron_ratio = saffron_pixels / float(total_pixels)

    # White/pale rice grains (Low saturation, moderate-to-high value)
    mask_white = cv2.inRange(hsv, np.array([0, 0, 160]), np.array([180, 50, 255]))
    white_pixels = cv2.countNonZero(mask_white)
    white_ratio = white_pixels / float(total_pixels)

    # Green herbs / garnish (mint/coriander leaves) (Hue: 35 - 85, Saturation > 50)
    mask_green = cv2.inRange(hsv, np.array([35, 50, 40]), np.array([85, 255, 220]))
    green_pixels = cv2.countNonZero(mask_green)
    green_ratio = green_pixels / float(total_pixels)

    # Brown / Caramelized fried onions (birista) (Hue 8-25, Low-mid brightness)
    mask_brown = cv2.inRange(hsv, np.array([8, 60, 30]), np.array([25, 220, 120]))
    brown_pixels = cv2.countNonZero(mask_brown)
    brown_ratio = brown_pixels / float(total_pixels)

    # Visible features and positive culinary indicators
    positive_indicators = []
    if saffron_ratio > 0.10:
        positive_indicators.append("Rich saffron and turmeric rice coloration visible.")
    if white_ratio > 0.08 and saffron_ratio > 0.05:
        positive_indicators.append("Distinct multi-toned rice grain separation (dum style) observed.")
    if green_ratio > 0.01:
        positive_indicators.append("Fresh herb garnish (mint/coriander) detected.")
    if brown_ratio > 0.03:
        positive_indicators.append("Caramelized fried onions (birista) visible.")

    # 2. Suspicious Area & Irregularity Assessment
    detected_irregularities = detect_biryani_irregularities(cv_image)
    visible_issues = []

    if detected_irregularities:
        visual_status = "POTENTIAL_VISUAL_CONCERN"
        quality_level = "REQUIRES_INSPECTION"
        reason = "Potential visual irregularity detected. Its cause cannot be confirmed from this image. Please inspect the food carefully."
        visible_issues.append("Potential visual irregularity detected. Its cause cannot be confirmed from this image. Please inspect the food carefully.")
        defect_score = min(40.0, 15.0 * len(detected_irregularities))
    else:
        # Check for excessive general scorching or extreme discoloration
        mask_charred = cv2.inRange(hsv, np.array([0, 0, 0]), np.array([180, 255, 35]))
        charred_ratio = cv2.countNonZero(mask_charred) / float(total_pixels)

        if charred_ratio > 0.06:
            visual_status = "POTENTIAL_VISUAL_CONCERN"
            quality_level = "REQUIRES_INSPECTION"
            reason = "Potential visual irregularity detected (elevated dark/scorched areas). Please inspect carefully."
            visible_issues.append("Noticeable scorched or dark portions observed.")
            defect_score = 25.0
        else:
            visual_status = "NO_OBVIOUS_VISUAL_CONCERN"
            quality_level = "STANDARD_APPEARANCE"
            reason = "No obvious visual concern detected. This does not confirm food safety."
            defect_score = 0.0

    how_to_eat = [
        "Enjoy hot with cooling cucumber or mint raita.",
        "Pair with traditional Mirchi ka Salan or rich baghara baingan gravy.",
        "Accompany with sliced onions, fresh lemon wedges, and mint leaves.",
        "Ensure biryani has been held at safe hot-holding temperatures (above 60°C / 140°F) before consumption."
    ]

    limitations = (
        "Scientific Note: This assessment evaluates visible presentation and RGB optical characteristics only. "
        "Ordinary smartphone or camera photography cannot measure microbial count, bacterial species "
        "(e.g., Bacillus cereus, Salmonella), toxins, or internal chemical safety. "
        "Appearance alone does not prove hygiene or food safety. Always practice standard food safety and temperature control."
    )

    return {
        "success": True,
        "visualAssessmentStatus": visual_status,
        "qualityScore": None,  # No fabricated numerical hygiene score from RGB
        "defectScore": round(defect_score, 1),
        "qualityLevel": quality_level,
        "visibleIssues": visible_issues,
        "irregularities": detected_irregularities,
        "positiveIndicators": positive_indicators,
        "reason": reason,
        "howToEat": how_to_eat,
        "limitations": limitations,
        "metrics": {
            "saffron_ratio": round(saffron_ratio, 3),
            "white_rice_ratio": round(white_ratio, 3),
            "garnish_ratio": round(green_ratio, 3),
            "birista_ratio": round(brown_ratio, 3),
            "irregularity_count": len(detected_irregularities)
        }
    }
