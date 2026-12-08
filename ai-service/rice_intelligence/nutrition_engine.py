"""
Verified Rice Nutrition and Glycemic Knowledge Layer.

SCIENTIFIC SOURCES:
1. ICMR - National Institute of Nutrition (NIN): Indian Food Composition Tables (IFCT, 2017)
2. USDA FoodData Central (Standard Reference Legacy / Foundation Foods)
3. University of Sydney International Tables of Glycemic Index and Glycemic Load Values (Atkinson et al., 2021)

DISCLAIMER:
Image pixels cannot measure protein, minerals, carbohydrates, or glycemic response.
All nutritional values are verified reference data from ICMR-NIN and USDA publications.
Both RAW (per 100g raw milled rice) and COOKED (per 100g cooked portion) bases are explicitly provided.
"""

VERIFIED_RICE_NUTRITION_DATABASE = {
    "basmati": {
        "variety_name": "Milled Basmati Rice (Aged Extra-Long Slender)",
        "raw_per_100g": {
            "basis": "per 100g raw milled rice",
            "energy_kcal": 356,
            "protein_g": 7.9,
            "carbohydrates_g": 78.2,
            "fat_g": 0.6,
            "dietary_fiber_g": 1.4,
            "minerals_mg": {
                "iron": 1.08,
                "zinc": 1.25,
                "magnesium": 23.0,
                "phosphorus": 108.0,
                "potassium": 115.0,
                "calcium": 9.0
            }
        },
        "cooked_per_100g": {
            "basis": "per 100g cooked portion (water absorption factor ~2.6x)",
            "energy_kcal": 130,
            "protein_g": 2.8,
            "carbohydrates_g": 28.2,
            "fat_g": 0.3,
            "dietary_fiber_g": 0.5
        },
        "glycemic": {
            "gi": 54,
            "gi_category": "Low to Medium (Typically 50 - 58)",
            "glycemic_load_per_cooked_serving": "18 - 22 (per 150g cooked portion)",
            "amylose_content": "Intermediate to High (~20% - 24%)",
            "interpretation": (
                "Basmati rice is internationally documented as having a lower glycemic index (50 - 58) "
                "than most standard white rices, attributed to its higher amylose-to-amylopectin ratio and intact elongated grain structure."
            )
        }
    },
    "sona_masuri": {
        "variety_name": "Milled Sona Masuri Rice (BPT 5204 candidate)",
        "raw_per_100g": {
            "basis": "per 100g raw milled rice",
            "energy_kcal": 350,
            "protein_g": 7.1,
            "carbohydrates_g": 79.0,
            "fat_g": 0.5,
            "dietary_fiber_g": 1.2,
            "minerals_mg": {
                "iron": 0.85,
                "zinc": 1.15,
                "magnesium": 21.0,
                "phosphorus": 96.0,
                "potassium": 105.0,
                "calcium": 8.0
            }
        },
        "cooked_per_100g": {
            "basis": "per 100g cooked portion (water absorption factor ~2.7x)",
            "energy_kcal": 132,
            "protein_g": 2.6,
            "carbohydrates_g": 28.5,
            "fat_g": 0.3,
            "dietary_fiber_g": 0.4
        },
        "glycemic": {
            "gi": 68,
            "gi_category": "Medium to High (Typically 65 - 72)",
            "glycemic_load_per_cooked_serving": "24 - 28 (per 150g cooked portion)",
            "amylose_content": "Intermediate (~20% - 22%)",
            "interpretation": (
                "Sona Masuri has a medium to high glycemic index (65 - 72), reflecting its faster starch gelatinization "
                "and digestion rate compared to aged Basmati."
            )
        }
    },
    "other_rice": {
        "variety_name": "Standard White Rice (Generic Medium/Short Grain)",
        "raw_per_100g": {
            "basis": "per 100g raw milled rice",
            "energy_kcal": 358,
            "protein_g": 6.8,
            "carbohydrates_g": 79.5,
            "fat_g": 0.5,
            "dietary_fiber_g": 1.0,
            "minerals_mg": {
                "iron": 0.80,
                "zinc": 1.10,
                "magnesium": 19.0,
                "phosphorus": 90.0,
                "potassium": 98.0,
                "calcium": 7.0
            }
        },
        "cooked_per_100g": {
            "basis": "per 100g cooked portion (water absorption factor ~2.7x)",
            "energy_kcal": 135,
            "protein_g": 2.5,
            "carbohydrates_g": 29.0,
            "fat_g": 0.3,
            "dietary_fiber_g": 0.4
        },
        "glycemic": {
            "gi": 72,
            "gi_category": "High (Typically 70 - 78)",
            "glycemic_load_per_cooked_serving": "26 - 32 (per 150g cooked portion)",
            "amylose_content": "Lower amylose, higher amylopectin (~15% - 19%)",
            "interpretation": (
                "Standard short/medium grain white rice exhibits rapid enzymatic breakdown in the small intestine, "
                "leading to a higher glycemic response."
            )
        }
    }
}

COOKING_AND_METABOLIC_FACTORS = (
    "Factors modulating glycemic and digestive response in Biryani:\n"
    "1. Starch Retrogradation: Cooling and dum-holding of cooked rice promotes formation of Resistant Starch (Type 3 / RS3), "
    "which resists enzymatic digestion and attenuates postprandial glucose spikes.\n"
    "2. Meal Matrix Effect: Biryani is co-ingested with protein (meat/eggs), dietary lipids (ghee/oil), and fiber (fried onions/herbs). "
    "This mixed food matrix significantly slows gastric emptying, blunting glycemic impact compared to eating plain white rice alone.\n"
    "3. Degree of Gelatinization: Extended boiling with excess water increases starch accessibility, whereas controlled dum steaming maintains grain integrity."
)

