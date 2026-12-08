"""Zero-leakage multi-task dataset builder using local archives, IIIT-H video frames, HF, MM-Food-100K, and Wikimedia Commons.

Builds clean deduplicated train/val/test datasets for:
  1. ml/biryani/datasets/{train,validation,test} (Stage-1 food_validator QC'd) + real_smartphone_test
  2. biryani_variant/data/{train,val,test}
  3. rice_variety/data_cooked/{train,val,test} + rice_variety/data_raw/{train,val,test} (raw separated!)
  4. chicken_eval/samples/ (curated chicken surface test photos across browning levels)
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import random
import shutil
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

REPO_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = REPO_ROOT / ".cache"
HF_CACHE = CACHE_DIR / "huggingface"
HF_CACHE.mkdir(parents=True, exist_ok=True)
os.environ.setdefault("HF_HOME", str(HF_CACHE))

AI_SERVICE_DIR = REPO_ROOT / "ai-service"
sys.path.insert(0, str(AI_SERVICE_DIR))

from PIL import Image, ImageFile  # noqa: E402
ImageFile.LOAD_TRUNCATED_IMAGES = True
import numpy as np  # noqa: E402
import requests  # noqa: E402
from datasets import load_dataset  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

from food_validator import FoodImageValidator  # noqa: E402

SEED = 42
random.seed(SEED)
np.random.seed(SEED)

HEADERS = {"User-Agent": "FoodSafeAI-DatasetBuilder/1.0 (https://food-safety-l3xp.onrender.com)"}
LOCK = threading.Lock()


def log(msg: str) -> None:
    with LOCK:
        print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def normalize_rgb(im: Image.Image) -> Image.Image:
    im.load()
    if im.mode in ("P", "PA"):
        im = im.convert("RGBA")
    if im.mode in ("RGBA", "LA"):
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        return Image.alpha_composite(bg, im).convert("RGB")
    return im.convert("RGB") if im.mode != "RGB" else im.copy()


def compute_pix_sha256(rgb_im: Image.Image) -> str:
    w, h = rgb_im.size
    return hashlib.sha256(f"{w}x{h}:".encode() + rgb_im.tobytes()).hexdigest()


def compute_dhash(rgb_im: Image.Image, size: int = 8) -> int:
    small = rgb_im.convert("L").resize((size + 1, size), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.uint8)
    bits = (arr[:, 1:] > arr[:, :-1]).flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(bool(b))
    return val


def is_near_dup(h: int, existing: list[int], max_dist: int = 6) -> bool:
    for prev in existing:
        if (h ^ prev).bit_count() <= max_dist:
            return True
    return False


def save_rgb_jpeg(rgb_im: Image.Image, dest: Path, max_side: int = 640) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    im = rgb_im
    if max(im.size) > max_side:
        im = im.copy()
        im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    tmp = dest.with_suffix(".tmp.jpg")
    im.save(tmp, format="JPEG", quality=92)
    tmp.replace(dest)


def search_commons_images(queries: list[str], target_count: int, exclude_terms: tuple[str, ...] = ()) -> list[dict]:
    found: list[dict] = []
    seen_urls: set[str] = set()
    for q in queries:
        offset = 0
        while len(found) < target_count and offset < 250:
            try:
                resp = requests.get(
                    "https://commons.wikimedia.org/w/api.php",
                    params={
                        "action": "query",
                        "format": "json",
                        "generator": "search",
                        "gsrsearch": f"{q} filetype:bitmap",
                        "gsrnamespace": 6,
                        "gsrlimit": 50,
                        "gsroffset": offset,
                        "prop": "imageinfo",
                        "iiprop": "url|extmetadata|size|mime",
                        "iiurlwidth": 640,
                    },
                    headers=HEADERS,
                    timeout=12,
                )
                if not resp.ok:
                    break
                data = resp.json()
                pages = data.get("query", {}).get("pages", {})
                if not pages:
                    break
                for _, page in pages.items():
                    title = str(page.get("title", "")).lower()
                    if any(ex in title for ex in exclude_terms):
                        continue
                    ii = (page.get("imageinfo") or [{}])[0]
                    mime = str(ii.get("mime", "")).lower()
                    w = int(ii.get("width") or 0)
                    h = int(ii.get("height") or 0)
                    if mime not in ("image/jpeg", "image/png", "image/webp") or min(w, h) < 180:
                        continue
                    url = ii.get("thumburl") or ii.get("url")
                    if not url or url in seen_urls:
                        continue
                    meta = ii.get("extmetadata", {})
                    desc = str(meta.get("ImageDescription", {}).get("value", "")).lower()
                    if any(ex in desc for ex in exclude_terms):
                        continue
                    seen_urls.add(url)
                    found.append({
                        "url": url,
                        "orig_url": ii.get("url"),
                        "title": page.get("title", ""),
                        "license": meta.get("LicenseShortName", {}).get("value", "CC"),
                        "source": f"wikimedia:{q}",
                    })
                    if len(found) >= target_count:
                        break
                if "continue" not in data:
                    break
                offset = data["continue"].get("gsroffset", offset + 50)
            except Exception as exc:
                log(f"Commons query warn [{q}]: {exc}")
                break
    return found


def download_and_validate_url(item: dict, validator: FoodImageValidator, require_food: bool = True) -> tuple[dict, Image.Image, str, int] | None:
    try:
        r = requests.get(item["url"], headers=HEADERS, timeout=12)
        if not r.ok or len(r.content) < 4000:
            return None
        raw = r.content
        if require_food:
            v = validator.validate(raw, filename="dl.jpg")
            if not v.get("isFoodImage", False):
                return None
        with Image.open(io.BytesIO(raw)) as im:
            rgb = normalize_rgb(im)
        if min(rgb.size) < 160:
            return None
        return item, rgb, compute_pix_sha256(rgb), compute_dhash(rgb)
    except Exception:
        return None


def download_pool_parallel(items: list[dict], validator: FoodImageValidator, limit: int, cache_subdir: Path, require_food: bool = True) -> list[dict]:
    cache_subdir.mkdir(parents=True, exist_ok=True)
    meta_file = cache_subdir / "_downloads.json"
    cached_items: list[dict] = []
    seen_urls: set[str] = set()
    if meta_file.is_file():
        try:
            cached_items = json.loads(meta_file.read_text(encoding="utf-8"))
            cached_items = [x for x in cached_items if (REPO_ROOT / x["rel_path"]).is_file()]
            seen_urls = {x["url"] for x in cached_items}
        except Exception:
            cached_items = []

    if len(cached_items) >= limit:
        return cached_items[:limit]

    todo = [it for it in items if it["url"] not in seen_urls]
    seen_pix = {x["pix_hash"] for x in cached_items}
    seen_dh = [x["dhash"] for x in cached_items]

    idx_counter = len(cached_items)
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(download_and_validate_url, it, validator, require_food) for it in todo[: limit * 3]]
        for fut in as_completed(futs):
            if len(cached_items) >= limit:
                break
            res = fut.result()
            if res is None:
                continue
            it, rgb, ph, dh = res
            if ph in seen_pix or is_near_dup(dh, seen_dh, max_dist=5):
                continue
            seen_pix.add(ph)
            seen_dh.append(dh)
            fname = f"img_{idx_counter:04d}.jpg"
            idx_counter += 1
            out_p = cache_subdir / fname
            save_rgb_jpeg(rgb, out_p)
            rec = {
                **it,
                "rel_path": str(out_p.relative_to(REPO_ROOT)).replace("\\", "/"),
                "pix_hash": ph,
                "dhash": dh,
            }
            cached_items.append(rec)

    meta_file.write_text(json.dumps(cached_items, indent=2), encoding="utf-8")
    return cached_items


def clean_iith_frames_with_food_validator(validator: FoodImageValidator) -> dict:
    """Filters harvested IIIT-H regional biryani frames through Stage-1 food_validator.tflite (no person/non-food)."""
    ml_dir = REPO_ROOT / "ml" / "biryani" / "datasets"
    clean_path = ml_dir / "clean_manifest.json"
    if clean_path.is_file():
        cm = json.loads(clean_path.read_text(encoding="utf-8"))
        if cm.get("kept_total", 0) > 500:
            log(f"Reusing Stage-1 cleaned IIIT-H manifest ({cm['kept_total']} kept frames).")
            return cm
    hm_path = ml_dir / "harvest_manifest.json"
    if not hm_path.is_file():
        raise FileNotFoundError(f"Missing {hm_path}. Run harvest_iith_frames.py first.")
    hm = json.loads(hm_path.read_text(encoding="utf-8"))

    kept_records = []
    removed = 0
    seen_pix = set()
    # Clean order: test -> validation -> train so any duplicate prefers removal from train
    priority_order = {"test": 0, "validation": 1, "train": 2}
    ordered_recs = sorted(hm["records"], key=lambda r: priority_order.get(r["split"], 9))

    for r in ordered_recs:
        fp = REPO_ROOT / r["rel_path"]
        if not fp.is_file():
            continue
        raw = fp.read_bytes()
        val = validator.validate(raw, filename=fp.name)
        # Keep strictly FOOD_DETECTED frames without dominant person-holding distraction for regional/variant datasets
        grp = (val.get("stage1_model_info") or {}).get("predicted_group")
        if not val.get("isFoodImage") or grp == "nonfood_person":
            fp.unlink(missing_ok=True)
            removed += 1
            continue
        with Image.open(io.BytesIO(raw)) as im:
            rgb = normalize_rgb(im)
        ph = compute_pix_sha256(rgb)
        if ph in seen_pix:
            fp.unlink(missing_ok=True)
            removed += 1
            continue
        seen_pix.add(ph)
        r["pix_hash"] = ph
        r["dhash"] = compute_dhash(rgb)
        kept_records.append(r)

    counts = {"train": {}, "validation": {}, "test": {}}
    for r in kept_records:
        sp = r["split"]
        rc = r["regional_class"]
        counts[sp][rc] = counts[sp].get(rc, 0) + 1

    clean_manifest = {
        "kept_total": len(kept_records),
        "removed_nonfood_or_dup": removed,
        "split_class_counts": counts,
        "records": kept_records,
    }
    (ml_dir / "clean_manifest.json").write_text(json.dumps(clean_manifest, indent=2), encoding="utf-8")
    log(f"IIIT-H Stage-1 cleanup: kept={len(kept_records)}, removed={removed}, counts={counts}")
    return clean_manifest


def load_mm_food_subset(dish_filter_fn, limit: int) -> list[dict]:
    mm_csv = CACHE_DIR / "MM-Food-100K.csv"
    if not mm_csv.is_file():
        log("Downloading MM-Food-100K.csv index...")
        r = requests.get("https://huggingface.co/datasets/Codatta/MM-Food-100K/resolve/main/MM-Food-100K.csv", timeout=60)
        r.raise_for_status()
        mm_csv.write_bytes(r.content)
    hits = []
    with open(mm_csv, "r", encoding="utf-8", errors="replace") as f:
        reader = csv.DictReader(f)
        for row in reader:
            dname = str(row.get("dish_name", "")).strip()
            url = str(row.get("image_url", "")).strip()
            if not url or float(row.get("food_prob") or 0) < 0.7:
                continue
            if dish_filter_fn(dname.lower(), str(row.get("ingredients", "")).lower()):
                hits.append({
                    "url": url,
                    "title": dname,
                    "ingredients": row.get("ingredients", ""),
                    "license": "Codatta/MM-Food-100K",
                    "source": "MM-Food-100K",
                })
                if len(hits) >= limit:
                    break
    return hits


def materialize_split_dir(base_dir: Path, split_map: dict[str, list[dict]], validator: FoodImageValidator | None = None) -> dict:
    if base_dir.exists():
        shutil.rmtree(base_dir)
    summary = {"train": {}, "val": {}, "test": {}}
    # Verify 0 pixel hash overlap across splits
    split_hashes = {"train": set(), "val": set(), "test": set()}

    for cls_name, recs in split_map.items():
        # Preserve explicit splits if records already carry pre-assigned zero-leakage video splits
        if all("pre_split" in r for r in recs):
            split_buckets = {"train": [], "val": [], "test": []}
            for r in recs:
                sp = "val" if r["pre_split"] == "validation" else r["pre_split"]
                split_buckets[sp].append(r)
        else:
            # Group by group_key if present (e.g. URL/author)
            idxs = list(range(len(recs)))
            if len(idxs) < 15:
                continue
            tr_i, tmp_i = train_test_split(idxs, test_size=0.30, random_state=SEED)
            va_i, te_i = train_test_split(tmp_i, test_size=0.50, random_state=SEED)
            split_buckets = {
                "train": [recs[i] for i in tr_i],
                "val": [recs[i] for i in va_i],
                "test": [recs[i] for i in te_i],
            }

        for sp in ("train", "val", "test"):
            dest_cls = base_dir / sp / cls_name
            dest_cls.mkdir(parents=True, exist_ok=True)
            cnt = 0
            for j, item in enumerate(split_buckets[sp]):
                ph = item["pix_hash"]
                # Prevent hash duplicate across splits
                if any(ph in split_hashes[other] for other in ("train", "val", "test") if other != sp):
                    continue
                if ph in split_hashes[sp]:
                    continue
                src_p = REPO_ROOT / item["rel_path"]
                if not src_p.is_file():
                    continue
                split_hashes[sp].add(ph)
                dst_p = dest_cls / f"{cls_name}_{j:04d}.jpg"
                shutil.copy2(src_p, dst_p)
                cnt += 1
            summary[sp][cls_name] = cnt

    assert len(split_hashes["train"] & split_hashes["val"]) == 0
    assert len(split_hashes["train"] & split_hashes["test"]) == 0
    assert len(split_hashes["val"] & split_hashes["test"]) == 0
    return summary


def export_hf_split_records(ds_name: str, split_name: str, label_filter_fn, cache_subdir: Path, limit: int, prefix: str) -> list[dict]:
    cache_subdir.mkdir(parents=True, exist_ok=True)
    meta_file = cache_subdir / f"_{prefix}_records.json"
    if meta_file.is_file():
        recs = json.loads(meta_file.read_text(encoding="utf-8"))
        if len(recs) >= min(limit, 20) and all((REPO_ROOT / r["rel_path"]).is_file() for r in recs[:10]):
            return recs[:limit]

    ds = load_dataset(ds_name, split=split_name)
    feat = ds.features["label"]
    names = list(feat.names) if hasattr(feat, "names") else []
    recs = []
    seen_pix = set()
    for idx, row in enumerate(ds):
        lbl_idx = int(row["label"])
        lbl_name = names[lbl_idx] if names else str(lbl_idx)
        if not label_filter_fn(lbl_name.lower()):
            continue
        rgb = normalize_rgb(row["image"])
        if min(rgb.size) < 120:
            continue
        ph = compute_pix_sha256(rgb)
        if ph in seen_pix:
            continue
        seen_pix.add(ph)
        out_p = cache_subdir / f"{prefix}_{idx:05d}.jpg"
        save_rgb_jpeg(rgb, out_p, max_side=512)
        recs.append({
            "rel_path": str(out_p.relative_to(REPO_ROOT)).replace("\\", "/"),
            "pix_hash": ph,
            "url": f"hf://{ds_name}/{split_name}/{idx}",
            "source": f"{ds_name}:{lbl_name}",
        })
        if len(recs) >= limit:
            break

    meta_file.write_text(json.dumps(recs, indent=2), encoding="utf-8")
    return recs


def prepare_raw_milled_rice_benchmark() -> dict:
    """Builds cleanly separated raw milled grain splits from local Milled_Rice_Dataset.7z."""
    ext_dir = REPO_ROOT / "rice-classification" / "data" / "raw" / "extracted"
    archive = REPO_ROOT / "rice-classification" / "data" / "raw" / "Milled_Rice_Dataset.7z"
    if not any(ext_dir.glob("*/*.jpg")) and not any(ext_dir.glob("*/*/*.jpg")):
        if archive.is_file():
            ext_dir.mkdir(parents=True, exist_ok=True)
            os.system(f'tar -xf "{archive}" -C "{ext_dir}"')

    img_root = ext_dir / "image_Dataset" if (ext_dir / "image_Dataset").is_dir() else ext_dir
    out_raw = REPO_ROOT / "rice_variety" / "data_raw"
    if (out_raw / "manifest.json").is_file():
        return json.loads((out_raw / "manifest.json").read_text(encoding="utf-8"))

    counts = {"train": {}, "val": {}, "test": {}}
    seen_hashes = set()
    for cls_dir in sorted(img_root.iterdir()):
        if not cls_dir.is_dir():
            continue
        cname = cls_dir.name.lower()
        # Sample up to 450 distinct grains per variety (300 train / 75 val / 75 test)
        files = sorted(cls_dir.glob("*.jpg"))
        random.Random(SEED).shuffle(files)
        picked = []
        for f in files:
            if len(picked) >= 450:
                break
            try:
                with Image.open(f) as im:
                    rgb = normalize_rgb(im)
                ph = compute_pix_sha256(rgb)
                if ph in seen_hashes:
                    continue
                seen_hashes.add(ph)
                picked.append((f, ph))
            except Exception:
                continue
        if len(picked) < 60:
            continue
        n_tr = int(len(picked) * 0.70)
        n_va = int(len(picked) * 0.15)
        buckets = {"train": picked[:n_tr], "val": picked[n_tr : n_tr + n_va], "test": picked[n_tr + n_va :]}
        for sp, lst in buckets.items():
            d = out_raw / sp / cname
            d.mkdir(parents=True, exist_ok=True)
            for k, (fp, _) in enumerate(lst):
                shutil.copy2(fp, d / f"{cname}_{k:04d}.jpg")
            counts[sp][cname] = len(lst)

    (out_raw / "manifest.json").write_text(json.dumps({"counts": counts}, indent=2), encoding="utf-8")
    log(f"Prepared raw milled grain benchmark at {out_raw}: {counts}")
    return {"counts": counts}


def main() -> None:
    validator = FoodImageValidator()
    if not validator.is_ready():
        raise RuntimeError(f"FoodImageValidator failed to load: {validator.load_error}")

    # 1. Filter IIIT-H harvested regional frames through Stage-1 food validator
    iith_clean = clean_iith_frames_with_food_validator(validator)
    iith_recs = iith_clean["records"]

    pool_dir = CACHE_DIR / "harvest_pools"

    # 2. Download independent Wikimedia Commons CC still photos per regional style (+ Andhra probe)
    regional_still_dir = REPO_ROOT / "ml" / "biryani" / "datasets" / "real_smartphone_test"
    regional_queries = {
        "hyderabadi": ["Hyderabadi biryani", "Hyderabadi chicken dum biryani"],
        "kolkata": ["Kolkata biryani", "Calcutta biryani"],
        "awadhi": ["Lucknowi biryani", "Awadhi biryani"],
        "ambur": ["Ambur biryani"],
        "dindigul": ["Dindigul biryani", "Thalappakatti biryani"],
        "thalassery": ["Thalassery biryani"],
        "malabar": ["Malabar biryani", "Kerala biryani"],
        "donne": ["Donne biryani"],
        "bombay": ["Bombay biryani", "Mumbai biryani"],
        "sindhi": ["Sindhi biryani"],
        "kashmiri": ["Kashmiri biryani"],
        "mughlai": ["Mughlai biryani"],
        "andhra": ["Andhra biryani", "Natu kodi biryani", "Fry piece biryani", "Kunda biryani"],
    }
    regional_still_counts = {}
    for rstyle, qs in regional_queries.items():
        cands = search_commons_images(qs, target_count=18)
        got = download_pool_parallel(cands, validator, limit=12, cache_subdir=pool_dir / f"regional_still_{rstyle}", require_food=True)
        out_r = regional_still_dir / rstyle
        out_r.mkdir(parents=True, exist_ok=True)
        for idx, g in enumerate(got):
            shutil.copy2(REPO_ROOT / g["rel_path"], out_r / f"{rstyle}_cc_{idx:02d}.jpg")
        regional_still_counts[rstyle] = len(got)
    log(f"Independent Wikimedia regional stills: {regional_still_counts}")

    # 3. Phase 2 Biryani Variant Dataset (preserved splits from IIIT-H + MM-Food-100K + Commons + HF)
    # Chicken Biryani
    mm_chick = load_mm_food_subset(lambda d, _i: "chicken biryani" in d, limit=80)
    cc_chick = search_commons_images(["chicken biryani", "hyderabadi chicken biryani"], target_count=120, exclude_terms=("mutton", "lamb", "egg biryani", "veg", "prawn", "shrimp"))
    dl_chick = download_pool_parallel(mm_chick + cc_chick, validator, limit=140, cache_subdir=pool_dir / "var_chicken")

    # Mutton Biryani
    cc_mutton = search_commons_images(["mutton biryani", "lamb biryani", "gosht biryani"], target_count=160, exclude_terms=("chicken", "egg biryani", "veg", "prawn"))
    dl_mutton = download_pool_parallel(cc_mutton, validator, limit=120, cache_subdir=pool_dir / "var_mutton")

    # Egg Biryani
    cc_egg = search_commons_images(["egg biryani", "muttai biryani", "egg dum biryani"], target_count=180, exclude_terms=("chicken", "mutton", "lamb", "prawn", "shrimp", "kolkata"))
    dl_egg = download_pool_parallel(cc_egg, validator, limit=120, cache_subdir=pool_dir / "var_egg")

    # Vegetable Biryani
    mm_veg = load_mm_food_subset(lambda d, _i: any(t in d for t in ("vegetable biryani", "veg biryani", "paneer biryani")), limit=40)
    cc_veg = search_commons_images(["vegetable biryani", "veg biryani", "paneer biryani"], target_count=160, exclude_terms=("chicken", "mutton", "lamb", "egg", "prawn", "fish", "beef"))
    dl_veg = download_pool_parallel(mm_veg + cc_veg, validator, limit=120, cache_subdir=pool_dir / "var_veg")

    # Prawn Biryani probe (honest audit)
    mm_prawn = load_mm_food_subset(lambda d, _i: any(t in d for t in ("prawn biryani", "shrimp biryani", "seafood biryani")), limit=30)
    cc_prawn = search_commons_images(["prawn biryani", "shrimp biryani", "chemmeen biryani", "jhinga biryani"], target_count=80)
    dl_prawn = download_pool_parallel(mm_prawn + cc_prawn, validator, limit=80, cache_subdir=pool_dir / "var_prawn")
    log(f"Prawn biryani validated unique CC+MM images found: {len(dl_prawn)}")

    # Other Rice Dishes (Fried Rice, Jeera Rice, Pulao, Plain Cooked Rice) — keep jeera separate for Rice Variety!
    mm_rice = load_mm_food_subset(lambda d, _i: any(t in d for t in ("fried rice", "cooked white rice", "steamed white rice", "vegetable fried rice", "chicken fried rice")), limit=180)
    cc_other_rice = search_commons_images(["curd rice", "lemon rice", "peas pulao"], target_count=140, exclude_terms=("biryani", "jeera"))
    dl_mm_rice = download_pool_parallel(mm_rice + cc_other_rice, validator, limit=220, cache_subdir=pool_dir / "var_other_rice")
    cc_jeera_only = download_pool_parallel(
        search_commons_images(["jeera rice", "cumin rice"], target_count=80, exclude_terms=("biryani", "raw")),
        validator, limit=60, cache_subdir=pool_dir / "rice_jeera_cooked",
    )
    hf_fried_rice = export_hf_split_records("rajistics/indian_food_images", "train", lambda l: l == "fried_rice", pool_dir / "hf_other_rice", limit=180, prefix="rj_fr")

    # Other Food (non-biryani, non-rice Indian dishes)
    hf_other_food = export_hf_split_records("bharat-raghunathan/indian-foods-dataset", "train", lambda l: l not in ("biryani", "fried_rice"), pool_dir / "hf_other_food", limit=360, prefix="inf_other")

    # Combine IIIT-H protein frames (keeping pre_split so same video never crosses splits!)
    iith_chicken = [{**r, "pre_split": r["split"]} for r in iith_recs if r["protein_class"] == "chicken_biryani"]
    iith_mutton = [{**r, "pre_split": r["split"]} for r in iith_recs if r["protein_class"] == "mutton_biryani"]

    # Assign splits cleanly for downloaded image sets and merge pre-split video frames
    variant_split_map = {}

    def merge_presplit_and_iid(presplit_recs, iid_recs, cap_iid=160):
        # Assign deterministic train/val/test pre_split to iid_recs too, preserving exact ratios
        out = list(presplit_recs)
        sub = list(iid_recs)[:cap_iid]
        if len(sub) >= 12:
            idxs = list(range(len(sub)))
            tr_i, tmp_i = train_test_split(idxs, test_size=0.30, random_state=SEED)
            va_i, te_i = train_test_split(tmp_i, test_size=0.50, random_state=SEED)
            for i in tr_i:
                out.append({**sub[i], "pre_split": "train"})
            for i in va_i:
                out.append({**sub[i], "pre_split": "validation"})
            for i in te_i:
                out.append({**sub[i], "pre_split": "test"})
        return out

    def sample_presplit_capped(recs, tr_cap=300, va_cap=75, te_cap=90):
        by_sp = {"train": [], "validation": [], "test": []}
        for r in recs:
            sp = "validation" if r.get("pre_split") == "val" else r.get("pre_split", "train")
            if sp in by_sp:
                by_sp[sp].append(r)
        rng = random.Random(SEED)
        for lst in by_sp.values():
            rng.shuffle(lst)
        return by_sp["train"][:tr_cap] + by_sp["validation"][:va_cap] + by_sp["test"][:te_cap]

    variant_split_map["chicken_biryani"] = merge_presplit_and_iid(sample_presplit_capped(iith_chicken, 320, 75, 90), dl_chick, cap_iid=140)
    variant_split_map["mutton_biryani"] = merge_presplit_and_iid(sample_presplit_capped(iith_mutton, 220, 60, 70), dl_mutton, cap_iid=120)
    variant_split_map["egg_biryani"] = merge_presplit_and_iid([], dl_egg, cap_iid=120)
    variant_split_map["vegetable_biryani"] = merge_presplit_and_iid([], dl_veg, cap_iid=120)
    if len(dl_prawn) >= 30:
        variant_split_map["prawn_biryani"] = merge_presplit_and_iid([], dl_prawn, cap_iid=100)
    variant_split_map["other_rice_dishes"] = merge_presplit_and_iid([], dl_mm_rice + cc_jeera_only + hf_fried_rice, cap_iid=340)
    variant_split_map["other_food"] = merge_presplit_and_iid([], hf_other_food, cap_iid=360)

    var_dir = REPO_ROOT / "biryani_variant" / "data"
    var_summary = materialize_split_dir(var_dir, variant_split_map)
    var_audit = {
        "split_counts": var_summary,
        "prawn_biryani_downloaded": len(dl_prawn),
        "prawn_biryani_included": len(dl_prawn) >= 30,
        "missing_or_insufficient_classes": ([] if len(dl_prawn) >= 30 else ["prawn_biryani"]),
        "sources": [
            "IIIT-H How Does India Cook Biryani (120 YouTube videos, video-level split)",
            "Codatta/MM-Food-100K",
            "Wikimedia Commons (Creative Commons)",
            "rajistics/indian_food_images (fried_rice)",
            "bharat-raghunathan/indian-foods-dataset (other_food)",
        ],
    }
    (REPO_ROOT / "biryani_variant" / "dataset_manifest.json").write_text(json.dumps(var_audit, indent=2), encoding="utf-8")
    log(f"Prepared biryani_variant dataset: {var_summary}")

    # 4. Phase 4 Cooked Rice Variety Dataset (Strictly separating RAW vs COOKED!)
    # Verified regional cooked Basmati biryani styles vs cooked Seeraga Samba/Jeerakasala styles
    basmati_styles = {"hyderabadi", "awadhi", "kolkata", "mughlai", "kashmiri", "sindhi", "bombay"}
    samba_styles = {"ambur", "dindigul", "donne", "thalassery"}

    iith_basmati = [{**r, "pre_split": r["split"]} for r in iith_recs if r["regional_class"] in basmati_styles]
    iith_samba = [{**r, "pre_split": r["split"]} for r in iith_recs if r["regional_class"] in samba_styles]

    cc_basmati_cooked = download_pool_parallel(
        search_commons_images(["cooked basmati rice", "basmati rice pulao", "plain basmati rice"], target_count=120, exclude_terms=("raw", "dry", "uncooked", "field", "plant")),
        validator, limit=80, cache_subdir=pool_dir / "rice_basmati_cooked",
    )
    cc_samba_cooked = download_pool_parallel(
        search_commons_images(["seeraga samba biryani", "ambur biryani", "dindigul biryani", "thalassery biryani"], target_count=120),
        validator, limit=60, cache_subdir=pool_dir / "rice_samba_cooked",
    )
    dl_sona = download_pool_parallel(
        search_commons_images(["sona masoori cooked rice", "sona masoori rice"], target_count=40),
        validator, limit=40, cache_subdir=pool_dir / "rice_sona_probe",
    )
    dl_ponni = download_pool_parallel(
        search_commons_images(["ponni rice cooked", "boiled ponni rice"], target_count=40),
        validator, limit=40, cache_subdir=pool_dir / "rice_ponni_probe",
    )
    log(f"Audit cooked rice probes -> jeera={len(cc_jeera_only)}, basmati_cc={len(cc_basmati_cooked)}, samba_cc={len(cc_samba_cooked)}, sona_cooked_probe={len(dl_sona)}, ponni_cooked_probe={len(dl_ponni)}")

    cooked_map = {
        "basmati_cooked": merge_presplit_and_iid(sample_presplit_capped(iith_basmati, 280, 70, 80), cc_basmati_cooked, cap_iid=80),
        "seeraga_samba_cooked": merge_presplit_and_iid(sample_presplit_capped(iith_samba, 280, 70, 80), cc_samba_cooked, cap_iid=60),
        "other_cooked_rice": merge_presplit_and_iid([], dl_mm_rice + hf_fried_rice, cap_iid=240),
    }
    if len(cc_jeera_only) >= 25:
        cooked_map["jeera_rice"] = merge_presplit_and_iid([], cc_jeera_only, cap_iid=60)
    if len(dl_sona) >= 30:
        cooked_map["sona_masoori_cooked"] = merge_presplit_and_iid([], dl_sona, cap_iid=40)
    if len(dl_ponni) >= 30:
        cooked_map["ponni_cooked"] = merge_presplit_and_iid([], dl_ponni, cap_iid=40)

    cooked_dir = REPO_ROOT / "rice_variety" / "data_cooked"
    cooked_summary = materialize_split_dir(cooked_dir, cooked_map)
    missing_cooked = [name for name, cnt in [("jeera_rice", len(cc_jeera_only)), ("sona_masoori_cooked", len(dl_sona)), ("ponni_cooked", len(dl_ponni))] if cnt < (25 if name == "jeera_rice" else 30)]
    cooked_audit = {
        "split_counts": cooked_summary,
        "probe_counts": {
            "basmati_cc": len(cc_basmati_cooked),
            "seeraga_samba_cc": len(cc_samba_cooked),
            "jeera_rice": len(cc_jeera_only),
            "sona_masoori_cooked": len(dl_sona),
            "ponni_cooked": len(dl_ponni),
        },
        "missing_cooked_cultivar_datasets": missing_cooked,
        "note": "Raw milled grain dataset is NEVER mixed into cooked training or reported as cooked accuracy.",
    }
    (REPO_ROOT / "rice_variety" / "cooked_manifest.json").write_text(json.dumps(cooked_audit, indent=2), encoding="utf-8")
    log(f"Prepared cooked rice variety dataset: {cooked_summary} | missing={missing_cooked}")

    # 5. Raw Milled Grain isolated benchmark
    prepare_raw_milled_rice_benchmark()

    # 6. Curated Chicken Surface Appearance evaluation set across browning levels
    cands_chick_fry = search_commons_images(["fried chicken", "chicken 65", "chicken fry", "tandoori chicken"], target_count=40)
    dl_chick_eval = download_pool_parallel(cands_chick_fry, validator, limit=24, cache_subdir=REPO_ROOT / "chicken_eval" / "samples")
    log(f"Prepared Chicken surface appearance evaluation samples: {len(dl_chick_eval)}")


if __name__ == "__main__":
    main()
