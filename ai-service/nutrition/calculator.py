"""Component-based USDA FoodData Central & ICMR-NIN IFCT 2017 nutrition estimator.

Every nutritional estimate is computed deterministically from documented per-100g
reference values and explicit default recipe assumptions per 250g standard serving.
No random numbers or hardcoded claims are used; uncertainty bounds explicitly reflect
that single 2D RGB photographs cannot measure physical weight or hidden oil.
"""

from __future__ import annotations

from typing import Any

DATA_SOURCES = [
    "USDA FoodData Central (SR Legacy & Foundation Foods)",
    "ICMR-NIN Indian Food Composition Tables (IFCT, 2017)",
]

# Verified nutritional composition per 100g edible cooked/prepared ingredient
INGREDIENT_REF_PER_100G: dict[str, dict[str, Any]] = {
    "cooked_rice": {
        "label": "Cooked Milled Rice (~2.6x water absorption)",
        "calories_kcal": 130.0,
        "carbohydrates_g": 28.2,
        "protein_g": 2.7,
        "fat_g": 0.3,
        "saturated_fat_g": 0.08,
        "dietary_fiber_g": 0.4,
        "sodium_mg": 2.0,
        "micronutrients": ["Vitamin B1 (Thiamine)", "Selenium", "Manganese"],
    },
    "cooked_chicken": {
        "label": "Braised / Stewed Chicken Pieces (boneless eq.)",
        "calories_kcal": 184.0,
        "carbohydrates_g": 0.0,
        "protein_g": 24.8,
        "fat_g": 8.9,
        "saturated_fat_g": 2.4,
        "dietary_fiber_g": 0.0,
        "sodium_mg": 82.0,
        "micronutrients": ["Vitamin B3 (Niacin)", "Vitamin B6", "Phosphorus", "Zinc"],
    },
    "fried_chicken": {
        "label": "Deep/Pan-Fried Spiced Chicken (Chicken 65 / Fry)",
        "calories_kcal": 246.0,
        "carbohydrates_g": 6.2,
        "protein_g": 22.4,
        "fat_g": 14.5,
        "saturated_fat_g": 3.8,
        "dietary_fiber_g": 0.3,
        "sodium_mg": 520.0,
        "micronutrients": ["Vitamin B3 (Niacin)", "Vitamin B6", "Selenium"],
    },
    "cooked_mutton": {
        "label": "Stewed Mutton / Goat / Lamb Pieces (boneless eq.)",
        "calories_kcal": 218.0,
        "carbohydrates_g": 0.0,
        "protein_g": 25.6,
        "fat_g": 12.1,
        "saturated_fat_g": 4.9,
        "dietary_fiber_g": 0.0,
        "sodium_mg": 72.0,
        "micronutrients": ["Iron (Heme)", "Vitamin B12", "Zinc", "Selenium"],
    },
    "boiled_egg": {
        "label": "Boiled Whole Egg (50g per egg equivalent)",
        "calories_kcal": 155.0,
        "carbohydrates_g": 1.1,
        "protein_g": 12.6,
        "fat_g": 10.6,
        "saturated_fat_g": 3.3,
        "dietary_fiber_g": 0.0,
        "sodium_mg": 124.0,
        "micronutrients": ["Choline", "Vitamin B12", "Vitamin D", "Riboflavin"],
    },
    "cooked_prawn": {
        "label": "Cooked Prawns / Shrimp (shelled)",
        "calories_kcal": 99.0,
        "carbohydrates_g": 0.2,
        "protein_g": 24.0,
        "fat_g": 0.3,
        "saturated_fat_g": 0.1,
        "dietary_fiber_g": 0.0,
        "sodium_mg": 111.0,
        "micronutrients": ["Vitamin B12", "Selenium", "Iodine"],
    },
    "oil_ghee": {
        "label": "Cooking Oil & Clarified Butter (50/50 Ghee-Vegetable Oil blend)",
        "calories_kcal": 884.0,
        "carbohydrates_g": 0.0,
        "protein_g": 0.0,
        "fat_g": 99.8,
        "saturated_fat_g": 46.5,
        "dietary_fiber_g": 0.0,
        "sodium_mg": 0.0,
        "micronutrients": ["Fat-soluble Vitamins A & E"],
    },
    "masala_veg_base": {
        "label": "Spiced Onion-Yogurt Masala / Mixed Vegetables / Potato",
        "calories_kcal": 82.0,
        "carbohydrates_g": 14.2,
        "protein_g": 2.4,
        "fat_g": 1.4,
        "saturated_fat_g": 0.4,
        "dietary_fiber_g": 2.8,
        "sodium_mg": 680.0,  # reflects standard restaurant salt seasoning absorbed into masala (~0.4-0.5g salt per serving)
        "micronutrients": ["Potassium", "Vitamin C (herbs/tomato)", "Antioxidant spice polyphenols"],
    },
}

