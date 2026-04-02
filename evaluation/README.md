# Evaluation Module

This folder contains the complete model evaluation pipeline for SmartPark.

## Files

| File | Purpose |
| --- | --- |
| `evaluate_model.py` | Runs model evaluation, computes metrics, applies parking-specific gates, writes reports. |
| `thresholds.json` | Pass/fail thresholds for standard and parking-specific quality gates. |
| `requirements.txt` | Evaluation dependencies. |
| `results/` | Generated outputs (`evaluation_report.json`, `EVALUATION_SUMMARY.md`). |

## Why This Metric Set Is Used
Parking ETA prediction quality cannot be judged by one number. In this system, a bad prediction has different business impact based on error type:
- Too early prediction can frustrate users (slot still occupied when app says it should be free).
- Too late prediction can reduce slot utilization (slot is free but system still says busy).
- Large tail errors harm trust, even if average error is acceptable.
- Region behavior can differ (Entrance vs Middle vs Corner), so aggregate metrics alone can hide weak zones.

Because of that, this evaluator measures 4 layers together:
1. Core regression quality (average goodness of fit).
2. Tail risk (worst-case behavior).
3. Parking operational behavior (user-facing practical performance).
4. Segment consistency (per-region reliability).

## Metric Interpretation Guide

Reading direction:
- Lower is better: error metrics and risk-rate metrics.
- Higher is better: accuracy, precision, recall, F1, and explained-variance metrics.

## 1) Standard DL/Regression Metrics

| Metric | What it means | Why this metric is selected | What result infers |
| --- | --- | --- | --- |
| `mae_minutes` | Average absolute error in minutes: mean(abs(pred - true)). | Best single metric for typical user experience because unit is minutes and easy to interpret. | Lower means better typical ETA reliability. If MAE is high, users frequently see wrong ETAs even when outliers are ignored. |
| `rmse_minutes` | Root mean squared error in minutes; large errors are penalized more strongly than MAE. | Captures instability and large misses that MAE can hide. Important for avoiding severe failures. | If RMSE is much larger than MAE, model likely has heavy outliers. Lower RMSE implies fewer severe misses. |
| `r2` | Proportion of target variance explained by model. | Standard DL/regression goodness-of-fit signal used for model comparison across versions. | Near 1 means strong explanatory power, near 0 means weak, negative means worse than baseline mean predictor. |
| `explained_variance` | How much variance in target is captured by predictions. | Complements R2 by focusing on variance capture quality. | Higher is better; low values imply model does not track occupancy duration dynamics well. |
| `median_ae_minutes` | Median of absolute errors. | Robust central tendency metric less sensitive to outliers than MAE/RMSE. | If median is low but MAE high, typical predictions are decent but a subset has very large failures. |
| `mape_percent` | Mean absolute percentage error. | Useful when stakeholders prefer percentage interpretation over raw minutes. | High MAPE means relative error is high. In this task, near-zero true durations can inflate MAPE, so do not use MAPE alone. |
| `p90_abs_error_minutes` | 90th percentile of absolute error. | Tail-risk control metric. Ensures most users (90%) stay under a practical error bound. | Lower P90 means strong consistency. High P90 indicates frequent painful misses for a meaningful user segment. |
| `p95_abs_error_minutes` | 95th percentile of absolute error. | Stricter tail metric to monitor near worst-case population behavior. | Lower P95 implies safer late-stage deployment; high P95 indicates unreliable edge cases. |
| `max_abs_error_minutes` | Maximum observed absolute error. | Safety net metric for identifying catastrophic failures. | Large max error suggests extreme scenarios are not learned; investigate those samples even if average metrics look acceptable. |

## 2) Parking-Specific Operational Metrics

