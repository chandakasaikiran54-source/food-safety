"""Regression tests verifying /api/auth/login reaches Express auth instead of falling back to 404."""

import concurrent.futures
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKEND_NODE_MODULES = (REPO_ROOT / "backend" / "node_modules").resolve()
HELDOUT_BIRYANI = REPO_ROOT / "biryani_classifier" / "heldout_samples" / "heldout_00_biryani_biryani.jpg"
HELDOUT_OTHER = REPO_ROOT / "biryani_classifier" / "heldout_samples" / "heldout_05_other_food_cholebhature.png"

PRELOAD_TEMPLATE = r"""
const fs = require('fs');
const path = require('path');
const mongoose = require(path.join(fs.realpathSync.native(__BACKEND_MODULES__), 'mongoose'));

const users = new Map();
const scans = [];
const officers = [];
async function mockConnect() {
  mongoose.connection._readyState = 1;
  Object.defineProperty(mongoose.connection, 'readyState', { value: 1, configurable: true });
  Object.defineProperty(mongoose.connection, 'name', { value: 'foodsafe-ai', configurable: true });
  mongoose.connection.emit('connected');
  return this;
}
mongoose.Mongoose.prototype.connect = mockConnect;
mongoose.connect = mockConnect;

const origModel = mongoose.model.bind(mongoose);
mongoose.model = function patchedModel(name, schema, collection, options) {
  const model = origModel(name, schema, collection, options);
  if (name === 'User' && schema) {
    model.findOne = async (q = {}) => {
      for (const u of users.values()) {
        if (q.email !== undefined && u.email !== q.email) continue;
        if (q.officerId !== undefined && u.officerId !== q.officerId) continue;
        if (q.resetPasswordTokenHash !== undefined && u.resetPasswordTokenHash !== q.resetPasswordTokenHash) continue;
        if (q.resetPasswordExpires && q.resetPasswordExpires.$gt) {
          if (!u.resetPasswordExpires || u.resetPasswordExpires <= q.resetPasswordExpires.$gt) continue;
        }
        return u;
      }
      return null;
    };
    model.create = async (data) => {
      const doc = new model(data);
      await doc.validate();
      const pres = schema.s?.hooks?._pres?.get('save') || [];
      for (const hook of pres) await hook.fn.call(doc);
      // Enforce unique email atomically at insert time (just like MongoDB's unique index)
      for (const existing of users.values()) {
        if (existing.email === doc.email) {
          const dupErr = new Error('E11000 duplicate key error collection');
          dupErr.code = 11000;
          throw dupErr;
        }
      }
      doc.save = async () => {
        await doc.validate();
        const hooks = schema.s?.hooks?._pres?.get('save') || [];
        for (const hook of hooks) await hook.fn.call(doc);
        users.set(String(doc._id), doc);
        return doc;
      };
      users.set(String(doc._id), doc);
      return doc;
    };
    model.updateOne = async (filter = {}, update = {}) => {
      const u = await model.findOne(filter);
      if (!u) return { matchedCount: 0, modifiedCount: 0 };
      if (update.$set) Object.assign(u, update.$set);
      return { matchedCount: 1, modifiedCount: 1 };
    };
    model.deleteOne = async (filter = {}) => {
      for (const [k, u] of users.entries()) {
        if (filter._id !== undefined && String(u._id) === String(filter._id)) {
          users.delete(k);
          return { deletedCount: 1 };
        }
      }
      return { deletedCount: 0 };
    };
    model.findById = (id) => {
      const resolveUser = async (proj = '') => {
        const u = users.get(String(id));
        if (!u) return null;
        if (String(proj || '').includes('-password')) {
          const obj = u.toObject();
          delete obj.password;
          return obj;
        }
        return u;
      };
      return {
        select: (proj) => resolveUser(proj),
        then: (onFulfilled, onRejected) => resolveUser('').then(onFulfilled, onRejected),
      };
    };
  } else if (name === 'VerifiedOfficer' && schema) {
    model.findOne = async (q = {}) => officers.find((o) => !q.officerId || o.officerId === q.officerId) || null;
    model.create = async (data) => {
      const doc = new model(data);
      await doc.validate();
      officers.push(doc);
      return doc;
    };
  } else if (name === 'Scan' && schema) {
    model.create = async (data) => {
      const doc = new model(data);
      await doc.validate();
      doc.save = async () => doc;
      scans.unshift(doc);
      return doc;
    };
    model.find = (q = {}) => ({
      sort: async () => scans.filter((s) => !q.userId || String(s.userId) === String(q.userId)),
    });
    model.findOne = async (q = {}) =>
      scans.find(
        (s) =>
          (!q._id || String(s._id) === String(q._id)) &&
          (!q.userId || String(s.userId) === String(q.userId))
      ) || null;
    model.deleteOne = async (q = {}) => {
      const idx = scans.findIndex(
        (s) =>
          (!q._id || String(s._id) === String(q._id)) &&
          (!q.userId || String(s.userId) === String(q.userId))
      );
      if (idx >= 0) {
        scans.splice(idx, 1);
        return { deletedCount: 1 };
      }
      return { deletedCount: 0 };
    };
  } else if (['Inspection', 'Complaint', 'LabResult'].includes(name) && schema) {
    const store = [];
    model.create = async (data) => {
      const doc = new model(data);
      doc.save = async () => doc;
      store.unshift(doc);
      return doc;
    };
    model.find = () => ({ sort: async () => [], then: (fn) => Promise.resolve([]).then(fn) });
    model.findOne = async () => null;
    model.findById = async () => null;
    model.updateOne = async () => ({ matchedCount: 0, modifiedCount: 0 });
    model.updateMany = async () => ({ matchedCount: 0, modifiedCount: 0 });
  }
  return model;
};
"""


