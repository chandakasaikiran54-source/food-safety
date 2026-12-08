"""Phase 2: Train and evaluate Biryani Variant & Dish Subtype Classifier on Intel XPU."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "training_pipelines"))

from xpu_classifier_trainer import train_and_evaluate_task  # noqa: E402


def main() -> None:
    work_dir = Path(__file__).resolve().parent
    data_dir = work_dir / "data"
    manifest = work_dir / "dataset_manifest.json"
    extra = {}
    if manifest.is_file():
        extra["dataset_audit"] = json.loads(manifest.read_text(encoding="utf-8"))

    train_and_evaluate_task(
        task_name="Biryani Variant & Rice Dish Classifier",
        data_dir=data_dir,
        out_dir=work_dir,
        tflite_filename="biryani_variant.tflite",
        frozen_epochs=4,
        max_epochs=15,
        patience=4,
        compare_archs=("mobilenet_v2", "efficientnet_b0"),
        min_confidence_coverage=0.58,
        extra_metadata=extra,
    )


if __name__ == "__main__":
    main()
