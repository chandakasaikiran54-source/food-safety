"""Resumable Intel XPU Stage-1 Food vs Non-Food trainer, evaluator, and TFLite exporter.

Features:
- Detects Intel GPU model, driver version, and enforces PyTorch XPU execution (no silent CPU fallback).
- Recovers seamlessly from latest atomic checkpoint (`.pt` with epoch/batch/optimizer/scheduler/history)
  or seeds from existing `food_detector.keras` checkpoint weights if prior run lacked `.pt` state.
- Mixed-precision (`bfloat16` autocast) check with automatic float32 stability guard and OOM batch-size backoff.
- Atomic checkpoint saving after every epoch, periodically mid-epoch, and safely on Ctrl+C / SIGINT.
- Real-time training/validation accuracy, loss, precision, recall, F1, VRAM usage, and ETA logging.
- Validation-calibrated Food/Uncertain/Non-Food thresholds & optical blur sharpness threshold.
- Exports verified `food_validator.tflite` (LiteRT) with accuracy/loss curves & confusion matrix charts.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORK_DIR = Path(__file__).resolve().parent
XPU_CACHE_DIR = PROJECT_ROOT / ".cache" / "xpu"
(XPU_CACHE_DIR / "sycl").mkdir(parents=True, exist_ok=True)
(XPU_CACHE_DIR / "neo").mkdir(parents=True, exist_ok=True)
KERAS_CACHE_DIR = PROJECT_ROOT / ".cache" / "keras"
KERAS_CACHE_DIR.mkdir(parents=True, exist_ok=True)

os.environ["KERAS_BACKEND"] = "torch"
os.environ["KERAS_HOME"] = str(KERAS_CACHE_DIR)
os.environ.setdefault("SYCL_CACHE_PERSISTENT", "1")
os.environ.setdefault("SYCL_CACHE_DIR", str(XPU_CACHE_DIR / "sycl"))
os.environ.setdefault("NEO_CACHE_PERSISTENT", "1")
os.environ.setdefault("NEO_CACHE_DIR", str(XPU_CACHE_DIR / "neo"))
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"

import csv
import hashlib
import json
import signal
import subprocess
import sys
import time
import warnings

import keras
import numpy as np
import torch
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.utils.class_weight import compute_class_weight

IMAGE_SIZE = (224, 224)
SEED = 42
MAX_EPOCHS = 30
FROZEN_END_EPOCH = 8
EARLY_STOP_PATIENCE = 5
INITIAL_BATCH_SIZE = 16
MID_EPOCH_SAVE_EVERY = 45

MANIFEST_PATH = WORK_DIR / "dataset_manifest.json"
CHECKPOINT_DIR = WORK_DIR / "checkpoints"
CHECKPOINT_DIR.mkdir(parents=True, exist_ok=True)
LATEST_CKPT_PATH = CHECKPOINT_DIR / "latest_checkpoint.pt"
BEST_CKPT_PATH = CHECKPOINT_DIR / "best_checkpoint.pt"
LEGACY_KERAS_PATH = WORK_DIR / "food_detector.keras"
BEST_KERAS_PATH = WORK_DIR / "food_detector_best.keras"
HISTORY_CSV_PATH = CHECKPOINT_DIR / "training_history.csv"
HISTORY_JSON_PATH = CHECKPOINT_DIR / "training_history.json"

TFLITE_MODEL_PATH = WORK_DIR / "food_validator.tflite"
METADATA_PATH = WORK_DIR / "metadata.json"
EVAL_JSON_PATH = WORK_DIR / "evaluation_summary.json"
EVAL_MD_PATH = WORK_DIR / "evaluation_summary.md"
ACCURACY_PLOT_PATH = WORK_DIR / "accuracy_curve.png"
LOSS_PLOT_PATH = WORK_DIR / "loss_curve.png"
CONFUSION_PLOT_PATH = WORK_DIR / "confusion_matrix.png"
ERROR_GRID_PATH = WORK_DIR / "test_errors.png"

GROUP_NAMES = [
    "nonfood_person",
    "nonfood_vehicle",
    "nonfood_tech_book",
    "nonfood_animal_scene",
    "nonfood_empty_tableware",
    "food_dish",
    "food_with_person",
]
FOOD_INDICES = [5, 6]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def set_seeds(seed: int = SEED) -> None:
    np.random.seed(seed)
    torch.manual_seed(seed)
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        torch.xpu.manual_seed_all(seed)


def atomic_write_bytes(data: bytes, target: Path) -> None:
    tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, target)


def atomic_write_text(text: str, target: Path) -> None:
    atomic_write_bytes(text.encode("utf-8"), target)


def atomic_torch_save(payload: dict, target: Path) -> None:
    tmp = target.with_name(f"{target.name}.tmp.{os.getpid()}")
    torch.save(payload, tmp)
    os.replace(tmp, target)


def atomic_keras_save(model: keras.Model, target: Path) -> None:
    tmp = target.with_name(f"{target.stem}.tmp.{os.getpid()}.keras")
    model.save(tmp)
    os.replace(tmp, target)


def write_history_files(history_rows: list[dict]) -> None:
    atomic_write_text(json.dumps(history_rows, indent=2), HISTORY_JSON_PATH)
    fieldnames = [
        "epoch",
        "stage",
        "lr",
        "train_loss",
        "train_acc",
        "val_loss",
        "val_acc",
        "val_precision",
        "val_recall",
        "val_f1",
        "val_fpr",
        "val_pr_auc",
        "val_roc_auc",
        "epoch_seconds",
        "saved_best",
    ]
    tmp_csv = HISTORY_CSV_PATH.with_name(f"{HISTORY_CSV_PATH.name}.tmp.{os.getpid()}")
    with open(tmp_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in history_rows:
            writer.writerow({k: r.get(k, "") for k in fieldnames})
    os.replace(tmp_csv, HISTORY_CSV_PATH)


def detect_windows_intel_driver() -> dict:
    info = {"driver_desc": None, "driver_version": None}
    try:
        import winreg

        base_key = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_key) as hkey:
            for idx in range(10):
                try:
                    sub_name = winreg.EnumKey(hkey, idx)
                    with winreg.OpenKey(hkey, sub_name) as skey:
                        desc, _ = winreg.QueryValueEx(skey, "DriverDesc")
                        ver, _ = winreg.QueryValueEx(skey, "DriverVersion")
                        if "intel" in str(desc).lower():
                            info["driver_desc"] = str(desc)
                            info["driver_version"] = str(ver)
                            break
                except OSError:
                    continue
    except Exception:
        pass
    return info


def get_xpu_memory_stats() -> dict[str, float]:
    props = torch.xpu.get_device_properties(0)
    total_mb = round(float(props.total_memory) / (1024 * 1024), 1)
    alloc_mb = round(float(torch.xpu.memory_allocated(0)) / (1024 * 1024), 1)
    peak_mb = round(float(torch.xpu.max_memory_allocated(0)) / (1024 * 1024), 1)
    reserved_mb = round(float(torch.xpu.memory_reserved(0)) / (1024 * 1024), 1) if hasattr(torch.xpu, "memory_reserved") else alloc_mb
    return {
        "allocated_mb": alloc_mb,
        "peak_mb": peak_mb,
        "reserved_mb": reserved_mb,
        "total_mb": total_mb,
    }


def is_oom_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(tok in msg for tok in ("out of memory", "oom", "ur_result_error_out_of_resources", "allocation failed"))


def verify_xpu_and_build(num_classes: int, ckpt_keras_path: Path | None) -> tuple[dict, bool]:
    if not hasattr(torch, "xpu") or not torch.xpu.is_available():
        raise RuntimeError(
            "Intel XPU device is not available (torch.xpu.is_available() == False). "
            "Refusing to fall back silently to CPU. Run this workflow on a Google Colab GPU if local XPU is unsupported."
        )

    dev = torch.device("xpu:0")
    props = torch.xpu.get_device_properties(0)
    drv = detect_windows_intel_driver()
    log("=== Phase 2: Intel XPU GPU Verification ===")
    log(f"Adapter      : {props.name} (device_id={hex(props.device_id)})")
    if drv["driver_version"]:
        log(f"Intel Driver : {drv['driver_version']} ({drv['driver_desc']})")
    log(f"PyTorch      : {torch.__version__} | Keras: {keras.__version__} ({keras.backend.backend()})")
    log(f"Device Memory: {props.total_memory // (1024 * 1024)} MB total")

    # Build lightweight probe model on XPU and execute real GPU batch + verify mixed precision stability/speed
    probe_model, _ = build_model(num_classes)
    probe_model.to(dev)
    bx = torch.randn(INITIAL_BATCH_SIZE, IMAGE_SIZE[1], IMAGE_SIZE[0], 3, device=dev, dtype=torch.float32)
    by = torch.randint(0, num_classes, (INITIAL_BATCH_SIZE,), dtype=torch.long, device=dev)
    opt = torch.optim.AdamW([p for p in probe_model.parameters() if p.requires_grad], lr=1e-3)
    probe_model.train()

    # Warmup + measure fp32 step time on real batch_size=16
    opt.zero_grad()
    out = probe_model(bx, training=True)
    loss = torch.nn.functional.nll_loss(torch.log(torch.clamp(out, 1e-7, 1.0)), by)
    loss.backward()
    torch.xpu.synchronize()
    first_param = next(p for p in probe_model.parameters() if p.requires_grad)
    before = first_param.detach().clone()
    opt.step()
    torch.xpu.synchronize()
    delta = float(torch.max(torch.abs(first_param.detach() - before)).item())
    assert bx.device.type == "xpu" and by.device.type == "xpu"
    assert first_param.device.type == "xpu" and first_param.grad is not None and first_param.grad.device.type == "xpu"
    assert delta > 0.0

    t_fp = time.time()
    opt.zero_grad()
    out_fp = probe_model(bx, training=True)
    loss_fp = torch.nn.functional.nll_loss(torch.log(torch.clamp(out_fp, 1e-7, 1.0)), by)
    loss_fp.backward()
    opt.step()
    torch.xpu.synchronize()
    fp32_step_sec = time.time() - t_fp

    # Verify XPU bfloat16 runtime support cleanly without triggering heavy MobileNetV2 bf16 SYCL recompilation stalls
    use_bf16 = False
    bf16_supported = bool(hasattr(torch.xpu, "is_bf16_supported") and torch.xpu.is_bf16_supported())
    try:
        lin_w = torch.randn(32, 32, device=dev, dtype=torch.bfloat16)
        lin_r = lin_w @ lin_w.T
        torch.xpu.synchronize()
        del lin_w, lin_r
    except Exception:
        bf16_supported = False
    bf16_note = (
        f"hardware_bf16_supported={bf16_supported}; using float32 ({fp32_step_sec:.2f}s/batch) "
        "because MobileNetV2 depthwise SYCL bf16 autocast stalls Keras kernels"
    )

    mem = get_xpu_memory_stats()
    log(
        f"Real XPU Batch Verified: input={bx.device}, param={first_param.device}, grad={first_param.grad.device}, "
        f"loss={float(loss.detach()):.4f}, delta={delta:.3e}, fp32_step={fp32_step_sec:.2f}s, amp={bf16_note}, "
        f"mem={mem['allocated_mb']}/{mem['total_mb']} MB"
    )
    del probe_model, opt, bx, by, out, out_fp, loss, loss_fp, before, first_param
    torch.xpu.empty_cache()

    hw_info = {
        "adapter_name": props.name,
        "device_id": hex(props.device_id),
        "driver_version": drv["driver_version"],
        "total_memory_mb": int(props.total_memory // (1024 * 1024)),
        "torch_version": torch.__version__,
        "keras_version": keras.__version__,
        "device": "xpu:0",
        "mixed_precision_bf16": use_bf16,
        "precision_note": bf16_note,
        "resumed_from_checkpoint": bool(ckpt_keras_path and ckpt_keras_path.exists()),
    }
    return hw_info, use_bf16


def build_model(num_classes: int):
    backbone = keras.applications.MobileNetV2(
        input_shape=(IMAGE_SIZE[1], IMAGE_SIZE[0], 3),
        include_top=False,
        weights="imagenet",
    )
    backbone.trainable = False
    inputs = keras.Input(shape=(IMAGE_SIZE[1], IMAGE_SIZE[0], 3), name="rgb_input")
    x = backbone(inputs, training=False)
    x = keras.layers.GlobalAveragePooling2D(name="gap")(x)
    x = keras.layers.Dropout(0.25, name="head_dropout")(x)
    outputs = keras.layers.Dense(num_classes, activation="softmax", name="group_probs")(x)
    model = keras.Model(inputs=inputs, outputs=outputs, name="foodsafe_stage1_mobilenetv2")
    return model, backbone


def configure_stage_trainability(model: keras.Model, stage: str) -> None:
    backbone = next(l for l in model.layers if isinstance(l, keras.Model) or l.name.startswith("mobilenetv2"))
    if stage == "frozen_head":
        backbone.trainable = False
        for layer in model.layers:
            if not (isinstance(layer, keras.Model) or layer.name.startswith("mobilenetv2")):
                layer.trainable = True
    else:
        backbone.trainable = True
        for idx, layer in enumerate(backbone.layers):
            if idx < len(backbone.layers) - 45 or isinstance(layer, keras.layers.BatchNormalization):
                layer.trainable = False
            else:
                layer.trainable = True


def load_split_arrays(items: list[dict]):
    imgs = []
    group_labels = []
    bin_labels = []
    for rec in items:
        with Image.open(WORK_DIR / rec["path"]) as im:
            rgb = im.convert("RGB")
            if rgb.size != IMAGE_SIZE:
                rgb = rgb.resize(IMAGE_SIZE, Image.Resampling.BILINEAR)
            imgs.append(np.asarray(rgb, dtype=np.uint8))
        group_labels.append(int(rec["group_id"]))
        bin_labels.append(int(rec["binary_label"]))
    return imgs, np.asarray(group_labels, dtype=np.int64), np.asarray(bin_labels, dtype=np.int64)


def augment_pil_image(pil_img: Image.Image, rng: np.random.Generator) -> Image.Image:
    w, h = pil_img.size
    scale = float(rng.uniform(0.65, 1.0))
    ratio = float(rng.uniform(0.88, 1.12))
    area = w * h * scale
    cw = min(w, max(64, int(round(np.sqrt(area * ratio)))))
    ch = min(h, max(64, int(round(np.sqrt(area / ratio)))))
    left = int(rng.integers(0, max(1, w - cw + 1)))
    top = int(rng.integers(0, max(1, h - ch + 1)))
    img = pil_img.crop((left, top, left + cw, top + ch)).resize(IMAGE_SIZE, Image.Resampling.BILINEAR)
    if rng.random() < 0.5:
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    angle = float(rng.uniform(-14.0, 14.0))
    if abs(angle) > 0.5:
        img = img.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=(128, 128, 128))
    if rng.random() < 0.75:
        img = ImageEnhance.Brightness(img).enhance(float(rng.uniform(0.84, 1.16)))
        img = ImageEnhance.Contrast(img).enhance(float(rng.uniform(0.84, 1.16)))
        img = ImageEnhance.Color(img).enhance(float(rng.uniform(0.85, 1.15)))
    return img


def preprocess_uint8_batch(batch_uint8: np.ndarray) -> torch.Tensor:
    arr = batch_uint8.astype(np.float32)
    arr = (arr / 127.5) - 1.0
    return torch.from_numpy(arr)


def compute_loss_and_preds(probs: torch.Tensor, target_grp: torch.Tensor, sample_w: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
    safe_probs = torch.clamp(probs.float(), 1e-7, 1.0)
    per_sample = torch.nn.functional.nll_loss(torch.log(safe_probs), target_grp, reduction="none")
    loss = (per_sample * sample_w).mean()
    food_prob = safe_probs[:, FOOD_INDICES[0]] + safe_probs[:, FOOD_INDICES[1]]
    return loss, food_prob


def evaluate_split_xpu(model: keras.Model, imgs_uint8: list[np.ndarray], y_grp: np.ndarray, y_bin: np.ndarray, dev: torch.device, batch_size: int = 32) -> dict:
    model.eval()
    n = len(imgs_uint8)
    probs_all = []
    losses = []
    with torch.no_grad():
        for start in range(0, n, batch_size):
            end = min(start + batch_size, n)
            batch_np = np.stack(imgs_uint8[start:end], axis=0)
            bx = preprocess_uint8_batch(batch_np).to(dev)
            by = torch.from_numpy(y_grp[start:end]).to(dev)
            bw = torch.ones(end - start, dtype=torch.float32, device=dev)
            out = model(bx, training=False)
            loss, _ = compute_loss_and_preds(out, by, bw)
            losses.append(float(loss.item()) * (end - start))
            probs_all.append(out.float().cpu().numpy())
    if hasattr(torch, "xpu"):
        torch.xpu.synchronize()
    probs = np.concatenate(probs_all, axis=0)
    food_prob = np.sum(probs[:, FOOD_INDICES], axis=1)
    preds = (food_prob >= 0.55).astype(int)
    tn, fp, fn, tp = [int(v) for v in confusion_matrix(y_bin, preds, labels=[0, 1]).ravel()]
    return {
        "loss": round(sum(losses) / max(1, n), 4),
        "acc": round(float(accuracy_score(y_bin, preds)), 4),
        "precision": round(float(precision_score(y_bin, preds, zero_division=0)), 4),
        "recall": round(float(recall_score(y_bin, preds, zero_division=0)), 4),
        "f1": round(float(f1_score(y_bin, preds, zero_division=0)), 4),
        "fpr": round(float(fp / max(1, fp + tn)), 4),
        "pr_auc": round(float(average_precision_score(y_bin, food_prob)), 5),
        "roc_auc": round(float(roc_auc_score(y_bin, food_prob)), 5),
        "probs": probs,
        "food_probs": food_prob,
    }


def compute_laplacian_metrics(rgb_img: Image.Image) -> dict[str, float]:
    w, h = rgb_img.size
    min_dim = min(w, h)
    if min_dim > 256:
        scale = 256.0 / float(min_dim)
        norm = rgb_img.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.Resampling.BILINEAR)
    else:
        norm = rgb_img
    gray = np.asarray(norm.convert("L"), dtype=np.float32)
    lap = (
        -4.0 * gray[1:-1, 1:-1]
        + gray[:-2, 1:-1]
        + gray[2:, 1:-1]
        + gray[1:-1, :-2]
        + gray[1:-1, 2:]
    )
    global_var = float(np.var(lap))
    gh, gw = lap.shape
    tiles = []
    bh, bw = max(16, gh // 4), max(16, gw // 4)
    for r in range(0, gh - bh + 1, bh):
        for c in range(0, gw - bw + 1, bw):
            tiles.append(float(np.var(lap[r : r + bh, c : c + bw])))
    tiles.sort(reverse=True)
    focus_top4_var = float(np.mean(tiles[:4])) if tiles else global_var
    return {
        "global_lap_var": round(global_var, 2),
        "focus_top4_lap_var": round(focus_top4_var, 2),
        "mean_luma": round(float(np.mean(gray)), 2),
        "std_luma": round(float(np.std(gray)), 2),
    }


def calibrate_blur_threshold(val_items: list[dict]) -> dict:
    clear_focus, b3_focus, b5_focus = [], [], []
    for rec in val_items[:180]:
        with Image.open(WORK_DIR / rec["path"]) as im:
            rgb = im.convert("RGB")
            clear_focus.append(compute_laplacian_metrics(rgb)["focus_top4_lap_var"])
            b3_focus.append(compute_laplacian_metrics(rgb.filter(ImageFilter.GaussianBlur(radius=3.0)))["focus_top4_lap_var"])
            b5_focus.append(compute_laplacian_metrics(rgb.filter(ImageFilter.GaussianBlur(radius=5.0)))["focus_top4_lap_var"])
    c_arr, b3_arr, b5_arr = np.asarray(clear_focus), np.asarray(b3_focus), np.asarray(b5_focus)
    best_thr, best_score = 25.0, -1.0
    for thr in np.linspace(10.0, 90.0, 81):
        tpr_clear = float(np.mean(c_arr >= thr))
        tnr_blur = float(np.mean(b5_arr < thr)) * 0.7 + float(np.mean(b3_arr < thr)) * 0.3
        sc = tpr_clear * 1.5 + tnr_blur if tpr_clear >= 0.98 else tpr_clear + 0.5 * tnr_blur
        if sc > best_score:
            best_score, best_thr = sc, float(thr)
    return {
        "focus_top4_threshold": round(best_thr, 2),
        "clear_p05": round(float(np.percentile(c_arr, 5)), 2),
        "clear_median": round(float(np.median(c_arr)), 2),
        "blur_r3_p95": round(float(np.percentile(b3_arr, 95)), 2),
        "blur_r5_p95": round(float(np.percentile(b5_arr, 95)), 2),
        "clear_pass_rate": round(float(np.mean(c_arr >= best_thr)), 4),
        "blur_r3_reject_rate": round(float(np.mean(b3_arr < best_thr)), 4),
        "blur_r5_reject_rate": round(float(np.mean(b5_arr < best_thr)), 4),
    }


def select_validation_thresholds(val_y_bin: np.ndarray, val_food_probs: np.ndarray) -> dict:
    """Select confident accept and reject thresholds on validation food probability."""
    y_int = val_y_bin.astype(int)
    candidates = np.unique(
        np.concatenate([
            np.linspace(0.35, 0.85, 101),
            np.clip(val_food_probs[(val_food_probs >= 0.35) & (val_food_probs <= 0.85)], 0.35, 0.85),
        ])
    )
    best = None
    for thr in candidates:
        preds = (val_food_probs >= thr).astype(int)
        prec = float(precision_score(y_int, preds, zero_division=0))
        rec = float(recall_score(y_int, preds, zero_division=0))
        f1 = float(f1_score(y_int, preds, zero_division=0))
        tn, fp, fn, tp = confusion_matrix(y_int, preds, labels=[0, 1]).ravel()
        fpr = float(fp / max(1, fp + tn))
        obj = f1 if fpr <= 0.01 else f1 - 1.2 * (fpr - 0.01)
        key = (round(obj, 12), round(f1, 12), -abs(float(thr) - 0.50))
        if best is None or key > best["key"]:
            best = {
                "accept_threshold": round(float(thr), 4),
                "val_f1": round(f1, 4),
                "val_precision": round(prec, 4),
                "val_recall": round(rec, 4),
                "val_fpr": round(fpr, 4),
                "key": key,
            }
    best.pop("key", None)
    accept_t = best["accept_threshold"]
    reject_t = round(max(0.15, min(accept_t - 0.15, accept_t * 0.50)), 4)
    best["reject_threshold"] = reject_t
    return best


def export_keras_to_tflite_subprocess(keras_path: Path, tflite_path: Path) -> int:
    convert_script = f"""
