"""Train, evaluate, export, and verify MobileNetV2 Biryani vs Other Food classifier on Intel XPU."""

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
os.environ.setdefault("KERAS_HOME", str(KERAS_CACHE_DIR))
os.environ.setdefault("SYCL_CACHE_PERSISTENT", "1")
os.environ.setdefault("SYCL_CACHE_DIR", str(XPU_CACHE_DIR / "sycl"))
os.environ.setdefault("NEO_CACHE_PERSISTENT", "1")
os.environ.setdefault("NEO_CACHE_DIR", str(XPU_CACHE_DIR / "neo"))
os.environ["TF_CPP_MIN_LOG_LEVEL"] = "2"

import json
import subprocess
import sys
import time
import zipfile

import keras
import numpy as np
import torch
from PIL import Image, ImageDraw, ImageEnhance, ImageFont
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    roc_auc_score,
    recall_score,
)
from sklearn.utils.class_weight import compute_class_weight

IMAGE_SIZE = (224, 224)
SEED = 42
MANIFEST_PATH = WORK_DIR / "dataset_manifest.json"
KERAS_MODEL_PATH = WORK_DIR / "biryani_classifier.keras"
TFLITE_MODEL_PATH = WORK_DIR / "biryani_classifier.tflite"
METADATA_PATH = WORK_DIR / "metadata.json"
EVAL_JSON_PATH = WORK_DIR / "evaluation_summary.json"
EVAL_MD_PATH = WORK_DIR / "evaluation_summary.md"
ERROR_GRID_PATH = WORK_DIR / "test_errors.png"
HELDOUT_DIR = WORK_DIR / "heldout_samples"
ZIP_PATH = WORK_DIR / "foodsafe_biryani_model.zip"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def set_seeds(seed: int = SEED) -> None:
    np.random.seed(seed)
    torch.manual_seed(seed)
    if hasattr(torch, "xpu") and torch.xpu.is_available():
        torch.xpu.manual_seed_all(seed)


def preprocess_mobilenet_v2(arr_uint8_or_float: np.ndarray) -> np.ndarray:
    """Apply MobileNetV2 ImageNet preprocessing: RGB [0, 255] -> float32 [-1.0, 1.0]."""
    arr = arr_uint8_or_float.astype(np.float32)
    return keras.applications.mobilenet_v2.preprocess_input(arr)


def load_split_arrays(items: list[dict], target_size: tuple[int, int] | None = IMAGE_SIZE):
    """Load RGB uint8 images and binary labels from dataset manifest entries."""
    imgs = []
    labels = []
    for rec in items:
        img_path = WORK_DIR / rec["path"]
        with Image.open(img_path) as im:
            rgb = im.convert("RGB")
            if target_size is not None and rgb.size != target_size:
                rgb = rgb.resize(target_size, Image.Resampling.BILINEAR)
            imgs.append(np.asarray(rgb, dtype=np.uint8))
        labels.append(int(rec["binary_label"]))
    return imgs, np.asarray(labels, dtype=np.float32)


def augment_pil_image(pil_img: Image.Image, rng: np.random.Generator) -> Image.Image:
    """Apply randomized training-only augmentations before MobileNetV2 preprocessing."""
    w, h = pil_img.size
    # Random resized crop (scale 0.75 - 1.0, aspect ratio 0.9 - 1.1)
    scale = float(rng.uniform(0.75, 1.0))
    ratio = float(rng.uniform(0.9, 1.1))
    area = w * h * scale
    crop_w = min(w, max(64, int(round(np.sqrt(area * ratio)))))
    crop_h = min(h, max(64, int(round(np.sqrt(area / ratio)))))
    left = int(rng.integers(0, max(1, w - crop_w + 1)))
    top = int(rng.integers(0, max(1, h - crop_h + 1)))
    img = pil_img.crop((left, top, left + crop_w, top + crop_h))
    img = img.resize(IMAGE_SIZE, Image.Resampling.BILINEAR)

    if rng.random() < 0.5:
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    angle = float(rng.uniform(-15.0, 15.0))
    if abs(angle) > 0.5:
        img = img.rotate(angle, resample=Image.Resampling.BILINEAR, fillcolor=(128, 128, 128))

    # Mild brightness, contrast, and saturation jitter (preserve saffron/turmeric hue cues)
    if rng.random() < 0.8:
        img = ImageEnhance.Brightness(img).enhance(float(rng.uniform(0.85, 1.15)))
        img = ImageEnhance.Contrast(img).enhance(float(rng.uniform(0.85, 1.15)))
        img = ImageEnhance.Color(img).enhance(float(rng.uniform(0.85, 1.15)))
    return img


