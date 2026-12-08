"""Shared Intel XPU (torch+keras) Transfer Learning Trainer, Comparator & TFLite Exporter.

Supports:
  - Intel XPU device audit + live XPU batch verification (input=xpu:0, param=xpu:0, grad=xpu:0)
  - Architecture comparison (MobileNetV2 vs EfficientNetB0) on validation macro-F1 / accuracy
  - Two-stage fine-tuning (frozen head -> unfreeze top backbone layers)
  - Class-imbalance balanced sample weights
  - Atomic per-epoch & mid-epoch SIGINT checkpoint recovery
  - Early stopping preserving best validation macro-F1 / loss weights
  - Validation confidence-threshold calibration for safe Uncertain / Rejection routing
  - Float16-quantized TFLite export (minimal Render Free RAM/disk) + LiteRT CPU parity check
  - Pure Pillow accuracy/loss/confusion-matrix chart generation & Markdown/JSON evaluation report
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import random
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

os.environ["KERAS_BACKEND"] = "torch"
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("SYCL_CACHE_PERSISTENT", "1")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

REPO_ROOT = Path(__file__).resolve().parent.parent
XPU_CACHE_DIR = REPO_ROOT / ".cache" / "xpu"
(XPU_CACHE_DIR / "sycl").mkdir(parents=True, exist_ok=True)
(XPU_CACHE_DIR / "neo").mkdir(parents=True, exist_ok=True)
os.environ["SYCL_CACHE_PERSISTENT"] = "1"
os.environ["SYCL_CACHE_DIR"] = str(XPU_CACHE_DIR / "sycl")
os.environ["NEO_CACHE_PERSISTENT"] = "1"
os.environ["NEO_CACHE_DIR"] = str(XPU_CACHE_DIR / "neo")
KERAS_CACHE = REPO_ROOT / ".cache" / "keras"
KERAS_CACHE.mkdir(parents=True, exist_ok=True)
os.environ["KERAS_HOME"] = str(KERAS_CACHE)

import keras  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from ai_edge_litert.interpreter import Interpreter  # noqa: E402
from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps  # noqa: E402
from sklearn.metrics import (  # noqa: E402
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
)
from sklearn.utils.class_weight import compute_class_weight  # noqa: E402

IMAGE_SIZE = (224, 224)
SEED = 42


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def set_seeds(seed: int = SEED) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    keras.utils.set_random_seed(seed)


def atomic_write_text(text: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".tmp_{dest.name}")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(dest)


def atomic_torch_save(payload: dict, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".tmp_{dest.name}")
    torch.save(payload, tmp)
    tmp.replace(dest)


def atomic_keras_save(model: keras.Model, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f".tmp_{dest.name}")
    model.save(tmp)
    tmp.replace(dest)


def query_intel_adapter_info() -> dict[str, Any]:
    adapter, drv = "Intel XPU", "unknown"
    try:
        ps = (
            "Get-CimInstance Win32_VideoController | Where-Object { $_.Name -like '*Intel*' } "
            "| Select-Object -First 1 -ExpandProperty DriverVersion"
        )
        out = subprocess.check_output(["powershell", "-NoProfile", "-Command", ps], text=True, timeout=6).strip()
        if out:
            drv = out
    except Exception:
        pass
    props = torch.xpu.get_device_properties(0)
    return {
        "adapter_name": props.name,
        "driver_version": drv,
        "total_memory_mb": int(round(props.total_memory / (1024 * 1024))),
        "torch_version": torch.__version__,
        "keras_version": keras.__version__,
        "device": "xpu:0",
    }


def preprocess_uint8_batch(uint8_imgs: np.ndarray) -> torch.Tensor:
    x = uint8_imgs.astype(np.float32)
    x = (x / 127.5) - 1.0
    return torch.from_numpy(x)


def augment_pil_image(im: Image.Image) -> np.ndarray:
    if random.random() < 0.5:
        im = ImageOps.mirror(im)
    if random.random() < 0.70:
        ang = random.uniform(-16.0, 16.0)
        im = im.rotate(ang, resample=Image.Resampling.BILINEAR, fillcolor=(120, 110, 100))
    if random.random() < 0.55:
        w, h = im.size
        crop_s = random.uniform(0.76, 0.96)
        nw, nh = int(w * crop_s), int(h * crop_s)
        if nw >= 120 and nh >= 120:
            x0 = random.randint(0, w - nw)
            y0 = random.randint(0, h - nh)
            im = im.crop((x0, y0, x0 + nw, y0 + nh))
    im = im.resize(IMAGE_SIZE, Image.Resampling.BILINEAR)
    if random.random() < 0.65:
        im = ImageEnhance.Brightness(im).enhance(random.uniform(0.84, 1.16))
        im = ImageEnhance.Contrast(im).enhance(random.uniform(0.86, 1.16))
        im = ImageEnhance.Color(im).enhance(random.uniform(0.85, 1.18))
    return np.asarray(im, dtype=np.uint8)


def load_folder_dataset(data_dir: Path, class_names: list[str] | None = None) -> tuple[list[str], dict]:
    train_dir = data_dir / "train"
    val_dir = data_dir / "val"
    if not val_dir.is_dir():
        val_dir = data_dir / "validation"
    test_dir = data_dir / "test"

    if class_names is None:
        class_names = sorted([d.name for d in train_dir.iterdir() if d.is_dir()])

    splits = {}
    for key, root in (("train", train_dir), ("val", val_dir), ("test", test_dir)):
        imgs, labels, paths = [], [], []
        for idx, cname in enumerate(class_names):
            cdir = root / cname
            if not cdir.is_dir():
                continue
            files = sorted([p for p in cdir.iterdir() if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")])
            for fp in files:
                try:
                    with Image.open(fp) as im:
                        rgb = im.convert("RGB").resize(IMAGE_SIZE, Image.Resampling.BILINEAR)
                        imgs.append(np.asarray(rgb, dtype=np.uint8))
                    labels.append(idx)
                    paths.append(str(fp))
                except Exception:
                    continue
        splits[key] = (imgs, np.asarray(labels, dtype=np.int64), paths)
    return class_names, splits


def build_backbone_model(arch: str, num_classes: int, dropout: float = 0.25) -> tuple[keras.Model, keras.Model]:
    inputs = keras.Input(shape=(IMAGE_SIZE[1], IMAGE_SIZE[0], 3), dtype="float32", name="rgb_input")
    if arch == "efficientnet_b0":
        # Note: Keras EfficientNetB0 expects [-1, 1] or [0, 255]; wrap rescaling cleanly inside model if inputs are [-1, 1]!
        rescaled = keras.layers.Rescaling(scale=127.5, offset=127.5, name="eff_rescale")(inputs)
        base = keras.applications.EfficientNetB0(
            input_shape=(IMAGE_SIZE[1], IMAGE_SIZE[0], 3),
            include_top=False,
            weights="imagenet",
            pooling="avg",
        )
        x = base(rescaled, training=False)
    elif arch == "mobilenet_v2":
        base = keras.applications.MobileNetV2(
            input_shape=(IMAGE_SIZE[1], IMAGE_SIZE[0], 3),
            include_top=False,
            weights="imagenet",
            pooling="avg",
        )
        x = base(inputs, training=False)
    else:
        raise ValueError(f"Unsupported architecture: {arch}")

    x = keras.layers.Dropout(dropout)(x)
    x = keras.layers.Dense(160, activation="relu")(x)
    x = keras.layers.Dropout(dropout * 0.6)(x)
    outputs = keras.layers.Dense(num_classes, activation="softmax", name="probs")(x)
    model = keras.Model(inputs=inputs, outputs=outputs, name=f"foodsafe_{arch}_{num_classes}c")
    return model, base


def _verify_xpu_arch_direct(arch: str, num_classes: int) -> dict[str, Any]:
    """Probes one real training step on Intel XPU to verify gradient flow and kernel stability."""
    dev = torch.device("xpu:0")
    try:
        model, _ = build_backbone_model(arch, num_classes)
        configure_trainability(model, "finetune")
        model.to(dev)
        model.train()
        opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=1e-3)
        loss_fn = torch.nn.CrossEntropyLoss()
        xb = torch.randn(4, IMAGE_SIZE[1], IMAGE_SIZE[0], 3, dtype=torch.float32, device=dev)
        yb = torch.zeros(4, dtype=torch.long, device=dev)
        trainable = [p for p in model.parameters() if p.requires_grad]
        before = trainable[0].detach().clone()

        t0 = time.time()
        opt.zero_grad()
        out = model(xb)
        logits = torch.log(torch.clamp(out, 1e-7, 1.0 - 1e-7))
        loss = loss_fn(logits, yb)
        loss.backward()
        grad_dev = str(trainable[0].grad.device)
        opt.step()
        torch.xpu.synchronize()
        dt = time.time() - t0
        delta = float(torch.max(torch.abs(trainable[0].detach() - before)).item())
        del model, opt, xb, yb, out, loss
        torch.xpu.empty_cache()
        return {"supported": True, "step_seconds": round(dt, 3), "grad_device": grad_dev, "delta": delta}
    except Exception as exc:
        torch.xpu.empty_cache()
        return {"supported": False, "error": str(exc)}


def verify_xpu_arch_step(arch: str, num_classes: int, timeout_sec: int = 40) -> dict[str, Any]:
    """Runs Intel XPU probe in a bounded subprocess so stalled SYCL kernels skip cleanly."""
    sub_code = f"""