def get_rice_nutrition_profile(rice_type):
    """
    Returns verified reference nutrition and glycemic data for the identified rice variety.
    When variety is uncertain / unknown, returns a verified general reference range for Indian white rice.
    """
    data = VERIFIED_RICE_NUTRITION_DATABASE.get(str(rice_type).lower())
    if not data:
        # Step 6 compliance: When variety is uncertain, show a general reference range instead of false precision
        return {
            "nutrition": {
                "variety_referenced": "Indian Milled White Rice (General Varietal Reference Range)",
                "basis": "ICMR-NIN Reference Benchmark (per 100g raw / per 100g cooked)",
                "calories_kcal": "345 - 360 (raw) | ~130 (cooked)",
                "protein_g": "6.5 - 8.5 (raw) | ~2.6 (cooked)",
                "carbohydrates_g": "77 - 80 (raw) | ~28 (cooked)",
                "fat_g": "0.4 - 0.8 (raw) | ~0.3 (cooked)",
                "fiber_g": "1.0 - 1.8 (raw) | ~0.4 (cooked)",
                "minerals_mg": {
                    "iron": "0.8 - 1.2",
                    "zinc": "1.0 - 1.4",
                    "magnesium": "19 - 25",
                    "calcium": "7 - 10",
                    "potassium": "95 - 120"
                },
                "raw_values": {
                    "calories_kcal": 355,
                    "protein_g": 7.3,
                    "carbohydrates_g": 78.5,
                    "fat_g": 0.6,
                    "fiber_g": 1.2
                },
                "cooked_values": {
                    "calories_kcal": 130,
                    "protein_g": 2.6,
                    "carbohydrates_g": 28.0,
                    "fat_g": 0.3,
                    "fiber_g": 0.4
                },
                "reference_note": (
                    "General reference range for milled white rice from ICMR-NIN IFCT (2017). "
                    "Image pixels cannot measure nutrient content directly; values represent standard reference benchmarks."
                )
            },
            "glycemic_information": {
                "gi": "50 - 75",
                "gi_category": "Variable (Low to High depending on variety & preparation)",
                "glycemic_load": "18 - 30 (per 150g cooked portion)",
                "amylose_context": "15% - 24% (varies by cultivar)",
                "interpretation": (
                    "Without confirmed varietal identification, glycemic index spans from ~54 (aged Basmati) "
                    "to ~72+ (short/medium grain white rice)."
                ),
                "cooking_factors": COOKING_AND_METABOLIC_FACTORS,
                "limitations": (
                    "Glycemic response depends heavily on cooking technique, cooling/reheating (RS3 formation), "
                    "and the accompanying meal matrix (ghee, protein, fiber)."
                )
            }
        }

    raw = data["raw_per_100g"]
    cooked = data["cooked_per_100g"]

    return {
        "nutrition": {
            "variety_referenced": data["variety_name"],
            "basis": f"{raw['basis']} | {cooked['basis']}",
            "calories_kcal": f"{raw['energy_kcal']} (raw) | {cooked['energy_kcal']} (cooked)",
            "protein_g": f"{raw['protein_g']} (raw) | {cooked['protein_g']} (cooked)",
            "carbohydrates_g": f"{raw['carbohydrates_g']} (raw) | {cooked['carbohydrates_g']} (cooked)",
            "fat_g": f"{raw['fat_g']} (raw) | {cooked['fat_g']} (cooked)",
            "fiber_g": f"{raw['dietary_fiber_g']} (raw) | {cooked['dietary_fiber_g']} (cooked)",
            "minerals_mg": raw["minerals_mg"],
            "raw_values": {
                "calories_kcal": raw["energy_kcal"],
                "protein_g": raw["protein_g"],
                "carbohydrates_g": raw["carbohydrates_g"],
                "fat_g": raw["fat_g"],
                "fiber_g": raw["dietary_fiber_g"]
            },
            "cooked_values": {
                "calories_kcal": cooked["energy_kcal"],
                "protein_g": cooked["protein_g"],
                "carbohydrates_g": cooked["carbohydrates_g"],
                "fat_g": cooked["fat_g"],
                "fiber_g": cooked["dietary_fiber_g"]
            },
            "reference_note": (
                "Verified published reference data from ICMR-NIN IFCT / USDA FoodData Central. "
                "Image pixels cannot measure macronutrients or micronutrients; actual values vary by agricultural soil, milling, and portion size."
            )
        },
        "glycemic_information": {
            "gi": data["glycemic"]["gi"],
            "gi_category": data["glycemic"]["gi_category"],
            "glycemic_load": data["glycemic"]["glycemic_load_per_cooked_serving"],
            "amylose_context": data["glycemic"]["amylose_content"],
            "interpretation": data["glycemic"]["interpretation"],
            "cooking_factors": COOKING_AND_METABOLIC_FACTORS,
            "limitations": (
                "GI values are published reference benchmarks. Individual metabolic response varies with insulin sensitivity, "
                "preparation method, cooling/reheating, and co-consumed foods."
            )
        }
    }

