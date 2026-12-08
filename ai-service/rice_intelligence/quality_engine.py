from .config import QUALITY_HIGH_BROKEN_MAX, QUALITY_MEDIUM_BROKEN_MAX

def assess_rice_quality(morphology_result, color_result):
    """
    Evaluates visual quality of rice based on measurable optical and geometric criteria:
    - Grain uniformity
    - Broken grains percentage (raw spread grains only)
    - Foreign material presence (raw grains vs culinary spices in cooked dishes)
    - Abnormal / chalky grains
    - Visible discoloration

    SCIENTIFIC INTEGRITY:
    - Photographs CANNOT measure microbiological hygiene, bacterial spores (Bacillus cereus),
      mycotoxins (aflatoxins), or chemical residues.
    - If broken grains cannot be measured (e.g. cooked dish / clumping), explicitly returns null
      with scientific explanation rather than an invented score.

    Returns:
    - indicator: "high", "medium", "low", or "insufficient_evidence"
    - broken_grains: percentage (float) or None
    - foreign_material: bool
    - abnormal_grains: bool
    - reason: evidence-based scientific rationale
    - scientific_disclaimer: transparent disclosure of RGB limitations
    """
    SCIENTIFIC_DISCLAIMER = (
        "Visual optical assessment only. Standard RGB photography cannot detect invisible microorganisms "
        "(such as Bacillus cereus spores or Salmonella), fungal mycotoxins, chemical residues, or heavy metals. "
        "Laboratory microbiological or chemical testing is required to verify absolute food safety."
    )

    if not morphology_result or not morphology_result.get("success", False):
        return {
            "indicator": "insufficient_evidence",
            "broken_grains": None,
            "foreign_material": False,
            "abnormal_grains": False,
            "reason": "Unable to segment sufficient rice grains to assess physical quality.",
            "scientific_disclaimer": SCIENTIFIC_DISCLAIMER
        }

    metrics = morphology_result.get("metrics")
    if not metrics:
        return {
            "indicator": "insufficient_evidence",
            "broken_grains": None,
            "foreign_material": False,
            "abnormal_grains": False,
            "reason": "Grain morphology metrics not available.",
            "scientific_disclaimer": SCIENTIFIC_DISCLAIMER
        }

    broken_pct = metrics.get("broken_grain_percentage")
    uniformity = metrics.get("uniformity", "medium")
    is_cooked = morphology_result.get("is_cooked_dish", False)
    has_discoloration = color_result.get("visible_discoloration", False) if color_result else False
    discoloration_details = color_result.get("discoloration_details", []) if color_result else []

    # Detect abnormal/foreign indicators:
    # In cooked Biryani / rice dishes, dark specks are typically culinary spices (shahi jeera, cloves,
    # black pepper, fried onions / birista), NOT foreign contaminants.
    foreign_material = False
    abnormal_grains = False

    if not is_cooked:
        # On raw white rice, dark speckles indicate possible weed seeds, insect fragments, or stones
        if has_discoloration and any("dark speckles" in d.lower() for d in discoloration_details):
            foreign_material = True

        if uniformity == "low" or has_discoloration:
            abnormal_grains = True
    else:
        # In a cooked dish, only flag abnormal grains if discoloration is dull/greyish rot
        if has_discoloration and any("dull" in d.lower() or "brownish" in d.lower() for d in discoloration_details):
            abnormal_grains = True

    # Cooked dish assessment (where broken grains cannot be measured from 2D contours)
    if is_cooked:
        if abnormal_grains:
            indicator = "medium"
            reason = (
                "Cooked rice dish shows noticeable uneven surface tone or discoloration. "
                "Physical broken-grain percentage cannot be measured from overlapping grains."
            )
        else:
            indicator = "high"
            reason = (
                "Cooked rice shows standard visual presentation and characteristic grain distribution. "
                "Note: Precise broken-grain percentage requires flat raw grain inspection and cannot be measured on cooked dishes."
            )
        return {
            "indicator": indicator,
            "broken_grains": None,
            "foreign_material": False,
            "abnormal_grains": abnormal_grains,
            "reason": reason,
            "scientific_disclaimer": SCIENTIFIC_DISCLAIMER
        }

    # If raw grains, but broken percentage could not be calculated (e.g. bulk raw pile)
    if broken_pct is None:
        indicator = "medium"
        reason = (
            "Grains are clustered in bulk pile. Single-grain broken ratio requires spread grain inspection on a contrasting surface."
        )
        return {
            "indicator": indicator,
            "broken_grains": None,
            "foreign_material": foreign_material,
            "abnormal_grains": abnormal_grains,
            "reason": reason,
            "scientific_disclaimer": SCIENTIFIC_DISCLAIMER
        }

    # Raw Grain Grade determination based on broken percentage and uniformity
    if broken_pct <= QUALITY_HIGH_BROKEN_MAX and uniformity == "high" and not has_discoloration:
        indicator = "high"
        reason = f"Excellent raw quality. Low broken grain ratio ({broken_pct:.1f}% <= {QUALITY_HIGH_BROKEN_MAX}%), high size uniformity, and clean grain appearance."
    elif broken_pct <= QUALITY_MEDIUM_BROKEN_MAX and not foreign_material:
        indicator = "medium"
        reason = f"Acceptable commercial raw quality. Moderate broken grain ratio ({broken_pct:.1f}%) and standard grain uniformity."
    else:
        indicator = "low"
        issues = []
        if broken_pct > QUALITY_MEDIUM_BROKEN_MAX:
            issues.append(f"elevated broken grain percentage ({broken_pct:.1f}%)")
        if uniformity == "low":
            issues.append("irregular grain sizing")
        if has_discoloration:
            issues.append("visible surface discoloration")
        if foreign_material:
            issues.append("contrasting foreign particulate detected")
        reason = f"Sub-optimal raw grain quality: {', '.join(issues)}."

    return {
        "indicator": indicator,
        "broken_grains": round(float(broken_pct), 1) if broken_pct is not None else None,
        "foreign_material": foreign_material,
        "abnormal_grains": abnormal_grains,
        "reason": reason,
        "scientific_disclaimer": SCIENTIFIC_DISCLAIMER
    }

