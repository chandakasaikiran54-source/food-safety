"""End-to-end verification of the upgraded FoodSafe AI Multi-Task Biryani, Regional Style,
Cooked Rice Intelligence, Nutrition, and Chicken Surface Appearance System.
"""

from __future__ import annotations

import json
import os
import sys
import time
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
AI_SERVICE_DIR = REPO_ROOT / "ai-service"
HELDOUT_DIR = REPO_ROOT / "food_detector" / "heldout_10"

if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

os.environ.setdefault("FOODSAFE_MANAGED_BY_LAUNCHER", "1")
os.environ.setdefault("FOODSAFE_MULTITASK_WARM_SLOTS", "1")


def get_process_memory_mb() -> tuple[float | None, float | None]:
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            class PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", wintypes.DWORD),
                    ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]

            p = PMC()
            p.cb = ctypes.sizeof(p)
            ctypes.windll.kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            ctypes.windll.psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
            if ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(p), p.cb):
                return round(p.WorkingSetSize / (1024 * 1024), 2), round(p.PeakWorkingSetSize / (1024 * 1024), 2)
        except Exception:
            pass
    return None, None


class AdvancedBiryaniPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        import web_app

        cls.web_app = web_app
        cls.client = web_app.app.test_client()

    def _post_image(self, endpoint: str, img_path: Path, extra_form: dict | None = None) -> tuple[int, dict, float]:
        t0 = time.time()
        with open(img_path, "rb") as fh:
            data = {"image": (fh, img_path.name)}
            if extra_form:
                data.update(extra_form)
            resp = self.client.post(endpoint, data=data, content_type="multipart/form-data")
        ms = round((time.time() - t0) * 1000.0, 1)
        return resp.status_code, (resp.get_json() or {}), ms

    def test_01_all_models_and_manifests_present(self) -> None:
        health_resp = self.client.get("/api/health")
        self.assertEqual(health_resp.status_code, 200)
        h = health_resp.get_json()
        self.assertTrue(h.get("food_validator_loaded"))
        self.assertTrue(h.get("model_loaded"))
        self.assertTrue(h.get("opencv_available"))
        mt = h.get("multitask_models") or {}
        self.assertTrue(mt.get("biryani_variant_available"))
        self.assertTrue(mt.get("regional_biryani_available"))
        self.assertTrue(mt.get("cooked_rice_variety_available"))

        # Preserved legacy model integrity
        legacy_model = REPO_ROOT / "biryani_classifier" / "biryani_classifier.tflite"
        self.assertGreater(legacy_model.stat().st_size, 8_000_000)

        # Dataset honesty manifests
        bv_manifest = json.loads((REPO_ROOT / "biryani_variant" / "dataset_manifest.json").read_text(encoding="utf-8"))
        self.assertIn("prawn_biryani", bv_manifest.get("missing_or_insufficient_classes", []))

        rice_manifest = json.loads((REPO_ROOT / "rice_variety" / "cooked_manifest.json").read_text(encoding="utf-8"))
        missing_cv = rice_manifest.get("missing_cooked_cultivar_datasets", [])
        self.assertIn("sona_masoori_cooked", missing_cv)
        self.assertIn("ponni_cooked", missing_cv)

        domain_cmp = json.loads((REPO_ROOT / "rice_variety" / "domain_comparison.json").read_text(encoding="utf-8"))
        self.assertGreater(domain_cmp["raw_test_acc"], 0.90)
        self.assertGreater(domain_cmp["cooked_test_acc"], 0.65)
        self.assertIn("scientific_warning", domain_cmp)

    def test_02_stage1_nonfood_blurry_and_corrupted_rejections(self) -> None:
        for nonfood_name in ("01_human_selfie.jpg", "02_laptop.jpg", "03_vehicle.jpg", "08_empty_plate.jpg", "11_animal.jpg"):
            code, payload, _ = self._post_image("/analyze", HELDOUT_DIR / nonfood_name)
            self.assertEqual(code, 200, nonfood_name)
            d = payload["data"]
            self.assertEqual(d["status"], "NOT_FOOD", nonfood_name)
            self.assertFalse(d["isFoodImage"], nonfood_name)
            self.assertIsNone(d["biryaniVariant"])
            self.assertIsNone(d["regionalBiryani"])
            self.assertIsNone(d["riceAnalysis"])
            self.assertIsNone(d["chickenAppearance"])
            self.assertIsNone(d["nutritionEstimate"])

        code_b, payload_b, _ = self._post_image("/analyze", HELDOUT_DIR / "09_blurry_image.jpg")
        self.assertEqual(code_b, 200)
        self.assertEqual(payload_b["data"]["status"], "LOW_IMAGE_QUALITY")
        self.assertIsNone(payload_b["data"]["qualityScore"])
        self.assertIsNone(payload_b["data"].get("riceChickenVisualCheck"))

        # Low-clarity blurred food image -> optical visual quality unavailable or "Unable to assess"
        from PIL import ImageFilter
        with Image.open(HELDOUT_DIR / "04_chicken_biryani.jpg") as orig_cb:
            soft_cb = orig_cb.convert("RGB").resize((224, 224)).filter(ImageFilter.GaussianBlur(radius=3.5))
        import io
        s_buf = io.BytesIO()
        soft_cb.save(s_buf, format="JPEG", quality=85)
        soft_resp = self.client.post(
            "/analyze",
            data={"image": (io.BytesIO(s_buf.getvalue()), "soft_biryani.jpg")},
            content_type="multipart/form-data",
        )
        self.assertEqual(soft_resp.status_code, 200)
        soft_d = soft_resp.get_json()["data"]
        if soft_d.get("isFoodImage") is False:
            self.assertIn(soft_d["status"], ("LOW_IMAGE_QUALITY", "UNCERTAIN"))
            self.assertIsNone(soft_d["qualityScore"])
        else:
            vc_soft = soft_d.get("riceChickenVisualCheck") or {}
            self.assertEqual((vc_soft.get("rice") or {}).get("status"), "Unable to assess")

        # Person holding real food plate MUST be accepted
        code_p, payload_p, _ = self._post_image("/analyze", HELDOUT_DIR / "10_person_holding_food_plate.jpg")
        self.assertEqual(code_p, 200)
        self.assertTrue(payload_p["data"]["isFoodImage"])

        # Corrupted / invalid image bytes -> clean HTTP 400
        bad_resp = self.client.post(
            "/analyze",
            data={"image": (io.BytesIO(b"not-a-valid-jpeg-stream"), "bad.jpg")},
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_resp.status_code, 400)

    def test_03_dosa_other_food_gates_out_rice_and_chicken(self) -> None:
        code, payload, _ = self._post_image("/analyze", HELDOUT_DIR / "07_dosa.jpg")
        self.assertEqual(code, 200)
        d = payload["data"]
        self.assertTrue(d["isFoodImage"])
        self.assertEqual(d["foodName"], "Other Food")
        self.assertEqual((d.get("biryaniVariant") or {}).get("variant"), "other_food")
        self.assertIsNone(d.get("regionalBiryani"))
        self.assertFalse((d.get("riceAnalysis") or {}).get("applicable", True))
        self.assertFalse(bool(d.get("chickenAppearance")))
        vc_dosa = d.get("riceChickenVisualCheck") or {}
        self.assertFalse((vc_dosa.get("rice") or {}).get("visible", True))
        self.assertFalse((vc_dosa.get("chicken") or {}).get("visible", True))
        self.assertEqual(vc_dosa.get("note"), "A photo cannot verify hygiene or detect bacteria.")

    def test_04_biryani_and_fried_rice_end_to_end_variants_and_nutrition(self) -> None:
        # 1. Chicken Biryani test sample -> should trigger Chicken Appearance, Rice & Chicken Visual Check & Quality Score
        cb_path = next((REPO_ROOT / "biryani_variant" / "data" / "test" / "chicken_biryani").glob("*.jpg"))
        code, payload, ms = self._post_image("/analyze", cb_path, {"serving_weight_g": "350"})
        self.assertEqual(code, 200)
        self.assertLess(ms, 4000.0)
        d = payload["data"]
        self.assertIn(d["foodName"], ("Biryani", "Other Food"))
        self.assertTrue(d["isFoodImage"])
        self.assertIsNotNone(d.get("biryaniVariant"))
        self.assertIsNotNone(d.get("regionalBiryani"))
        self.assertIn("origin_disclaimer", d["regionalBiryani"])
        self.assertIsInstance(d.get("qualityScore"), (int, float))
        self.assertGreaterEqual(d["qualityScore"], 25)
        self.assertLessEqual(d["qualityScore"], 96)

        vc_cb = d.get("riceChickenVisualCheck") or {}
        self.assertEqual(vc_cb.get("sectionTitle"), "Rice and chicken visual check")
        self.assertEqual(vc_cb.get("note"), "A photo cannot verify hygiene or detect bacteria.")
        self.assertTrue((vc_cb.get("rice") or {}).get("visible"))
        self.assertTrue((vc_cb.get("chicken") or {}).get("visible"))
        self.assertIn((vc_cb.get("rice") or {}).get("status"), ("Visible concern", "No obvious visible concern in this photo", "Unable to assess"))
        self.assertIn((vc_cb.get("chicken") or {}).get("status"), ("Visible concern", "No obvious visible concern in this photo", "Unable to assess"))

        nu = d.get("nutritionEstimate") or {}
        self.assertGreater((nu.get("per_100g") or {}).get("calories_kcal", 0), 80)

        # 2. Vegetable biryani MUST hide Chicken check cleanly while keeping Rice check
        vb_path = HELDOUT_DIR / "05_vegetable_biryani.jpg"
        code_v, p_v, _ = self._post_image("/analyze", vb_path)
        self.assertEqual(code_v, 200)
        dv = p_v["data"]
        self.assertEqual((dv.get("biryaniVariant") or {}).get("variant"), "vegetable_biryani")
        self.assertFalse(bool((dv.get("chickenAppearance") or {}).get("chicken_detected", False)))
        vc_vb = dv.get("riceChickenVisualCheck") or {}
        self.assertTrue((vc_vb.get("rice") or {}).get("visible"))
        self.assertFalse((vc_vb.get("chicken") or {}).get("visible"))

        # 3. Fried rice -> rice analysis active with Watershed grains >= 20, NO chicken check, cooked broken=None
        fr_path = HELDOUT_DIR / "06_fried_rice.jpg"
        code_f, p_f, _ = self._post_image("/analyze", fr_path)
        self.assertEqual(code_f, 200)
        df = p_f["data"]
        self.assertEqual((df.get("biryaniVariant") or {}).get("variant"), "other_rice_dishes")
        vc_fr = df.get("riceChickenVisualCheck") or {}
        self.assertFalse((vc_fr.get("chicken") or {}).get("visible", True))
        rice_f = (df.get("riceAnalysis") or {}).get("rice") or {}
        self.assertGreaterEqual(rice_f.get("segmented_grains_count", 0), 20)
        self.assertTrue((rice_f.get("overlay_data_url") or "").startswith("data:image/jpeg;base64,"))
        self.assertIsNone((rice_f.get("visual_characteristics") or {}).get("grain_length_mm"))
        self.assertFalse((rice_f.get("visual_characteristics") or {}).get("physical_scale_calibrated"))
        self.assertIsNone((rice_f.get("quality") or {}).get("broken_grains"))
        self.assertIn("cannot directly measure", ((rice_f.get("biryani_suitability") or {}).get("observed_vs_documented_note", "")).lower())

        # Verify physical mm scale returns valid mm ONLY when mm_per_px is calibrated
        _, p_cal, _ = self._post_image("/api/rice-intelligence/analyze", fr_path, {"mm_per_px": "0.12"})
        vc_cal = ((p_cal.get("rice") or {}).get("visual_characteristics") or {})
        self.assertTrue(vc_cal.get("physical_scale_calibrated"))
        self.assertIsNotNone(vc_cal.get("grain_length_mm"))
        self.assertGreater(vc_cal["grain_length_mm"], 0)

    def test_05_regional_ood_and_cooked_rice_evaluation_checks(self) -> None:
        # Video split zero leakage check
        vmanifest = json.loads((REPO_ROOT / "ml" / "biryani" / "datasets" / "video_split_manifest.json").read_text(encoding="utf-8"))
        by_split = {"train": set(), "validation": set(), "test": set()}
        for cat_videos in vmanifest["video_manifest"].values():
            for info in cat_videos.values():
                sp = info.get("split")
                url = info.get("url")
                if sp in by_split and url:
                    by_split[sp].add(url)
        tr_u, va_u, te_u = by_split["train"], by_split["validation"], by_split["test"]
        self.assertGreater(len(tr_u), 50)
        self.assertEqual(len(tr_u & va_u), 0)
        self.assertEqual(len(tr_u & te_u), 0)
        self.assertEqual(len(va_u & te_u), 0)

        # Andhra OOD samples should mostly fall below regional threshold and NEVER output "andhra" as trained class
        from tflite_model_pool import get_multitask_model_pool

        pool = get_multitask_model_pool()
        andhra_imgs = sorted((REPO_ROOT / "ml" / "biryani" / "datasets" / "real_smartphone_test" / "andhra").glob("*.jpg"))[:6]
        low_conf_cnt = 0
        for ap in andhra_imgs:
            with Image.open(ap) as im:
                rgb = np.asarray(im.convert("RGB"), dtype=np.uint8)
            r_out = pool.predict_regional_style(rgb)
            self.assertNotEqual(r_out.get("regional_style"), "andhra")
            if not r_out.get("is_confident"):
                low_conf_cnt += 1
                self.assertEqual(r_out.get("message"), "Regional biryani style could not be confidently identified.")
        self.assertGreaterEqual(low_conf_cnt, 3)

    def test_06_chicken_analyzer_endpoint_and_mandatory_safety_warning(self) -> None:
        samples = sorted((REPO_ROOT / "chicken_eval" / "samples").glob("*.jpg"))[:5]
        self.assertGreaterEqual(len(samples), 3)
        detected_any = False
        for cp in samples:
            code, payload, _ = self._post_image("/api/chicken/analyze", cp)
            self.assertEqual(code, 200)
            ca = payload.get("chickenAppearance") or {}
            self.assertTrue(ca.get("analyzed"))
            if ca.get("chicken_detected"):
                detected_any = True
                bd = ca.get("browning_distribution_pct") or {}
                total_pct = (
                    bd.get("light_surface_pct", 0)
                    + bd.get("golden_brown_pct", 0)
                    + bd.get("dark_brown_pct", 0)
                    + bd.get("very_dark_charred_pct", 0)
                )
                self.assertAlmostEqual(total_pct, 100.0, delta=0.5)
                self.assertTrue((ca.get("overlay_data_url") or "").startswith("data:image/jpeg;base64,"))
                safety_txt = ca.get("thermometer_safety_message") or ""
                self.assertIn("74", safety_txt)
        self.assertTrue(detected_any)

        # Passing dish_type=chicken_fry on /analyze enables chicken appearance cleanly
        code_df, p_df, _ = self._post_image("/analyze", samples[0], {"dish_type": "chicken_fry"})
        self.assertEqual(code_df, 200)
        self.assertTrue((p_df["data"].get("chickenAppearance") or {}).get("analyzed"))

    def test_07_render_free_512mb_memory_headroom(self) -> None:
        rss_mb, peak_mb = get_process_memory_mb()
        self.assertIsNotNone(rss_mb)
        # Render Free tier gives 512 MB combined across Python (~205 MB peak) + Node (~88 MB)
        self.assertLess(rss_mb, 260.0, f"Python RSS {rss_mb} MB leaves insufficient Render 512 MB room")
        self.assertLess(peak_mb, 290.0, f"Python Peak {peak_mb} MB exceeded target bound")
        print(f"[RAM CHECK] Python WorkingSet={rss_mb} MB, Peak={peak_mb} MB (Combined w/ ~88MB Node ~= {round(peak_mb + 88, 1)} MB <= 512 MB)")


if __name__ == "__main__":
    unittest.main(verbosity=2)
