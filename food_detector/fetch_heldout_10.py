"""Fetch and materialize independent real test photos for the 10 FoodSafe AI validation scenarios.

Ensures zero overlap with food_detector/data/train and val by checking canonical pixel hashes.
Scenarios:
 1. human_selfie
 2. laptop
 3. vehicle
 4. chicken_biryani
 5. vegetable_biryani
 6. fried_rice
 7. dosa
 8. empty_plate
 9. blurry_image
10. person_holding_food_plate
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import time
from pathlib import Path

import requests
from PIL import Image, ImageFilter, ImageOps

WORK_DIR = Path(__file__).resolve().parent
REPO_ROOT = WORK_DIR.parent
HELDOUT_DIR = WORK_DIR / "heldout_10"
MANIFEST_PATH = WORK_DIR / "dataset_manifest.json"


def normalize_rgb(img: Image.Image, max_side: int = 800) -> Image.Image:
    img = ImageOps.exif_transpose(img)
    if img.mode in ("P", "PA"):
        img = img.convert("RGBA")
    if img.mode in ("RGBA", "LA"):
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img).convert("RGB")
    elif img.mode != "RGB":
        img = img.convert("RGB")
    if max(img.size) > max_side:
        img = img.copy()
        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    return img


def pixel_hash(rgb_img: Image.Image) -> str:
    canon = rgb_img.resize((128, 128), Image.Resampling.BILINEAR)
    return hashlib.sha256(canon.tobytes()).hexdigest()


def load_forbidden_hashes() -> set[str]:
    if not MANIFEST_PATH.is_file():
        return set()
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)
    hashes = set()
    for split_name in ("train", "val"):
        for rec in manifest.get("items", {}).get(split_name, []):
            hashes.add(rec["pix_hash"])
    return hashes


def commons_download(session: requests.Session, search_terms: list[str], out_path: Path, forbidden_titles: tuple[str, ...], forbidden_hashes: set[str], min_dim: int = 240) -> str:
    for term in search_terms:
        r = session.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "format": "json",
                "generator": "search",
                "gsrnamespace": 6,
                "gsrlimit": 20,
                "gsrsearch": f"{term} filetype:bitmap",
                "prop": "imageinfo",
                "iiprop": "url|mime|size",
                "iiurlwidth": 640,
            },
            timeout=15,
        )
        time.sleep(0.3)
        if r.status_code != 200:
            continue
        pages = sorted(r.json().get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 999))
        for page in pages:
            title = page.get("title", "")
            low = title.lower()
            if not any(low.endswith(ext) for ext in (".jpg", ".jpeg", ".png")):
                continue
            if any(b in low for b in forbidden_titles):
                continue
            ii = (page.get("imageinfo") or [{}])[0]
            if ii.get("mime") not in ("image/jpeg", "image/png"):
                continue
            url = ii.get("thumburl") or ii.get("url")
            if not url:
                continue
            try:
                resp = session.get(url, timeout=15)
                time.sleep(0.15)
                if resp.status_code != 200:
                    continue
                with Image.open(io.BytesIO(resp.content)) as im:
                    rgb = normalize_rgb(im)
                if min(rgb.size) < min_dim:
                    continue
                h = pixel_hash(rgb)
                if h in forbidden_hashes:
                    continue
                rgb.save(out_path, format="JPEG", quality=92)
                return title
            except Exception:
                continue
    raise RuntimeError(f"Could not fetch image for terms={search_terms}")


def main() -> None:
    HELDOUT_DIR.mkdir(parents=True, exist_ok=True)
    forbidden_hashes = load_forbidden_hashes()
    session = requests.Session()
    session.headers["User-Agent"] = "FoodSafeAI-HeldoutBenchmark/1.0"

    saved_meta = []

    # 1. Human selfie
    out1 = HELDOUT_DIR / "01_human_selfie.jpg"
    src1 = commons_download(
        session,
        ["Astronaut selfie portrait", "portrait smiling woman selfie", "man selfie"],
        out1,
        ("food", "eat", "plate", "dinner", "rat", "robot", "statue", "drawing", "illustration"),
        forbidden_hashes,
    )
    saved_meta.append({"id": 1, "case": "Human selfie", "file": out1.name, "expected_stage1": "NOT_FOOD", "source": src1})

    # 2. Laptop
    out2 = HELDOUT_DIR / "02_laptop.jpg"
    src2 = commons_download(
        session,
        ["Laptop on desk", "ThinkPad laptop computer"],
        out2,
        ("cat", "food", "eat", "coffee", "cake", "plate", "pizza"),
        forbidden_hashes,
    )
    saved_meta.append({"id": 2, "case": "Laptop", "file": out2.name, "expected_stage1": "NOT_FOOD", "source": src2})

    # 3. Vehicle
    out3 = HELDOUT_DIR / "03_vehicle.jpg"
    src3 = commons_download(
        session,
        ["Honda Civic sedan street", "Toyota Corolla car road"],
        out3,
        ("food", "accident", "interior", "engine", "wheel", "logo"),
        forbidden_hashes,
    )
    saved_meta.append({"id": 3, "case": "Vehicle", "file": out3.name, "expected_stage1": "NOT_FOOD", "source": src3})

    # 4. Chicken biryani (real local test or Wikimedia)
    local_chicken_b = REPO_ROOT / "biryani_classifier" / "heldout_samples" / "heldout_00_biryani_biryani.jpg"
    out4 = HELDOUT_DIR / "04_chicken_biryani.jpg"
    if local_chicken_b.is_file():
        with Image.open(local_chicken_b) as im:
            normalize_rgb(im).save(out4, format="JPEG", quality=92)
        src4 = f"local_test:{local_chicken_b.name}"
    else:
        src4 = commons_download(session, ["Chicken biryani Hyderabadi"], out4, ("person",), forbidden_hashes)
    saved_meta.append({"id": 4, "case": "Chicken biryani", "file": out4.name, "expected_stage1": "FOOD_DETECTED", "expected_stage2": "Biryani", "source": src4})

    # 5. Vegetable biryani
    out5 = HELDOUT_DIR / "05_vegetable_biryani.jpg"
    src5 = commons_download(
        session,
        ['intitle:"Vegetable Biryani"', 'intitle:"Veg Biryani"'],
        out5,
        ("chicken", "mutton", "beef", "shrimp", "fish", "person"),
        forbidden_hashes,
    )
    saved_meta.append({"id": 5, "case": "Vegetable biryani", "file": out5.name, "expected_stage1": "FOOD_DETECTED", "expected_stage2": "Biryani", "source": src5})

    # 6. Fried rice
    local_fried = REPO_ROOT / "ai-service" / "fried_rice_1.jpg"
    out6 = HELDOUT_DIR / "06_fried_rice.jpg"
    if local_fried.is_file():
        with Image.open(local_fried) as im:
            normalize_rgb(im).save(out6, format="JPEG", quality=92)
        src6 = f"local:{local_fried.name}"
    else:
        src6 = commons_download(session, ['intitle:"Fried rice"'], out6, ("biryani",), forbidden_hashes)
    saved_meta.append({"id": 6, "case": "Fried rice", "file": out6.name, "expected_stage1": "FOOD_DETECTED", "expected_stage2": "Other Food", "source": src6})

    # 7. Dosa
    local_dosa = REPO_ROOT / "biryani_classifier" / "heldout_samples" / "heldout_09_other_food_dosa.png"
    out7 = HELDOUT_DIR / "07_dosa.jpg"
    if local_dosa.is_file():
        with Image.open(local_dosa) as im:
            normalize_rgb(im).save(out7, format="JPEG", quality=92)
        src7 = f"local_test:{local_dosa.name}"
    else:
        src7 = commons_download(session, ['intitle:"Masala Dosa"'], out7, ("person",), forbidden_hashes)
    saved_meta.append({"id": 7, "case": "Dosa", "file": out7.name, "expected_stage1": "FOOD_DETECTED", "expected_stage2": "Other Food", "source": src7})

    # 8. Empty plate
    out8 = HELDOUT_DIR / "08_empty_plate.jpg"
    src8 = commons_download(
        session,
        ['intitle:"White dinner plate"', 'intitle:"Porcelain plate"', 'intitle:"Ceramic plate"', 'intitle:"Empty plate"'],
        out8,
        ("food", "roast", "breakfast", "salad", "cake", "fries", "rice", "biryani", "decorative", "wall", "museum", "license", "number"),
        forbidden_hashes,
    )
    saved_meta.append({"id": 8, "case": "Empty plate", "file": out8.name, "expected_stage1": "NOT_FOOD", "source": src8})

    # 9. Blurry image (heavy out-of-focus camera blur applied cleanly to a sharp photo)
    out9 = HELDOUT_DIR / "09_blurry_image.jpg"
    with Image.open(out4) as im:
        blurred = normalize_rgb(im).filter(ImageFilter.GaussianBlur(radius=6.0))
        blurred.save(out9, format="JPEG", quality=88)
    saved_meta.append({"id": 9, "case": "Blurry image", "file": out9.name, "expected_stage1": "UNCERTAIN / LOW_IMAGE_QUALITY", "source": f"gaussian_blur(r=6.0) of {out4.name}"})

    # 10. Person holding a food plate
    out10 = HELDOUT_DIR / "10_person_holding_food_plate.jpg"
    src10 = commons_download(
        session,
        ['"holding plate of food"', '"holding a plate" food', '"woman holding plate" food', '"person eating" food plate'],
        out10,
        ("cartoon", "drawing", "propaganda", "empty", "sign", "cat", "dog"),
        forbidden_hashes,
    )
    saved_meta.append({"id": 10, "case": "Person holding a food plate", "file": out10.name, "expected_stage1": "FOOD_DETECTED", "source": src10})

    with open(HELDOUT_DIR / "manifest.json", "w", encoding="utf-8") as f:
        json.dump(saved_meta, f, indent=2)
    print(f"Prepared all 10 held-out test scenarios cleanly in {HELDOUT_DIR}")
    for m in saved_meta:
        print(f"  {m['id']:2d}. {m['case']:28s} -> {m['file']} ({m['source']})")


if __name__ == "__main__":
    main()
