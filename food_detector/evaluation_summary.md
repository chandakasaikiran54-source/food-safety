# FoodSafe AI Stage 1 — Food vs Non-Food Validator Evaluation

- **GPU Device**: `xpu:0 (Intel(R) Graphics, driver=32.0.101.6737)`
- **TFLite Artifact**: `food_validator.tflite` (8,948,148 bytes)
- **Validation Accept Threshold (`FOOD_DETECTED`)**: `p_food >= 0.4130`
- **Validation Reject Threshold (`NOT_FOOD` vs `UNCERTAIN`)**: `p_food < 0.2065` (`[0.2065, 0.4130)` -> `UNCERTAIN`)
- **Blur Threshold (`focus_top4_lap_var`)**: `< 61.0`

## Reserved Test Set Metrics (LiteRT CPU Inference)
- **Accuracy**: `0.9805`
- **Food Precision**: `0.9898`
- **Food Recall**: `0.9627`
- **Food F1**: `0.9760`
- **Food PR-AUC**: `0.9960` | **ROC-AUC**: `0.9966`
- **False Positive Rate**: `0.0070` (`4` false positives out of `574` non-food images)

```text
precision    recall  f1-score   support

Non-Food (0)     0.9744    0.9930    0.9836       574
    Food (1)     0.9898    0.9627    0.9760       402

    accuracy                         0.9805       976
   macro avg     0.9821    0.9779    0.9798       976
weighted avg     0.9807    0.9805    0.9805       976
```

## Per-Category Test Breakdown
- `nonfood_person`: total=172, correct_strict=170, uncertain=2, false_decision=0 (strict=98.8%, non_accept_or_food=100.0%)
- `nonfood_vehicle`: total=122, correct_strict=122, uncertain=0, false_decision=0 (strict=100.0%, non_accept_or_food=100.0%)
- `nonfood_tech_book`: total=122, correct_strict=121, uncertain=0, false_decision=1 (strict=99.2%, non_accept_or_food=99.2%)
- `nonfood_animal_scene`: total=122, correct_strict=119, uncertain=1, false_decision=2 (strict=97.5%, non_accept_or_food=98.4%)
- `nonfood_empty_tableware`: total=36, correct_strict=34, uncertain=1, false_decision=1 (strict=94.4%, non_accept_or_food=97.2%)
- `food_dish`: total=311, correct_strict=304, uncertain=1, false_decision=6 (strict=97.8%, non_accept_or_food=97.8%)
- `food_with_person`: total=91, correct_strict=83, uncertain=2, false_decision=6 (strict=91.2%, non_accept_or_food=91.2%)