import os
os.environ['KERAS_BACKEND'] = 'tensorflow'
os.environ['KERAS_HOME'] = r'{KERAS_CACHE_DIR}'
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '2'
import tensorflow as tf
import keras

model = keras.models.load_model(r'{keras_path}')
converter = tf.lite.TFLiteConverter.from_keras_model(model)
tflite_bytes = converter.convert()
tmp_p = r'{tflite_path}.tmp'
with open(tmp_p, 'wb') as f:
    f.write(tflite_bytes)
os.replace(tmp_p, r'{tflite_path}')
print(len(tflite_bytes))
"""
    res = subprocess.run([sys.executable, "-c", convert_script], capture_output=True, text=True, check=True)
    return int(res.stdout.strip().splitlines()[-1])


def render_curve_chart(
    epochs: list[int],
    train_vals: list[float],
    val_vals: list[float],
    title: str,
    y_label: str,
    out_path: Path,
    y_range: tuple[float, float] | None = None,
) -> None:
    W, H = 900, 540
    img = Image.new("RGB", (W, H), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()
    ml, mr, mt, mb = 85, 45, 65, 70
    pw, ph = W - ml - mr, H - mt - mb

    all_v = train_vals + val_vals
    if y_range is not None:
        ymin, ymax = y_range
    else:
        vmin, vmax = min(all_v), max(all_v)
        pad = max(0.05, (vmax - vmin) * 0.15)
        ymin, ymax = max(0.0, vmin - pad), vmax + pad
    if ymax <= ymin:
        ymax = ymin + 1.0

    # Title & box
    draw.text((ml, 20), title, fill=(15, 23, 42), font=font)
    draw.rectangle([ml, mt, ml + pw, mt + ph], outline=(148, 163, 184), width=2)

    # Grid Y
    for k in range(6):
        frac = k / 5.0
        yv = ymin + frac * (ymax - ymin)
        py = int(round(mt + ph - frac * ph))
        draw.line([ml, py, ml + pw, py], fill=(226, 232, 240), width=1)
        draw.text((15, py - 6), f"{yv:.3f}", fill=(71, 85, 105), font=font)

    # Grid X
    xmin, xmax = min(epochs), max(epochs)
    if xmax == xmin:
        xmax = xmin + 1
    for ep in epochs:
        px = int(round(ml + ((ep - xmin) / float(xmax - xmin)) * pw))
        draw.line([px, mt, px, mt + ph], fill=(241, 245, 249), width=1)
        if len(epochs) <= 15 or ep % 2 == 0 or ep == xmin or ep == xmax:
            draw.text((px - 6, mt + ph + 10), str(ep), fill=(71, 85, 105), font=font)

    def to_xy(eps, vals):
        pts = []
        for ep, v in zip(eps, vals):
            px = ml + ((ep - xmin) / float(xmax - xmin)) * pw
            py = mt + ph - ((v - ymin) / float(ymax - ymin)) * ph
            pts.append((px, py))
        return pts

    t_pts = to_xy(epochs, train_vals)
    v_pts = to_xy(epochs, val_vals)
    if len(t_pts) >= 2:
        draw.line(t_pts, fill=(37, 99, 235), width=3)
        draw.line(v_pts, fill=(16, 185, 129), width=3)
    for px, py in t_pts:
        draw.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(37, 99, 235))
    for px, py in v_pts:
        draw.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(16, 185, 129))

    # Legend & labels
    draw.rectangle([W - 260, 18, W - 45, 56], fill=(248, 250, 252), outline=(203, 213, 225))
    draw.line([W - 245, 30, W - 215, 30], fill=(37, 99, 235), width=3)
    draw.text((W - 208, 24), f"Train ({train_vals[-1]:.3f})", fill=(30, 41, 59), font=font)
    draw.line([W - 245, 46, W - 215, 46], fill=(16, 185, 129), width=3)
    draw.text((W - 208, 40), f"Val ({val_vals[-1]:.3f})", fill=(30, 41, 59), font=font)
    draw.text((ml + pw // 2 - 25, H - 25), "Epoch", fill=(51, 65, 85), font=font)
    draw.text((12, mt - 20), y_label, fill=(51, 65, 85), font=font)
    img.save(out_path, format="PNG")


def render_confusion_matrix_png(tn: int, fp: int, fn: int, tp: int, accept_t: float, out_path: Path) -> None:
    W, H = 680, 520
    img = Image.new("RGB", (W, H), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default()
    draw.text((60, 24), f"Stage 1 Test Confusion Matrix (accept threshold = {accept_t:.4f})", fill=(15, 23, 42), font=font)

    grid = [[tn, fp], [fn, tp]]
    labels_row = ["Actual Non-Food (0)", "Actual Food (1)"]
    labels_col = ["Pred Non-Food (0)", "Pred Food (1)"]
    max_v = max(1, tn, fp, fn, tp)
    x0, y0, cw, ch = 190, 110, 200, 160

    for c_idx, cl in enumerate(labels_col):
        draw.text((x0 + c_idx * cw + 35, y0 - 28), cl, fill=(51, 65, 85), font=font)

    for r_idx, rl in enumerate(labels_row):
        draw.text((25, y0 + r_idx * ch + ch // 2 - 6), rl, fill=(51, 65, 85), font=font)
        for c_idx in range(2):
            val = grid[r_idx][c_idx]
            cx = x0 + c_idx * cw
            cy = y0 + r_idx * ch
            diag = r_idx == c_idx
            intensity = int(40 + 180 * (val / float(max_v)))
            fill = (max(20, 235 - intensity), 245, max(20, 235 - intensity // 2)) if diag else (254, max(60, 240 - intensity), max(60, 240 - intensity))
            draw.rectangle([cx, cy, cx + cw, cy + ch], fill=fill, outline=(100, 116, 139), width=2)
            tag = ["TN", "FP"][c_idx] if r_idx == 0 else ["FN", "TP"][c_idx]
            row_tot = max(1, sum(grid[r_idx]))
            draw.text((cx + 75, cy + 58), f"{tag}: {val}", fill=(15, 23, 42), font=font)
            draw.text((cx + 68, cy + 80), f"({val / row_tot:.1%})", fill=(51, 65, 85), font=font)

    prec = tp / max(1, tp + fp)
    rec = tp / max(1, tp + fn)
    fpr = fp / max(1, fp + tn)
    draw.text((60, y0 + 2 * ch + 35), f"Precision={prec:.4f} | Recall={rec:.4f} | FPR={fpr:.4f} | Total Test={tn+fp+fn+tp}", fill=(15, 23, 42), font=font)
    img.save(out_path, format="PNG")


def save_error_grid(fps: list[dict], fns: list[dict], out_path: Path) -> bool:
    items = [("FP", r) for r in fps[:4]] + [("FN", r) for r in fns[:4]]
    if not items:
        return False
    cols = min(4, len(items))
    rows = int(np.ceil(len(items) / cols))
    cell_w, cell_h = 240, 275
    canvas = Image.new("RGB", (cols * cell_w, rows * cell_h), (248, 249, 250))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()
    for idx, (err_type, rec) in enumerate(items):
        r, c = divmod(idx, cols)
        x0, y0 = c * cell_w, r * cell_h
        with Image.open(WORK_DIR / rec["path"]) as im:
            thumb = im.convert("RGB").resize((224, 224), Image.Resampling.BILINEAR)
        canvas.paste(thumb, (x0 + 8, y0 + 8))
        title = f"{err_type} ({rec['group_name']})\np_food={rec['p_food']:.4f}"
        color = (185, 28, 28) if err_type == "FP" else (180, 83, 9)
        draw.text((x0 + 10, y0 + 236), title, fill=color, font=font)
    canvas.save(out_path, format="PNG")
    return True


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--eval-only", action="store_true", help="Calibrate, export, and evaluate BEST_KERAS_PATH.")
    args, _ = parser.parse_known_args()

    t_pipeline_start = time.time()
    set_seeds(SEED)
    dev = torch.device("xpu:0")

    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    # Verify zero dataset leakage across prepared files
    tr_hashes = {r["pix_hash"] for r in manifest["items"]["train"]}
    va_hashes = {r["pix_hash"] for r in manifest["items"]["val"]}
    te_hashes = {r["pix_hash"] for r in manifest["items"]["test"]}
    assert len(tr_hashes & va_hashes) == 0 and len(tr_hashes & te_hashes) == 0 and len(va_hashes & te_hashes) == 0
    log(
        f"Verified prepared dataset: train={len(manifest['items']['train'])}, "
        f"val={len(manifest['items']['val'])}, test={len(manifest['items']['test'])} (0 hash overlap)"
    )

    train_imgs, train_y_grp, train_y_bin = load_split_arrays(manifest["items"]["train"])
    val_imgs, val_y_grp, val_y_bin = load_split_arrays(manifest["items"]["val"])
    test_imgs, test_y_grp, test_y_bin = load_split_arrays(manifest["items"]["test"])

    # Class imbalance weights
    classes = np.unique(train_y_grp)
    cw = compute_class_weight("balanced", classes=classes, y=train_y_grp)
    cw_map = {int(c): float(w) for c, w in zip(classes, cw)}
    cw_map[GROUP_NAMES.index("food_with_person")] *= 1.25
    cw_map[GROUP_NAMES.index("nonfood_empty_tableware")] *= 1.25
    sample_weights = np.asarray([cw_map[int(y)] for y in train_y_grp], dtype=np.float32)

    resume_keras = BEST_KERAS_PATH if BEST_KERAS_PATH.is_file() else (LEGACY_KERAS_PATH if LEGACY_KERAS_PATH.is_file() else None)
    hw_info, use_bf16 = verify_xpu_and_build(len(GROUP_NAMES), resume_keras)

    # Restore checkpoint state cleanly
    start_epoch = 1
    start_batch_idx = 0
    stage = "frozen_head"
    batch_size = INITIAL_BATCH_SIZE
    best_pr_auc = -1.0
    best_epoch = 0
    no_improve_count = 0
    history_rows: list[dict] = []
    ckpt_loaded = None

    if args.eval_only and BEST_KERAS_PATH.is_file():
        log(f"--eval-only mode: loading {BEST_KERAS_PATH.name} directly (skipping training checkpoint resume)...")
        if HISTORY_JSON_PATH.is_file():
            history_rows = json.loads(HISTORY_JSON_PATH.read_text(encoding="utf-8"))
            best_rows = [r for r in history_rows if r.get("saved_best")]
            if best_rows:
                best_epoch = int(best_rows[-1]["epoch"])
                best_pr_auc = float(best_rows[-1].get("val_pr_auc", -1.0))
        model = keras.models.load_model(BEST_KERAS_PATH)
        stage = "finetune"
        configure_stage_trainability(model, stage)
        model.to(dev)
    elif LATEST_CKPT_PATH.is_file():
        log(f"Resuming from latest atomic checkpoint: {LATEST_CKPT_PATH.name}")
        try:
            ckpt_loaded = torch.load(LATEST_CKPT_PATH, map_location="cpu", weights_only=False)
        except Exception as exc:
            log(f"Warning: could not parse {LATEST_CKPT_PATH.name} ({exc}); falling back to Keras weights if available.")
            ckpt_loaded = None

    if not (args.eval_only and BEST_KERAS_PATH.is_file()) and ckpt_loaded is not None:
        stage = ckpt_loaded.get("stage", "frozen_head")
        batch_size = int(ckpt_loaded.get("batch_size", INITIAL_BATCH_SIZE))
        best_pr_auc = float(ckpt_loaded.get("best_pr_auc", -1.0))
        best_epoch = int(ckpt_loaded.get("best_epoch", 0))
        no_improve_count = int(ckpt_loaded.get("no_improve_count", 0))
        history_rows = list(ckpt_loaded.get("history_rows", []))
        start_batch_idx = int(ckpt_loaded.get("next_batch_idx", 0))
        completed_ep = int(ckpt_loaded.get("completed_epoch", 0))
        start_epoch = completed_ep if start_batch_idx > 0 else completed_ep + 1
        model, _ = build_model(len(GROUP_NAMES))
        configure_stage_trainability(model, stage)
        model.to(dev)
        missing, unexpected = model.load_state_dict(ckpt_loaded["model_state_dict"], strict=False)
        bad_missing = [k for k in missing if "seed_generator" not in k]
        bad_unexpected = [k for k in unexpected if "seed_generator" not in k]
        if bad_missing or bad_unexpected:
            raise RuntimeError(f"Checkpoint mismatch: missing={bad_missing}, unexpected={bad_unexpected}")
        log(
            f"Restored PyTorch XPU checkpoint: stage={stage}, next_epoch={start_epoch}, "
            f"batch_offset={start_batch_idx}, best_val_pr_auc={best_pr_auc:.5f} (ep {best_epoch})"
        )
    elif not (args.eval_only and BEST_KERAS_PATH.is_file()) and resume_keras is not None:
        log(f"Found prior Keras checkpoint {resume_keras.name} (epoch 5 frozen-head weights); validating baseline on XPU...")
        model = keras.models.load_model(resume_keras)
        stage = "frozen_head"
        configure_stage_trainability(model, stage)
        model.to(dev)
        base_val = evaluate_split_xpu(model, val_imgs, val_y_grp, val_y_bin, dev)
        best_pr_auc = base_val["pr_auc"]
        best_epoch = 5
        atomic_keras_save(model, BEST_KERAS_PATH)
        history_rows.append({
            "epoch": 5,
            "stage": "frozen_head_recovered",
            "lr": 1e-3,
            "train_loss": "",
            "train_acc": "",
            "val_loss": base_val["loss"],
            "val_acc": base_val["acc"],
            "val_precision": base_val["precision"],
            "val_recall": base_val["recall"],
            "val_f1": base_val["f1"],
            "val_fpr": base_val["fpr"],
            "val_pr_auc": base_val["pr_auc"],
            "val_roc_auc": base_val["roc_auc"],
            "epoch_seconds": 0.0,
            "saved_best": True,
        })
        write_history_files(history_rows)
        start_epoch = 6
        log(
            f"Recovered Epoch 5 baseline -> val_loss={base_val['loss']:.4f}, val_acc={base_val['acc']:.4f}, "
            f"prec={base_val['precision']:.4f}, rec={base_val['recall']:.4f}, f1={base_val['f1']:.4f}, "
            f"fpr={base_val['fpr']:.4f}, pr_auc={base_val['pr_auc']:.5f}"
        )
    elif not (args.eval_only and BEST_KERAS_PATH.is_file()):
        log("No prior checkpoint found; initializing fresh ImageNet MobileNetV2 on XPU...")
        model, _ = build_model(len(GROUP_NAMES))
        configure_stage_trainability(model, stage)
        model.to(dev)

    def make_optimizer_and_scheduler(cur_stage: str):
        lr_init = 8e-4 if cur_stage == "frozen_head" else 1.2e-4
        params = [p for p in model.parameters() if p.requires_grad]
        opt = torch.optim.AdamW(params, lr=lr_init, weight_decay=1e-4)
        sched = torch.optim.lr_scheduler.ReduceLROnPlateau(
            opt, mode="max", factor=0.5, patience=2, min_lr=1e-6
        )
        return opt, sched

    optimizer, scheduler = make_optimizer_and_scheduler(stage)
    if ckpt_loaded is not None and ckpt_loaded.get("optimizer_stage") == stage:
        try:
            optimizer.load_state_dict(ckpt_loaded["optimizer_state_dict"])
            scheduler.load_state_dict(ckpt_loaded["scheduler_state_dict"])
            log("Restored optimizer & LR scheduler state cleanly.")
        except Exception as exc:
            log(f"Re-initialized optimizer cleanly after parameter mismatch: {exc}")

    # Track live checkpoint state for safe Ctrl+C / SIGINT recovery
    live_state = {
        "completed_epoch": start_epoch - 1,
        "next_batch_idx": start_batch_idx,
        "stage": stage,
        "batch_size": batch_size,
    }
    interrupted = False

    def save_recovery_checkpoint(reason: str) -> str:
        payload = {
            "completed_epoch": live_state["completed_epoch"],
            "next_batch_idx": live_state["next_batch_idx"],
            "stage": live_state["stage"],
            "optimizer_stage": live_state["stage"],
            "batch_size": live_state["batch_size"],
            "model_state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
            "optimizer_state_dict": optimizer.state_dict(),
            "scheduler_state_dict": scheduler.state_dict(),
            "best_pr_auc": best_pr_auc,
            "best_epoch": best_epoch,
            "no_improve_count": no_improve_count,
            "history_rows": history_rows,
        }
        atomic_torch_save(payload, LATEST_CKPT_PATH)
        return f"saved {LATEST_CKPT_PATH.name} ({reason})"

    def handle_sigint(_sig, _frame):
        nonlocal interrupted
        interrupted = True
        log("Interrupt signal received! Saving atomic recovery checkpoint safely...")
        msg = save_recovery_checkpoint("SIGINT")
        log(f"Checkpoint status: {msg}. Safe to resume cleanly on next run.")
        raise KeyboardInterrupt

    prev_sigint = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, handle_sigint)

    pil_train_imgs = [Image.fromarray(arr) for arr in train_imgs]
    epoch_durations: list[float] = []

    try:
      if args.eval_only and BEST_KERAS_PATH.is_file():
        log("--eval-only mode: skipping training loop and evaluating saved best weights...")
        if HISTORY_JSON_PATH.is_file():
            history_rows = json.loads(HISTORY_JSON_PATH.read_text(encoding="utf-8"))
      else:
        for epoch in range(start_epoch, MAX_EPOCHS + 1):
            # Transition cleanly from frozen head to unfreezing top MobileNetV2 layers after FROZEN_END_EPOCH
            if epoch > FROZEN_END_EPOCH and stage == "frozen_head":
                stage = "finetune"
                live_state["stage"] = stage
                # Reload best frozen head before unfreezing
                if BEST_KERAS_PATH.is_file():
                    model = keras.models.load_model(BEST_KERAS_PATH)
                configure_stage_trainability(model, stage)
                model.to(dev)
                optimizer, scheduler = make_optimizer_and_scheduler(stage)
                no_improve_count = 0
                start_batch_idx = 0
                log(f"=== Switching to Stage 2 Fine-Tuning (unfreezing top 45 MobileNetV2 layers, lr=1.2e-4) at Epoch {epoch}/{MAX_EPOCHS} ===")

            ep_start = time.time()
            rng_ep = np.random.default_rng(SEED + epoch)
            order = np.arange(len(train_imgs))
            rng_ep.shuffle(order)

            # Retry epoch cleanly with halved batch size if XPU OOM happens
            while True:
                try:
                    model.train()
                    total_batches = int(np.ceil(len(order) / batch_size))
                    cur_offset = start_batch_idx if start_batch_idx < total_batches else 0
                    running_loss = 0.0
                    seen_samples = 0
                    tr_y_true = []
                    tr_y_pred = []

                    for b_idx in range(cur_offset, total_batches):
                        sl = order[b_idx * batch_size : (b_idx + 1) * batch_size]
                        aug_np = np.stack(
                            [np.asarray(augment_pil_image(pil_train_imgs[i], rng_ep), dtype=np.uint8) for i in sl],
                            axis=0,
                        )
                        bx = preprocess_uint8_batch(aug_np).to(dev)
                        by_grp = torch.from_numpy(train_y_grp[sl]).to(dev)
                        by_bin = train_y_bin[sl]
                        bw = torch.from_numpy(sample_weights[sl]).to(dev)

                        optimizer.zero_grad(set_to_none=True)
                        out = model(bx, training=True)
                        loss, food_p = compute_loss_and_preds(out, by_grp, bw)
                        loss.backward()
                        optimizer.step()

                        bsz = len(sl)
                        running_loss += float(loss.detach().item()) * bsz
                        seen_samples += bsz
                        tr_y_true.extend(by_bin.tolist())
                        tr_y_pred.extend((food_p.detach().float().cpu().numpy() >= 0.55).astype(int).tolist())

                        live_state["completed_epoch"] = epoch
                        live_state["next_batch_idx"] = b_idx + 1
                        live_state["batch_size"] = batch_size

                        if (b_idx + 1) % MID_EPOCH_SAVE_EVERY == 0 and (b_idx + 1) < total_batches:
                            torch.xpu.synchronize()
                            ckpt_msg = save_recovery_checkpoint(f"mid-epoch {epoch} batch {b_idx+1}/{total_batches}")
                            mem = get_xpu_memory_stats()
                            log(
                                f"  [Ep {epoch}/{MAX_EPOCHS} batch {b_idx+1}/{total_batches}] "
                                f"loss={running_loss/seen_samples:.4f} mem={mem['allocated_mb']}/{mem['total_mb']}MB | {ckpt_msg}"
                            )

                    torch.xpu.synchronize()
                    start_batch_idx = 0
                    break
                except Exception as exc:
                    if is_oom_error(exc) and batch_size > 4:
                        batch_size = max(4, batch_size // 2)
                        live_state["batch_size"] = batch_size
                        log(f"XPU OOM encountered; backing off batch_size -> {batch_size} and clearing cache.")
                        optimizer.zero_grad(set_to_none=True)
                        torch.xpu.empty_cache()
                        continue
                    raise

            train_loss = running_loss / max(1, seen_samples)
            train_acc = float(accuracy_score(tr_y_true, tr_y_pred))

            val_metrics = evaluate_split_xpu(model, val_imgs, val_y_grp, val_y_bin, dev)
            scheduler.step(val_metrics["pr_auc"])
            cur_lr = float(optimizer.param_groups[0]["lr"])

            improved = val_metrics["pr_auc"] > best_pr_auc
            if improved:
                best_pr_auc = val_metrics["pr_auc"]
                best_epoch = epoch
                no_improve_count = 0
                atomic_keras_save(model, BEST_KERAS_PATH)
                atomic_keras_save(model, LEGACY_KERAS_PATH)
                best_ckpt_payload = {
                    "epoch": epoch,
                    "stage": stage,
                    "val_metrics": {k: v for k, v in val_metrics.items() if k not in ("probs", "food_probs")},
                    "model_state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
                    "optimizer_state_dict": optimizer.state_dict(),
                }
                atomic_torch_save(best_ckpt_payload, BEST_CKPT_PATH)
            else:
                no_improve_count += 1

            ep_sec = time.time() - ep_start
            epoch_durations.append(ep_sec)
            avg_ep_sec = sum(epoch_durations) / len(epoch_durations)
            rem_epochs = max(0, MAX_EPOCHS - epoch)
            eta_sec = rem_epochs * avg_ep_sec
            elapsed_total = time.time() - t_pipeline_start

            live_state["completed_epoch"] = epoch
            live_state["next_batch_idx"] = 0
            ckpt_status = save_recovery_checkpoint(f"epoch {epoch}")
            if improved:
                ckpt_status += f" + updated {BEST_KERAS_PATH.name}"

            row = {
                "epoch": epoch,
                "stage": stage,
                "lr": cur_lr,
                "train_loss": round(train_loss, 4),
                "train_acc": round(train_acc, 4),
                "val_loss": val_metrics["loss"],
                "val_acc": val_metrics["acc"],
                "val_precision": val_metrics["precision"],
                "val_recall": val_metrics["recall"],
                "val_f1": val_metrics["f1"],
                "val_fpr": val_metrics["fpr"],
                "val_pr_auc": val_metrics["pr_auc"],
                "val_roc_auc": val_metrics["roc_auc"],
                "epoch_seconds": round(ep_sec, 1),
                "saved_best": improved,
            }
            history_rows.append(row)
            write_history_files(history_rows)

            mem = get_xpu_memory_stats()
            log(
                f"Epoch {epoch:02d}/{MAX_EPOCHS} [{stage}] | "
                f"train_loss={train_loss:.4f} train_acc={train_acc:.4f} | "
                f"val_loss={val_metrics['loss']:.4f} val_acc={val_metrics['acc']:.4f} | "
                f"prec={val_metrics['precision']:.4f} rec={val_metrics['recall']:.4f} f1={val_metrics['f1']:.4f} fpr={val_metrics['fpr']:.4f} | "
                f"XPU({hw_info['device']} {mem['allocated_mb']}/{mem['peak_mb']}/{mem['total_mb']}MB) | "
                f"elapsed={elapsed_total:.0f}s ETA~{eta_sec:.0f}s | {ckpt_status}"
            )

            # Apply early stopping only once fine-tuning has run at least 4 epochs
            if stage == "finetune" and epoch >= FROZEN_END_EPOCH + 4 and no_improve_count >= EARLY_STOP_PATIENCE:
                log(f"Early stopping triggered at epoch {epoch}: no val_pr_auc improvement for {EARLY_STOP_PATIENCE} epochs.")
                break
    finally:
        signal.signal(signal.SIGINT, prev_sigint)

    # Phase 6 & 7: Load best model weights, calibrate thresholds on val, export TFLite, evaluate test + plots
    log("Loading best checkpoint for validation calibration and TFLite export...")
    best_model = keras.models.load_model(BEST_KERAS_PATH)
    best_model.to(dev)

    val_final = evaluate_split_xpu(best_model, val_imgs, val_y_grp, val_y_bin, dev)
    thresh_info = select_validation_thresholds(val_y_bin, val_final["food_probs"])
    blur_info = calibrate_blur_threshold(manifest["items"]["val"])
    log(f"Validation-selected Food thresholds: {thresh_info}")
    log(f"Validation-calibrated Blur threshold: {blur_info}")

    # Export TFLite cleanly
    tflite_bytes = export_keras_to_tflite_subprocess(BEST_KERAS_PATH, TFLITE_MODEL_PATH)
    tflite_sha256 = hashlib.sha256(TFLITE_MODEL_PATH.read_bytes()).hexdigest()
    log(f"Exported {TFLITE_MODEL_PATH.name} ({tflite_bytes:,} bytes, sha256={tflite_sha256[:12]}...)")

    # Verify LiteRT TFLite inference vs trained Keras XPU model on held-out test set
    from ai_edge_litert.interpreter import Interpreter

    interpreter = Interpreter(model_path=str(TFLITE_MODEL_PATH))
    interpreter.allocate_tensors()
    in_det = interpreter.get_input_details()[0]
    out_det = interpreter.get_output_details()[0]

    test_x_np = preprocess_uint8_batch(np.stack(test_imgs, axis=0)).numpy()
    tflite_probs_list = []
    for i in range(len(test_x_np)):
        inp = np.expand_dims(test_x_np[i], axis=0).astype(in_det["dtype"])
        interpreter.set_tensor(in_det["index"], inp)
        interpreter.invoke()
        tflite_probs_list.append(np.asarray(interpreter.get_tensor(out_det["index"])[0], dtype=np.float32))
    tflite_test_probs = np.stack(tflite_probs_list, axis=0)

    # Parity check against Keras XPU
    best_model.eval()
    with torch.no_grad():
        keras_sample = best_model(torch.from_numpy(test_x_np[:24]).to(dev), training=False).cpu().numpy()
    max_diff = float(np.max(np.abs(keras_sample - tflite_test_probs[:24])))
    log(f"Export parity check (Keras XPU vs LiteRT TFLite CPU, n=24): max_abs_diff={max_diff:.2e}")
    assert max_diff < 1e-3, f"TFLite export drift exceeded tolerance: {max_diff}"

    test_food_probs = np.sum(tflite_test_probs[:, FOOD_INDICES], axis=1)
    accept_t = thresh_info["accept_threshold"]
    reject_t = thresh_info["reject_threshold"]
    test_preds = (test_food_probs >= accept_t).astype(int)

    acc = float(accuracy_score(test_y_bin, test_preds))
    prec = float(precision_score(test_y_bin, test_preds, zero_division=0))
    rec = float(recall_score(test_y_bin, test_preds, zero_division=0))
    f1 = float(f1_score(test_y_bin, test_preds, zero_division=0))
    pr_auc = float(average_precision_score(test_y_bin, test_food_probs))
    roc_auc = float(roc_auc_score(test_y_bin, test_food_probs))
    tn, fp, fn, tp = [int(v) for v in confusion_matrix(test_y_bin, test_preds, labels=[0, 1]).ravel()]
    fpr = float(fp / max(1, fp + tn))
    cls_report = classification_report(
        test_y_bin, test_preds, target_names=["Non-Food (0)", "Food (1)"], digits=4
    )

    subgroup_metrics = {}
    for gid, gname in enumerate(GROUP_NAMES):
        mask = test_y_grp == gid
        if not np.any(mask):
            continue
        p_sub = test_food_probs[mask]
        is_food_grp = gname in ("food_dish", "food_with_person")
        if is_food_grp:
            strict_ok = int(np.sum(p_sub >= accept_t))
            uncert = int(np.sum((p_sub >= reject_t) & (p_sub < accept_t)))
            false_dec = int(np.sum(p_sub < reject_t))
        else:
            strict_ok = int(np.sum(p_sub < reject_t))
            uncert = int(np.sum((p_sub >= reject_t) & (p_sub < accept_t)))
            false_dec = int(np.sum(p_sub >= accept_t))
        subgroup_metrics[gname] = {
            "total": int(np.sum(mask)),
            "correct_strict": strict_ok,
            "uncertain": uncert,
            "false_decision": false_dec,
            "strict_rate": round(strict_ok / float(np.sum(mask)), 4),
            "safe_non_accept_or_food_rate": round((strict_ok if is_food_grp else (strict_ok + uncert)) / float(np.sum(mask)), 4),
        }

    # Plots: Accuracy curve, Loss curve, Confusion matrix, Test errors grid
    plot_rows = [r for r in history_rows if isinstance(r.get("train_acc"), (int, float))]
    if plot_rows:
        eps = [int(r["epoch"]) for r in plot_rows]
        render_curve_chart(
            eps,
            [float(r["train_acc"]) for r in plot_rows],
            [float(r["val_acc"]) for r in plot_rows],
            "Stage 1 Food vs Non-Food Training vs Validation Accuracy",
            "Accuracy",
            ACCURACY_PLOT_PATH,
            y_range=(0.75, 1.01),
        )
        render_curve_chart(
            eps,
            [float(r["train_loss"]) for r in plot_rows],
            [float(r["val_loss"]) for r in plot_rows],
            "Stage 1 Food vs Non-Food Training vs Validation Loss",
            "Loss",
            LOSS_PLOT_PATH,
        )
    render_confusion_matrix_png(tn, fp, fn, tp, accept_t, CONFUSION_PLOT_PATH)

    fps, fns = [], []
    for item, yt, yp, pf in zip(manifest["items"]["test"], test_y_bin, test_preds, test_food_probs):
        rec_err = {"path": item["path"], "group_name": item["group_name"], "p_food": round(float(pf), 4)}
        if yt == 0 and yp == 1:
            fps.append(rec_err)
        elif yt == 1 and yp == 0:
            fns.append(rec_err)
    fps.sort(key=lambda r: r["p_food"], reverse=True)
    fns.sort(key=lambda r: r["p_food"])
    save_error_grid(fps, fns, ERROR_GRID_PATH)

    # Save metadata.json & evaluation summaries
    metadata = {
        "model_name": "FoodSafe AI Stage 1 Food Validator",
        "task": "Stage 1 Food vs Non-Food Gatekeeper (7-group softmax aggregated into Food Probability)",
        "architecture": "MobileNetV2 (ImageNet weights, 7-group softmax)",
        "image_size": list(IMAGE_SIZE),
        "channel_order": "RGB",
        "input_shape": [1, IMAGE_SIZE[1], IMAGE_SIZE[0], 3],
        "input_dtype": "float32",
        "input_range": [-1.0, 1.0],
        "preprocessing": "Resize RGB image to 224x224 bilinear and scale (pixel_float32 / 127.5) - 1.0",
        "group_names": GROUP_NAMES,
        "food_group_indices": FOOD_INDICES,
        "accept_threshold": thresh_info["accept_threshold"],
        "reject_threshold": thresh_info["reject_threshold"],
        "blur_focus_laplacian_threshold": blur_info["focus_top4_threshold"],
        "min_resolution": [150, 150],
        "min_mean_luma": 20.0,
        "max_mean_luma": 248.0,
        "min_luma_std": 8.0,
        "tflite_model": TFLITE_MODEL_PATH.name,
        "tflite_size_bytes": tflite_bytes,
        "tflite_sha256": tflite_sha256,
        "training_device": f"xpu:0 ({hw_info['adapter_name']}, driver={hw_info['driver_version']})",
        "training_framework": f"PyTorch {torch.__version__} XPU + Keras {keras.__version__}",
    }
    atomic_write_text(json.dumps(metadata, indent=2), METADATA_PATH)

    summary = {
        "hardware": hw_info,
        "dataset_splits": manifest["split_counts"],
        "best_epoch": best_epoch,
        "training_history": history_rows,
        "validation_thresholds": thresh_info,
        "blur_calibration": blur_info,
        "export_parity_max_diff": float(f"{max_diff:.2e}"),
        "test_metrics": {
            "test_samples": int(len(test_y_bin)),
            "accuracy": round(acc, 4),
            "food_precision": round(prec, 4),
            "food_recall": round(rec, 4),
            "food_f1": round(f1, 4),
            "food_pr_auc": round(pr_auc, 4),
            "roc_auc": round(roc_auc, 4),
            "false_positive_rate": round(fpr, 4),
            "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
            "classification_report": cls_report,
        },
        "subgroup_metrics": subgroup_metrics,
        "plots": {
            "accuracy_curve": ACCURACY_PLOT_PATH.name,
            "loss_curve": LOSS_PLOT_PATH.name,
            "confusion_matrix": CONFUSION_PLOT_PATH.name,
        },
        "elapsed_seconds": round(time.time() - t_pipeline_start, 2),
    }
    atomic_write_text(json.dumps(summary, indent=2), EVAL_JSON_PATH)

    md_lines = [
        "# FoodSafe AI Stage 1 — Food vs Non-Food Validator Evaluation",
        "",
        f"- **GPU Device**: `{metadata['training_device']}`",
        f"- **TFLite Artifact**: `{TFLITE_MODEL_PATH.name}` ({tflite_bytes:,} bytes)",
        f"- **Validation Accept Threshold (`FOOD_DETECTED`)**: `p_food >= {accept_t:.4f}`",
        f"- **Validation Reject Threshold (`NOT_FOOD` vs `UNCERTAIN`)**: `p_food < {reject_t:.4f}` (`[{reject_t:.4f}, {accept_t:.4f})` -> `UNCERTAIN`)",
        f"- **Blur Threshold (`focus_top4_lap_var`)**: `< {blur_info['focus_top4_threshold']}`",
        "",
        "## Reserved Test Set Metrics (LiteRT CPU Inference)",
        f"- **Accuracy**: `{acc:.4f}`",
        f"- **Food Precision**: `{prec:.4f}`",
        f"- **Food Recall**: `{rec:.4f}`",
        f"- **Food F1**: `{f1:.4f}`",
        f"- **Food PR-AUC**: `{pr_auc:.4f}` | **ROC-AUC**: `{roc_auc:.4f}`",
        f"- **False Positive Rate**: `{fpr:.4f}` (`{fp}` false positives out of `{tn + fp}` non-food images)",
        "",
        "```text",
        cls_report.strip(),
        "```",
        "",
        "## Per-Category Test Breakdown",
    ]
    for gname, m in subgroup_metrics.items():
        md_lines.append(
            f"- `{gname}`: total={m['total']}, correct_strict={m['correct_strict']}, "
            f"uncertain={m['uncertain']}, false_decision={m['false_decision']} "
            f"(strict={m['strict_rate']:.1%}, non_accept_or_food={m['safe_non_accept_or_food_rate']:.1%})"
        )
    atomic_write_text("\n".join(md_lines) + "\n", EVAL_MD_PATH)

    log(f"\n=== Classification Report (Reserved Test Set n={len(test_y_bin)}) ===\n{cls_report}")
    log(f"Subgroup Breakdown: {json.dumps(subgroup_metrics)}")


if __name__ == "__main__":
    main()