# Standard baseline assumptions normalized to a 250g serving
DEFAULT_DISH_RECIPES: dict[str, dict[str, Any]] = {
    "chicken_biryani": {
        "display_name": "Chicken Biryani",
        "base_serving_g": 250.0,
        "assumptions": "Assumes ~60% cooked rice (150g), ~22% cooked chicken (55g), ~4.4% added oil/ghee (11g), and ~13.6% salted onion-yogurt-herb masala (34g).",
        "components_250g": {
            "rice_g": 150.0,
            "chicken_g": 55.0,
            "oil_ghee_g": 11.0,
            "egg_count": 0.0,
            "other_g": 34.0,
        },
        "protein_key": "cooked_chicken",
        "glycemic_context": "Mixed protein + lipid matrix moderates postprandial glycemic peak relative to plain rice alone.",
    },
    "mutton_biryani": {
        "display_name": "Mutton / Lamb Biryani",
        "base_serving_g": 250.0,
        "assumptions": "Assumes ~58% cooked rice (145g), ~22% stewed mutton/goat meat (55g), ~5.2% oil/ghee (13g), and ~14.8% spiced masala base (37g).",
        "components_250g": {
            "rice_g": 145.0,
            "chicken_g": 55.0,
            "oil_ghee_g": 13.0,
            "egg_count": 0.0,
            "other_g": 37.0,
        },
        "protein_key": "cooked_mutton",
        "glycemic_context": "High fat and meat protein content blunts glycemic absorption rate while raising caloric density.",
    },
    "egg_biryani": {
        "display_name": "Egg Biryani",
        "base_serving_g": 250.0,
        "assumptions": "Assumes ~62% cooked rice (155g), 1 boiled egg (~50g eq.), ~4% oil/ghee (10g), and ~14% onion-tomato masala (35g).",
        "components_250g": {
            "rice_g": 155.0,
            "chicken_g": 0.0,
            "oil_ghee_g": 10.0,
            "egg_count": 1.0,
            "other_g": 35.0,
        },
        "protein_key": "boiled_egg",
        "glycemic_context": "Single egg adds ~6.3g bioavailable protein alongside rice carbohydrates.",
    },
    "vegetable_biryani": {
        "display_name": "Vegetable / Paneer Biryani",
        "base_serving_g": 250.0,
        "assumptions": "Assumes ~62% cooked rice (155g), ~34% mixed spiced vegetables, peas, carrots, potatoes & onion masala (85g), and ~4% oil/ghee (10g).",
        "components_250g": {
            "rice_g": 155.0,
            "chicken_g": 0.0,
            "oil_ghee_g": 10.0,
            "egg_count": 0.0,
            "other_g": 85.0,
        },
        "protein_key": None,
        "glycemic_context": "Higher carbohydrate-to-protein ratio than meat biryani, partially buffered by vegetable dietary fiber.",
    },
    "prawn_biryani": {
        "display_name": "Prawn / Seafood Biryani",
        "base_serving_g": 250.0,
        "assumptions": "Assumes ~62% cooked rice (155g), ~20% cooked prawns (50g), ~4% oil/ghee (10g), and ~14% coastal masala base (35g).",
        "components_250g": {
            "rice_g": 155.0,
            "chicken_g": 50.0,
            "oil_ghee_g": 10.0,
            "egg_count": 0.0,
            "other_g": 35.0,
        },
        "protein_key": "cooked_prawn",
        "glycemic_context": "Lean seafood protein keeps saturated fat relatively low compared to red-meat biryanis.",
    },
    "generic_biryani": {
        "display_name": "Biryani (Mixed Estimate)",
        "base_serving_g": 250.0,
        "assumptions": "Default mixed biryani assumption: ~62% cooked rice (155g), ~18% mixed protein/garnish (45g chicken eq.), ~4.4% oil/ghee (11g), and ~15.6% spiced masala (39g).",
        "components_250g": {
            "rice_g": 155.0,
            "chicken_g": 45.0,
            "oil_ghee_g": 11.0,
            "egg_count": 0.0,
            "other_g": 39.0,
        },
        "protein_key": "cooked_chicken",
        "glycemic_context": "Assumes balanced mixed dum preparation; actual calories vary depending on meat vs vegetable ratio.",
    },
    "jeera_rice": {
        "display_name": "Jeera Rice",
        "base_serving_g": 250.0,
        "assumptions": "Assumes ~88% cooked basmati/long-grain rice (220g), ~4.8% ghee/tempering oil (12g), and ~7.2% cumin/herb/salt seasoning (18g).",
        "components_250g": {
            "rice_g": 220.0,
            "chicken_g": 0.0,
            "oil_ghee_g": 12.0,
            "egg_count": 0.0,
            "other_g": 18.0,
        },
        "protein_key": None,
        "glycemic_context": "Predominantly carbohydrate meal; pairing with dal, curd, or lean protein lowers glycemic spike.",
    },
    "other_rice_dishes": {
        "display_name": "Cooked Mixed Rice / Fried Rice / Pulao",
        "base_serving_g": 250.0,
        "assumptions": "Assumes ~74% cooked rice (185g), ~4.8% cooking oil (12g), ~21.2% mixed vegetables/aromatics/seasoning (53g).",
        "components_250g": {
            "rice_g": 185.0,
            "chicken_g": 0.0,
            "oil_ghee_g": 12.0,
            "egg_count": 0.0,
            "other_g": 53.0,
        },
        "protein_key": None,
        "glycemic_context": "Starch-forward preparation; oil/soy/spice additions substantially drive calorie and sodium variability.",
    },
    "plain_cooked_rice": {
        "display_name": "Plain Cooked White Rice",
        "base_serving_g": 250.0,
        "assumptions": "Assumes 100% steamed/boiled white rice (250g cooked weight) with negligible added oil or salt.",
        "components_250g": {
            "rice_g": 250.0,
            "chicken_g": 0.0,
            "oil_ghee_g": 0.0,
            "egg_count": 0.0,
            "other_g": 0.0,
        },
        "protein_key": None,
        "glycemic_context": "Plain milled rice without fat or protein digests faster (GI ~54 for Basmati, ~68–73 for standard short/medium grain).",
    },
    "chicken_fry": {
        "display_name": "Chicken Fry / Fried Chicken",
        "base_serving_g": 200.0,
        "assumptions": "Assumes ~175g fried spiced chicken pieces with ~10g surface oil retention and ~15g marinade/curry-leaf crust.",
        "components_250g": {
            "rice_g": 0.0,
            "chicken_g": 218.75,
            "oil_ghee_g": 12.5,
            "egg_count": 0.0,
            "other_g": 18.75,
        },
        "protein_key": "fried_chicken",
        "glycemic_context": "Very low carbohydrate; calorie density driven cleanly by chicken protein and frying oil absorption.",
    },
}


