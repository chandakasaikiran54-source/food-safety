"""Parallel zero-leakage frame extractor for IIIT-H 120-video Biryani dataset.

Reads ml/biryani/datasets/video_split_manifest.json and .cache/iith_meta metadata
from farzanashaju/how-does-india-cook-biryani, extracts serving/plating/final
dish frames per video using yt-dlp stream URLs + OpenCV seek, applies optical
quality + face rejection + perceptual dHash dedup, and writes clean train / val /
test images with strict video-level isolation.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

REPO_ROOT = Path(__file__).resolve().parent.parent
ML_BIRYANI_DIR = REPO_ROOT / "ml" / "biryani"
DATASETS_DIR = ML_BIRYANI_DIR / "datasets"
MANIFEST_PATH = DATASETS_DIR / "video_split_manifest.json"
HARVEST_MANIFEST_PATH = DATASETS_DIR / "harvest_manifest.json"
IITH_CACHE_ROOT = REPO_ROOT / ".cache" / "iith_meta"

sys.path.insert(0, str(ML_BIRYANI_DIR))
from config.biryani_config import IIITH_TO_CANONICAL  # noqa: E402
from preprocessing.quality_filter import FrameQualityFilter  # noqa: E402

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import yt_dlp  # noqa: E402

PRINT_LOCK = threading.Lock()


def log(msg: str) -> None:
    with PRINT_LOCK:
        print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def locate_iith_segmentation_dir() -> Path:
    matches = list(IITH_CACHE_ROOT.glob("*/video-segmentation/data"))
    if not matches:
        raise FileNotFoundError(
            f"IIIT-H segmentation metadata not found under {IITH_CACHE_ROOT}"
        )
    return matches[0]


def infer_protein_from_title(title: str) -> str:
    tl = title.lower()
    if any(w in tl for w in ("prawn", "shrimp", "jhinga", "chemmeen", "royyalu")):
        return "prawn_biryani"
    if any(w in tl for w in ("mutton", "lamb", "goat", "gosht", "मटन", "மட்டன்", "మటన్")):
        return "mutton_biryani"
    if any(w in tl for w in ("chicken", "murgh", "चिकन", "சிக்கன்", "చிகెన్", "కోడి")):
        return "chicken_biryani"
    if any(w in tl for w in ("egg biryani", "anda biryani", "muttai biryani")):
        return "egg_biryani"
    if any(w in tl for w in ("veg biryani", "vegetable biryani", "paneer biryani", "subz biryani", "kathal")):
        return "vegetable_biryani"
    if any(w in tl for w in ("beef", "kalyani")):
        return "beef_or_other_biryani"
    return "unknown_biryani"


def extract_candidate_timestamps(meta_dir: Path, duration_s: float) -> list[float]:
    timestamps: list[float] = []
    aligned_path = meta_dir / "aligned.json"
    if aligned_path.is_file():
        try:
            blocks = json.loads(aligned_path.read_text(encoding="utf-8"))
            serving_kw = ("serv", "plat", "garnish", "ready", "bowl", "layered", "dum", "finish")
            for blk in blocks:
                for ch in blk.get("aligned_chunks", []):
                    actions = " ".join(ch.get("actions", [])).lower()
                    ts_str = str(ch.get("timestamp", ""))
                    if "-" not in ts_str:
                        continue
                    try:
                        s_t, e_t = [float(x.strip()) for x in ts_str.split("-", 1)]
                    except Exception:
                        continue
                    if duration_s > 0 and e_t > duration_s:
                        continue
                    if any(k in actions for k in serving_kw):
                        mid = 0.5 * (s_t + e_t)
                        if mid >= 4.0:
                            timestamps.append(round(mid, 1))
        except Exception:
            pass

    # Always sample dense points from the final 28% of the video (plating / serving zone)
    dur = max(60.0, float(duration_s or 360.0))
    for frac in np.linspace(0.72, 0.96, 12):
        timestamps.append(round(float(dur * frac), 1))
    # Also sample opening finished-dish showcase (around 6s-18s if present)
    for t_open in (6.0, 10.0, 14.0):
        if t_open < dur * 0.25:
            timestamps.append(t_open)

    # Deduplicate timestamps within 2.5s while keeping late serving shots prioritized
    ordered: list[float] = []
    # Prioritize tail serving zone first, then aligned serving chunks
    seen = set()
    for t in sorted(timestamps, reverse=True):
        bucket = int(t // 2.5)
        if bucket not in seen and 4.0 <= t < dur - 2.0:
            seen.add(bucket)
            ordered.append(t)
    return ordered[:28]


def pix_sha256(bgr_img: np.ndarray) -> str:
    rgb = cv2.cvtColor(bgr_img, cv2.COLOR_BGR2RGB)
    h, w = rgb.shape[:2]
    return hashlib.sha256(f"{w}x{h}:".encode() + rgb.tobytes()).hexdigest()


def process_single_video(task: dict) -> dict:
    split_name = task["split"]
    cat_name = task["cat_name"]
    canon = task["canonical"]
    v_key = task["video_key"]
    url = task["url"]
    target_frames = task["target_frames"]
    out_dir = Path(task["out_dir"])
    meta_dir = Path(task["meta_dir"])

    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = f"{canon}_{v_key}_"
    existing = sorted(out_dir.glob(f"{prefix}*.jpg"))

    title = ""
    desc_path = meta_dir / "description.json"
    if desc_path.is_file():
        try:
            ddata = json.loads(desc_path.read_text(encoding="utf-8"))
            if isinstance(ddata, list) and ddata:
                title = str(ddata[0].get("title", ""))
        except Exception:
            pass

    protein = infer_protein_from_title(title)

    if len(existing) >= target_frames:
        records = []
        for ep in existing:
            im = cv2.imread(str(ep))
            if im is not None:
                records.append({
                    "rel_path": str(ep.relative_to(REPO_ROOT)).replace("\\", "/"),
                    "pix_hash": pix_sha256(im),
                    "split": split_name,
                    "regional_class": canon,
                    "video_id": f"{cat_name}/{v_key}",
                    "url": url,
                    "title": title,
                    "protein_class": protein,
                })
        return {
            "key": f"{split_name}/{canon}/{v_key}",
            "status": "cached",
            "saved": len(records),
            "records": records,
        }

    ydl_opts = {
        "quiet": True,
        "no_warnings": True,
        "js_runtimes": {"node": {}},
        "format": "bestvideo[height<=480]/best[height<=480]/best",
    }
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
        stream_url = info.get("url")
        duration_s = float(info.get("duration") or 360.0)
        if not title:
            title = str(info.get("title") or "")
            protein = infer_protein_from_title(title)
    except Exception as exc:
        return {
            "key": f"{split_name}/{canon}/{v_key}",
            "status": f"ytdlp_err:{str(exc)[:80]}",
            "saved": len(existing),
            "records": [],
        }

    if not stream_url:
        return {
            "key": f"{split_name}/{canon}/{v_key}",
            "status": "no_stream_url",
            "saved": len(existing),
            "records": [],
        }

    q_filter = FrameQualityFilter(
        blur_threshold=28.0,
        min_brightness=34.0,
        max_brightness=236.0,
        min_contrast=20.0,
        min_food_ratio=0.22,
        max_face_area_ratio=0.10,
        dup_hash_dist_threshold=8,
    )

    records = []
    for ep in existing:
        im = cv2.imread(str(ep))
        if im is not None:
            q_filter.seen_hashes.append(q_filter.compute_dhash(im))
            records.append({
                "rel_path": str(ep.relative_to(REPO_ROOT)).replace("\\", "/"),
                "pix_hash": pix_sha256(im),
                "split": split_name,
                "regional_class": canon,
                "video_id": f"{cat_name}/{v_key}",
                "url": url,
                "title": title,
                "protein_class": protein,
            })

    cand_ts = extract_candidate_timestamps(meta_dir, duration_s)
    cap = cv2.VideoCapture(stream_url)
    if not cap.isOpened():
        return {
            "key": f"{split_name}/{canon}/{v_key}",
            "status": "cap_open_failed",
            "saved": len(records),
            "records": records,
        }

    try:
        for t_sec in cand_ts:
            if len(records) >= target_frames:
                break
            cap.set(cv2.CAP_PROP_POS_MSEC, int(t_sec * 1000))
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            keep, _reason, _metrics = q_filter.evaluate_frame(frame)
            if not keep:
                continue
            # Ensure centered food crop fits clean resolution without black letterbox bars
            h, w = frame.shape[:2]
            if w > h * 1.45:
                margin = int((w - h * 1.25) / 2)
                if margin > 12:
                    frame = frame[:, margin : w - margin]
            out_path = out_dir / f"{canon}_{v_key}_{int(t_sec)}s.jpg"
            tmp_path = out_dir / f".tmp_{canon}_{v_key}_{int(t_sec)}.jpg"
            cv2.imwrite(str(tmp_path), frame, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            tmp_path.replace(out_path)
            records.append({
                "rel_path": str(out_path.relative_to(REPO_ROOT)).replace("\\", "/"),
                "pix_hash": pix_sha256(frame),
                "split": split_name,
                "regional_class": canon,
                "video_id": f"{cat_name}/{v_key}",
                "url": url,
                "title": title,
                "protein_class": protein,
            })
    finally:
        cap.release()

    return {
        "key": f"{split_name}/{canon}/{v_key}",
        "status": "ok",
        "saved": len(records),
        "records": records,
    }


def main() -> None:
    seg_dir = locate_iith_segmentation_dir()
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    splits = manifest["splits"]
    vmanifest = manifest["video_manifest"]

    # Clear tiny sparse placeholders (< 10 frames total) ONLY if named differently; keep valid *_s.jpg files
    tasks: list[dict] = []
    seen_urls: set[str] = set()
    for split_name, target_n in (("train", 14), ("validation", 14), ("test", 14)):
        for cat_name, v_keys in splits[split_name].items():
            canon = IIITH_TO_CANONICAL.get(cat_name, cat_name)
            out_dir = DATASETS_DIR / split_name / canon
            # Remove old test extraction placeholders from previous incomplete run so naming is consistent
            if out_dir.is_dir():
                for old in list(out_dir.glob("*.jpg")):
                    if not re.match(rf"^{re.escape(canon)}_video\d+_\d+s\.jpg$", old.name):
                        old.unlink(missing_ok=True)
            for v_key in v_keys:
                vinfo = vmanifest.get(cat_name, {}).get(v_key, {})
                url = vinfo.get("url", "")
                if not url or url in seen_urls or vinfo.get("duplicate_of_assigned_url"):
                    continue
                seen_urls.add(url)
                tasks.append({
                    "split": split_name,
                    "cat_name": cat_name,
                    "canonical": canon,
                    "video_key": v_key,
                    "url": url,
                    "target_frames": target_n,
                    "out_dir": str(out_dir),
                    "meta_dir": str(seg_dir / cat_name / v_key),
                })

    log(f"Scheduled {len(tasks)} unique IIIT-H videos for frame extraction across 12 regional biryani styles.")
    all_records: list[dict] = []
    errors: list[str] = []
    done = 0

    with ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(process_single_video, t) for t in tasks]
        for fut in as_completed(futs):
            res = fut.result()
            done += 1
            all_records.extend(res["records"])
            if res["status"] not in ("ok", "cached"):
                errors.append(f"{res['key']} -> {res['status']} (saved={res['saved']})")
            if done % 10 == 0 or done == len(tasks):
                log(f"Progress: {done}/{len(tasks)} videos | total frames retained: {len(all_records)}")

    # Summary counts
    by_split: dict[str, dict[str, int]] = {"train": {}, "validation": {}, "test": {}}
    protein_counts: dict[str, int] = {}
    for r in all_records:
        sp = r["split"]
        rc = r["regional_class"]
        pr = r["protein_class"]
        by_split[sp][rc] = by_split[sp].get(rc, 0) + 1
        protein_counts[pr] = protein_counts.get(pr, 0) + 1

    summary = {
        "total_videos_scheduled": len(tasks),
        "total_frames_retained": len(all_records),
        "split_class_counts": by_split,
        "protein_frame_counts": protein_counts,
        "video_errors": errors,
        "records": all_records,
    }
    tmp_m = HARVEST_MANIFEST_PATH.with_suffix(".json.tmp")
    tmp_m.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    tmp_m.replace(HARVEST_MANIFEST_PATH)
    log(f"Saved harvest manifest -> {HARVEST_MANIFEST_PATH}")
    log(f"Split counts: {json.dumps(by_split)}")
    log(f"Protein counts: {json.dumps(protein_counts)}")
    if errors:
        log(f"Video warnings ({len(errors)}): {errors[:10]}")


if __name__ == "__main__":
    main()
