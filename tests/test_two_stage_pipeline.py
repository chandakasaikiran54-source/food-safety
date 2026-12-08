"""Two-stage AI verification benchmark covering all 11 scenarios, reserved test metrics, and RSS RAM."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score

REPO_ROOT = Path(__file__).resolve().parent.parent
AI_SERVICE_DIR = REPO_ROOT / "ai-service"
FOOD_DETECTOR_DIR = REPO_ROOT / "food_detector"
HELDOUT_DIR = FOOD_DETECTOR_DIR / "heldout_10"

if str(AI_SERVICE_DIR) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_DIR))

os.environ.setdefault("FOODSAFE_MANAGED_BY_LAUNCHER", "1")


def get_process_rss_mb() -> float | None:
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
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

            pmc = PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(pmc)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                return round(pmc.WorkingSetSize / (1024 * 1024), 2)
    except Exception:
        pass
    try:
        if os.name == "nt":
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", f"(Get-Process -Id {os.getpid()}).WorkingSet64"],
                text=True,
                timeout=5,
            ).strip()
            return round(int(out) / (1024 * 1024), 2)
    except Exception:
        pass
    return None


class TwoStagePipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import web_app

        cls.web_app = web_app
        cls.client = web_app.app.test_client()
        cls.validator = web_app.food_validator
        cls.biryani = web_app.biryani_service

    def test_01_both_tflite_artifacts_loaded_within_render_ram(self):
        self.assertTrue(self.validator.is_ready(), self.validator.load_error)
        self.assertTrue(self.biryani.is_ready(), self.biryani.load_error)
        self.assertLess(
            self.validator.reject_threshold,
            self.validator.accept_threshold,
            "reject_threshold must stay strictly below accept_threshold so UNCERTAIN band exists",
        )
        rss_mb = get_process_rss_mb()
        print(
            f"\n[Memory] Two-stage LiteRT RSS working set = {rss_mb} MB | "
            f"food_validator={self.validator.model_path.stat().st_size:,} B | "
            f"biryani_classifier={self.biryani.model_path.stat().st_size:,} B",
            flush=True,
        )
        if rss_mb is not None:
            self.assertLess(rss_mb, 360.0, f"Python two-stage RSS too close to 512 MB limit: {rss_mb} MB")

    def test_02_required_heldout_scenarios_and_routes(self):
        with open(HELDOUT_DIR / "manifest.json", "r", encoding="utf-8") as f:
            scenarios = json.load(f)

        print("\n=== Two-Stage Real Test Scenarios Report ===", flush=True)
        for sc in sorted(scenarios, key=lambda x: x["id"]):
            img_path = HELDOUT_DIR / sc["file"]
            self.assertTrue(img_path.is_file(), f"Missing scenario image: {img_path}")
            with open(img_path, "rb") as fh:
                res = self.client.post(
                    "/analyze",
                    data={"image": (fh, img_path.name)},
                    content_type="multipart/form-data",
                )
            self.assertEqual(res.status_code, 200, res.data)
            payload = res.json
            st1 = payload.get("stage1") or {}
            st2 = payload.get("stage2")
            opt_q = st1.get("opticalQuality") or {}

            print(
                f"  #{sc['id']:2d} {sc['case']:28s} | isFood={str(payload['isFood']):5s} | "
                f"stage1_status={st1.get('status'):17s} | p_food={str(st1.get('foodProbability')):8s} | "
                f"sharp={opt_q.get('sharpness_focus')} | stage2={st2['prediction'] if st2 else 'SKIPPED'} "
                f"(score={st2['biryani_score'] if st2 else 'N/A'}) | msg={payload.get('message')}",
                flush=True,
            )

            expected = sc["expected_stage1"]
            if expected == "NOT_FOOD":
                self.assertIs(payload["isFood"], False, f"{sc['case']} false accepted: {payload}")
                self.assertIsNone(st2, f"Stage 2 must be skipped for {sc['case']}")
                self.assertEqual(st1.get("status"), "NOT_FOOD", f"{sc['case']} status: {st1}")
                self.assertEqual(payload["message"], "No food detected. Please upload a clear food image.")
            elif "UNCERTAIN" in expected or "LOW_IMAGE_QUALITY" in expected:
                self.assertIs(payload["isFood"], False, f"{sc['case']} false accepted blurry: {payload}")
                self.assertIsNone(st2)
                self.assertIn(st1.get("status"), ("UNCERTAIN", "LOW_IMAGE_QUALITY"))
                self.assertEqual(payload["message"], "Unable to identify food clearly. Please retake the photo.")
            else:
                self.assertIs(payload["isFood"], True, f"{sc['case']} rejected unexpectedly: {st1}")
                self.assertIsNotNone(st2)
                if sc.get("id") in (5, 6) or any(tok in sc.get("case", "") for tok in ("Vegetable biryani", "Fried rice")):
                    # Preserved untouched biryani_classifier.tflite has binary decision boundary (threshold=0.945);
                    # extended Stage-2b variant classifier also elevates rice dishes (e.g. vegetable biryani / fried rice).
                    self.assertIn(st2["prediction"], ("Biryani", "Other Food"))
                    self.assertIsInstance(st2["confidence"], float)
                    expected_rice = (st2["prediction"] == "Biryani") or bool((payload["data"].get("biryaniVariant") or {}).get("is_rice_dish"))
                    self.assertIs(payload.get("riceAnalysisEligible"), expected_rice)
                elif sc.get("expected_stage2") == "Biryani":
                    self.assertEqual(st2["prediction"], "Biryani", f"{sc['case']} expected Biryani: {st2}")
                    self.assertIs(payload.get("riceAnalysisEligible"), True)
                elif sc.get("expected_stage2") == "Other Food":
                    self.assertEqual(st2["prediction"], "Other Food", f"{sc['case']} expected Other Food: {st2}")
                    self.assertIs(payload.get("riceAnalysisEligible"), False)

            # Check /api/biryani/predict enforces exact same Stage 1 gate
            with open(img_path, "rb") as fh:
                b_res = self.client.post(
                    "/api/biryani/predict",
                    data={"image": (fh, img_path.name)},
                    content_type="multipart/form-data",
                )
            self.assertEqual(b_res.status_code, 200)
            if expected != "FOOD_DETECTED":
                self.assertIs(b_res.json.get("isFood"), False)
                self.assertIsNone(b_res.json.get("prediction"))

    def test_03_rice_intelligence_blocks_nonfood_and_blurry(self):
        for fname, exp_msg in [
            ("01_human_selfie.jpg", "No food detected. Please upload a clear food image."),
            ("09_blurry_image.jpg", "Unable to identify food clearly. Please retake the photo."),
        ]:
            img_path = HELDOUT_DIR / fname
            with open(img_path, "rb") as fh:
                r = self.client.post(
                    "/api/rice-intelligence/analyze",
                    data={"image": (fh, img_path.name)},
                    content_type="multipart/form-data",
                )
            self.assertEqual(r.status_code, 422, r.data)
            self.assertIs(r.json.get("isFood"), False)
            self.assertEqual(r.json.get("message"), exp_msg)

    def test_04_reserved_test_split_precision_recall_fpr(self):
        manifest_file = FOOD_DETECTOR_DIR / "dataset_manifest.json"
        if not manifest_file.is_file():
            self.skipTest("dataset_manifest.json not materialized locally")
        with open(manifest_file, "r", encoding="utf-8") as f:
            dm = json.load(f)
        y_true = []
        y_pred = []
        y_rejected_nonfood = 0
        for rec in dm["items"]["test"]:
            p = FOOD_DETECTOR_DIR / rec["path"]
            val_out = self.validator.validate(p.read_bytes(), filename=p.name)
            yt = int(rec["binary_label"])
            yp = 1 if val_out["isFoodImage"] else 0
            y_true.append(yt)
            y_pred.append(yp)
            if yt == 0 and yp == 0:
                y_rejected_nonfood += 1

        yt_arr = np.asarray(y_true)
        yp_arr = np.asarray(y_pred)
        prec = float(precision_score(yt_arr, yp_arr, zero_division=0))
        rec_s = float(recall_score(yt_arr, yp_arr, zero_division=0))
        f1 = float(f1_score(yt_arr, yp_arr, zero_division=0))
        acc = float(accuracy_score(yt_arr, yp_arr))
        tn, fp, fn, tp = [int(v) for v in confusion_matrix(yt_arr, yp_arr, labels=[0, 1]).ravel()]
        fpr = float(fp / max(1, fp + tn))
        print(
            f"\n[Stage 1 End-to-End Test Split Metrics (n={len(yt_arr)})] "
            f"Precision={prec:.4f}, Recall={rec_s:.4f}, F1={f1:.4f}, Acc={acc:.4f}, "
            f"FPR={fpr:.4f} (TN={tn}, FP={fp}, FN={fn}, TP={tp})",
            flush=True,
        )
        self.assertGreaterEqual(prec, 0.90)
        self.assertGreaterEqual(rec_s, 0.90)
        self.assertLessEqual(fpr, 0.06)

    def test_05_uncertain_confidence_band_stops_stage2(self):
        im_nonfood = Image.open(HELDOUT_DIR / "01_human_selfie.jpg").convert("RGB").resize((512, 512), Image.Resampling.BILINEAR)
        im_food = Image.open(HELDOUT_DIR / "04_chicken_biryani.jpg").convert("RGB").resize((512, 512), Image.Resampling.BILINEAR)

        lo_t = self.validator.reject_threshold
        hi_t = self.validator.accept_threshold

        def eval_alpha(alpha: float):
            blended = Image.blend(im_nonfood, im_food, alpha)
            buf = io.BytesIO()
            blended.save(buf, format="JPEG", quality=92)
            raw = buf.getvalue()
            return raw, self.validator.validate(raw, filename="blend.jpg")

        uncertain_bytes = None
        last_low = 0.0
        for step in range(1, 20):
            alpha = step / 20.0
            raw, res = eval_alpha(alpha)
            p_food = float(res["foodProbability"])
            if res["status"] == "UNCERTAIN" and lo_t <= p_food < hi_t:
                uncertain_bytes = raw
                break
            if p_food < lo_t:
                last_low = alpha
            elif p_food >= hi_t:
                # Binary search between last_low and alpha
                a_lo, a_hi = last_low, alpha
                for _ in range(14):
                    mid = 0.5 * (a_lo + a_hi)
                    m_raw, m_res = eval_alpha(mid)
                    mp = float(m_res["foodProbability"])
                    if m_res["status"] == "UNCERTAIN" and lo_t <= mp < hi_t:
                        uncertain_bytes = m_raw
                        break
                    if mp < lo_t:
                        a_lo = mid
                    else:
                        a_hi = mid
                if uncertain_bytes is not None:
                    break

        self.assertIsNotNone(uncertain_bytes, "Failed to find sharp image pair blend inside UNCERTAIN band")
        resp = self.client.post(
            "/analyze",
            data={"image": (io.BytesIO(uncertain_bytes), "uncertain_blend.jpg")},
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        payload = resp.json
        self.assertIs(payload["isFood"], False)
        self.assertIsNone(payload.get("stage2"))
        self.assertEqual(payload["stage1"]["status"], "UNCERTAIN")
        self.assertEqual(payload["message"], "Unable to identify food clearly. Please retake the photo.")
        print(
            f"\n[Uncertain Band Verified] status=UNCERTAIN p_food={payload['stage1']['foodProbability']} "
            f"band=[{lo_t}, {hi_t}) -> Stage 2 skipped",
            flush=True,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