def _normalize_dish_key(dish_label: str | None) -> str:
    s = str(dish_label or "").strip().lower()
    if not s:
        return "generic_biryani"
    if "mutton" in s or "lamb" in s or "goat" in s:
        return "mutton_biryani"
    if "prawn" in s or "shrimp" in s:
        return "prawn_biryani"
    if "egg" in s:
        return "egg_biryani"
    if "veg" in s or "paneer" in s:
        return "vegetable_biryani"
    if "chicken fry" in s or "fried chicken" in s or "chicken 65" in s:
        return "chicken_fry"
    if "chicken" in s and "biryani" in s:
        return "chicken_biryani"
    if "jeera" in s:
        return "jeera_rice"
    if "plain" in s and "rice" in s:
        return "plain_cooked_rice"
    if "fried rice" in s or "pulao" in s or "other rice" in s or "other_rice" in s:
        return "other_rice_dishes"
    if "biryani" in s:
        return "generic_biryani"
    return "generic_biryani"


def _add_nutrients(acc: dict[str, float], ref: dict[str, Any], weight_g: float) -> None:
    if weight_g <= 0:
        return
    factor = weight_g / 100.0
    for k in ("calories_kcal", "carbohydrates_g", "protein_g", "fat_g", "saturated_fat_g", "dietary_fiber_g", "sodium_mg"):
        acc[k] += float(ref[k]) * factor


