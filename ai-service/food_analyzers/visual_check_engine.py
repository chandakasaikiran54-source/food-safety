"""Validated Optical Visual Quality & Separate Rice / Chicken Visual Check Engine.

Scientific Guarantees:
- Never uses dish-classification confidence as a substitute for visual quality.
- Evaluates rice grain condition and chicken surface browning strictly from
  measurable computer-vision features (sharpness, illumination, morphometry,
  colorimetry, and surface region segmentation).
- Explicitly enforces: "A photo cannot verify hygiene or detect bacteria."
- Keeps surface browning and grain clumping strictly as appearance observations
  and never turns colour, browning, ratings, or model confidence into a bacteria,
  internal doneness, or safe-to-eat verdict.
"""

from __future__ import annotations

from typing import Any

STATUS_VISIBLE_CONCERN = "Visible concern"
STATUS_NO_CONCERN = "No obvious visible concern in this photo"
STATUS_UNABLE = "Unable to assess"

SECTION_TITLE = "Rice and chicken visual check"
BACTERIA_LIMITATION_NOTE = "A photo cannot verify hygiene or detect bacteria."


def build_rice_and_chicken_visual_check(
    opt_q: dict[str, Any] | None,
    rice_report: dict[str, Any] | None,
    rice_eligible: bool,
    var_key: str,
    chicken_res: dict[str, Any] | None,
    chicken_expected: bool,
    biryani_vis: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Builds separate Rice and Chicken optical appearance assessments."""
    opt = opt_q or {}
    sharpness = float(opt.get("sharpness_focus") or opt.get("sharpness_global") or 0.0)
    mean_luma = float(opt.get("mean_luma") or 120.0)
    poor_lighting = mean_luma < 40.0 or mean_luma > 236.0
    too_blurry_for_detail = sharpness > 0.0 and sharpness < 72.0

    # --- 1. Rice visual check (hidden when dish is non-rice, e.g. Dosa / Chicken Fry only) ---
    rice_visible = bool(rice_eligible or (rice_report and rice_report.get("rice")))
    if not rice_visible:
        rice_check = {
            "visible": False,
            "status": None,
            "observation": None,
        }
    else:
        rice = (rice_report or {}).get("rice") or {}
        vc = rice.get("visual_characteristics") or {}
        qual = rice.get("quality") or {}
        hyg = rice.get("hygiene_indicator") or {}
        segs = int(rice.get("segmented_grains_count") or 0)
        is_cooked = bool(rice.get("is_cooked_dish", True))

        if poor_lighting or too_blurry_for_detail or not rice_report or segs < 5:
            reason_parts = []
            if poor_lighting:
                reason_parts.append("uneven or extreme lighting")
            if too_blurry_for_detail:
                reason_parts.append("motion/focus blur")
            if not reason_parts:
                reason_parts.append("grain overlap or sauce/ingredient occlusion")
            rice_check = {
                "visible": True,
                "status": STATUS_UNABLE,
                "observation": f"Unable to inspect individual rice grains clearly due to {' and '.join(reason_parts)}.",
            }
        else:
            foreign_mat = bool(qual.get("foreign_material", False))
            abnormal = bool(qual.get("abnormal_grains", False))
            # Cooked biryani regularly contains whole spices / birista; only flag suspected foreign object
            # or non-spice dull discoloration when supported by vision engines.
            vis_concerns = [str(x) for x in (hyg.get("visible_concerns") or []) if x]
            broken_pct = qual.get("broken_grains")
            sep = str(vc.get("grain_separation") or "").lower()
            clump = str(vc.get("clumping_level") or "").lower()

            if foreign_mat:
                rice_check = {
                    "visible": True,
                    "status": STATUS_VISIBLE_CONCERN,
                    "observation": "Suspected contrasting foreign particle observed among grains (visual inspection advised).",
                }
            elif abnormal or vis_concerns:
                detail = vis_concerns[0] if vis_concerns else "Noticeable dull or uneven grain discoloration detected."
                rice_check = {
                    "visible": True,
                    "status": STATUS_VISIBLE_CONCERN,
                    "observation": f"{detail} (Appearance observation only; does not establish contamination.)",
                }
            elif not is_cooked and isinstance(broken_pct, (int, float)) and broken_pct > 25.0:
                rice_check = {
                    "visible": True,
                    "status": STATUS_VISIBLE_CONCERN,
                    "observation": f"Elevated broken rice grains observed (~{broken_pct:.1f}%).",
                }
            else:
                if clump in ("high", "elevated") or sep == "low":
                    grain_note = (
                        f"Visible rice grains appear clustered/clumped ({segs} grains segmented) — "
                        "clumping is an appearance observation and does not establish contamination."
                    )
                else:
                    grain_note = (
                        f"Visible rice grains show {sep or 'moderate'} separation with typical grain condition "
                        f"({segs} grains inspected; does not establish contamination)."
                    )
                rice_check = {
                    "visible": True,
                    "status": STATUS_NO_CONCERN,
                    "observation": grain_note,
                }

    # --- 2. Chicken visual check (hidden on Vegetable / Egg / Mutton / Prawn / Plain Rice / Dosa) ---
    chicken_visible = bool(chicken_expected or (chicken_res and chicken_res.get("chicken_detected")))
    if var_key in ("vegetable_biryani", "egg_biryani", "mutton_biryani", "prawn_biryani", "other_rice_dishes", "other_food"):
        # Unless caller explicitly passed dish_type=chicken_fry handled via chicken_expected when chicken_res ran
        if var_key != "other_food" or not (chicken_res and chicken_res.get("chicken_detected")):
            chicken_visible = False

    if not chicken_visible:
        chicken_check = {
            "visible": False,
            "status": None,
            "observation": None,
        }
    else:
        ch = chicken_res or {}
        if poor_lighting or too_blurry_for_detail:
            chicken_check = {
                "visible": True,
                "status": STATUS_UNABLE,
                "observation": "Surface browning could not be assessed reliably due to lighting or image blur.",
            }
        elif not ch.get("chicken_detected"):
            chicken_check = {
                "visible": True,
                "status": STATUS_UNABLE,
                "observation": "Chicken pieces appear occluded beneath rice/spices or too small to inspect clearly.",
            }
        else:
            bd = ch.get("browning_distribution_pct") or {}
            char_pct = float(bd.get("very_dark_charred_pct") or 0.0)
            dark_pct = float(bd.get("dark_brown_pct") or 0.0)
            golden_pct = float(bd.get("golden_brown_pct") or 0.0)
            uneven = bool(ch.get("uneven_browning", False))
            summary_txt = str(ch.get("summary") or "")

            if "difficult to assess" in summary_txt.lower():
                chicken_check = {
                    "visible": True,
                    "status": STATUS_UNABLE,
                    "observation": "Surface browning is difficult to assess due to marinade spice coating or lighting.",
                }
            elif char_pct >= 9.0:
                chicken_check = {
                    "visible": True,
                    "status": STATUS_VISIBLE_CONCERN,
                    "observation": (
                        f"Visible charring/very dark areas (~{char_pct:.1f}%) and uneven surface browning observed "
                        "(appearance observation only; colour does not indicate bacteria or internal doneness)."
                    ),
                }
            else:
                parts = []
                if golden_pct >= 35.0:
                    parts.append(f"golden-brown surface tones (~{golden_pct:.0f}%)")
                elif dark_pct >= 30.0:
                    parts.append(f"dark-brown roasted surface tones (~{dark_pct:.0f}%)")
                else:
                    parts.append("mixed golden and spiced surface tones")
                if uneven:
                    parts.append("with uneven browning variation")
                else:
                    parts.append("with relatively even browning")
                chicken_check = {
                    "visible": True,
                    "status": STATUS_NO_CONCERN,
                    "observation": (
                        f"Visible chicken pieces show {' '.join(parts)}. "
                        "Browning is a surface appearance observation only; verify 74°C internally with a thermometer."
                    ),
                }

    return {
        "sectionTitle": SECTION_TITLE,
        "note": BACTERIA_LIMITATION_NOTE,
        "rice": rice_check,
        "chicken": chicken_check,
    }


def compute_validated_optical_quality(
    opt_q: dict[str, Any] | None,
    biryani_vis: dict[str, Any] | None,
    rice_report: dict[str, Any] | None,
    chicken_res: dict[str, Any] | None,
    visual_check: dict[str, Any],
) -> dict[str, Any]:
    """Computes validated optical visual-quality score (0..100) from image metrics ONLY.

    Returns quality_score=None when lighting/blur prevents inspection or when no
    supported visual inspection target was evaluated. Never uses classifier
    confidence.
    """
    opt = opt_q or {}
    sharpness = float(opt.get("sharpness_focus") or opt.get("sharpness_global") or 0.0)
    mean_luma = float(opt.get("mean_luma") or 120.0)

    rice_chk = visual_check.get("rice") or {}
    chk_chk = visual_check.get("chicken") or {}
    any_visible = bool(rice_chk.get("visible") or chk_chk.get("visible"))
    all_unable = any_visible and (
        (not rice_chk.get("visible") or rice_chk.get("status") == STATUS_UNABLE)
        and (not chk_chk.get("visible") or chk_chk.get("status") == STATUS_UNABLE)
    )

    if not any_visible or all_unable:
        return {
            "quality_score": None,
            "defect_score": None,
            "unavailable_reason": "Optical visual quality score is unavailable because inspectable food features could not be clearly assessed.",
        }

    if mean_luma < 35.0 or mean_luma > 240.0 or (sharpness > 0.0 and sharpness < 65.0):
        return {
            "quality_score": None,
            "defect_score": None,
            "unavailable_reason": "Image lighting or sharpness prevents reliable visual quality scoring.",
        }

    # Optical quality deduction model driven strictly by measured CV metrics
    defect = 0.0
    notes: list[str] = []

    # 1. Optical sharpness & exposure deductions
    if sharpness < 120.0:
        defect += 8.0
        notes.append("mild focus softness")
    if mean_luma < 58.0 or mean_luma > 215.0:
        defect += 7.0
        notes.append("sub-optimal lighting exposure")

    # 2. Rice morphology / appearance deductions
    if rice_chk.get("visible") and rice_report and rice_report.get("rice"):
        r = rice_report["rice"]
        vc = r.get("visual_characteristics") or {}
        qual = r.get("quality") or {}
        sep = str(vc.get("grain_separation") or "").lower()
        unif = str(vc.get("uniformity") or "").lower()
        if sep == "low":
            defect += 7.0
            notes.append("grain clustering")
        elif sep == "moderate":
            defect += 3.0
        if unif == "low":
            defect += 6.0
        if qual.get("foreign_material"):
            defect += 22.0
            notes.append("suspected foreign particle")
        if qual.get("abnormal_grains"):
            defect += 12.0
            notes.append("uneven grain discoloration")
        broken = qual.get("broken_grains")
        if isinstance(broken, (int, float)) and broken > 15.0:
            defect += min(18.0, (broken - 10.0) * 0.6)

    # 3. Chicken surface charring / uneven browning deductions
    if chk_chk.get("visible") and chicken_res and chicken_res.get("chicken_detected"):
        bd = chicken_res.get("browning_distribution_pct") or {}
        char_pct = float(bd.get("very_dark_charred_pct") or 0.0)
        if char_pct >= 9.0:
            defect += min(22.0, char_pct * 1.1)
            notes.append("visible surface charring")
        elif chicken_res.get("uneven_browning"):
            defect += 4.0

    # 4. General surface dark irregularity score from biryani_analyzer
    if biryani_vis and biryani_vis.get("success"):
        vis_def = float(biryani_vis.get("defectScore") or 0.0)
        defect += min(18.0, vis_def * 0.45)

    # Bounded calibrated baseline 92 -> minus measured optical defect points
    ai_q = int(round(max(25.0, min(95.0, 92.0 - defect))))
    return {
        "quality_score": ai_q,
        "defect_score": round(defect, 1),
        "unavailable_reason": None,
        "factors": notes,
    }
