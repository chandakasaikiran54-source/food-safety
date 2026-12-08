import sys
import json
from pathlib import Path
import cv2
import numpy as np

# Setup paths
AI_SERVICE_DIR = Path(__file__).resolve().parent
REPO_ROOT = AI_SERVICE_DIR.parent
sys.path.insert(0, str(AI_SERVICE_DIR))
sys.path.insert(0, str(REPO_ROOT / "biryani"))

from food_validator import get_food_validator
from inference.biryani_inference import get_biryani_inference_engine
from app import app

client = app.test_client()

test_cases = [
    {
        "test_id": 1,
        "name": "Biryani Image 1 (Previously Rejected bir2)",
        "path": REPO_ROOT / "backend" / "uploads" / "1792159050421-bir2.jpeg",
        "expected": "FOOD_DETECTED / Chicken Biryani"
    },
    {
        "test_id": 2,
        "name": "Biryani Image 2 (bir3 from screenshot 2)",
        "path": REPO_ROOT / "backend" / "uploads" / "1792159074155-bir3.jpg",
        "expected": "FOOD_DETECTED / Chicken Biryani"
    },
    {
        "test_id": 3,
        "name": "Non-Food Image (Car)",
        "path": AI_SERVICE_DIR / "test_images" / "car.jpg",
        "expected": "NOT_FOOD rejection"
    },
    {
        "test_id": 4,
        "name": "Different Food Image (Plain Rice)",
        "path": AI_SERVICE_DIR / "plain_rice_1.jpg",
        "expected": "FOOD_DETECTED / Non-Biryani Food"
    },
    {
        "test_id": 5,
        "name": "Blurry Image (Pulao 1)",
        "path": AI_SERVICE_DIR / "pulao_1.jpg",
        "expected": "LOW_IMAGE_QUALITY rejection"
    }
]

print("=" * 80)
print("FOODSAFE AI — COMPREHENSIVE PIPELINE VERIFICATION SUITE")
print("=" * 80)

results = []

validator = get_food_validator()
biryani_engine = get_biryani_inference_engine()

for tc in test_cases:
    p = tc["path"]
    t_id = tc["test_id"]
    name = tc["name"]
    print(f"\n--- [TEST {t_id}] {name} ---")
    print(f"File Path: {p}")
    if not p.exists():
        print(f"Status: NOT RUN (File not found at {p})")
        results.append({
            "test_id": t_id,
            "name": name,
            "status": "NOT RUN",
            "reason": f"File not found: {p}"
        })
        continue

    cv_img = cv2.imread(str(p))
    if cv_img is None:
        print("Status: FAILED TO READ IMAGE")
        continue

    # Step 1: Raw Food Validator
    val_res = validator.validate(cv_img)
    val_model = "MobileNetV3-Small (ImageNet-1k) + YOLOv8n"
    val_decision = val_res.get("status")
    is_food = val_res.get("isFoodImage")

    print(f"1. Food Validator Model: {val_model}")
    print(f"   Raw Output: {val_res}")
    print(f"   Food Validation Decision: {val_decision} (isFood={is_food})")

    # Step 2: Biryani Classifier Inference
    b_res = biryani_engine.predict(cv_img, skip_food_validation=True)
    b_model = f"{b_res.get('model_info', {}).get('architecture', 'MobileNetV3-Small')} (PyTorch, checkpoint: {b_res.get('model_info', {}).get('checkpoint')})"
    p_food = b_res.get("food")
    b_conf = b_res.get("confidence")

    print(f"2. Biryani Classifier Model: {b_model}")
    print(f"   Raw Output: food='{p_food}', is_biryani={b_res.get('is_biryani')}, conf={b_conf}")
    print(f"   Model Info Provided: {b_res.get('model_info') is not None}")

    # Step 3: Full End-to-End API /analyze Call
    with open(str(p), "rb") as f:
        response = client.post("/analyze", data={"image": (f, p.name)}, content_type="multipart/form-data")
    
    api_status = response.status_code
    api_data = json.loads(response.data)
    frontend_status = api_data.get("status")
    frontend_is_food = api_data.get("isFood")
    data_block = api_data.get("data", {})
    detected_dish = data_block.get("foodName")
    category_conf = data_block.get("foodConfidence")
    model_info_returned = data_block.get("model_info")

    print(f"3. Full API (/analyze) Response Code: {api_status}")
    print(f"   Frontend isFood: {frontend_is_food}, status: {frontend_status}")
    print(f"   Detected Dish: {detected_dish}, Category Confidence: {category_conf}")
    print(f"   Model Info Display Name: {model_info_returned.get('display_name') if model_info_returned else None}")
    print(f"   Model Info Architecture: {model_info_returned.get('architecture') if model_info_returned else None}")

    # Verification of correctness
    correct = False
    if t_id == 1:
        correct = (frontend_is_food is True and detected_dish == "Chicken Biryani" and category_conf >= 0.85)
    elif t_id == 2:
        correct = (frontend_is_food is True and detected_dish == "Chicken Biryani" and category_conf >= 0.95)
    elif t_id == 3:
        correct = (frontend_is_food is False and frontend_status == "NOT_FOOD")
    elif t_id == 4:
        correct = (frontend_is_food is True and detected_dish != "Chicken Biryani")
    elif t_id == 5:
        correct = (api_status == 400 and (val_decision == "LOW_IMAGE_QUALITY" or "blurry" in api_data.get("message", "").lower()))

    print(f"4. Result Correct: {'YES' if correct else 'NO'}")

    results.append({
        "test_id": t_id,
        "name": name,
        "val_model": val_model,
        "val_decision": val_decision,
        "biryani_model": b_model,
        "predicted_class": detected_dish,
        "confidence": category_conf,
        "frontend_result": f"isFood={frontend_is_food}, status={frontend_status}, dish={detected_dish}",
        "correct": correct
    })

print("\n" + "=" * 80)
print("FINAL TEST SUMMARY")
print("=" * 80)
for r in results:
    print(f"Test {r['test_id']} [{r['name']}]: {'PASSED' if r.get('correct') else 'FAILED'}")