def wait_until_ready(session: requests.Session, url: str, check_fn, timeout_s: float = 25.0):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            resp = session.get(url, timeout=2)
            if resp.status_code == 200 and check_fn(resp.json()):
                return resp.json()
        except Exception:
            pass
        time.sleep(0.25)
    raise TimeoutError(f"Service at {url} did not become ready within {timeout_s}s")


class ProductionAuthRouteRegressionTests(unittest.TestCase):
    """Ensure production entry points route /api/auth/* to Express auth rather than 404 fallback."""

    @classmethod
    def setUpClass(cls):
        cls._tmpdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.preload_file = Path(cls._tmpdir.name) / "mongo_preload.js"
        cls.preload_file.write_text(
            PRELOAD_TEMPLATE.replace("__BACKEND_MODULES__", json.dumps(str(BACKEND_NODE_MODULES))),
            encoding="utf-8",
        )
        cls.session = requests.Session()
        cls.session.trust_env = False

    @classmethod
    def tearDownClass(cls):
        cls.session.close()
        cls._tmpdir.cleanup()

    def _run_auth_flow(self, base_url: str, check_biryani: bool = True, ai_base_url: str | None = None):
        login_page = self.session.get(f"{base_url}/login", timeout=10)
        self.assertEqual(login_page.status_code, 200)
        self.assertIn('<div id="root"></div>', login_page.text)

        email = "regtest@foodsafe.local"
        password = "RegressionPassword123!"

        reg = self.session.post(
            f"{base_url}/api/auth/register",
            json={"name": "Regression Tester", "email": email, "password": password},
            timeout=10,
        )
        self.assertNotEqual(reg.status_code, 404, f"Register hit fallback 404: {reg.text}")
        self.assertEqual(reg.status_code, 201, reg.text)
        self.assertTrue(reg.json().get("success"))
        self.assertTrue(reg.json()["data"].get("token"))

        dup = self.session.post(
            f"{base_url}/api/auth/register",
            json={"name": "Duplicate Tester", "email": email.upper(), "password": password},
            timeout=10,
        )
        self.assertEqual(dup.status_code, 409, dup.text)
        self.assertEqual(dup.json().get("errorCode"), "EMAIL_EXISTS")
        self.assertEqual(dup.json().get("message"), "Email already exists")

        # Concurrent duplicate registration race: at most one 201, conflict returns 409 EMAIL_EXISTS
        race_email = f"race_{int(time.time() * 1000)}_{base_url.rsplit(':', 1)[-1]}@foodsafe.local"
        def submit_race():
            s = requests.Session()
            s.trust_env = False
            try:
                r = s.post(
                    f"{base_url}/api/auth/register",
                    json={"name": "Race User", "email": race_email, "password": password},
                    timeout=10,
                )
                return r.status_code, r.json().get("errorCode")
            finally:
                s.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            race_results = list(pool.map(lambda _: submit_race(), range(2)))
        statuses = sorted(r[0] for r in race_results)
        self.assertEqual(statuses, [201, 409], f"Unexpected concurrent race results: {race_results}")

        bad_login = self.session.post(
            f"{base_url}/api/auth/login",
            json={"email": email, "password": "WrongPassword!"},
            timeout=10,
        )
        self.assertNotEqual(bad_login.status_code, 404, f"Login hit fallback 404: {bad_login.text}")
        self.assertNotIn("not available in this deployment", bad_login.text)
        self.assertEqual(bad_login.status_code, 401, bad_login.text)
        self.assertEqual(bad_login.json().get("message"), "Invalid credentials")

        good_login = self.session.post(
            f"{base_url}/api/auth/login",
            json={"email": f"  {email.upper()}  ", "password": password},
            timeout=10,
        )
        self.assertEqual(good_login.status_code, 200, good_login.text)
        token = good_login.json()["data"]["token"]
        self.assertTrue(token)

        profile = self.session.get(
            f"{base_url}/api/auth/profile",
            headers={"Authorization": f"Bearer {token}"},
            timeout=10,
        )
        self.assertEqual(profile.status_code, 200, profile.text)
        self.assertEqual(profile.json()["data"]["email"], email)

        no_auth = self.session.get(f"{base_url}/api/auth/profile", timeout=10)
        self.assertEqual(no_auth.status_code, 401)

        forgot = self.session.post(
            f"{base_url}/api/auth/forgot-password",
            json={"email": email},
            timeout=10,
        )
        self.assertEqual(forgot.status_code, 200, forgot.text)
        self.assertNotIn("token\"", forgot.text.lower())

        bad_reset = self.session.post(
            f"{base_url}/api/auth/reset-password",
            json={"token": "invalid-recovery-token", "password": "NewPassword456!"},
            timeout=10,
        )
        self.assertEqual(bad_reset.status_code, 400, bad_reset.text)

        new_pw = "RotatedPassword456!"
        chg = self.session.post(
            f"{base_url}/api/auth/change-password",
            headers={"Authorization": f"Bearer {token}"},
            json={"currentPassword": password, "newPassword": new_pw},
            timeout=10,
        )
        self.assertEqual(chg.status_code, 200, chg.text)
        self.assertTrue(chg.json()["data"].get("token"))

        old_login = self.session.post(
            f"{base_url}/api/auth/login",
            json={"email": email, "password": password},
            timeout=10,
        )
        self.assertEqual(old_login.status_code, 401)

        rotated_login = self.session.post(
            f"{base_url}/api/auth/login",
            json={"email": email, "password": new_pw},
            timeout=10,
        )
        self.assertEqual(rotated_login.status_code, 200, rotated_login.text)

        if check_biryani and HELDOUT_BIRYANI.is_file():
            with open(HELDOUT_BIRYANI, "rb") as fh:
                pred = self.session.post(
                    f"{base_url}/api/biryani/predict",
                    files={"image": (HELDOUT_BIRYANI.name, fh, "image/jpeg")},
                    timeout=15,
                )
            self.assertEqual(pred.status_code, 200, pred.text)
            self.assertEqual(pred.json().get("prediction"), "Biryani")

            # Verify Express /api/scans/analyze -> Python POST /analyze + MongoDB Scan storage (no HTTP 405!)
            auth_hdr = {"Authorization": f"Bearer {rotated_login.json()['data']['token']}"}
            with open(HELDOUT_BIRYANI, "rb") as fh:
                scan_b = self.session.post(
                    f"{base_url}/api/scans/analyze",
                    headers=auth_hdr,
                    files={"image": (HELDOUT_BIRYANI.name, fh, "image/jpeg")},
                    timeout=20,
                )
            self.assertEqual(scan_b.status_code, 201, scan_b.text)
            scan_b_data = scan_b.json()["data"]
            self.assertEqual(scan_b_data.get("detectedFood"), "Biryani")
            self.assertEqual(scan_b_data.get("modelInfo", {}).get("checkpoint"), "biryani_classifier.tflite")
            self.assertTrue(str(scan_b_data.get("image", "")).startswith("data:image/jpeg;base64,"))

            if HELDOUT_OTHER.is_file():
                with open(HELDOUT_OTHER, "rb") as fh:
                    scan_o = self.session.post(
                        f"{base_url}/api/scans/analyze",
                        headers=auth_hdr,
                        files={"image": (HELDOUT_OTHER.name, fh, "image/png")},
                        timeout=20,
                    )
                self.assertEqual(scan_o.status_code, 201, scan_o.text)
                self.assertEqual(scan_o.json()["data"].get("detectedFood"), "Other Food")

            selfie_p = REPO_ROOT / "food_detector" / "heldout_10" / "01_human_selfie.jpg"
            if selfie_p.is_file():
                with open(selfie_p, "rb") as fh:
                    scan_nf = self.session.post(
                        f"{base_url}/api/scans/analyze",
                        headers=auth_hdr,
                        files={"image": (selfie_p.name, fh, "image/jpeg")},
                        timeout=20,
                    )
                self.assertEqual(scan_nf.status_code, 201, scan_nf.text)
                nf_data = scan_nf.json()["data"]
                self.assertIs(nf_data.get("isFood"), False, nf_data)
                self.assertEqual(nf_data.get("status"), "NOT_FOOD")
                self.assertEqual(nf_data.get("message"), "No food detected. Please upload a clear food image.")
                self.assertIsNone(nf_data.get("detectedFood"))
                assess_rej = self.session.post(
                    f"{base_url}/api/scans/{nf_data['_id']}/customer-assessment",
                    headers=auth_hdr,
                    json={"quality": "Good", "taste": "Good", "comment": "should fail"},
                    timeout=10,
                )
                self.assertEqual(assess_rej.status_code, 400, assess_rej.text)

            blurry_p = REPO_ROOT / "food_detector" / "heldout_10" / "09_blurry_image.jpg"
            if blurry_p.is_file():
                with open(blurry_p, "rb") as fh:
                    scan_bl = self.session.post(
                        f"{base_url}/api/scans/analyze",
                        headers=auth_hdr,
                        files={"image": (blurry_p.name, fh, "image/jpeg")},
                        timeout=20,
                    )
                self.assertEqual(scan_bl.status_code, 201, scan_bl.text)
                bl_data = scan_bl.json()["data"]
                self.assertIs(bl_data.get("isFood"), False, bl_data)
                self.assertIn(bl_data.get("status"), ("UNCERTAIN", "LOW_IMAGE_QUALITY"))
                self.assertEqual(bl_data.get("message"), "Unable to identify food clearly. Please retake the photo.")

            bad_scan = self.session.post(
                f"{base_url}/api/scans/analyze",
                headers=auth_hdr,
                files={"image": ("bad.txt", b"not-an-image", "text/plain")},
                timeout=10,
            )
            self.assertEqual(bad_scan.status_code, 400, bad_scan.text)

            hist = self.session.get(f"{base_url}/api/scans", headers=auth_hdr, timeout=10)
            self.assertEqual(hist.status_code, 200, hist.text)
            self.assertGreaterEqual(len(hist.json().get("data", [])), 1)
            one = self.session.get(
                f"{base_url}/api/scans/{scan_b_data['_id']}",
                headers=auth_hdr,
                timeout=10,
            )
            self.assertEqual(one.status_code, 200, one.text)
            self.assertEqual(one.json()["data"].get("detectedFood"), "Biryani")

            if ai_base_url:
                with open(HELDOUT_BIRYANI, "rb") as fh:
                    direct_ai = self.session.post(
                        f"{ai_base_url}/analyze",
                        files={"image": (HELDOUT_BIRYANI.name, fh, "image/jpeg")},
                        timeout=15,
                    )
                self.assertNotEqual(direct_ai.status_code, 405, direct_ai.text)
                self.assertEqual(direct_ai.status_code, 200, direct_ai.text)
                self.assertEqual(direct_ai.json()["data"].get("foodName"), "Biryani")

                direct_bad = self.session.post(
                    f"{ai_base_url}/analyze",
                    files={"image": ("bad.txt", b"not-an-image", "text/plain")},
                    timeout=10,
                )
                self.assertEqual(direct_bad.status_code, 400, direct_bad.text)

    def test_missing_jwt_secret_fails_before_saving_partial_user(self):
        env = os.environ.copy()
        env["PORT"] = "8098"
        env["AI_SERVICE_PORT"] = "8099"
        env["NODE_ENV"] = "production"
        env["MONGO_URI"] = "mongodb://127.0.0.1:27017/foodsafe-ai"
        env["JWT_SECRET"] = ""
        env["NODE_OPTIONS"] = f"--require {self.preload_file.as_posix()}"

        proc = subprocess.Popen(
            [sys.executable, "-u", str(REPO_ROOT / "start_server.py")],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            health = wait_until_ready(
                self.session,
                "http://127.0.0.1:8098/api/health",
                lambda d: d.get("database") == "connected" and d.get("model_loaded") is True,
            )
            self.assertFalse(health.get("auth_configured"))

            reg = self.session.post(
                "http://127.0.0.1:8098/api/auth/register",
                json={"name": "No Secret", "email": "partial@example.com", "password": "Password123!"},
                timeout=10,
            )
            self.assertEqual(reg.status_code, 503, reg.text)
            self.assertEqual(reg.json().get("status"), "AUTH_CONFIG_UNAVAILABLE")

            # Must remain 503 AUTH_CONFIG_UNAVAILABLE on repeat (must NOT save partial user as duplicate)
            reg2 = self.session.post(
                "http://127.0.0.1:8098/api/auth/register",
                json={"name": "No Secret", "email": "partial@example.com", "password": "Password123!"},
                timeout=10,
            )
            self.assertEqual(reg2.status_code, 503, reg2.text)
            self.assertNotIn("Email already exists", reg2.text)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def test_start_server_entry_point_auth_and_session(self):
        env = os.environ.copy()
        env["PORT"] = "8092"
        env["AI_SERVICE_PORT"] = "8093"
        env["NODE_ENV"] = "production"
        env["MONGO_URI"] = "mongodb://127.0.0.1:27017/regtest"
        env["JWT_SECRET"] = "regression_test_jwt_secret"
        env["NODE_OPTIONS"] = f"--require {self.preload_file.as_posix()}"

        proc = subprocess.Popen(
            [sys.executable, "-u", str(REPO_ROOT / "start_server.py")],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait_until_ready(
                self.session,
                "http://127.0.0.1:8092/api/health",
                lambda d: d.get("database") == "connected" and d.get("model_loaded") is True,
            )
            self._run_auth_flow("http://127.0.0.1:8092", ai_base_url="http://127.0.0.1:8093")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def test_start_server_db_disconnected_never_returns_404(self):
        env = os.environ.copy()
        env["PORT"] = "8094"
        env["AI_SERVICE_PORT"] = "8095"
        env["NODE_ENV"] = "production"
        env["MONGO_URI"] = ""
        env["JWT_SECRET"] = "regression_test_jwt_secret"

        proc = subprocess.Popen(
            [sys.executable, "-u", str(REPO_ROOT / "start_server.py")],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait_until_ready(
                self.session,
                "http://127.0.0.1:8094/api/health",
                lambda d: d.get("server") == "running" and d.get("model_loaded") is True,
            )
            resp = self.session.post(
                "http://127.0.0.1:8094/api/auth/login",
                json={"email": "x@example.com", "password": "secret"},
                timeout=5,
            )
            self.assertNotEqual(resp.status_code, 404)
            self.assertEqual(resp.status_code, 503)
            self.assertEqual(resp.json().get("status"), "DATABASE_UNAVAILABLE")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()

    def test_web_app_direct_gunicorn_fallback_bridge(self):
        env = os.environ.copy()
        env["HOST"] = "127.0.0.1"
        env["PORT"] = "8096"
        env["EXPRESS_INTERNAL_PORT"] = "5097"
        env["NODE_ENV"] = "production"
        env["MONGO_URI"] = "mongodb://127.0.0.1:27017/regtest"
        env["JWT_SECRET"] = "regression_test_jwt_secret"
        env["NODE_OPTIONS"] = f"--require {self.preload_file.as_posix()}"
        env.pop("FOODSAFE_MANAGED_BY_LAUNCHER", None)

        proc = subprocess.Popen(
            [sys.executable, "-u", str(REPO_ROOT / "ai-service" / "web_app.py")],
            cwd=str(REPO_ROOT / "ai-service"),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            wait_until_ready(
                self.session,
                "http://127.0.0.1:8096/api/health",
                lambda d: d.get("model_loaded") is True,
            )
            # Wait briefly for background Express bridge startup
            deadline = time.time() + 15.0
            while time.time() < deadline:
                db_r = self.session.get("http://127.0.0.1:8096/api/health/db", timeout=3)
                if db_r.status_code == 200:
                    break
                time.sleep(0.25)
            self._run_auth_flow("http://127.0.0.1:8096")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    unittest.main(verbosity=2)
