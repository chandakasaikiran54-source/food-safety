"""Phase 4: Train Cooked Rice Variety Classifier cleanly on XPU + separate Raw Milled Grain benchmark."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "training_pipelines"))

from xpu_classifier_trainer import log, train_and_evaluate_task  # noqa: E402


def main() -> None:
    work_dir = Path(__file__).resolve().parent
    cooked_dir = work_dir / "data_cooked"
    raw_dir = work_dir / "data_raw"
    manifest_p = work_dir / "cooked_manifest.json"
    extra = {}
    if manifest_p.is_file():
        extra["cooked_dataset_audit"] = json.loads(manifest_p.read_text(encoding="utf-8"))

    # 1. Train & export DEPLOYED cooked rice variety model strictly on cooked/biryani imagery
    cooked_eval = train_and_evaluate_task(
        task_name="Cooked Rice Variety Classifier",
        data_dir=cooked_dir,
        out_dir=work_dir / "cooked_model",
        tflite_filename="cooked_rice_variety.tflite",
        frozen_epochs=4,
        max_epochs=15,
        patience=4,
        compare_archs=("mobilenet_v2", "efficientnet_b0"),
        min_confidence_coverage=0.55,
        extra_metadata=extra,
    )

    # 2. Separately evaluate raw milled grain benchmark ONLY as RAW domain report (never conflated!)
    if (raw_dir / "train").is_dir() and (raw_dir / "test").is_dir():
        log("Evaluating raw milled grain benchmark cleanly in isolated raw_model directory...")
        raw_eval = train_and_evaluate_task(
            task_name="Raw Milled Rice Grain Benchmark (Isolated from Cooked Evaluation)",
            data_dir=raw_dir,
            out_dir=work_dir / "raw_model",
            tflite_filename="raw_rice_variety.tflite",
            frozen_epochs=3,
            max_epochs=10,
            patience=3,
            compare_archs=("mobilenet_v2",),
            min_confidence_coverage=0.65,
            extra_metadata={"domain": "RAW_MILLED_GRAINS_ONLY", "source": "Mendeley DOI 10.17632/c5y6gjwdzh.1"},
        )
        combined_note = {
            "cooked_test_acc": cooked_eval["test_metrics"]["accuracy"],
            "cooked_test_macro_f1": cooked_eval["test_metrics"]["macro_f1"],
            "raw_test_acc": raw_eval["test_metrics"]["accuracy"],
            "raw_test_macro_f1": raw_eval["test_metrics"]["macro_f1"],
            "scientific_warning": "Raw milled grain accuracy reflects isolated laboratory backgrounds and is NEVER used to claim cooked rice accuracy.",
        }
        (work_dir / "domain_comparison.json").write_text(json.dumps(combined_note, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