import json, sys
sys.path.insert(0, {repr(str(Path(__file__).resolve().parent))})
from xpu_classifier_trainer import _verify_xpu_arch_direct
print(json.dumps(_verify_xpu_arch_direct({repr(arch)}, {int(num_classes)})))
"""
    try:
        proc = subprocess.run(
            [sys.executable, "-u", "-c", sub_code],
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip().splitlines()[-1]
            return {"supported": False, "error": f"XPU probe failed: {err}"}
        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        return json.loads(lines[-1])
    except subprocess.TimeoutExpired:
        return {"supported": False, "error": f"XPU SYCL step exceeded {timeout_sec}s timeout; skipped cleanly"}


def configure_trainability(model: keras.Model, stage: str) -> None:
    backbone = None
    for layer in model.layers:
        if any(k in layer.name.lower() for k in ("mobilenetv2", "efficientnetb0")):
            backbone = layer
            break
    if backbone is None:
        return
    if stage == "frozen_head":
        backbone.trainable = False
    else:
        backbone.trainable = True
        layers = getattr(backbone, "layers", [])
        n_freeze = max(0, len(layers) - 45)
        for idx, lyr in enumerate(layers):
            if idx < n_freeze or isinstance(lyr, keras.layers.BatchNormalization):
                lyr.trainable = False
            else:
                lyr.trainable = True


def eval_xpu(model: keras.Model, imgs: list[np.ndarray], labels: np.ndarray, dev: torch.device, batch_size: int = 32) -> dict[str, Any]:
    model.eval()
    probs_all = []
    nll_total = 0.0
    n = len(imgs)
    with torch.no_grad():
        for i in range(0, n, batch_size):
            xb_np = np.stack(imgs[i : i + batch_size], axis=0)
            xb = preprocess_uint8_batch(xb_np).to(dev)
            yb = torch.from_numpy(labels[i : i + batch_size]).to(dev)
            probs = torch.clamp(model(xb), 1e-7, 1.0 - 1e-7)
            nll = torch.nn.functional.nll_loss(torch.log(probs), yb, reduction="sum")
            nll_total += float(nll.item())
            probs_all.append(probs.detach().cpu().numpy())

    p_mat = np.concatenate(probs_all, axis=0)
    preds = np.argmax(p_mat, axis=1)
    acc = float(accuracy_score(labels, preds))
    mf1 = float(f1_score(labels, preds, average="macro", zero_division=0))
    wf1 = float(f1_score(labels, preds, average="weighted", zero_division=0))
    return {
        "loss": round(nll_total / max(1, n), 4),
        "acc": round(acc, 4),
        "macro_f1": round(mf1, 4),
        "weighted_f1": round(wf1, 4),
        "probs": p_mat,
        "preds": preds,
    }


def render_curve_chart(epochs: list[int], train_vals: list[float], val_vals: list[float], title: str, ylab: str, out_path: Path) -> None:
    w, h = 820, 480
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    font = ImageFont.load_default()
    ml, mr, mt, mb = 75, 35, 55, 55
    pw, ph = w - ml - mr, h - mt - mb
    dr.text((ml, 18), title, fill=(15, 23, 42), font=font)
    dr.rectangle([ml, mt, ml + pw, mt + ph], outline=(148, 163, 184), width=2)

    all_v = train_vals + val_vals
    ymin, ymax = max(0.0, min(all_v) - 0.05), min(1.05, max(all_v) + 0.08) if "Acc" in ylab or "F1" in ylab else max(all_v) * 1.12 + 0.05
    if ymax <= ymin:
        ymax = ymin + 1.0

    for step in range(5):
        frac = step / 4.0
        yv = ymin + frac * (ymax - ymin)
        py = int(mt + ph - frac * ph)
        dr.line([(ml, py), (ml + pw, py)], fill=(226, 232, 240), width=1)
        dr.text((12, py - 6), f"{yv:.2f}", fill=(71, 85, 105), font=font)

    def to_xy(ep, val):
        if len(epochs) <= 1:
            px = ml + pw // 2
        else:
            px = ml + int(((ep - epochs[0]) / float(epochs[-1] - epochs[0])) * pw)
        py = mt + ph - int(((val - ymin) / (ymax - ymin)) * ph)
        return px, max(mt, min(mt + ph, py))

    pts_tr = [to_xy(e, v) for e, v in zip(epochs, train_vals)]
    pts_va = [to_xy(e, v) for e, v in zip(epochs, val_vals)]
    if len(pts_tr) >= 2:
        dr.line(pts_tr, fill=(37, 99, 235), width=3)
        dr.line(pts_va, fill=(16, 185, 129), width=3)
    for px, py in pts_tr:
        dr.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(37, 99, 235))
    for px, py in pts_va:
        dr.ellipse([px - 4, py - 4, px + 4, py + 4], fill=(16, 185, 129))
    for i, e in enumerate(epochs):
        if len(epochs) <= 15 or i % 2 == 0 or i == len(epochs) - 1:
            px, _ = to_xy(e, ymin)
            dr.text((px - 6, mt + ph + 10), str(e), fill=(51, 65, 85), font=font)

    dr.rectangle([w - 230, 14, w - 20, 50], outline=(203, 213, 225), width=1)
    dr.line([(w - 215, 25), (w - 185, 25)], fill=(37, 99, 235), width=3)
    dr.text((w - 178, 19), f"Train ({train_vals[-1]:.3f})", fill=(30, 41, 59), font=font)
    dr.line([(w - 215, 41), (w - 185, 41)], fill=(16, 185, 129), width=3)
    dr.text((w - 178, 35), f"Val ({val_vals[-1]:.3f})", fill=(30, 41, 59), font=font)
    im.save(out_path, format="PNG")


def render_confusion_matrix(cm: np.ndarray, class_names: list[str], title: str, out_path: Path) -> None:
    k = len(class_names)
    cell = max(44, min(72, 620 // max(1, k)))
    ml, mt, mb, mr = 165, 130, 45, 30
    w, h = ml + k * cell + mr, mt + k * cell + mb
    im = Image.new("RGB", (w, h), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    font = ImageFont.load_default()
    dr.text((20, 14), title, fill=(15, 23, 42), font=font)

    row_sums = np.maximum(1, cm.sum(axis=1, keepdims=True))
    norm = cm / row_sums

    for i in range(k):
        dr.text((10, mt + i * cell + cell // 2 - 5), class_names[i][:20], fill=(30, 41, 59), font=font)
        # Diagonal header top label
        dr.text((ml + i * cell + 4, mt - 18), class_names[i][:8], fill=(30, 41, 59), font=font)
        for j in range(k):
            x0, y0 = ml + j * cell, mt + i * cell
            v = float(norm[i, j])
            if i == j:
                fill = (int(235 - 175 * v), int(248 - 40 * v), int(235 - 135 * v))
            else:
                fill = (int(255 - 15 * v), int(245 - 125 * v), int(245 - 125 * v))
            dr.rectangle([x0, y0, x0 + cell, y0 + cell], fill=fill, outline=(148, 163, 184), width=1)
            dr.text((x0 + 8, y0 + cell // 2 - 6), str(int(cm[i, j])), fill=(15, 23, 42), font=font)

    im.save(out_path, format="PNG")


def export_tflite_quantized(keras_model_path: Path, tflite_path: Path, quantize_fp16: bool = True) -> int:
    sub_code = f"""
