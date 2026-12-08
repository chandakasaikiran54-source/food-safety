"""Train and evaluate 12-Class Regional Biryani Classifier on Intel XPU & export regional_biryani.tflite."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from ai_edge_litert.interpreter import Interpreter
from PIL import Image
from sklearn.metrics import accuracy_score, f1_score

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "training_pipelines"))

from xpu_classifier_trainer import IMAGE_SIZE, log, preprocess_uint8_batch, train_and_evaluate_task  # noqa: E402


def evaluate_still_ood(tflite_path: Path, class_names: list[str], still_dir: Path, conf_thr: float) -> dict:
    if not still_dir.is_dir():
        return {"available": False}
    interp = Interpreter(model_path=str(tflite_path))
    interp.allocate_tensors()
    in_det = interp.get_input_details()[0]
    out_det = interp.get_output_details()[0]

    y_true, y_pred, confs, details = [], [], [], []
    andhra_preds = []
    c2i = {c.lower(): i for i, c in enumerate(class_names)}

    for cls_dir in sorted(still_dir.iterdir()):
        if not cls_dir.is_dir():
            continue
        cname = cls_dir.name.lower()
        for fp in sorted(cls_dir.glob("*.jpg")):
            try:
                with Image.open(fp) as im:
                    rgb = np.asarray(im.convert("RGB").resize(IMAGE_SIZE, Image.Resampling.BILINEAR), dtype=np.uint8)
                x = preprocess_uint8_batch(np.expand_dims(rgb, axis=0)).numpy().astype(in_det["dtype"])
                interp.set_tensor(in_det["index"], x)
                interp.invoke()
                probs = np.asarray(interp.get_tensor(out_det["index"])[0], dtype=np.float32)
                idx = int(np.argmax(probs))
                conf = float(probs[idx])
                pred_cls = class_names[idx]
                if cname in c2i:
                    y_true.append(c2i[cname])
                    y_pred.append(idx)
                    confs.append(conf)
                    details.append({"true": cname, "pred": pred_cls, "conf": round(conf, 4), "file": fp.name})
                elif cname == "andhra":
                    andhra_preds.append({"pred": pred_cls, "conf": round(conf, 4), "below_thr": conf < conf_thr, "file": fp.name})
            except Exception:
                continue

    out = {
        "available": True,
        "in_domain_still_count": len(y_true),
        "in_domain_still_accuracy": round(float(accuracy_score(y_true, y_pred)), 4) if y_true else None,
        "in_domain_still_macro_f1": round(float(f1_score(y_true, y_pred, average="macro", zero_division=0)), 4) if y_true else None,
        "andhra_ood_samples": andhra_preds,
        "sample_predictions": details[:25],
    }
    log(f"Independent Wikimedia Still Evaluation: n={len(y_true)}, acc={out['in_domain_still_accuracy']}, andhra_ood={len(andhra_preds)}")
    return out


def main() -> None:
    ml_dir = Path(__file__).resolve().parent
    data_dir = ml_dir / "datasets"
    cm_path = data_dir / "clean_manifest.json"
    extra = {
        "dataset_source": "IIIT Hyderabad 'How Does India Cook Biryani?' (12 regional styles, strict video-level split)",
        "covered_styles": 12,
        "untrained_requested_style": "Andhra Biryani (insufficient verified dataset; mapped to Unknown / Other when low-confidence)",
    }
    if cm_path.is_file():
        cm = json.loads(cm_path.read_text(encoding="utf-8"))
        extra["split_counts"] = cm.get("split_class_counts")

    summary = train_and_evaluate_task(
        task_name="12-Class Regional Biryani Style Classifier",
        data_dir=data_dir,
        out_dir=ml_dir / "models",
        tflite_filename="regional_biryani.tflite",
        frozen_epochs=4,
        max_epochs=18,
        patience=5,
        compare_archs=("mobilenet_v2", "efficientnet_b0"),
        min_confidence_coverage=0.50,
        extra_metadata=extra,
    )

    meta_classes = json.loads((ml_dir / "models" / "metadata.json").read_text(encoding="utf-8"))["classes"]
    still_res = evaluate_still_ood(
        ml_dir / "models" / "regional_biryani.tflite",
        meta_classes,
        data_dir / "real_smartphone_test",
        summary["confidence_calibration"]["threshold"],
    )
    summary["independent_still_photo_eval"] = still_res
    (ml_dir / "models" / "evaluation_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