| Metric | What it means | Why this metric is selected | What result infers |
| --- | --- | --- | --- |
| `within_5min_accuracy` | Fraction of samples with abs error <= 5 min. | Strict user-trust metric for high-precision ETA use cases. | Higher means near-real-time ETA quality is strong. Low value means model is too noisy for short-horizon decisions. |
| `within_10min_accuracy` | Fraction with abs error <= 10 min. | Practical near-term parking decision metric. | Higher means users can plan arrival with moderate confidence. |
| `within_15min_accuracy` | Fraction with abs error <= 15 min. | Operational acceptance metric and default deployment gate. | Higher means model is usable for regular parking workflows. Low value implies poor practical usefulness. |
| `early_prediction_rate` | Rate of negative error (predicted free too early). | Early predictions are user-facing failure mode (arrive and slot still occupied). | Lower is safer. High rate indicates optimistic bias. |
| `mean_early_error_minutes` | Average magnitude of early errors only. | Quantifies severity when optimistic errors occur. | Lower is better. High values indicate serious over-promise behavior. |
| `late_prediction_rate` | Rate of positive error (predicted free too late). | Late predictions hurt utilization and can increase idle capacity. | Lower is better. High values indicate conservative bias and missed opportunities. |
| `mean_late_error_minutes` | Average magnitude of late errors only. | Measures operational cost of pessimistic predictions. | Lower means less utilization loss from delayed availability estimates. |
| `critical_early_rate_10min` | Rate where error <= -10 min (too optimistic by at least 10 min). | Safety-style metric for bad user experience prevention. | Must be low for deployment; high values indicate frequent trust-breaking optimistic errors. |
| `severe_late_rate_20min` | Rate where error >= +20 min (too pessimistic by at least 20 min). | Prevents excessive under-utilization and stale unavailable states. | Lower is better; high values indicate business inefficiency risk. |
| `long_stay_precision` | Precision for long-stay class (true duration >= 120 min). | Helps planning and policy for long occupancy slots. | High precision means when model flags long-stay, it is usually correct. |
| `long_stay_recall` | Recall for long-stay class. | Missing long-stay events can harm scheduling and expectations. | High recall means model detects most long-stay cases; low recall means many misses. |
| `long_stay_f1` | Harmonic mean of long-stay precision and recall. | Balanced single score for long-stay detection trade-off. | Higher means better balanced detection quality. |
| `long_stay_support` | Number of true long-stay samples in evaluation split. | Gives context so long-stay precision/recall are interpreted with sample volume. | Very low support means long-stay metrics are less stable and should be interpreted carefully. |

## 3) Region Breakdown Metrics
Per-region metrics for `Entrance`, `Middle`, `Corner`:
- sample count
- MAE
- RMSE
- R2
- within-10 accuracy
- within-15 accuracy
- critical early rate

Why region breakdown is selected:
- Parking behavior differs by location (higher turnover at Entrance, longer stays at Corner).
- A single global score can hide weak performance in one region.
- Region metrics allow targeted retraining, feature design, or threshold tuning.

How to infer region results:
- If one region has much higher MAE or critical-early rate, prioritize model/data fixes for that region.
- If one region has poor R2 but acceptable MAE, model may be biased toward central estimates and missing dynamic patterns.
- If support is low for a region, collect more data before making strict conclusions.

## Quality Gates (Pass/Fail)
The evaluator checks mandatory thresholds from `thresholds.json` and reports:
- each gate status (`PASS` / `FAIL`)
- overall decision (`overall_pass`)

Default gate categories:
- Standard quality gates: MAE, RMSE, R2, P90 error.
- Parking safety/experience gates: within-15 accuracy, critical early rate, severe late rate, long-stay recall.

Gate inference guidance:
- `overall_pass = true` means the model satisfies minimum operational quality bars configured for your parking system.
- `overall_pass = false` means one or more deployment risks remain and should be fixed before production rollout.
- A failure in safety/experience gates (critical early, severe late) is usually more urgent than a small miss in aggregate goodness-of-fit.

Recommended reading order when analyzing a run:
1. Check gate failures first.
2. Inspect tail metrics (`p90`, `p95`, critical early, severe late).
3. Inspect directional bias (early vs late rates).
4. Inspect per-region breakdown for root-cause localization.
5. Use MAE/RMSE/R2 as overall health summary after risk checks.

## Usage
Run from project root (`parking-dashboard`):

```bash
python evaluation/evaluate_model.py
```

If you need custom paths:

```bash
python evaluation/evaluate_model.py \
  --model-path parking_model.pt \
  --dataset-path ml_train/training_data.csv \
  --thresholds-path evaluation/thresholds.json \
  --output-dir evaluation/results
```

## Outputs
After running:
- `evaluation/results/evaluation_report.json`: full machine-readable report.
- `evaluation/results/EVALUATION_SUMMARY.md`: concise human-readable summary.

## Notes
- By default, evaluation matches training behavior by using only occupied samples (`is_occupied == 1`).
- Use `--include-all-samples` if you want to evaluate across the full dataset.

## Quick Interpretation Example
- Low MAE but high critical early rate:
  The model looks good on average, but it is unsafe for user trust because it often predicts free too early.
- Good R2 but poor within-15 accuracy:
  The model follows broad trends but still misses practical ETA tolerance for users.
- Strong global metrics but weak one-region metrics:
  Model quality is uneven; deployment may be acceptable only with region-specific tuning.