def build_dynamic_pros_cons(
    per_serving: dict[str, float],
    per_100g: dict[str, float],
    serving_g: float,
    dish_display: str,
    rice_variety: str | None = None,
) -> dict[str, Any]:
    """Generates dynamic evidence-backed advantages, disadvantages, and balanced suggestions."""
    advantages: list[str] = []
    disadvantages: list[str] = []
    suggestions: list[str] = []

    prot = per_serving["protein_g"]
    carbs = per_serving["carbohydrates_g"]
    kcal = per_serving["calories_kcal"]
    sat_fat = per_serving["saturated_fat_g"]
    fiber = per_serving["dietary_fiber_g"]
    sodium = per_serving["sodium_mg"]
    kcal_100 = per_100g["calories_kcal"]

    if prot >= 18.0:
        advantages.append(
            f"Strong protein contribution (~{prot:.1f}g per {serving_g:.0f}g serving, ~{(prot * 4 / max(1.0, kcal)) * 100:.0f}% of calories) supporting satiety and lean tissue maintenance."
        )
    elif prot >= 10.0:
        advantages.append(
            f"Moderate protein contribution (~{prot:.1f}g per {serving_g:.0f}g serving) from meat, egg, or legumes."
        )

    if carbs >= 35.0:
        advantages.append(
            f"Provides readily available starch energy (~{carbs:.1f}g carbohydrates per serving) for active daily energy expenditure."
        )

    rv = (rice_variety or "").lower()
    if "basmati" in rv:
        advantages.append(
            "Aged Basmati rice typically has higher amylose (~20–24%) and a lower documented GI (~50–58) compared with standard short-grain white rice, alongside elongated cooked separation."
        )
    elif "seeraga" in rv or "jeerakasala" in rv:
        advantages.append(
            "Seeraga Samba / Jeerakasala grains absorb whole-spice essences uniformly and deliver authentic South Indian coastal / Kongu biryani texture."
        )

    if "chicken" in dish_display.lower() or "egg" in dish_display.lower():
        advantages.append("Contains bioavailable B-vitamins (niacin B3, B6/B12), zinc, and phosphorus.")
    elif "mutton" in dish_display.lower():
        advantages.append("Provides highly bioavailable heme iron, vitamin B12, and zinc from slow-cooked meat.")
    elif "veg" in dish_display.lower():
        advantages.append("Supplies vegetable phytonutrients and higher baseline plant fiber (~{:.1f}g) than plain white rice.".format(fiber))

    if kcal_100 >= 185.0 or kcal >= 620.0:
        disadvantages.append(
            f"High caloric density (~{kcal_100:.0f} kcal/100g; ~{kcal:.0f} kcal for {serving_g:.0f}g) largely driven by absorbed cooking oil or ghee (~{per_serving['fat_g']:.1f}g total fat)."
        )
    if sat_fat >= 6.5:
        disadvantages.append(
            f"Elevated saturated fat (~{sat_fat:.1f}g per serving) if prepared generously with ghee or fatty cuts."
        )
    if sodium >= 550.0:
        disadvantages.append(
            f"Potentially high sodium load (~{sodium:.0f}mg estimated per serving) from layered masala salt and spice marinades; restaurant recipes vary widely."
        )
    if fiber < 3.0:
        disadvantages.append(
            f"Low dietary fiber (~{fiber:.1f}g per {serving_g:.0f}g serving) because milled white rice has its bran removed."
        )
    if serving_g >= 350.0:
        disadvantages.append(
            f"Large portion size ({serving_g:.0f}g) increases cumulative glycemic load and energy intake in a single sitting."
        )

    suggestions.append("Pair this dish with a fresh cucumber-onion raita or leafy vegetable kachumber salad to add fiber and hydration.")
    if sodium >= 500.0 or kcal >= 550.0:
        suggestions.append("If managing sodium or calorie goals, split restaurant servings (~350–500g) into two balanced ~200–250g meals.")
    if fiber < 3.0:
        suggestions.append("Adding sautéed vegetables or roasted legumes alongside the plate slows starch absorption cleanly.")

    return {
        "advantages": advantages,
        "disadvantages": disadvantages,
        "portion_suggestions": suggestions,
    }


