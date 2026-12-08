"""
FoodSafe AI — Rice Intelligence Automated Test Suite
Evaluates all 8 required test cases from Step 8:
1. A clear raw Basmati rice image.
2. A correctly labelled Sona Masuri/HMT image, if supported by the dataset.
3. An unknown or unsupported rice variety.
4. A cooked Biryani image.
5. A non-food image.
6. A blurry or poorly lit image.
7. Missing model files or inference errors.
8. Backend and frontend response consistency.
"""

import unittest
import os
import json
import numpy as np
import cv2
from pathlib import Path

from rice_intelligence import analyze_rice_image
from rice_intelligence.variety_classifier import get_neural_engine

BASE_DIR = Path(__file__).resolve().parent
SCRATCH_DIR = BASE_DIR / "scratch" / "synthetic_test_grains"
BIRYANI_DIR = BASE_DIR.parent / "biryani" / "dataset" / "test" / "biryani"
TEST_IMG_DIR = BASE_DIR / "test_images"

class TestRiceIntelligence(unittest.TestCase):

    def test_1_clear_raw_basmati_rice(self):
        """1. A clear raw Basmati rice image (Extra-Long Slender aspect ratio >= 3.20)."""
        # Uses geometric mock benchmark with measured aspect ratio ~3.4
        mock_basmati = SCRATCH_DIR / "mock_basmati_slender.png"
        self.assertTrue(mock_basmati.exists(), "Mock Basmati benchmark file missing")

        res = analyze_rice_image(str(mock_basmati))
        self.assertTrue(res["success"], f"Pipeline failed: {res.get('message')}")
        self.assertIsNotNone(res["rice"], "Rice object missing in response")

        rice = res["rice"]
        self.assertEqual(rice["type"], "basmati", f"Expected basmati, got {rice['type']}")
        self.assertGreaterEqual(rice["confidence"], 0.70, "Confidence should be >= 0.70 for clear Basmati")
        self.assertIn("extra-long slender", rice["scientific_label"].lower())
        self.assertGreaterEqual(rice["visual_characteristics"]["aspect_ratio"], 3.20)
        self.assertFalse(rice["is_cooked_dish"], "Synthetic raw grains should not be flagged as cooked dish")
        print("\n[TEST 1 PASSED] Raw Basmati classified correctly with aspect ratio:", rice["visual_characteristics"]["aspect_ratio"])

    def test_2_sona_masuri_distinction(self):
        """2. A correctly labelled Sona Masuri/HMT image (Medium Slender, preserving HMT distinction)."""
        mock_medium = SCRATCH_DIR / "mock_medium_slender.png"
        self.assertTrue(mock_medium.exists(), "Mock Medium Slender benchmark file missing")

        res = analyze_rice_image(str(mock_medium))
        self.assertTrue(res["success"])
        rice = res["rice"]

        self.assertEqual(rice["type"], "sona_masuri", f"Expected sona_masuri, got {rice['type']}")
        self.assertGreaterEqual(rice["confidence"], 0.70)
        # Verify HMT distinction is preserved and not claimed interchangeable
        self.assertIn("Sona Masuri", rice["scientific_label"])
        self.assertIn("HMT is a distinct cultivar", rice["variety_notice"])
        ar = rice["visual_characteristics"]["aspect_ratio"]
        self.assertTrue(2.40 <= ar <= 3.10, f"Aspect ratio {ar} should be in Medium Slender range 2.4 - 3.1")
        print("\n[TEST 2 PASSED] Sona Masuri classified correctly; HMT distinction preserved. AR:", ar)

    def test_3_unknown_unsupported_rice_variety(self):
        """3. An unknown or unsupported rice variety (intermediate / ambiguous aspect ratio)."""
        # Create an image with ambiguous aspect ratio (e.g. 2.28, falling between bold and medium slender)
        img_ambig = np.zeros((300, 300, 3), dtype=np.uint8) + 30
        for i in range(10):
            x = 40 + (i % 3) * 80
            y = 50 + (i // 3) * 80
            # Ellipse: 39px length, 17px width -> aspect ratio ~2.29
            cv2.ellipse(img_ambig, (x, y), (8, 19), 0, 0, 360, (240, 240, 230), -1)

        res = analyze_rice_image(img_ambig)
        self.assertTrue(res["success"])
        rice = res["rice"]
        self.assertEqual(rice["type"], "unknown", f"Expected unknown for intermediate ratio, got {rice['type']}")
        self.assertLessEqual(rice["confidence"], 0.50, "Confidence for ambiguous variety should be <= 0.50")
        print("\n[TEST 3 PASSED] Ambiguous rice returned unknown status with confidence:", rice["confidence"])

    def test_4_cooked_biryani_image(self):
        """4. A cooked Biryani image (evaluates cooked dish handling and avoids false short-grain classification)."""
        biryani_img = BIRYANI_DIR / "biryani_14.jpg"
        self.assertTrue(biryani_img.exists(), "Biryani test image missing")

        res = analyze_rice_image(str(biryani_img))
        self.assertTrue(res["success"])
        rice = res["rice"]

        # Crucial checks from Steps 2, 4, 7:
        # - Must recognize as a cooked dish
        self.assertTrue(rice["is_cooked_dish"], "Cooked Biryani should be detected as cooked dish")
        # - Broken grain percentage MUST be null / not measured on overlapping cooked grains
        self.assertIsNone(rice["quality"]["broken_grains"], "Broken grains must NOT be fabricated for cooked biryani")
        # - Must not invent low quality score due to overlapping grains
        self.assertIn("cooked", rice["quality"]["reason"].lower())
        # - Must provide qualified culinary suitability
        self.assertIn(rice["biryani_suitability"]["rating"], ["high", "moderate"])
        print("\n[TEST 4 PASSED] Cooked Biryani correctly handled as cooked dish; broken grains:", rice["quality"]["broken_grains"])

    def test_5_non_food_image(self):
        """5. A non-food image (car.jpg)."""
        car_img = TEST_IMG_DIR / "car.jpg"
        self.assertTrue(car_img.exists(), "Car test image missing")

        res = analyze_rice_image(str(car_img))
        self.assertTrue(res["success"])
        rice = res["rice"]
        self.assertEqual(rice["type"], "unknown", f"Expected unknown for car, got {rice['type']}")
        self.assertEqual(rice["confidence"], 0.0, "Confidence should be 0.0 for non-food")
        self.assertEqual(rice["quality"]["indicator"], "insufficient_evidence")
        print("\n[TEST 5 PASSED] Non-food image (car) correctly returned unknown type with 0.0 confidence.")

    def test_6_blurry_or_poorly_lit_image(self):
        """6. A blurry or poorly lit image (quality gate rejection)."""
        pulao_blurry = BASE_DIR / "pulao_1.jpg"
        self.assertTrue(pulao_blurry.exists(), "Blurry test image missing")

        res = analyze_rice_image(str(pulao_blurry))
        # Image quality check must reject blurry image
        self.assertFalse(res["success"], "Blurry image should fail image quality check")
        self.assertIn("too blurry", res["message"].lower())
        self.assertIsNone(res["rice"], "No rice output should be generated when quality check fails")
        print("\n[TEST 6 PASSED] Blurry image cleanly rejected with message:", res["message"])

    def test_7_missing_model_files_handling(self):
        """7. Missing model files or inference errors (transparent fallback, no silent crashes)."""
        # Verify that neural engine handles missing checkpoint cleanly
        engine = get_neural_engine()
        # Since no checkpoint was placed in models/rice_classifier.pth, engine should be None
        self.assertIsNone(engine, "Neural engine should be None when checkpoint is absent")

        # The pipeline must not crash; it should use optical morphology fallback
        mock_basmati = SCRATCH_DIR / "mock_basmati_slender.png"
        res = analyze_rice_image(str(mock_basmati))
        self.assertTrue(res["success"])
        rice = res["rice"]
        self.assertEqual(rice["model_source"], "optical_morphology_calibrated_engine")
        self.assertIn("calibrated", rice["model_source"].lower())
        print("\n[TEST 7 PASSED] Missing neural weights handled transparently via optical fallback.")

    def test_8_backend_frontend_consistency(self):
        """8. Backend and frontend response consistency (all required structured fields present)."""
        mock_basmati = SCRATCH_DIR / "mock_basmati_slender.png"
        res = analyze_rice_image(str(mock_basmati))

        # Expected top-level keys
        self.assertTrue(res["success"])
        self.assertEqual(res["module"], "rice_intelligence")
        self.assertIn("rice_contribution_weight", res)

        rice = res["rice"]
        # Required sub-objects
        required_sections = [
            "type", "confidence", "scientific_label", "model_source",
            "visual_characteristics", "quality", "biryani_suitability",
            "culinary_profile", "nutrition", "glycemic_information", "hygiene_indicator"
        ]
        for sec in required_sections:
            self.assertIn(sec, rice, f"Missing required response field: {sec}")

        # Nutrition dual basis verification (raw and cooked)
        nut = rice["nutrition"]
        self.assertIn("raw_values", nut, "Raw nutrition values missing")
        self.assertIn("cooked_values", nut, "Cooked nutrition values missing")
        self.assertIsNotNone(nut["raw_values"]["calories_kcal"])
        self.assertIsNotNone(nut["cooked_values"]["calories_kcal"])

        # Scientific disclaimers verification
        self.assertIn("scientific_disclaimer", rice["quality"])
        self.assertIn("limitations", rice["hygiene_indicator"])
        print("\n[TEST 8 PASSED] Full structured schema verified for frontend-backend contract consistency.")

if __name__ == "__main__":
    unittest.main()
