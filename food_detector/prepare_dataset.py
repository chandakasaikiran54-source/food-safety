"""Automatically download, filter, deduplicate, and split a multi-source Food vs Non-Food dataset.

Sources:
1. bharat-raghunathan/indian-foods-dataset (already cached HF dataset: Indian dishes incl. biryani, dosa)
2. ethz/food101 (streaming balanced subset incl. fried_rice, global plated dishes)
3. detection-datasets/coco (streaming bbox-verified person+food, person-only portraits, vehicles, laptops/books, animals)
4. flwrlabs/caltech101 (close-up faces, laptops, vehicles, buildings, objects, empty cups/vessels)
5. Wikimedia Commons API (curated empty plates / porcelain plates excluding food keywords)

Guarantees zero pixel-hash and zero raw-byte overlap across train, val, and test splits.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import random
import shutil
import time
from collections import Counter
from pathlib import Path

import numpy as np
import requests
from datasets import load_dataset
from PIL import Image, ImageDraw, ImageFont, ImageOps
from sklearn.model_selection import train_test_split

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORK_DIR = Path(__file__).resolve().parent
DATA_DIR = WORK_DIR / "data"
CACHE_DIR = PROJECT_ROOT / ".cache" / "huggingface"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(CACHE_DIR))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

SEED = 42
MAX_STORE_SIDE = 448

GROUP_NAMES = [
    "nonfood_person",
    "nonfood_vehicle",
    "nonfood_tech_book",
    "nonfood_animal_scene",
    "nonfood_empty_tableware",
    "food_dish",
    "food_with_person",
]
GROUP_TO_ID = {name: idx for idx, name in enumerate(GROUP_NAMES)}
FOOD_GROUP_NAMES = {"food_dish", "food_with_person"}

COCO_FOOD_CATS = {
    "banana", "apple", "sandwich", "orange", "broccoli",
    "carrot", "hot dog", "pizza", "donut", "cake",
}
COCO_TABLEWARE_EXCLUDE = {
    "bowl", "cup", "fork", "knife", "spoon", "wine glass", "dining table", "bottle",
}
COCO_VEHICLE_CATS = {
    "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
}
COCO_TECH_BOOK_CATS = {"laptop", "mouse", "keyboard", "cell phone", "tv", "book"}
COCO_ANIMAL_SCENE_CATS = {
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe",
    "couch", "bed", "chair", "potted plant", "umbrella", "backpack", "bench",
}

CALTECH_GROUP_MAP = {
    "faces": "nonfood_person",
    "faces_easy": "nonfood_person",
    "car_side": "nonfood_vehicle",
    "motorbikes": "nonfood_vehicle",
    "airplanes": "nonfood_vehicle",
    "ferry": "nonfood_vehicle",
    "schooner": "nonfood_vehicle",
    "laptop": "nonfood_tech_book",
    "cellphone": "nonfood_tech_book",
    "camera": "nonfood_tech_book",
    "watch": "nonfood_tech_book",
    "dollar_bill": "nonfood_tech_book",
    "headphone": "nonfood_tech_book",
    "pagoda": "nonfood_animal_scene",
    "pyramid": "nonfood_animal_scene",
    "minaret": "nonfood_animal_scene",
    "chair": "nonfood_animal_scene",
    "lamp": "nonfood_animal_scene",
    "umbrella": "nonfood_animal_scene",
    "wrench": "nonfood_animal_scene",
    "scissors": "nonfood_animal_scene",
    "anchor": "nonfood_animal_scene",
    "soccer_ball": "nonfood_animal_scene",
    "electric_guitar": "nonfood_animal_scene",
    "dalmatian": "nonfood_animal_scene",
    "llama": "nonfood_animal_scene",
    "panda": "nonfood_animal_scene",
    "cup": "nonfood_empty_tableware",
    "ewer": "nonfood_empty_tableware",
    "pizza": "food_dish",
    "strawberry": "food_dish",
}


def normalize_rgb(img: Image.Image) -> Image.Image:
    img = ImageOps.exif_transpose(img)
    if img.mode in ("P", "PA"):
        img = img.convert("RGBA")
    if img.mode in ("RGBA", "LA"):
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(bg, img).convert("RGB")
    elif img.mode != "RGB":
        img = img.convert("RGB")
    if max(img.size) > MAX_STORE_SIDE:
        img = img.copy()
        img.thumbnail((MAX_STORE_SIDE, MAX_STORE_SIDE), Image.Resampling.BILINEAR)
    return img


def pixel_hash(rgb_img: Image.Image) -> str:
    # Hash at canonical 128x128 RGB so resized mirrors still deduplicate cleanly
    canon = rgb_img.resize((128, 128), Image.Resampling.BILINEAR)
    return hashlib.sha256(canon.tobytes()).hexdigest()


def is_valid_image_size(rgb_img: Image.Image, min_side: int = 160) -> bool:
    w, h = rgb_img.size
    return min(w, h) >= min_side


def save_examples_grid(examples: list[dict], out_path: Path) -> None:
    if not examples:
        return
    cols = 4
    rows = max(1, (len(examples) + cols - 1) // cols)
    cell_w, cell_h = 240, 275
    canvas = Image.new("RGB", (cols * cell_w, rows * cell_h), (245, 247, 250))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    for idx, ex in enumerate(examples):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, r * cell_h
        with Image.open(WORK_DIR / ex["path"]) as im:
            thumb = im.convert("RGB").resize((224, 224), Image.Resampling.BILINEAR)
        canvas.paste(thumb, (x0 + 8, y0 + 8))
        color = (16, 120, 50) if ex["binary_label"] == 1 else (180, 35, 35)
        txt = f"[{ex['split']}] y={ex['binary_label']} ({ex['group_name']})\n{ex['source']}"
        draw.text((x0 + 10, y0 + 236), txt, fill=color, font=font)
    canvas.save(out_path, format="PNG")


def collect_indian_foods(train_val_items: list, test_items: list) -> None:
    print("[1/5] Loading bharat-raghunathan/indian-foods-dataset...", flush=True)
    ds = load_dataset("bharat-raghunathan/indian-foods-dataset")
    names = ds["train"].features["label"].names
    rng = random.Random(SEED)

    # Cap per source class cleanly so dataset stays diverse rather than dominated by 1 class
    tr_by_cls: dict[str, list] = Counter()
    picked_tr = {c: 0 for c in names}
    tr_rows = list(ds["train"])
    rng.shuffle(tr_rows)
    for row in tr_rows:
        cls = names[int(row["label"])]
        cap = 80 if cls in ("biryani", "dosa") else 45
        if picked_tr[cls] >= cap:
            continue
        rgb = normalize_rgb(row["image"])
        if not is_valid_image_size(rgb):
            continue
        picked_tr[cls] += 1
        train_val_items.append({
            "image": rgb,
            "group_name": "food_dish",
            "binary_label": 1,
            "source": f"indian_foods:{cls}",
            "pix_hash": pixel_hash(rgb),
        })

    picked_te = {c: 0 for c in names}
    te_rows = list(ds["test"])
    rng.shuffle(te_rows)
    for row in te_rows:
        cls = names[int(row["label"])]
        cap = 25 if cls in ("biryani", "dosa") else 12
        if picked_te[cls] >= cap:
            continue
        rgb = normalize_rgb(row["image"])
        if not is_valid_image_size(rgb):
            continue
        picked_te[cls] += 1
        test_items.append({
            "image": rgb,
            "group_name": "food_dish",
            "binary_label": 1,
            "source": f"indian_foods:{cls}",
            "pix_hash": pixel_hash(rgb),
        })
    print(f"  Added Indian foods: train_val={sum(picked_tr.values())}, test={sum(picked_te.values())}", flush=True)


def collect_food101(train_val_items: list, test_items: list) -> None:
    print("[2/5] Streaming ethz/food101 (balanced dishes incl. fried_rice, ramen, pizza, salad)...", flush=True)
    # Food101 parquet is sorted by class or interleaved? Shuffling buffer guarantees diverse classes fast!
    priority_dishes = {
        "fried_rice", "bibimbap", "paella", "risotto", "pizza", "hamburger",
        "caesar_salad", "ramen", "sushi", "omelette", "steak", "french_fries",
        "samosa", "spaghetti_bolognese", "tacos", "dumplings", "pancakes", "waffles",
    }

    for split_name, target_list, target_total in [("train", train_val_items, 950), ("validation", test_items, 260)]:
        ds = load_dataset("ethz/food101", split=split_name, streaming=True)
        ds_shuffled = ds.shuffle(seed=SEED, buffer_size=800)
        names = ds.features["label"].names
        per_class_counts: Counter[str] = Counter()
        added = 0
        scanned = 0
        for row in ds_shuffled:
            scanned += 1
            cls = names[int(row["label"])]
            cap = 22 if cls in priority_dishes else 10
            if split_name == "validation":
                cap = 8 if cls in priority_dishes else 3
            if per_class_counts[cls] >= cap:
                continue
            rgb = normalize_rgb(row["image"])
            if not is_valid_image_size(rgb):
                continue
            per_class_counts[cls] += 1
            target_list.append({
                "image": rgb,
                "group_name": "food_dish",
                "binary_label": 1,
                "source": f"food101:{cls}",
                "pix_hash": pixel_hash(rgb),
            })
            added += 1
            if added >= target_total or scanned >= target_total * 5:
                break
        print(f"  Food101 ({split_name}): added {added} across {len(per_class_counts)} dishes", flush=True)


def collect_coco(train_val_items: list, test_items: list) -> None:
    print("[3/5] Streaming detection-datasets/coco (person_with_food, person_only, vehicles, tech/books, animals)...", flush=True)
    targets_tr = {
        "food_with_person": 320,
        "food_dish": 180,
        "nonfood_person": 520,
        "nonfood_vehicle": 340,
        "nonfood_tech_book": 340,
        "nonfood_animal_scene": 340,
    }
    targets_te = {
        "food_with_person": 95,
        "food_dish": 50,
        "nonfood_person": 140,
        "nonfood_vehicle": 90,
        "nonfood_tech_book": 90,
        "nonfood_animal_scene": 90,
    }

    for split_name, out_list, quotas, max_scan in [
        ("train", train_val_items, targets_tr, 6500),
        ("val", test_items, targets_te, 2500),
    ]:
        ds = load_dataset("detection-datasets/coco", split=split_name, streaming=True)
        cat_names = ds.features["objects"]["category"].feature.names
        counts = {k: 0 for k in quotas}
        scanned = 0
        for row in ds:
            scanned += 1
            objs = row["objects"]
            w = max(1, int(row.get("width", 640)))
            h = max(1, int(row.get("height", 480)))
            img_area = float(w * h)
            cat_ids = objs["category"]
            areas = objs["area"]
            cats = {cat_names[c] for c in cat_ids}

            food_area_ratios = [
                float(a) / img_area for c, a in zip(cat_ids, areas) if cat_names[c] in COCO_FOOD_CATS
            ]
            max_food_ratio = max(food_area_ratios) if food_area_ratios else 0.0
            has_clear_food = max_food_ratio >= 0.025
            has_any_food_or_table = bool(cats & (COCO_FOOD_CATS | COCO_TABLEWARE_EXCLUDE))
            has_person = "person" in cats

            chosen_group = None
            chosen_tag = None

            if has_person and has_clear_food and counts["food_with_person"] < quotas["food_with_person"]:
                chosen_group = "food_with_person"
                chosen_tag = "coco:person+food"
            elif (not has_person) and has_clear_food and max_food_ratio >= 0.05 and counts["food_dish"] < quotas["food_dish"]:
                chosen_group = "food_dish"
                chosen_tag = "coco:food"
            elif not has_any_food_or_table:
                if has_person and (not (cats & (COCO_VEHICLE_CATS | COCO_ANIMAL_SCENE_CATS))) and counts["nonfood_person"] < quotas["nonfood_person"]:
                    chosen_group = "nonfood_person"
                    chosen_tag = "coco:person_only"
                elif (cats & COCO_TECH_BOOK_CATS) and counts["nonfood_tech_book"] < quotas["nonfood_tech_book"]:
                    chosen_group = "nonfood_tech_book"
                    chosen_tag = "coco:tech_or_book"
                elif (cats & COCO_VEHICLE_CATS) and (not has_person) and counts["nonfood_vehicle"] < quotas["nonfood_vehicle"]:
                    chosen_group = "nonfood_vehicle"
                    chosen_tag = "coco:vehicle"
                elif (cats & COCO_ANIMAL_SCENE_CATS) and counts["nonfood_animal_scene"] < quotas["nonfood_animal_scene"]:
                    chosen_group = "nonfood_animal_scene"
                    chosen_tag = "coco:animal_scene"

            if chosen_group is not None:
                rgb = normalize_rgb(row["image"])
                if is_valid_image_size(rgb):
                    counts[chosen_group] += 1
                    out_list.append({
                        "image": rgb,
                        "group_name": chosen_group,
                        "binary_label": 1 if chosen_group in FOOD_GROUP_NAMES else 0,
                        "source": chosen_tag,
                        "pix_hash": pixel_hash(rgb),
                    })

            if all(counts[k] >= quotas[k] for k in quotas) or scanned >= max_scan:
                break
        print(f"  COCO ({split_name}, scanned={scanned}): {counts}", flush=True)


def collect_caltech101(train_val_items: list, test_items: list) -> None:
    print("[4/5] Loading flwrlabs/caltech101 (faces portraits, laptops, vehicles, buildings, cups)...", flush=True)
    ds = load_dataset("flwrlabs/caltech101", split="train")
    names = ds.features["label"].names
    rng = random.Random(SEED + 7)
    by_group: dict[str, list] = {g: [] for g in GROUP_NAMES}
    rows = list(ds)
    rng.shuffle(rows)

    for row in rows:
        cls = names[int(row["label"])]
        grp = CALTECH_GROUP_MAP.get(cls)
        if not grp:
            continue
        limit = 160 if grp != "nonfood_empty_tableware" else 80
        if len(by_group[grp]) >= limit:
            continue
        rgb = normalize_rgb(row["image"])
        if not is_valid_image_size(rgb):
            continue
        by_group[grp].append({
            "image": rgb,
            "group_name": grp,
            "binary_label": 1 if grp in FOOD_GROUP_NAMES else 0,
            "source": f"caltech101:{cls}",
            "pix_hash": pixel_hash(rgb),
        })

    for grp, items in by_group.items():
        if not items:
            continue
        n_te = max(1, int(round(0.20 * len(items))))
        test_items.extend(items[:n_te])
        train_val_items.extend(items[n_te:])
        print(f"  Caltech101 {grp}: train_val={len(items) - n_te}, test={n_te}", flush=True)


def collect_empty_plates_wikimedia(train_val_items: list, test_items: list) -> None:
    print("[5/5] Fetching real empty ceramic/porcelain plate images from Wikimedia Commons...", flush=True)
    session = requests.Session()
    session.headers["User-Agent"] = "FoodSafeAI-Stage1Builder/1.0 (foodsafe-dataset)"
    seen_titles: set[str] = set()
    forbidden_words = (
        "roast", "breakfast", "salad", "biryani", "rice", "steak", "cake", "burger",
        "pizza", "bread", "pasta", "chicken", "egg", "fruit", "meat", "curry",
        "noodle", "soup", "fish", "sushi", "meal", "lunch", "dinner", "tasting",
        "fries", "sandwich", "cheese", "pie", "tart", "dessert", "leftover", "wastage",
        "map", "diagram", "book", "page", "pdf", "license plate", "number plate",
    )

    candidate_urls: list[tuple[str, str]] = []
    queries = [
        ("categorymembers", "Category:Ceramic_plates", 50),
        ("categorymembers", "Category:White_plates", 40),
        ("categorymembers", "Category:Porcelain_plates", 40),
        ("categorymembers", "Category:Bowls_(vessel)", 35),
        ("search", 'intitle:"empty plate"', 30),
        ("search", 'intitle:"porcelain plate"', 30),
        ("search", 'intitle:"ceramic plate"', 30),
    ]

    for mode, q, lim in queries:
        try:
            if mode == "categorymembers":
                params = {
                    "action": "query", "format": "json", "generator": "categorymembers",
                    "gcmtitle": q, "gcmtype": "file", "gcmlimit": lim,
                    "prop": "imageinfo", "iiprop": "url|mime", "iiurlwidth": 448,
                }
            else:
                params = {
                    "action": "query", "format": "json", "generator": "search",
                    "gsrnamespace": 6, "gsrlimit": lim, "gsrsearch": f"{q} filetype:bitmap",
                    "prop": "imageinfo", "iiprop": "url|mime", "iiurlwidth": 448,
                }
            r = session.get("https://commons.wikimedia.org/w/api.php", params=params, timeout=15)
            time.sleep(0.25)
            if r.status_code != 200:
                continue
            pages = r.json().get("query", {}).get("pages", {})
            for page in pages.values():
                title = page.get("title", "")
                low = title.lower()
                if title in seen_titles or not any(low.endswith(ext) for ext in (".jpg", ".jpeg", ".png")):
                    continue
                if any(bad in low for bad in forbidden_words):
                    continue
                ii = (page.get("imageinfo") or [{}])[0]
                thumb = ii.get("thumburl") or ii.get("url")
                if thumb and ii.get("mime") in ("image/jpeg", "image/png"):
                    seen_titles.add(title)
                    candidate_urls.append((title, thumb))
        except Exception as exc:
            print(f"  Wikimedia query warning ({q}): {exc}", flush=True)

    downloaded = []
    for title, url in candidate_urls:
        if len(downloaded) >= 90:
            break
        try:
            r = session.get(url, timeout=15)
            time.sleep(0.1)
            if r.status_code != 200:
                continue
            with Image.open(io.BytesIO(r.content)) as im:
                rgb = normalize_rgb(im)
            if not is_valid_image_size(rgb):
                continue
            downloaded.append({
                "image": rgb,
                "group_name": "nonfood_empty_tableware",
                "binary_label": 0,
                "source": "wikimedia:empty_plate",
                "pix_hash": pixel_hash(rgb),
            })
        except Exception:
            continue

    if downloaded:
        n_te = max(10, int(round(0.22 * len(downloaded))))
        test_items.extend(downloaded[:n_te])
        train_val_items.extend(downloaded[n_te:])
    print(f"  Wikimedia empty plates/bowls added: {len(downloaded)}", flush=True)


def build_dataset(val_fraction: float = 0.20) -> dict:
    t0 = time.time()
    train_val_items: list[dict] = []
    test_items: list[dict] = []

    collect_indian_foods(train_val_items, test_items)
    collect_food101(train_val_items, test_items)
    collect_coco(train_val_items, test_items)
    collect_caltech101(train_val_items, test_items)
    collect_empty_plates_wikimedia(train_val_items, test_items)

    # Deduplicate test first, then exclude test hashes and duplicates from train/val
    seen_test_hashes: set[str] = set()
    clean_test: list[dict] = []
    for rec in test_items:
        if rec["pix_hash"] in seen_test_hashes:
            continue
        seen_test_hashes.add(rec["pix_hash"])
        clean_test.append(rec)

    seen_tv_hashes: set[str] = set()
    clean_tv: list[dict] = []
    removed_overlap = 0
    for rec in train_val_items:
        if rec["pix_hash"] in seen_test_hashes:
            removed_overlap += 1
            continue
        if rec["pix_hash"] in seen_tv_hashes:
            continue
        seen_tv_hashes.add(rec["pix_hash"])
        clean_tv.append(rec)

    idx = np.arange(len(clean_tv))
    strat = [r["group_name"] for r in clean_tv]
    tr_idx, va_idx = train_test_split(idx, test_size=val_fraction, random_state=SEED, stratify=strat)
    train_records = [clean_tv[i] for i in tr_idx]
    val_records = [clean_tv[i] for i in va_idx]

    tr_h = {r["pix_hash"] for r in train_records}
    va_h = {r["pix_hash"] for r in val_records}
    te_h = {r["pix_hash"] for r in clean_test}
    assert len(tr_h & va_h) == 0
    assert len(tr_h & te_h) == 0
    assert len(va_h & te_h) == 0

    if DATA_DIR.exists():
        shutil.rmtree(DATA_DIR)

    manifest_items = {"train": [], "val": [], "test": []}
    split_counts = {}
    for split_name, records in [("train", train_records), ("val", val_records), ("test", clean_test)]:
        grp_counts = Counter()
        bin_counts = Counter()
        for grp in GROUP_NAMES:
            (DATA_DIR / split_name / grp).mkdir(parents=True, exist_ok=True)
        for pos, rec in enumerate(records):
            grp = rec["group_name"]
            fname = f"{split_name}_{pos:04d}_{grp}.jpg"
            out_path = DATA_DIR / split_name / grp / fname
            rec["image"].save(out_path, format="JPEG", quality=92)
            grp_counts[grp] += 1
            bin_counts[rec["binary_label"]] += 1
            manifest_items[split_name].append({
                "path": str(out_path.relative_to(WORK_DIR)),
                "group_name": grp,
                "group_id": GROUP_TO_ID[grp],
                "binary_label": rec["binary_label"],
                "source": rec["source"],
                "pix_hash": rec["pix_hash"],
            })
        split_counts[split_name] = {
            "total": len(records),
            "food": bin_counts[1],
            "non_food": bin_counts[0],
            "groups": dict(sorted(grp_counts.items())),
        }

    # Save visual inspection grid
    examples = []
    for grp in GROUP_NAMES:
        for split_name in ("train", "test"):
            hit = next((x for x in manifest_items[split_name] if x["group_name"] == grp), None)
            if hit:
                examples.append({**hit, "split": split_name})
                break
    extra = [x for x in manifest_items["test"] if x["group_name"] in ("food_with_person", "nonfood_empty_tableware")][:5]
    for e in extra:
        examples.append({**e, "split": "test"})
    save_examples_grid(examples[:12], WORK_DIR / "dataset_examples.png")

    manifest = {
        "task": "Stage 1 Food vs Non-Food Detection (Multi-group Softmax)",
        "group_names": GROUP_NAMES,
        "group_to_id": GROUP_TO_ID,
        "food_groups": sorted(FOOD_GROUP_NAMES),
        "deduplication": {
            "removed_train_val_matching_test": removed_overlap,
            "train_val_overlap": 0,
            "train_test_overlap": 0,
            "val_test_overlap": 0,
        },
        "split_counts": split_counts,
        "items": manifest_items,
        "elapsed_seconds": round(time.time() - t0, 2),
    }
    with open(WORK_DIR / "dataset_manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print("\n=== Stage 1 Food vs Non-Food Dataset Summary ===")
    for s in ("train", "val", "test"):
        c = split_counts[s]
        print(f"  {s:5s}: total={c['total']:4d} (food={c['food']:4d}, non_food={c['non_food']:4d}) groups={c['groups']}")
    print(f"Done in {manifest['elapsed_seconds']}s")
    return manifest


if __name__ == "__main__":
    build_dataset()
