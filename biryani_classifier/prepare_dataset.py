"""Dataset download, inspection, deduplication, and stratified splitting for Biryani classifier."""

import hashlib
import json
import os
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from sklearn.model_selection import train_test_split

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORK_DIR = Path(__file__).resolve().parent
DATA_DIR = WORK_DIR / "data"
CACHE_DIR = PROJECT_ROOT / ".cache" / "huggingface"
CACHE_DIR.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(CACHE_DIR))

from datasets import Image as HFImage
from datasets import load_dataset


def normalize_to_rgb(img: Image.Image) -> Image.Image:
    """Convert any PIL image mode (including palette/alpha) cleanly to RGB."""
    if img.mode in ("P", "PA"):
        img = img.convert("RGBA")
    if img.mode in ("RGBA", "LA"):
        bg = Image.new("RGBA", img.size, (255, 255, 255, 255))
        return Image.alpha_composite(bg, img).convert("RGB")
    if img.mode != "RGB":
        return img.convert("RGB")
    return img


def compute_hashes(raw_bytes: bytes | None, rgb_img: Image.Image) -> tuple[str | None, str]:
    """Compute SHA-256 hashes for raw encoded bytes and decoded RGB pixel contents."""
    raw_hash = hashlib.sha256(raw_bytes).hexdigest() if raw_bytes is not None else None
    pix_payload = f"{rgb_img.size[0]}x{rgb_img.size[1]}:".encode() + rgb_img.tobytes()
    pix_hash = hashlib.sha256(pix_payload).hexdigest()
    return raw_hash, pix_hash