class AugmentedTrainSequence(keras.utils.PyDataset):
    """Training batch sequence applying training-only augmentation and balanced sample weights."""

    def __init__(
        self,
        raw_images: list[np.ndarray],
        labels: np.ndarray,
        sample_weights: np.ndarray,
        batch_size: int = 16,
        seed: int = SEED,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.raw_images = raw_images
        self.labels = labels.astype(np.float32)
        self.sample_weights = sample_weights.astype(np.float32)
        self.batch_size = int(batch_size)
        self.rng = np.random.default_rng(seed)
        self.indices = np.arange(len(self.raw_images))
        self.rng.shuffle(self.indices)

    def __len__(self) -> int:
        return int(np.ceil(len(self.raw_images) / self.batch_size))

    def on_epoch_end(self) -> None:
        self.rng.shuffle(self.indices)

    def __getitem__(self, idx: int):
        low = idx * self.batch_size
        high = min(low + self.batch_size, len(self.raw_images))
        batch_idx = self.indices[low:high]

        batch_x = np.empty((len(batch_idx), IMAGE_SIZE[1], IMAGE_SIZE[0], 3), dtype=np.float32)
        for i, sample_i in enumerate(batch_idx):
            pil_img = Image.fromarray(self.raw_images[sample_i])
            aug_img = augment_pil_image(pil_img, self.rng)
            batch_x[i] = preprocess_mobilenet_v2(np.asarray(aug_img, dtype=np.float32))

        batch_y = self.labels[batch_idx].reshape(-1, 1)
        batch_w = self.sample_weights[batch_idx]
        return batch_x, batch_y, batch_w


def build_mobilenetv2_binary(dropout_rate: float = 0.25):
    """Build MobileNetV2 with ImageNet weights and binary sigmoid classification head."""
    base_model = keras.applications.MobileNetV2(
        input_shape=(IMAGE_SIZE[1], IMAGE_SIZE[0], 3),
        include_top=False,
        weights="imagenet",
    )
    base_model.trainable = False

    inputs = keras.Input(shape=(IMAGE_SIZE[1], IMAGE_SIZE[0], 3), name="image_input")
    x = base_model(inputs, training=False)
    x = keras.layers.GlobalAveragePooling2D(name="global_avg_pool")(x)
    x = keras.layers.Dropout(dropout_rate, name="head_dropout")(x)
    outputs = keras.layers.Dense(1, activation="sigmoid", name="biryani_prob")(x)
    model = keras.Model(inputs=inputs, outputs=outputs, name="foodsafe_biryani_mobilenetv2")
    return model, base_model


def verify_xpu_environment_and_single_batch(
    sample_x: np.ndarray, sample_y: np.ndarray
) -> dict:
    """Verify Intel XPU availability and run one real MobileNetV2 training batch on XPU."""
    if not hasattr(torch, "xpu") or not torch.xpu.is_available():
        raise RuntimeError(
            "Intel XPU device is not available (torch.xpu.is_available() == False). "
            "Refusing to fall back silently to CPU."
        )

    adapter_name = torch.xpu.get_device_name(0)
    props = torch.xpu.get_device_properties(0)
    keras_dev = keras.src.backend.torch.core.get_device()
    log("=== Intel XPU Training Verification ===")
    log(f"Keras version: {keras.__version__} | Backend: {keras.backend.backend()} | Torch device: {keras_dev}")
    log(f"PyTorch version: {torch.__version__} | Adapter: {adapter_name} | Total memory: {props.total_memory // (1024*1024)} MB")
    assert keras.backend.backend() == "torch", f"Expected torch backend, got {keras.backend.backend()}"
    assert str(keras_dev).startswith("xpu"), f"Expected Keras torch device 'xpu', got {keras_dev}"

    model, _ = build_mobilenetv2_binary()
    optimizer = keras.optimizers.Adam(learning_rate=1e-3)
    loss_fn = keras.losses.BinaryCrossentropy()
    optimizer.build(model.trainable_variables)

    x_tensor = keras.ops.convert_to_tensor(sample_x, dtype="float32")
    y_tensor = keras.ops.convert_to_tensor(sample_y.reshape(-1, 1), dtype="float32")

    model.zero_grad()
    preds = model(x_tensor, training=True)
    loss = loss_fn(y_tensor, preds)
    loss.backward()
    torch.xpu.synchronize()

    trainable_param = model.trainable_weights[0]
    grad = trainable_param.value.grad
    param_before = trainable_param.value.detach().clone()

    with torch.no_grad():
        optimizer.apply([v.value.grad for v in model.trainable_weights], model.trainable_weights)
    torch.xpu.synchronize()
    param_after = trainable_param.value.detach().clone()
    max_delta = float(torch.max(torch.abs(param_after - param_before)).item())

    info = {
        "adapter_name": adapter_name,
        "device_id": hex(props.device_id),
        "total_memory_mb": int(props.total_memory // (1024 * 1024)),
        "input_device": str(x_tensor.device),
        "trainable_param_name": trainable_param.name,
        "trainable_param_device": str(trainable_param.value.device),
        "gradient_device": str(grad.device) if grad is not None else None,
        "single_batch_loss": float(loss.item()),
        "max_param_update_delta": max_delta,
    }
    log(
        f"Single-batch check passed -> Adapter='{adapter_name}', "
        f"input={info['input_device']}, param={info['trainable_param_device']}, "
        f"grad={info['gradient_device']}, loss={info['single_batch_loss']:.6f}, "
        f"param_delta={max_delta:.6e}"
    )

    assert x_tensor.device.type == "xpu"
    assert trainable_param.value.device.type == "xpu"
    assert grad is not None and grad.device.type == "xpu"
    assert max_delta > 0.0

    del model, optimizer, x_tensor, y_tensor, preds, loss, param_before, param_after
    keras.backend.clear_session()
    torch.xpu.empty_cache()
    return info


class TrainingLoopDeviceAndPRAUCCallback(keras.callbacks.Callback):
    """Verify training-loop XPU placement, compute exact val PR-AUC, and checkpoint best model."""

    def __init__(
        self,
        val_x: np.ndarray,
        val_y: np.ndarray,
        checkpoint_path: Path,
        stage_name: str,
        initial_best_pr_auc: float = -1.0,
    ):
        super().__init__()
        self.val_x = val_x
        self.val_y = val_y.astype(int)
        self.checkpoint_path = checkpoint_path
        self.stage_name = stage_name
        self.best_pr_auc = float(initial_best_pr_auc)
        self.best_epoch = None
        self.device_verified = False
        self.history_rows = []

    def on_train_batch_begin(self, batch, logs=None):
        if not self.device_verified and batch == 0:
            p = self.model.trainable_weights[0].value
            if p.device.type != "xpu":
                raise RuntimeError(f"[{self.stage_name}] Training parameter on unexpected device: {p.device}")
            log(f"[{self.stage_name}] Verified training-loop device placement: {p.device}")
            self.device_verified = True

    def on_epoch_end(self, epoch, logs=None):
        torch.xpu.synchronize()
        val_probs = self.model.predict(self.val_x, batch_size=16, verbose=0).reshape(-1)
        torch.xpu.synchronize()
        pr_auc = float(average_precision_score(self.val_y, val_probs))
        roc_auc = float(roc_auc_score(self.val_y, val_probs))
        val_preds_05 = (val_probs >= 0.5).astype(int)
        f1_at_05 = float(f1_score(self.val_y, val_preds_05, pos_label=1, zero_division=0))

        if logs is not None:
            logs["val_pr_auc"] = pr_auc
            logs["val_roc_auc"] = roc_auc
            logs["val_f1_at_05"] = f1_at_05

        improved = pr_auc > self.best_pr_auc
        if improved:
            self.best_pr_auc = pr_auc
            self.best_epoch = epoch + 1
            self.model.save(self.checkpoint_path)

        row = {
            "stage": self.stage_name,
            "epoch": epoch + 1,
            "train_loss": round(float(logs.get("loss", 0.0)), 6),
            "val_loss": round(float(logs.get("val_loss", 0.0)), 6),
            "val_pr_auc": round(pr_auc, 6),
            "val_roc_auc": round(roc_auc, 6),
            "val_f1_at_05": round(f1_at_05, 6),
            "saved_best": improved,
        }
        self.history_rows.append(row)
        marker = " *BEST*" if improved else ""
        log(
            f"[{self.stage_name}] Epoch {epoch+1:2d} | train_loss={row['train_loss']:.4f} | "
            f"val_loss={row['val_loss']:.4f} | val_pr_auc={pr_auc:.4f} | "
            f"val_roc_auc={roc_auc:.4f} | val_f1@0.5={f1_at_05:.4f}{marker}"
        )


def is_oom_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "out of memory" in msg or "allocation failed" in msg or "ur_result_error_out_of_device_memory" in msg


def run_training_with_oom_retry(
    train_raw: list[np.ndarray],
    train_y: np.ndarray,
    sample_weights: np.ndarray,
    val_x: np.ndarray,
    val_y: np.ndarray,
) -> tuple[dict, list[dict]]:
    """Train Stage 1 (frozen head) then Stage 2 (fine-tuned top blocks), retrying smaller batch on OOM."""
    batch_candidates = [16, 8, 4]
    last_exc = None

    for bs in batch_candidates:
        try:
            set_seeds(SEED)
            keras.backend.clear_session()
            log(f"Starting training run with batch_size={bs} on Intel XPU...")
            train_seq = AugmentedTrainSequence(
                train_raw, train_y, sample_weights, batch_size=bs, seed=SEED
            )

            # Stage 1: Frozen MobileNetV2 backbone, train classification head
            model, base_model = build_mobilenetv2_binary(dropout_rate=0.25)
            model.compile(
                optimizer=keras.optimizers.Adam(learning_rate=1e-3),
                loss=keras.losses.BinaryCrossentropy(),
            )
            cb1 = TrainingLoopDeviceAndPRAUCCallback(
                val_x=val_x,
                val_y=val_y,
                checkpoint_path=KERAS_MODEL_PATH,
                stage_name="stage1_frozen_head",
                initial_best_pr_auc=-1.0,
            )
            es1 = keras.callbacks.EarlyStopping(
                monitor="val_pr_auc",
                mode="max",
                patience=5,
                restore_best_weights=True,
                verbose=1,
            )
            val_y_col = val_y.reshape(-1, 1)
            log("=== Stage 1: Training head with MobileNetV2 backbone frozen ===")
            model.fit(
                train_seq,
                validation_data=(val_x, val_y_col),
                epochs=12,
                callbacks=[cb1, es1],
                verbose=0,
            )
            torch.xpu.synchronize()
            stage1_best_pr_auc = cb1.best_pr_auc
            log(f"Stage 1 finished. Best val PR-AUC = {stage1_best_pr_auc:.6f} (epoch {cb1.best_epoch})")

            # Stage 2: Load best Stage 1 checkpoint and fine-tune top MobileNetV2 layers
            keras.backend.clear_session()
            torch.xpu.empty_cache()
            model = keras.models.load_model(KERAS_MODEL_PATH)
            # Find MobileNetV2 backbone inside loaded model
            backbone = next(l for l in model.layers if "mobilenetv2" in l.name.lower())
            backbone.trainable = True
            for idx, layer in enumerate(backbone.layers):
                if idx < 100 or isinstance(layer, keras.layers.BatchNormalization):
                    layer.trainable = False
                else:
                    layer.trainable = True

            trainable_count = sum(1 for v in model.trainable_weights)
            log(f"=== Stage 2: Fine-tuning top MobileNetV2 layers (trainable tensors: {trainable_count}) ===")
            model.compile(
                optimizer=keras.optimizers.Adam(learning_rate=3e-5),
                loss=keras.losses.BinaryCrossentropy(),
            )
            cb2 = TrainingLoopDeviceAndPRAUCCallback(
                val_x=val_x,
                val_y=val_y,
                checkpoint_path=KERAS_MODEL_PATH,
                stage_name="stage2_finetune",
                initial_best_pr_auc=stage1_best_pr_auc,
            )
            es2 = keras.callbacks.EarlyStopping(
                monitor="val_pr_auc",
                mode="max",
                patience=4,
                restore_best_weights=False,
                verbose=1,
            )
            train_seq_ft = AugmentedTrainSequence(
                train_raw, train_y, sample_weights, batch_size=bs, seed=SEED + 1
            )
            model.fit(
                train_seq_ft,
                validation_data=(val_x, val_y_col),
                epochs=10,
                callbacks=[cb2, es2],
                verbose=0,
            )
            torch.xpu.synchronize()
            best_overall = max(stage1_best_pr_auc, cb2.best_pr_auc)
            log(f"Stage 2 finished. Best overall val PR-AUC = {best_overall:.6f}")

            history = cb1.history_rows + cb2.history_rows
            train_info = {
                "batch_size": bs,
                "stage1_best_val_pr_auc": round(stage1_best_pr_auc, 6),
                "stage1_best_epoch": cb1.best_epoch,
                "stage2_best_val_pr_auc": round(cb2.best_pr_auc, 6),
                "stage2_best_epoch": cb2.best_epoch,
                "best_val_pr_auc": round(best_overall, 6),
            }
            return train_info, history

        except Exception as exc:
            if is_oom_error(exc):
                log(f"XPU Out-Of-Memory at batch_size={bs}: {exc}. Retrying with smaller batch size...")
                last_exc = exc
                keras.backend.clear_session()
                torch.xpu.empty_cache()
                continue
            raise

    raise RuntimeError(f"Exhausted batch sizes {batch_candidates} due to XPU OOM: {last_exc}")


def select_best_f1_threshold(y_true: np.ndarray, probs: np.ndarray) -> dict:
    """Select decision threshold on validation set maximizing biryani (class 1) F1."""
    y_int = y_true.astype(int)
    candidates = np.unique(
        np.concatenate([np.linspace(0.05, 0.95, 181), np.clip(probs, 0.01, 0.99)])
    )
    best = None
    for thresh in candidates:
        preds = (probs >= thresh).astype(int)
        f1 = float(f1_score(y_int, preds, pos_label=1, zero_division=0))
        prec = float(precision_score(y_int, preds, pos_label=1, zero_division=0))
        rec = float(recall_score(y_int, preds, pos_label=1, zero_division=0))
        key = (round(f1, 12), -abs(float(thresh) - 0.5))
        if best is None or key > best["sort_key"]:
            best = {
                "threshold": float(thresh),
                "val_biryani_f1": f1,
                "val_biryani_precision": prec,
                "val_biryani_recall": rec,
                "sort_key": key,
            }
    best.pop("sort_key", None)
    return best


def save_error_grid(
    fps: list[dict], fns: list[dict], out_path: Path
) -> bool:
    """Render false positives and false negatives into a visual diagnostic image."""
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
        img = Image.open(WORK_DIR / rec["path"]).convert("RGB").resize((224, 224), Image.Resampling.BILINEAR)
        canvas.paste(img, (x0 + 8, y0 + 8))
        title = (
            f"{err_type} | true={rec['source_class']}\n"
            f"p_biryani={rec['prob']:.4f}"
        )
        color = (185, 28, 28) if err_type == "FP" else (180, 83, 9)
        draw.text((x0 + 10, y0 + 236), title, fill=color, font=font)

    canvas.save(out_path, format="PNG")
    return True


def export_keras_to_tflite_subprocess(keras_path: Path, tflite_path: Path) -> int:
    """Convert saved .keras model to .tflite in a clean TensorFlow-backend subprocess."""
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
with open(r'{tflite_path}', 'wb') as f:
    f.write(tflite_bytes)
print(len(tflite_bytes))
"""
    res = subprocess.run(
        [sys.executable, "-c", convert_script],
        capture_output=True,
        text=True,
        check=True,
    )
    byte_len = int(res.stdout.strip().splitlines()[-1])
    log(f"Exported TFLite model: {tflite_path} ({byte_len:,} bytes)")
    return byte_len


def create_heldout_jpg_png_samples(test_items: list[dict], heldout_dir: Path) -> list[dict]:
    """Save 10 held-out test photos (5 biryani, 5 other_food) as real JPG and PNG files."""
    if heldout_dir.exists():
        import shutil
        shutil.rmtree(heldout_dir)
    heldout_dir.mkdir(parents=True, exist_ok=True)

    b_items = [x for x in test_items if x["binary_label"] == 1][:5]
    # Pick 5 distinct other_food dish classes when possible
    o_items = []
    seen_cls = set()
    for x in test_items:
        if x["binary_label"] == 0 and x["source_class"] not in seen_cls:
            o_items.append(x)
            seen_cls.add(x["source_class"])
        if len(o_items) == 5:
            break

    samples = []
    for i, item in enumerate(b_items + o_items):
        ext = ".jpg" if i % 2 == 0 else ".png"
        out_name = f"heldout_{i:02d}_{item['binary_name']}_{item['source_class']}{ext}"
        out_path = heldout_dir / out_name
        with Image.open(WORK_DIR / item["path"]) as im:
            rgb = im.convert("RGB")
            if ext == ".jpg":
                rgb.save(out_path, format="JPEG", quality=95)
            else:
                rgb.save(out_path, format="PNG")
        samples.append({
            "file": str(out_path),
            "filename": out_name,
            "format": ext.lstrip(".").upper(),
            "true_label": item["binary_label"],
            "true_name": item["binary_name"],
            "source_class": item["source_class"],
        })
    return samples


def main() -> None:
    t_start = time.time()
    set_seeds(SEED)

    if not MANIFEST_PATH.exists():
        raise FileNotFoundError(f"Dataset manifest not found at {MANIFEST_PATH}. Run prepare_dataset.py first.")

    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    # Load prepared dataset arrays
    log("Loading prepared dataset splits...")
    train_raw, train_y = load_split_arrays(manifest["items"]["train"], target_size=None)
    val_raw, val_y = load_split_arrays(manifest["items"]["val"], target_size=IMAGE_SIZE)
    test_raw, test_y = load_split_arrays(manifest["items"]["test"], target_size=IMAGE_SIZE)

    val_x = np.stack([preprocess_mobilenet_v2(img) for img in val_raw], axis=0)
    test_x = np.stack([preprocess_mobilenet_v2(img) for img in test_raw], axis=0)
    log(
        f"Loaded arrays -> train={len(train_raw)} (biryani={int(train_y.sum())}), "
        f"val={len(val_x)} (biryani={int(val_y.sum())}), "
        f"test={len(test_x)} (biryani={int(test_y.sum())})"
    )

    # 1. Verify single real MobileNetV2 training batch on Intel XPU before full training
    sample_x = np.stack(
        [
            preprocess_mobilenet_v2(
                np.asarray(Image.fromarray(img).resize(IMAGE_SIZE, Image.Resampling.BILINEAR))
            )
            for img in train_raw[:4]
        ],
        axis=0,
    )
    sample_y = train_y[:4]
    xpu_check = verify_xpu_environment_and_single_batch(sample_x, sample_y)

    # 2. Compute balanced class weights from training split
    classes = np.array([0, 1])
    cw_vals = compute_class_weight(class_weight="balanced", classes=classes, y=train_y.astype(int))
    class_weight_map = {0: float(cw_vals[0]), 1: float(cw_vals[1])}
    sample_weights = np.where(train_y == 1.0, class_weight_map[1], class_weight_map[0]).astype(np.float32)
    log(f"Computed balanced training class weights: {class_weight_map}")

    # 3. Full two-stage training on Intel XPU
    train_info, history = run_training_with_oom_retry(
        train_raw=train_raw,
        train_y=train_y,
        sample_weights=sample_weights,
        val_x=val_x,
        val_y=val_y,
    )

    # 4. Reload best checkpoint and select threshold maximizing validation biryani F1
    keras.backend.clear_session()
    best_model = keras.models.load_model(KERAS_MODEL_PATH)
    log(f"Reloaded best checkpoint from {KERAS_MODEL_PATH}")

    val_probs = best_model.predict(val_x, batch_size=32, verbose=0).reshape(-1)
    torch.xpu.synchronize()
    val_pr_auc = float(average_precision_score(val_y.astype(int), val_probs))
    thresh_info = select_best_f1_threshold(val_y, val_probs)
    threshold = thresh_info["threshold"]
    log(
        f"Validation threshold tuning -> best threshold={threshold:.4f} | "
        f"val_pr_auc={val_pr_auc:.4f}, val_biryani_f1={thresh_info['val_biryani_f1']:.4f} "
        f"(P={thresh_info['val_biryani_precision']:.4f}, R={thresh_info['val_biryani_recall']:.4f})"
    )

    # 5. Evaluate best checkpoint on reserved official test split
    test_probs = best_model.predict(test_x, batch_size=32, verbose=0).reshape(-1)
    torch.xpu.synchronize()
    test_y_int = test_y.astype(int)
    test_preds = (test_probs >= threshold).astype(int)

    test_precision = float(precision_score(test_y_int, test_preds, pos_label=1, zero_division=0))
    test_recall = float(recall_score(test_y_int, test_preds, pos_label=1, zero_division=0))
    test_f1 = float(f1_score(test_y_int, test_preds, pos_label=1, zero_division=0))
    test_pr_auc = float(average_precision_score(test_y_int, test_probs))
    test_roc_auc = float(roc_auc_score(test_y_int, test_probs))
    test_acc = float(accuracy_score(test_y_int, test_preds))
    cm = confusion_matrix(test_y_int, test_preds, labels=[0, 1])
    tn, fp, fn, tp = [int(v) for v in cm.ravel()]

    log("=== Reserved Test Set Results ===")
    log(f"  Accuracy          : {test_acc:.4f}")
    log(f"  Biryani Precision : {test_precision:.4f}")
    log(f"  Biryani Recall    : {test_recall:.4f}")
    log(f"  Biryani F1        : {test_f1:.4f}")
    log(f"  Biryani PR-AUC    : {test_pr_auc:.4f}")
    log(f"  ROC-AUC           : {test_roc_auc:.4f}")
    log("  Confusion Matrix (rows=Actual, cols=Predicted):")
    log(f"    Actual Other (0)   -> Pred Other (0): {tn:4d} | Pred Biryani (1): {fp:4d}")
    log(f"    Actual Biryani (1) -> Pred Other (0): {fn:4d} | Pred Biryani (1): {tp:4d}")

    # Collect false positives & false negatives
    false_positives = []
    false_negatives = []
    for item, y_t, y_p, prob in zip(manifest["items"]["test"], test_y_int, test_preds, test_probs):
        rec = {
            "path": item["path"],
            "source_class": item["source_class"],
            "true_label": int(y_t),
            "pred_label": int(y_p),
            "prob": round(float(prob), 6),
        }
        if y_t == 0 and y_p == 1:
            false_positives.append(rec)
        elif y_t == 1 and y_p == 0:
            false_negatives.append(rec)

    false_positives.sort(key=lambda r: r["prob"], reverse=True)
    false_negatives.sort(key=lambda r: r["prob"])

    log(f"False Positives ({len(false_positives)} total, showing up to 5):")
    for r in false_positives[:5]:
        log(f"  FP: file={Path(r['path']).name}, actual='{r['source_class']}', p_biryani={r['prob']:.4f}")
    log(f"False Negatives ({len(false_negatives)} total, showing up to 5):")
    for r in false_negatives[:5]:
        log(f"  FN: file={Path(r['path']).name}, actual='{r['source_class']}', p_biryani={r['prob']:.4f}")

    error_grid_saved = save_error_grid(false_positives, false_negatives, ERROR_GRID_PATH)
    if error_grid_saved:
        log(f"Saved error examples grid to {ERROR_GRID_PATH}")

    # 6. Export TFLite & save metadata.json
    tflite_bytes = export_keras_to_tflite_subprocess(KERAS_MODEL_PATH, TFLITE_MODEL_PATH)

    metadata = {
        "model_name": "FoodSafe AI Biryani Classifier",
        "task": "Binary Dish Recognition (Biryani vs Other Food)",
        "architecture": "MobileNetV2 (ImageNet weights, binary sigmoid head)",
        "image_size": [IMAGE_SIZE[0], IMAGE_SIZE[1]],
        "channel_order": "RGB",
        "input_shape": [1, IMAGE_SIZE[1], IMAGE_SIZE[0], 3],
        "input_dtype": "float32",
        "input_range": [-1.0, 1.0],
        "preprocessing": "Resize RGB image to 224x224 (bilinear) and apply keras.applications.mobilenet_v2.preprocess_input: (pixel_float32 / 127.5) - 1.0",
        "label_mapping": {"other_food": 0, "biryani": 1},
        "id_to_label": {"0": "other_food", "1": "biryani"},
        "decision_threshold": round(float(threshold), 6),
        "dataset": manifest["dataset"],
        "biryani_source_class_id": manifest["biryani_source_class_id"],
        "biryani_source_class_name": manifest["biryani_source_class_name"],
        "training_device": f"xpu:0 ({xpu_check['adapter_name']}, device_id={xpu_check['device_id']})",
        "training_framework": f"Keras {keras.__version__} (PyTorch {torch.__version__} XPU backend)",
        "export_route": "Keras (.keras) -> TensorFlow backend -> tf.lite.TFLiteConverter.from_keras_model -> .tflite",
        "native_checkpoint": KERAS_MODEL_PATH.name,
        "tflite_model": TFLITE_MODEL_PATH.name,
        "tflite_size_bytes": tflite_bytes,
    }
    with open(METADATA_PATH, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)
    log(f"Saved metadata to {METADATA_PATH}")

    # 7. Reload TFLite and compare paired predictions on held-out JPG and PNG photos from both classes
    sys.path.insert(0, str(WORK_DIR))
    from predict import predict_image, preprocess_image_file

    heldout_samples = create_heldout_jpg_png_samples(manifest["items"]["test"], HELDOUT_DIR)
    paired_results = []
    max_diff = 0.0
    all_agree = True

    log("=== Export Verification: Keras (XPU) vs Reloaded TFLite (CPU) on Held-Out Photos ===")
    for hs in heldout_samples:
        arr = preprocess_image_file(hs["file"], image_size=IMAGE_SIZE)
        keras_prob = float(best_model.predict(arr, verbose=0).reshape(-1)[0])
        tflite_res = predict_image(hs["file"], model_path=TFLITE_MODEL_PATH, metadata_path=METADATA_PATH)
        tflite_prob = float(tflite_res["biryani_probability"])
        diff = abs(keras_prob - tflite_prob)
        max_diff = max(max_diff, diff)

        keras_label = 1 if keras_prob >= threshold else 0
        tflite_label = int(tflite_res["class_id"])
        agree = keras_label == tflite_label
        all_agree = all_agree and agree

        pair = {
            "filename": hs["filename"],
            "format": hs["format"],
            "true_name": hs["true_name"],
            "source_class": hs["source_class"],
            "keras_score": round(keras_prob, 6),
            "tflite_score": round(tflite_prob, 6),
            "abs_diff": float(f"{diff:.2e}"),
            "keras_label": "biryani" if keras_label == 1 else "other_food",
            "tflite_label": tflite_res["label"],
            "labels_agree": agree,
        }
        paired_results.append(pair)
        log(
            f"  {pair['filename']:38s} | true={pair['true_name']:10s} | "
            f"keras={pair['keras_score']:.6f} ({pair['keras_label']:10s}) | "
            f"tflite={pair['tflite_score']:.6f} ({pair['tflite_label']:10s}) | "
            f"diff={diff:.2e} | agree={agree}"
        )

    log(f"Export parity summary: max_score_diff={max_diff:.2e}, all_labels_agree={all_agree}")
    if not all_agree or max_diff > 1e-4:
        raise RuntimeError(
            f"Export verification failed: all_agree={all_agree}, max_diff={max_diff:.6e}"
        )

    total_seconds = round(time.time() - t_start, 2)
    evaluation_summary = {
        "hardware_and_runtime": xpu_check,
        "dataset_splits": manifest["split_counts"],
        "deduplication": manifest["deduplication"],
        "class_weights": class_weight_map,
        "training_info": train_info,
        "training_history": history,
        "validation_threshold_tuning": thresh_info,
        "test_metrics": {
            "test_samples": int(len(test_y_int)),
            "accuracy": round(test_acc, 6),
            "biryani_precision": round(test_precision, 6),
            "biryani_recall": round(test_recall, 6),
            "biryani_f1": round(test_f1, 6),
            "biryani_pr_auc": round(test_pr_auc, 6),
            "roc_auc": round(test_roc_auc, 6),
            "confusion_matrix": {
                "labels": ["other_food (0)", "biryani (1)"],
                "tn": tn,
                "fp": fp,
                "fn": fn,
                "tp": tp,
                "matrix": [[tn, fp], [fn, tp]],
            },
        },
        "false_positives_top5": false_positives[:5],
        "false_negatives_top5": false_negatives[:5],
        "export_verification": {
            "max_score_difference": float(f"{max_diff:.2e}"),
            "all_labels_agree": all_agree,
            "paired_predictions": paired_results,
        },
        "total_pipeline_seconds": total_seconds,
    }
    with open(EVAL_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(evaluation_summary, f, indent=2)

    md_lines = [
        "# FoodSafe AI — Biryani vs Other Food Classifier Evaluation Summary",
        "",
        f"- **Training Device**: `{metadata['training_device']}`",
        f"- **Framework**: `{metadata['training_framework']}`",
        f"- **Model**: `{metadata['architecture']}`",
        f"- **Decision Threshold (Val Max F1)**: `{threshold:.6f}`",
        f"- **Total Pipeline Time**: `{total_seconds}s`",
        "",
        "## Dataset Counts (`biryani = 1`, `other_food = 0`)",
        f"- **Train**: {manifest['split_counts']['train']}",
        f"- **Validation**: {manifest['split_counts']['val']}",
        f"- **Test (Official Held-Out)**: {manifest['split_counts']['test']}",
        "",
        "## Reserved Test Set Metrics",
        f"- **Biryani Precision**: `{test_precision:.4f}`",
        f"- **Biryani Recall**: `{test_recall:.4f}`",
        f"- **Biryani F1**: `{test_f1:.4f}`",
        f"- **Biryani PR-AUC**: `{test_pr_auc:.4f}`",
        f"- **ROC-AUC**: `{test_roc_auc:.4f}`",
        f"- **Accuracy**: `{test_acc:.4f}`",
        "",
        "### Confusion Matrix",
        "| | Predicted Other Food (0) | Predicted Biryani (1) |",
        "|---|---|---|",
        f"| **Actual Other Food (0)** | {tn} (TN) | {fp} (FP) |",
        f"| **Actual Biryani (1)** | {fn} (FN) | {tp} (TP) |",
        "",
        "## Export Verification (Keras XPU vs Reloaded TFLite)",
        f"- **Max Score Difference**: `{max_diff:.2e}`",
        f"- **Predicted Label Agreement**: `{all_agree}` ({len(paired_results)}/{len(paired_results)} held-out JPG/PNG samples)",
    ]
    with open(EVAL_MD_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    # 8. Package verified artifacts into foodsafe_biryani_model.zip
    package_files = [
        TFLITE_MODEL_PATH,
        KERAS_MODEL_PATH,
        METADATA_PATH,
        WORK_DIR / "predict.py",
        EVAL_JSON_PATH,
        EVAL_MD_PATH,
    ]
    with zipfile.ZipFile(ZIP_PATH, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in package_files:
            zf.write(p, arcname=p.name)

    with zipfile.ZipFile(ZIP_PATH, "r") as zf:
        bad = zf.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP integrity check failed on {bad}")
        log(f"Created and verified ZIP package: {ZIP_PATH} ({ZIP_PATH.stat().st_size:,} bytes)")
        for info in zf.infolist():
            log(f"  ZIP entry: {info.filename:28s} ({info.file_size:,} bytes)")


if __name__ == "__main__":
    main()
