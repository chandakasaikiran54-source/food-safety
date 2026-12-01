# FoodSafe AI — Biryani vs Other Food Classifier Evaluation Summary

- **Training Device**: `xpu:0 (Intel(R) Graphics, device_id=0x7d41)`
- **Framework**: `Keras 3.15.1 (PyTorch 2.15.0+xpu XPU backend)`
- **Model**: `MobileNetV2 (ImageNet weights, binary sigmoid head)`
- **Decision Threshold (Val Max F1)**: `0.945000`
- **Total Pipeline Time**: `1117.68s`

## Dataset Counts (`biryani = 1`, `other_food = 0`)
- **Train**: {'biryani': 142, 'other_food': 2356, 'total': 2498}
- **Validation**: {'biryani': 35, 'other_food': 590, 'total': 625}
- **Test (Official Held-Out)**: {'biryani': 46, 'other_food': 915, 'total': 961}

## Reserved Test Set Metrics
- **Biryani Precision**: `0.8600`
- **Biryani Recall**: `0.9348`
- **Biryani F1**: `0.8958`
- **Biryani PR-AUC**: `0.9804`
- **ROC-AUC**: `0.9989`
- **Accuracy**: `0.9896`

### Confusion Matrix
| | Predicted Other Food (0) | Predicted Biryani (1) |
|---|---|---|
| **Actual Other Food (0)** | 908 (TN) | 7 (FP) |
| **Actual Biryani (1)** | 3 (FN) | 43 (TP) |

## Export Verification (Keras XPU vs Reloaded TFLite)
- **Max Score Difference**: `4.98e-07`
- **Predicted Label Agreement**: `True` (10/10 held-out JPG/PNG samples)