def save_examples_grid(examples: list[dict], out_path: Path) -> None:
    """Save a labeled visual grid of example images across splits."""
    cols = 4
    rows = max(1, (len(examples) + cols - 1) // cols)
    cell_w, cell_h = 240, 270
    canvas = Image.new("RGB", (cols * cell_w, rows * cell_h), (248, 249, 250))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    for idx, ex in enumerate(examples):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, r * cell_h
        img = Image.open(ex["path"]).convert("RGB").resize((224, 224), Image.Resampling.BILINEAR)
        canvas.paste(img, (x0 + 8, y0 + 8))
        caption = f"[{ex['split']}] y={ex['binary_label']} ({ex['binary_name']})\nsrc={ex['source_class']}"
        color = (12, 110, 45) if ex["binary_label"] == 1 else (40, 60, 120)
        draw.text((x0 + 10, y0 + 236), caption, fill=color, font=font)

    canvas.save(out_path, format="PNG")


def prepare_dataset(val_fraction: float = 0.20, seed: int = 42) -> dict:
    """Download, inspect, deduplicate, split, and materialize the Indian Foods dataset."""
    print("=== Step 2: Loading Hugging Face Dataset ===", flush=True)
    ds = load_dataset("bharat-raghunathan/indian-foods-dataset")
    print(f"Splits found: {list(ds.keys())}")
    for split_name, split_ds in ds.items():
        print(f"Split '{split_name}': rows={len(split_ds)}, columns={split_ds.column_names}")
        print(f"  Features: {split_ds.features}")

    label_feat = ds["train"].features["label"]
    class_names = list(label_feat.names)
    print(f"Class names ({len(class_names)}): {class_names}")

    biryani_matches = [i for i, name in enumerate(class_names) if name.strip().lower() == "biryani"]
    if len(biryani_matches) != 1:
        raise RuntimeError(f"Expected unique 'biryani' class name, found matches: {biryani_matches}")
    biryani_id = biryani_matches[0]
    print(f"Resolved 'biryani' by name -> source class index {biryani_id} ('{class_names[biryani_id]}')")
    print("Binary mapping: biryani = 1, all other food classes = 0")

    # Decode raw bytes view alongside PIL image view for dual hash checking
    test_raw_view = ds["test"].cast_column("image", HFImage(decode=False))
    train_raw_view = ds["train"].cast_column("image", HFImage(decode=False))

    # 1. Keep official test split intact and record all its hashes
    test_records = []
    test_pix_hashes = set()
    test_raw_hashes = set()
    for idx, (raw_row, dec_row) in enumerate(zip(test_raw_view, ds["test"])):
        rgb_img = normalize_to_rgb(dec_row["image"])
        raw_bytes = raw_row["image"].get("bytes")
        raw_h, pix_h = compute_hashes(raw_bytes, rgb_img)
        src_label = int(dec_row["label"])
        src_name = class_names[src_label]
        y_bin = 1 if src_label == biryani_id else 0
        test_pix_hashes.add(pix_h)
        if raw_h is not None:
            test_raw_hashes.add(raw_h)
        test_records.append({
            "orig_index": idx,
            "image": rgb_img,
            "source_label": src_label,
            "source_class": src_name,
            "binary_label": y_bin,
            "binary_name": "biryani" if y_bin == 1 else "other_food",
            "pix_hash": pix_h,
            "raw_hash": raw_h,
        })

    test_internal_dups = len(test_records) - len(test_pix_hashes)

    # 2. Filter training pool: remove any image duplicating test OR earlier train images
    train_pool = []
    seen_train_pix = {}
    seen_train_raw = set()
    removed_test_overlap = {"biryani": 0, "other_food": 0}
    removed_train_internal = {"biryani": 0, "other_food": 0}
    cross_class_conflicts = 0

    for idx, (raw_row, dec_row) in enumerate(zip(train_raw_view, ds["train"])):
        rgb_img = normalize_to_rgb(dec_row["image"])
        raw_bytes = raw_row["image"].get("bytes")
        raw_h, pix_h = compute_hashes(raw_bytes, rgb_img)
        src_label = int(dec_row["label"])
        src_name = class_names[src_label]
        y_bin = 1 if src_label == biryani_id else 0
        cls_key = "biryani" if y_bin == 1 else "other_food"

        if pix_h in test_pix_hashes or (raw_h is not None and raw_h in test_raw_hashes):
            removed_test_overlap[cls_key] += 1
            continue
        if pix_h in seen_train_pix or (raw_h is not None and raw_h in seen_train_raw):
            if pix_h in seen_train_pix and seen_train_pix[pix_h] != y_bin:
                cross_class_conflicts += 1
            removed_train_internal[cls_key] += 1
            continue

        seen_train_pix[pix_h] = y_bin
        if raw_h is not None:
            seen_train_raw.add(raw_h)
        train_pool.append({
            "orig_index": idx,
            "image": rgb_img,
            "source_label": src_label,
            "source_class": src_name,
            "binary_label": y_bin,
            "binary_name": cls_key,
            "pix_hash": pix_h,
            "raw_hash": raw_h,
        })

    print(f"\nDeduplication audit:")
    print(f"  Official test kept intact: {len(test_records)} rows ({len(test_pix_hashes)} unique pixel hashes; {test_internal_dups} internal test duplicates)")
    print(f"  Removed from train due to matching test images: {removed_test_overlap} (total={sum(removed_test_overlap.values())})")
    print(f"  Removed from train due to internal train duplicates: {removed_train_internal} (total={sum(removed_train_internal.values())}, label_conflicts={cross_class_conflicts})")
    print(f"  Deduplicated train+val pool: {len(train_pool)} images")

    # 3. Stratified validation split with seed 42 (stratified by original 15-class source label)
    indices = np.arange(len(train_pool))
    strat_labels = [rec["source_label"] for rec in train_pool]
    train_idx, val_idx = train_test_split(
        indices,
        test_size=val_fraction,
        random_state=seed,
        stratify=strat_labels,
    )
    train_records = [train_pool[i] for i in train_idx]
    val_records = [train_pool[i] for i in val_idx]

    # Assert zero hash leakage across train, val, and test
    tr_pix = {r["pix_hash"] for r in train_records}
    va_pix = {r["pix_hash"] for r in val_records}
    te_pix = {r["pix_hash"] for r in test_records}
    assert len(tr_pix & te_pix) == 0, "Train/Test pixel hash overlap detected!"
    assert len(va_pix & te_pix) == 0, "Val/Test pixel hash overlap detected!"
    assert len(tr_pix & va_pix) == 0, "Train/Val pixel hash overlap detected!"

    tr_raw = {r["raw_hash"] for r in train_records if r["raw_hash"] is not None}
    va_raw = {r["raw_hash"] for r in val_records if r["raw_hash"] is not None}
    te_raw = {r["raw_hash"] for r in test_records if r["raw_hash"] is not None}
    assert len(tr_raw & te_raw) == 0, "Train/Test raw hash overlap detected!"
    assert len(va_raw & te_raw) == 0, "Val/Test raw hash overlap detected!"
    assert len(tr_raw & va_raw) == 0, "Train/Val raw hash overlap detected!"
    print("Leakage verification passed: 0 identical images between train/val/test.")

    # 4. Materialize splits cleanly as PNGs on disk
    if DATA_DIR.exists():
        import shutil
        shutil.rmtree(DATA_DIR)

    split_map = {"train": train_records, "val": val_records, "test": test_records}
    manifest_items = {"train": [], "val": [], "test": []}
    split_counts = {}

    for split_name, records in split_map.items():
        for cls_name in ("biryani", "other_food"):
            (DATA_DIR / split_name / cls_name).mkdir(parents=True, exist_ok=True)
        counts = Counter()
        for pos, rec in enumerate(records):
            cls_name = rec["binary_name"]
            fname = f"{split_name}_{pos:04d}_{rec['source_class']}_{rec['orig_index']:04d}.png"
            out_file = DATA_DIR / split_name / cls_name / fname
            rec["image"].save(out_file, format="PNG")
            counts[cls_name] += 1
            manifest_items[split_name].append({
                "path": str(out_file.relative_to(WORK_DIR)),
                "binary_label": rec["binary_label"],
                "binary_name": cls_name,
                "source_label": rec["source_label"],
                "source_class": rec["source_class"],
                "orig_index": rec["orig_index"],
                "pix_hash": rec["pix_hash"],
            })
        split_counts[split_name] = {
            "biryani": counts["biryani"],
            "other_food": counts["other_food"],
            "total": counts["biryani"] + counts["other_food"],
        }

    print("\n=== Final Split Counts (biryani=1, other_food=0) ===")
    for split_name in ("train", "val", "test"):
        c = split_counts[split_name]
        print(f"  {split_name:5s}: biryani={c['biryani']:4d}, other_food={c['other_food']:4d}, total={c['total']:4d}")

    # 5. Select and display labeled examples (4 biryani, 4 other_food across splits)
    examples = []
    for split_name in ("train", "val", "test"):
        items = manifest_items[split_name]
        b_item = next(x for x in items if x["binary_label"] == 1)
        o_item = next(x for x in items if x["binary_label"] == 0)
        examples.append({**b_item, "split": split_name, "path": str(WORK_DIR / b_item["path"])})
        examples.append({**o_item, "split": split_name, "path": str(WORK_DIR / o_item["path"])})
    # Add 2 more examples from test for a full 2x4 grid
    extra_b = [x for x in manifest_items["test"] if x["binary_label"] == 1][1]
    extra_o = [x for x in manifest_items["test"] if x["binary_label"] == 0 and x["source_class"] != examples[-1]["source_class"]][0]
    examples.append({**extra_b, "split": "test", "path": str(WORK_DIR / extra_b["path"])})
    examples.append({**extra_o, "split": "test", "path": str(WORK_DIR / extra_o["path"])})

    grid_path = WORK_DIR / "dataset_examples.png"
    save_examples_grid(examples, grid_path)
    print(f"\nLabeled example grid saved to: {grid_path}")
    print("Sample labeled examples:")
    for ex in examples:
        print(f"  [{ex['split']}] label={ex['binary_label']} ({ex['binary_name']}), source='{ex['source_class']}', file={Path(ex['path']).name}")

    manifest = {
        "dataset": "bharat-raghunathan/indian-foods-dataset",
        "splits_present": list(ds.keys()),
        "columns": ds["train"].column_names,
        "source_class_names": class_names,
        "biryani_source_class_id": biryani_id,
        "biryani_source_class_name": class_names[biryani_id],
        "label_mapping": {"other_food": 0, "biryani": 1},
        "validation_split_seed": seed,
        "validation_fraction_of_dedup_train": val_fraction,
        "deduplication": {
            "official_test_total": len(test_records),
            "official_test_unique_pixel_hashes": len(test_pix_hashes),
            "official_test_internal_duplicates": test_internal_dups,
            "removed_from_train_matching_test": removed_test_overlap,
            "removed_from_train_internal_duplicates": removed_train_internal,
            "cross_class_label_conflicts_in_duplicates": cross_class_conflicts,
            "train_val_overlap_after_split": 0,
            "train_test_overlap_after_split": 0,
            "val_test_overlap_after_split": 0,
        },
        "split_counts": split_counts,
        "items": manifest_items,
        "examples_grid": str(grid_path),
    }

    manifest_path = WORK_DIR / "dataset_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"Dataset manifest saved to: {manifest_path}")
    return manifest


if __name__ == "__main__":
    prepare_dataset()