def estimate_dish_nutrition(
    dish_label: str | None = None,
    serving_weight_g: float = 250.0,
    rice_variety: str | None = None,
    custom_ingredients: dict[str, float] | None = None,
    has_egg_detected: bool = False,
) -> dict[str, Any]:
    """Computes serving nutrition & adjustable component weights using USDA & IFCT reference values."""
    dish_key = _normalize_dish_key(dish_label)
    recipe = DEFAULT_DISH_RECIPES[dish_key]

    try:
        serving_g = max(50.0, min(2000.0, float(serving_weight_g or 250.0)))
    except Exception:
        serving_g = 250.0

    scale = serving_g / recipe["base_serving_g"]
    comp_defaults = recipe["components_250g"]

    if custom_ingredients:
        rice_g = max(0.0, float(custom_ingredients.get("rice_g", comp_defaults["rice_g"] * scale)))
        protein_g = max(0.0, float(custom_ingredients.get("protein_g", custom_ingredients.get("chicken_g", comp_defaults["chicken_g"] * scale))))
        oil_ghee_g = max(0.0, float(custom_ingredients.get("oil_ghee_g", comp_defaults["oil_ghee_g"] * scale)))
        egg_count = max(0.0, float(custom_ingredients.get("egg_count", comp_defaults["egg_count"] * scale)))
        other_g = max(0.0, float(custom_ingredients.get("other_g", comp_defaults["other_g"] * scale)))
        total_comp_g = max(1.0, rice_g + protein_g + oil_ghee_g + (egg_count * 50.0) + other_g)
        actual_serving_g = total_comp_g
        custom_applied = True
    else:
        rice_g = round(comp_defaults["rice_g"] * scale, 1)
        protein_g = round(comp_defaults["chicken_g"] * scale, 1)
        oil_ghee_g = round(comp_defaults["oil_ghee_g"] * scale, 1)
        egg_count = round(comp_defaults["egg_count"] * scale, 2)
        other_g = round(comp_defaults["other_g"] * scale, 1)
        if has_egg_detected and egg_count == 0.0 and dish_key in ("generic_biryani", "chicken_biryani", "mutton_biryani"):
            egg_count = 0.5 * scale
        actual_serving_g = serving_g
        custom_applied = False

    acc = {
        "calories_kcal": 0.0,
        "carbohydrates_g": 0.0,
        "protein_g": 0.0,
        "fat_g": 0.0,
        "saturated_fat_g": 0.0,
        "dietary_fiber_g": 0.0,
        "sodium_mg": 0.0,
    }
    _add_nutrients(acc, INGREDIENT_REF_PER_100G["cooked_rice"], rice_g)
    if protein_g > 0 and recipe["protein_key"] in INGREDIENT_REF_PER_100G:
        _add_nutrients(acc, INGREDIENT_REF_PER_100G[recipe["protein_key"]], protein_g)
    elif protein_g > 0:
        _add_nutrients(acc, INGREDIENT_REF_PER_100G["cooked_chicken"], protein_g)
    _add_nutrients(acc, INGREDIENT_REF_PER_100G["oil_ghee"], oil_ghee_g)
    _add_nutrients(acc, INGREDIENT_REF_PER_100G["boiled_egg"], egg_count * 50.0)
    _add_nutrients(acc, INGREDIENT_REF_PER_100G["masala_veg_base"], other_g)

    norm_denom = max(1.0, (rice_g + protein_g + oil_ghee_g + egg_count * 50.0 + other_g) / 100.0)
    per_100g = {k: round(v / norm_denom, 2) for k, v in acc.items()}
    per_serving = {k: round(v, 1) for k, v in acc.items()}

    cal_min = int(round(per_serving["calories_kcal"] * 0.82))
    cal_max = int(round(per_serving["calories_kcal"] * 1.18))

    # Macronutrient caloric share percentages
    c_cal = per_serving["carbohydrates_g"] * 4.0
    p_cal = per_serving["protein_g"] * 4.0
    f_cal = per_serving["fat_g"] * 9.0
    macro_total_cal = max(1.0, c_cal + p_cal + f_cal)

    pros_cons = build_dynamic_pros_cons(per_serving, per_100g, actual_serving_g, recipe["display_name"], rice_variety)

    micronutrients: list[str] = []
    if rice_g > 0:
        micronutrients.extend(INGREDIENT_REF_PER_100G["cooked_rice"]["micronutrients"])
    if protein_g > 0 and recipe["protein_key"] in INGREDIENT_REF_PER_100G:
        micronutrients.extend(INGREDIENT_REF_PER_100G[recipe["protein_key"]]["micronutrients"])
    if egg_count > 0:
        micronutrients.extend(INGREDIENT_REF_PER_100G["boiled_egg"]["micronutrients"])
    micronutrients = list(dict.fromkeys(micronutrients))[:6]

    return {
        "dish_profile": recipe["display_name"],
        "dish_key": dish_key,
        "serving_weight_g": round(actual_serving_g, 1),
        "preset_servings_g": [100, 250, 350, 500],
        "custom_ingredients_applied": custom_applied,
        "ingredients_breakdown_g": {
            "rice_g": rice_g,
            "meat_or_protein_g": protein_g,
            "oil_ghee_g": oil_ghee_g,
            "egg_count": egg_count,
            "masala_vegetables_g": other_g,
        },
        "per_100g": per_100g,
        "per_serving": per_serving,
        "estimated_calorie_range_kcal": {"min": cal_min, "max": cal_max},
        "macro_caloric_split_pct": {
            "carbohydrates_pct": round((c_cal / macro_total_cal) * 100.0, 1),
            "protein_pct": round((p_cal / macro_total_cal) * 100.0, 1),
            "fat_pct": round((f_cal / macro_total_cal) * 100.0, 1),
        },
        "key_micronutrients": micronutrients,
        "glycemic_context": recipe["glycemic_context"],
        "assumptions": recipe["assumptions"],
        "data_sources": DATA_SOURCES,
        "is_estimate": True,
        "disclaimer": (
            "Estimated using published USDA FoodData Central & ICMR-NIN IFCT (2017) ingredient benchmarks. "
            "A single photograph cannot establish exact gram weight, grain hydration, or hidden oil/ghee quantity."
        ),
        "advantages_disadvantages": pros_cons,
    }