import os, pathlib
os.environ["KERAS_BACKEND"] = "tensorflow"
os.environ["KERAS_HOME"] = {repr(str(KERAS_CACHE))}
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"
import keras, tensorflow as tf
m = keras.models.load_model({repr(str(keras_model_path))}, compile=False)
conv = tf.lite.TFLiteConverter.from_keras_model(m)
if {repr(quantize_fp16)}:
    conv.optimizations = [tf.lite.Optimize.DEFAULT]
    conv.target_spec.supported_types = [tf.float16]
tfl = conv.convert()
if len(tfl) < 2_000_000:
    raise RuntimeError(f"Exported TFLite suspiciously small ({{len(tfl)}} bytes) - graph may have folded")
tmp = pathlib.Path({repr(str(tflite_path))}).with_name(".tmp_" + pathlib.Path({repr(str(tflite_path))}).name)
tmp.write_bytes(tfl)
tmp.replace({repr(str(tflite_path))})
print(len(tfl))
"""
    out = subprocess.check_output([sys.executable, "-c", sub_code], text=True).strip()
    return int(out.splitlines()[-1])


def calibrate_confidence_threshold(val_probs: np.ndarray, val_labels: np.ndarray, min_coverage: float = 0.55) -> dict[str, Any]:
    """Selects confidence threshold optimizing accuracy on accepted samples while preserving usable coverage."""
    confs = np.max(val_probs, axis=1)
    preds = np.argmax(val_probs, axis=1)
    correct = preds == val_labels

    best = {"threshold": 0.45, "val_accepted_acc": float(accuracy_score(val_labels, preds)), "val_coverage": 1.0, "score": 0.0}
    for thr in np.round(np.linspace(0.30, 0.80, 26), 3):
        mask = confs >= thr
        cov = float(np.mean(mask))
        if cov < min_coverage or int(np.sum(mask)) < 10:
            continue
        acc_acc = float(np.mean(correct[mask]))
        # Prefer high accepted accuracy without collapsing coverage
        utility = acc_acc - 0.15 * max(0.0, 0.80 - cov)
        if utility >= best["score"]:
            best = {
                "threshold": float(thr),
                "val_accepted_acc": round(acc_acc, 4),
                "val_coverage": round(cov, 4),
                "score": round(utility, 4),
            }
    return best


def train_and_evaluate_task(
    task_name: str,
    data_dir: Path,
    out_dir: Path,
    tflite_filename: str,
    frozen_epochs: int = 4,
    max_epochs: int = 16,
    patience: int = 4,
    compare_archs: tuple[str, ...] = ("mobilenet_v2", "efficientnet_b0"),
    min_confidence_coverage: float = 0.55,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Trains candidate architectures on Intel XPU, selects best on val, exports TFLite, and evaluates LiteRT test."""
    t_start = time.time()
    set_seeds(SEED)
    out_dir.mkdir(parents=True, exist_ok=True)
    dev = torch.device("xpu:0")
    hw_info = query_intel_adapter_info()

    class_names, splits = load_folder_dataset(data_dir)
    tr_imgs, tr_y, tr_paths = splits["train"]
    va_imgs, va_y, _ = splits["val"]
    te_imgs, te_y, te_paths = splits["test"]
    num_classes = len(class_names)

    log(f"=== Task [{task_name}] ===")
    log(f"Adapter: {hw_info['adapter_name']} (driver={hw_info['driver_version']}, mem={hw_info['total_memory_mb']}MB)")
    log(f"Classes ({num_classes}): {class_names}")
    log(f"Splits: train={len(tr_imgs)}, val={len(va_imgs)}, test={len(te_imgs)}")

    classes_u = np.unique(tr_y)
    cw = compute_class_weight("balanced", classes=classes_u, y=tr_y)
    cw_map = {int(c): float(w) for c, w in zip(classes_u, cw)}
    sample_weights = np.asarray([cw_map[int(y)] for y in tr_y], dtype=np.float32)

    pil_train = [Image.fromarray(arr) for arr in tr_imgs]

    comparison_results: list[dict[str, Any]] = []
    best_overall = None

    for arch in compare_archs:
        probe = verify_xpu_arch_step(arch, num_classes)
        if not probe.get("supported"):
            log(f"Architecture {arch} skipped cleanly on XPU: {probe.get('error')}")
            comparison_results.append({"architecture": arch, **probe})
            continue
        log(f"XPU Real Batch Verified [{arch}]: {probe}")

        arch_dir = out_dir / f"ckpt_{arch}"
        arch_dir.mkdir(parents=True, exist_ok=True)
        latest_pt = arch_dir / "latest_ckpt.pt"
        best_keras = arch_dir / "best.keras"

        stage = "frozen_head"
        batch_size = 32
        start_ep = 1
        start_batch = 0
        best_metric = -1.0
        best_ep = 0
        no_imp = 0
        hist_rows: list[dict] = []

        if latest_pt.is_file():
            try:
                ck = torch.load(latest_pt, map_location="cpu", weights_only=False)
                stage = ck.get("stage", "frozen_head")
                batch_size = int(ck.get("batch_size", 32))
                best_metric = float(ck.get("best_metric", -1.0))
                best_ep = int(ck.get("best_ep", 0))
                no_imp = int(ck.get("no_imp", 0))
                hist_rows = list(ck.get("hist_rows", []))
                completed_ep = int(ck.get("completed_ep", 0))
                start_batch = int(ck.get("next_batch", 0))
                start_ep = completed_ep if start_batch > 0 else completed_ep + 1
                model, _ = build_backbone_model(arch, num_classes)
                configure_trainability(model, stage)
                model.to(dev)
                missing, unexpected = model.load_state_dict(ck["model_state_dict"], strict=False)
                bad = [k for k in missing + unexpected if "seed_generator" not in k]
                if bad:
                    raise RuntimeError(f"Incompatible ckpt keys: {bad}")
                log(f"[{arch}] Resumed checkpoint epoch={start_ep}, best_val_macro_f1={best_metric:.4f}")
            except Exception as exc:
                log(f"[{arch}] Fresh init after ckpt warning: {exc}")
                start_ep = 1
                start_batch = 0
                best_metric = -1.0
                hist_rows = []
                model, _ = build_backbone_model(arch, num_classes)
                configure_trainability(model, stage)
                model.to(dev)
        else:
            model, _ = build_backbone_model(arch, num_classes)
            configure_trainability(model, stage)
            model.to(dev)

        def make_opt(cur_stage: str):
            lr_val = 9e-4 if cur_stage == "frozen_head" else 1.5e-4
            prms = [p for p in model.parameters() if p.requires_grad]
            opt = torch.optim.AdamW(prms, lr=lr_val, weight_decay=1e-4)
            sch = torch.optim.lr_scheduler.ReduceLROnPlateau(opt, mode="max", factor=0.5, patience=2, min_lr=1e-6)
            return opt, sch

        optimizer, scheduler = make_opt(stage)
        live = {"completed_ep": start_ep - 1, "next_batch": start_batch, "stage": stage, "batch_size": batch_size}

        def save_ckpt(reason: str) -> None:
            atomic_torch_save({
                "completed_ep": live["completed_ep"],
                "next_batch": live["next_batch"],
                "stage": live["stage"],
                "batch_size": live["batch_size"],
                "model_state_dict": {k: v.detach().cpu() for k, v in model.state_dict().items()},
                "optimizer_state_dict": optimizer.state_dict(),
                "best_metric": best_metric,
                "best_ep": best_ep,
                "no_imp": no_imp,
                "hist_rows": hist_rows,
            }, latest_pt)

        def on_sigint(_sig, _frm):
            save_ckpt("SIGINT")
            raise KeyboardInterrupt

        prev_sig = signal.getsignal(signal.SIGINT)
        signal.signal(signal.SIGINT, on_sigint)
        rng = np.random.default_rng(SEED)

        try:
            for ep in range(start_ep, max_epochs + 1):
                if ep > frozen_epochs and stage == "frozen_head":
                    stage = "finetune"
                    live["stage"] = stage
                    if best_keras.is_file():
                        model = keras.models.load_model(best_keras)
                    configure_trainability(model, stage)
                    model.to(dev)
                    optimizer, scheduler = make_opt(stage)
                    no_imp = 0
                    start_batch = 0
                    log(f"[{arch}] Fine-tuning stage at Epoch {ep}/{max_epochs}")

                t_ep = time.time()
                perm = rng.permutation(len(tr_imgs))
                n_batches = (len(perm) + batch_size - 1) // batch_size
                b_idx = start_batch if ep == start_ep else 0
                start_batch = 0
                run_loss, correct_cnt, seen_cnt = 0.0, 0, 0

                model.train()
                while b_idx < n_batches:
                    try:
                        sub = perm[b_idx * batch_size : (b_idx + 1) * batch_size]
                        xb_np = np.stack([augment_pil_image(pil_train[int(i)]) for i in sub], axis=0)
                        xb = preprocess_uint8_batch(xb_np).to(dev)
                        yb = torch.from_numpy(tr_y[sub]).to(dev)
                        wb = torch.from_numpy(sample_weights[sub]).to(dev)

                        optimizer.zero_grad()
                        probs = torch.clamp(model(xb), 1e-7, 1.0 - 1e-7)
                        per_ex = torch.nn.functional.nll_loss(torch.log(probs), yb, reduction="none")
                        loss = torch.mean(per_ex * wb)
                        loss.backward()
                        optimizer.step()

                        run_loss += float(loss.item()) * len(sub)
                        correct_cnt += int((torch.argmax(probs, dim=1) == yb).sum().item())
                        seen_cnt += len(sub)
                        b_idx += 1
                    except RuntimeError as oom_err:
                        if "out of memory" in str(oom_err).lower() and batch_size > 12:
                            batch_size = max(12, batch_size // 2)
                            live["batch_size"] = batch_size
                            torch.xpu.empty_cache()
                            n_batches = (len(perm) + batch_size - 1) // batch_size
                            log(f"[{arch}] XPU OOM backoff -> batch_size={batch_size}")
                            continue
                        raise

                tr_loss = round(run_loss / max(1, seen_cnt), 4)
                tr_acc = round(correct_cnt / max(1, seen_cnt), 4)
                val_res = eval_xpu(model, va_imgs, va_y, dev)
                score_val = float(val_res["macro_f1"] * 0.65 + val_res["acc"] * 0.35)
                scheduler.step(score_val)

                improved = False
                if score_val > best_metric + 1e-4 or not best_keras.is_file():
                    best_metric = score_val
                    best_ep = ep
                    no_imp = 0
                    improved = True
                    atomic_keras_save(model, best_keras)
                else:
                    no_imp += 1

                live["completed_ep"] = ep
                live["next_batch"] = 0
                row = {
                    "epoch": ep,
                    "stage": stage,
                    "lr": round(optimizer.param_groups[0]["lr"], 7),
                    "train_loss": tr_loss,
                    "train_acc": tr_acc,
                    "val_loss": val_res["loss"],
                    "val_acc": val_res["acc"],
                    "val_macro_f1": val_res["macro_f1"],
                    "val_weighted_f1": val_res["weighted_f1"],
                    "seconds": round(time.time() - t_ep, 1),
                    "saved_best": improved,
                }
                hist_rows.append(row)
                save_ckpt(f"ep_{ep}")
                log(
                    f"[{arch}] Ep {ep:02d}/{max_epochs} ({stage}) | tr_loss={tr_loss:.4f} tr_acc={tr_acc:.4f} | "
                    f"val_loss={val_res['loss']:.4f} val_acc={val_res['acc']:.4f} val_mf1={val_res['macro_f1']:.4f} | "
                    f"best={improved} ({row['seconds']}s)"
                )

                if stage == "finetune" and ep >= frozen_epochs + 3 and no_imp >= patience:
                    log(f"[{arch}] Early stopping at epoch {ep}.")
                    break
        finally:
            signal.signal(signal.SIGINT, prev_sig)

        best_m = keras.models.load_model(best_keras)
        best_m.to(dev)
        val_final = eval_xpu(best_m, va_imgs, va_y, dev)
        cand = {
            "architecture": arch,
            "supported": True,
            "best_epoch": best_ep,
            "val_acc": val_final["acc"],
            "val_macro_f1": val_final["macro_f1"],
            "val_loss": val_final["loss"],
            "composite_score": round(best_metric, 4),
            "best_keras": str(best_keras),
            "history": hist_rows,
            "val_probs": val_final["probs"],
        }
        comparison_results.append({k: v for k, v in cand.items() if k not in ("val_probs", "history")})
        if best_overall is None or cand["composite_score"] > best_overall["composite_score"]:
            best_overall = cand
        del model, best_m
        torch.xpu.empty_cache()

    if best_overall is None:
        raise RuntimeError(f"All architectures failed on Intel XPU for {task_name}: {comparison_results}")

    winner_arch = best_overall["architecture"]
    winner_keras = Path(best_overall["best_keras"])
    tflite_path = out_dir / tflite_filename
    tfl_bytes = export_tflite_quantized(winner_keras, tflite_path, quantize_fp16=True)
    tfl_sha = hashlib.sha256(tflite_path.read_bytes()).hexdigest()
    log(f"Selected winner [{winner_arch}] -> exported {tflite_path.name} ({tfl_bytes:,} bytes, fp16 quantized)")

    # Calibration + LiteRT CPU Test Evaluation
    conf_cal = calibrate_confidence_threshold(best_overall["val_probs"], va_y, min_coverage=min_confidence_coverage)

    interp = Interpreter(model_path=str(tflite_path))
    interp.allocate_tensors()
    in_det = interp.get_input_details()[0]
    out_det = interp.get_output_details()[0]

    te_x = preprocess_uint8_batch(np.stack(te_imgs, axis=0)).numpy()
    tfl_probs = []
    for i in range(len(te_x)):
        interp.set_tensor(in_det["index"], np.expand_dims(te_x[i], axis=0).astype(in_det["dtype"]))
        interp.invoke()
        tfl_probs.append(np.asarray(interp.get_tensor(out_det["index"])[0], dtype=np.float32))
    te_probs = np.stack(tfl_probs, axis=0)

    # Parity vs winner Keras XPU
    win_m = keras.models.load_model(winner_keras)
    win_m.to(dev)
    k_res = eval_xpu(win_m, te_imgs[: min(24, len(te_imgs))], te_y[: min(24, len(te_y))], dev)
    max_diff = float(np.max(np.abs(te_probs[: len(k_res["probs"])] - k_res["probs"])))
    del win_m
    torch.xpu.empty_cache()

    te_preds = np.argmax(te_probs, axis=1)
    te_confs = np.max(te_probs, axis=1)
    te_acc = float(accuracy_score(te_y, te_preds))
    te_mf1 = float(f1_score(te_y, te_preds, average="macro", zero_division=0))
    te_wf1 = float(f1_score(te_y, te_preds, average="weighted", zero_division=0))
    cm = confusion_matrix(te_y, te_preds, labels=list(range(num_classes)))

    # Accepted high-confidence accuracy
    acc_mask = te_confs >= conf_cal["threshold"]
    accepted_cov = float(np.mean(acc_mask))
    accepted_acc = float(np.mean(te_preds[acc_mask] == te_y[acc_mask])) if np.any(acc_mask) else 0.0

    precs, recs, f1s, sups = precision_recall_fscore_support(te_y, te_preds, labels=list(range(num_classes)), zero_division=0)
    per_class = {
        class_names[i]: {
            "precision": round(float(precs[i]), 4),
            "recall": round(float(recs[i]), 4),
            "f1": round(float(f1s[i]), 4),
            "support": int(sups[i]),
        }
        for i in range(num_classes)
    }
    cls_rep_str = classification_report(te_y, te_preds, labels=list(range(num_classes)), target_names=class_names, digits=4, zero_division=0)

    hist = best_overall["history"]
    eps = [int(r["epoch"]) for r in hist]
    render_curve_chart(eps, [r["train_acc"] for r in hist], [r["val_acc"] for r in hist], f"{task_name} ({winner_arch}) Accuracy", "Accuracy", out_dir / "accuracy_curve.png")
    render_curve_chart(eps, [r["train_loss"] for r in hist], [r["val_loss"] for r in hist], f"{task_name} ({winner_arch}) Loss", "Loss", out_dir / "loss_curve.png")
    render_confusion_matrix(cm, class_names, f"{task_name} Test Confusion Matrix (n={len(te_y)}, acc={te_acc:.3f})", out_dir / "confusion_matrix.png")

    meta_payload = {
        "task": task_name,
        "architecture": f"{winner_arch} (ImageNet pretrained, float16 TFLite quantized)",
        "image_size": list(IMAGE_SIZE),
        "channel_order": "RGB",
        "preprocessing": "(pixel_float32 / 127.5) - 1.0",
        "classes": class_names,
        "confidence_threshold": conf_cal["threshold"],
        "tflite_model": tflite_path.name,
        "tflite_size_bytes": tfl_bytes,
        "tflite_sha256": tfl_sha,
        "training_device": f"xpu:0 ({hw_info['adapter_name']}, driver={hw_info['driver_version']})",
        **(extra_metadata or {}),
    }
    atomic_write_text(json.dumps(meta_payload, indent=2), out_dir / "metadata.json")

    eval_payload = {
        "task": task_name,
        "hardware": hw_info,
        "architecture_comparison": comparison_results,
        "selected_architecture": winner_arch,
        "best_epoch": best_overall["best_epoch"],
        "confidence_calibration": conf_cal,
        "export_parity_max_diff": float(f"{max_diff:.2e}"),
        "dataset_splits": {
            "train": len(tr_imgs),
            "val": len(va_imgs),
            "test": len(te_imgs),
        },
        "test_metrics": {
            "accuracy": round(te_acc, 4),
            "macro_f1": round(te_mf1, 4),
            "weighted_f1": round(te_wf1, 4),
            "thresholded_coverage": round(accepted_cov, 4),
            "thresholded_accuracy": round(accepted_acc, 4),
            "per_class": per_class,
            "confusion_matrix": cm.tolist(),
            "classification_report": cls_rep_str,
        },
        "history": hist,
        "elapsed_seconds": round(time.time() - t_start, 2),
    }
    atomic_write_text(json.dumps(eval_payload, indent=2), out_dir / "evaluation_summary.json")

    # Also save concise history CSV
    with open(out_dir / "training_history.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(hist[0].keys()))
        wr.writeheader()
        wr.writerows(hist)

    log(f"=== Completed [{task_name}] ===")
    log(f"Test Acc={te_acc:.4f}, Macro-F1={te_mf1:.4f}, Threshold ({conf_cal['threshold']:.3f}) Acc={accepted_acc:.4f} @ Cov={accepted_cov:.1%}")
    log(f"\n{cls_rep_str}")
    return eval_payload
