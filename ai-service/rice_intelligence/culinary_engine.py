def evaluate_culinary_profile(variety_result, morphology_result, quality_result):
    """
    Evaluates culinary suitability for Biryani and expected cooking / texture profile.
    
    IMPORTANT SCIENTIFIC QUALIFICATIONS:
    - Taste, flavor, and final texture cannot be measured directly from RGB pixels.
    - Rice variety sets genetic potential, but actual cooking performance depends heavily on:
      1. Grain Age: Properly aged rice (1-2 years) undergoes amylase changes that maximize elongation
         and minimize stickiness; freshly harvested rice tends to become mushy.
      2. Processing Method: Raw milled vs parboiled / sella (parboiling gelatinizes starch beforehand,
         yielding extreme resilience against overcooking and high grain separation).
      3. Water-to-Rice Ratio & Dum Technique: Excessive water or boiling time causes burst grains regardless of variety.
    """
    rice_type = variety_result.get("type", "unknown") if variety_result else "unknown"
    is_cooked = morphology_result.get("is_cooked_dish", False) if morphology_result else False

    if is_cooked:
        # Image is of an already-cooked dish (e.g. Biryani)
        if rice_type == "basmati":
            rating = "high"
            reason = (
                "Cooked dish demonstrates elongated grain structure characteristic of traditional Basmati Biryani. "
                "Visible grain elongation and individual grain distinctness align with dum cooking standards."
            )
            expected_texture = "Fluffy, tender, and separated; grains maintain individual identity."
            grain_separation = "high"
            aroma_potential = "High (Characteristic Basmati floral aroma attributed to natural 2-acetyl-1-pyrroline)."
            cooking_characteristics = (
                "Aged Basmati yields optimum grain elongation without swelling in girth. "
                "Cooking outcome depends on pre-soaking (30-45 mins) and gentle parboiling (70-75% doneness) before dum layering."
            )
        else:
            rating = "moderate"
            reason = (
                "Cooked mixed rice dish. Grain boundaries are clustered and partially covered in spices/gravy. "
                "Visual appearance indicates a flavorful mixed rice preparation; specific varietal elongation cannot be certified from cooked dish alone."
            )
            expected_texture = "Soft to medium-firm depending on dum moisture retention."
            grain_separation = "moderate"
            aroma_potential = "Spiced bouquet; varietal aroma masked by cooking spices."
            cooking_characteristics = (
                "Culinary outcome is governed by the dum steam environment, ghee/oil distribution, and gravy moisture balance."
            )
    elif rice_type == "basmati":
        rating = "high"
        reason = (
            "Extra-long slender grain morphology (L/B >= 3.20) is the benchmark standard for authentic dum Biryani. "
            "Certified aged Basmati grains exhibit 1.8-2.0x longitudinal elongation upon cooking without bursting."
        )
        expected_texture = "Fluffy, dry, and distinct grains that do not clump together."
        grain_separation = "high"
        aroma_potential = "High (Characteristic natural Basmati aroma attributed to 2-acetyl-1-pyrroline)."
        cooking_characteristics = (
            "Requires gentle parboiling (typically 70-80% doneness) before dum layering. "
            "Aged grains absorb steam without splitting or leaching excess surface amylose."
        )

    elif rice_type == "sona_masuri":
        rating = "moderate"
        reason = (
            "Medium-slender raw grain profile. Highly esteemed in South Indian cuisine and popular in homestyle biryanis. "
            "Absorbs spices and meat juices effectively, but produces a softer, denser grain bed without the longitudinal elongation of Basmati. "
            "Note: HMT is a distinct cultivar with separate culinary properties."
        )
        expected_texture = "Soft, light, and delicate with moderate cohesion."
        grain_separation = "moderate"
        aroma_potential = "Subtle natural cereal aroma; lacks the distinct floral aroma of Basmati."
        cooking_characteristics = (
            "Cooks more quickly than aged Basmati. Requires precise water control (1:1.75 - 1:2.0 max) to prevent sogginess during extended dum."
        )

    elif rice_type == "other_rice":
        rating = "low"
        reason = (
            "Short or bold grain morphology contains higher surface amylopectin or starch leaching tendencies, "
            "causing grains to stick, clump, or turn mushy under extended steam. Unsuitable for traditional layered dum Biryani."
        )
        expected_texture = "Cohesive, dense, or sticky texture unsuited for loose Biryani rice."
        grain_separation = "low"
        aroma_potential = "Neutral."
        cooking_characteristics = (
            "Rapid moisture absorption with tendency to lose structural integrity under prolonged dum steaming. "
            "Better suited for dishes requiring creamy or sticky textures (e.g. Pongal, Khichdi, or Risotto)."
        )

    else:
        rating = "insufficient_evidence"
        reason = "Unable to determine Biryani culinary suitability due to inconclusive rice variety evidence."
        expected_texture = "Undetermined; requires verified rice variety classification."
        grain_separation = "undetermined"
        aroma_potential = "Undetermined."
        cooking_characteristics = "Cooking performance cannot be predicted from ambiguous grain evidence."

    return {
        "biryani_suitability": {
            "rating": rating,
            "reason": reason
        },
        "culinary_profile": {
            "expected_texture": expected_texture,
            "grain_separation": grain_separation,
            "aroma_potential": aroma_potential,
            "cooking_characteristics": cooking_characteristics,
            "taste_prediction": (
                "Expected culinary profile based on varietal standards only. "
                "Actual taste, mouthfeel, and texture depend on grain aging, water ratio, and culinary execution."
            )
        }
    }

