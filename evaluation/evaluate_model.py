"""Model evaluation pipeline for SmartPark.

Computes:
1) Standard deep-learning/regression metrics.
2) Parking-specific service-quality metrics.
3) Gate checks (pass/fail) based on configurable thresholds.

All artifacts are written under evaluation/results by default.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.metrics import (
    explained_variance_score,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    median_absolute_error,
    precision_score,
    r2_score,
    recall_score,
)
from sklearn.model_selection import train_test_split


THIS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = THIS_DIR.parent
DEFAULT_MODEL_PATH = PROJECT_ROOT / "parking_model.pt"
DEFAULT_DATASET_PATH = PROJECT_ROOT / "ml_train" / "training_data.csv"
DEFAULT_THRESHOLDS_PATH = THIS_DIR / "thresholds.json"
DEFAULT_OUTPUT_DIR = THIS_DIR / "results"

TARGET_COL = "time_to_free_minutes"


class ParkingNet(nn.Module):
    """Network architecture mirrored from training/inference code."""

    def __init__(self, in_features: int):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(in_features, 128),
            nn.ReLU(),
            nn.BatchNorm1d(128),
            nn.Dropout(0.2),
            nn.Linear(128, 64),
            nn.ReLU(),
            nn.BatchNorm1d(64),
            nn.Dropout(0.1),
            nn.Linear(64, 32),
            nn.ReLU(),
            nn.Linear(32, 1),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x).squeeze(-1)


@dataclass
class TestSplit:
    x_num_test: np.ndarray
    x_cat_test: np.ndarray
    y_test: np.ndarray
    regions_test: np.ndarray
    total_rows: int
    occupied_rows: int
    train_rows: int
    test_rows: int


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Evaluate SmartPark model quality")
    parser.add_argument("--model-path", default=str(DEFAULT_MODEL_PATH), help="Path to parking_model.pt")
    parser.add_argument("--dataset-path", default=str(DEFAULT_DATASET_PATH), help="Path to training_data.csv")
    parser.add_argument(
        "--thresholds-path",
        default=str(DEFAULT_THRESHOLDS_PATH),
        help="Path to gate threshold JSON",
    )
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Directory to write reports")
    parser.add_argument("--test-size", type=float, default=0.2, help="Test split fraction")
    parser.add_argument("--random-state", type=int, default=42, help="Random seed used in split")
    parser.add_argument(
        "--include-all-samples",
        action="store_true",
        help="If set, do not filter to occupied rows before split",
    )
    return parser.parse_args()


def load_checkpoint(model_path: Path) -> dict[str, Any]:
    if not model_path.exists():
        raise FileNotFoundError(f"Model file not found: {model_path}")

    checkpoint = torch.load(model_path, map_location="cpu", weights_only=False)
    required_keys = [
        "model_state",
        "scaler",
        "encoder",
        "numeric_cols",
        "categorical_cols",
        "in_features",
    ]
    missing = [k for k in required_keys if k not in checkpoint]
    if missing:
        raise KeyError(f"Checkpoint missing keys: {missing}")

    return checkpoint


def build_test_split(
    dataset_path: Path,
    numeric_cols: list[str],
    categorical_cols: list[str],
    test_size: float,
    random_state: int,
    include_all_samples: bool,
) -> TestSplit:
    if not dataset_path.exists():
        raise FileNotFoundError(f"Dataset not found: {dataset_path}")

    df = pd.read_csv(dataset_path)
    total_rows = len(df)

    if not include_all_samples:
        if "is_occupied" not in df.columns:
            raise KeyError("Column 'is_occupied' required for occupied-only evaluation")
        df = df[df["is_occupied"] == 1].copy()

    occupied_rows = len(df)

    x_num = df[numeric_cols].values
    x_cat = df[categorical_cols].values
    y = df[TARGET_COL].values.astype(np.float32)

    x_num_train, x_num_test, x_cat_train, x_cat_test, y_train, y_test = train_test_split(
        x_num,
        x_cat,
        y,
        test_size=test_size,
        random_state=random_state,
    )

    return TestSplit(
        x_num_test=x_num_test,
        x_cat_test=x_cat_test,
        y_test=y_test,
        regions_test=x_cat_test[:, 0],
        total_rows=total_rows,
        occupied_rows=occupied_rows,
        train_rows=len(y_train),
        test_rows=len(y_test),
    )


def run_inference(checkpoint: dict[str, Any], split: TestSplit) -> np.ndarray:
    scaler = checkpoint["scaler"]
    encoder = checkpoint["encoder"]

    x_num_scaled = scaler.transform(split.x_num_test)
    x_cat_encoded = encoder.transform(split.x_cat_test)
    features = np.hstack((x_num_scaled, x_cat_encoded)).astype(np.float32)

    model = ParkingNet(checkpoint["in_features"])
    model.load_state_dict(checkpoint["model_state"])
    model.eval()

    with torch.no_grad():
        preds = model(torch.from_numpy(features)).cpu().numpy()

    return np.clip(preds, a_min=0.0, a_max=None)


def safe_mape_percent(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    denominator = np.where(np.abs(y_true) < 1e-6, np.nan, np.abs(y_true))
    pct = np.abs((y_true - y_pred) / denominator)
    return float(np.nanmean(pct) * 100.0)


def mean_or_zero(values: np.ndarray) -> float:
    return float(values.mean()) if values.size > 0 else 0.0


def compute_standard_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    abs_err = np.abs(y_pred - y_true)
    return {
        "mae_minutes": float(mean_absolute_error(y_true, y_pred)),
        "rmse_minutes": float(np.sqrt(mean_squared_error(y_true, y_pred))),
        "r2": float(r2_score(y_true, y_pred)),
        "explained_variance": float(explained_variance_score(y_true, y_pred)),
        "median_ae_minutes": float(median_absolute_error(y_true, y_pred)),
        "mape_percent": safe_mape_percent(y_true, y_pred),
        "p90_abs_error_minutes": float(np.percentile(abs_err, 90)),
        "p95_abs_error_minutes": float(np.percentile(abs_err, 95)),
        "max_abs_error_minutes": float(np.max(abs_err)),
    }


def compute_parking_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    error = y_pred - y_true
    abs_err = np.abs(error)

    early_mask = error < 0  # predicted too early -> user may arrive before slot is truly free
    late_mask = error > 0

    early_errors = np.abs(error[early_mask])
    late_errors = np.abs(error[late_mask])

    true_long = y_true >= 120.0
    pred_long = y_pred >= 120.0

    return {
        "within_5min_accuracy": float(np.mean(abs_err <= 5.0)),
        "within_10min_accuracy": float(np.mean(abs_err <= 10.0)),
        "within_15min_accuracy": float(np.mean(abs_err <= 15.0)),
        "early_prediction_rate": float(np.mean(early_mask)),
        "mean_early_error_minutes": mean_or_zero(early_errors),
        "late_prediction_rate": float(np.mean(late_mask)),
        "mean_late_error_minutes": mean_or_zero(late_errors),
        "critical_early_rate_10min": float(np.mean(error <= -10.0)),
        "severe_late_rate_20min": float(np.mean(error >= 20.0)),
        "long_stay_precision": float(precision_score(true_long, pred_long, zero_division=0)),
        "long_stay_recall": float(recall_score(true_long, pred_long, zero_division=0)),
        "long_stay_f1": float(f1_score(true_long, pred_long, zero_division=0)),
        "long_stay_support": int(np.sum(true_long)),
    }


def compute_region_breakdown(
    regions: np.ndarray,
    y_true: np.ndarray,
    y_pred: np.ndarray,
) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {}

    for region in sorted(set(regions.tolist())):
        mask = regions == region
        if mask.sum() == 0:
            continue

        yt = y_true[mask]
        yp = y_pred[mask]
        err = yp - yt
        abs_err = np.abs(err)

        out[region] = {
            "samples": int(mask.sum()),
            "mae_minutes": float(mean_absolute_error(yt, yp)),
            "rmse_minutes": float(np.sqrt(mean_squared_error(yt, yp))),
            "r2": float(r2_score(yt, yp)) if len(yt) > 1 else 0.0,
            "within_10min_accuracy": float(np.mean(abs_err <= 10.0)),
            "within_15min_accuracy": float(np.mean(abs_err <= 15.0)),
            "critical_early_rate_10min": float(np.mean(err <= -10.0)),
        }

    return out


def load_thresholds(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Threshold file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def run_gates(
    standard_metrics: dict[str, float],
    parking_metrics: dict[str, float],
    thresholds: dict[str, Any],
) -> dict[str, Any]:
    std_cfg = thresholds.get("standard", {})
    park_cfg = thresholds.get("parking", {})

    rules = [
        {
            "name": "MAE ceiling",
            "metric": "mae_minutes",
            "value": standard_metrics["mae_minutes"],
            "operator": "<=",
            "threshold": std_cfg.get("max_mae_minutes", 9999.0),
            "description": "Average absolute prediction error must remain below operational target.",
        },
        {
            "name": "RMSE ceiling",
            "metric": "rmse_minutes",
            "value": standard_metrics["rmse_minutes"],
            "operator": "<=",
            "threshold": std_cfg.get("max_rmse_minutes", 9999.0),
            "description": "Large-error sensitivity must remain bounded.",
        },
        {
            "name": "R2 floor",
            "metric": "r2",
            "value": standard_metrics["r2"],
            "operator": ">=",
            "threshold": std_cfg.get("min_r2", -9999.0),
            "description": "Model should explain a minimum share of variance.",
        },
        {
            "name": "P90 absolute error",
            "metric": "p90_abs_error_minutes",
            "value": standard_metrics["p90_abs_error_minutes"],
            "operator": "<=",
            "threshold": std_cfg.get("max_p90_abs_error_minutes", 9999.0),
            "description": "90th percentile error must stay under user-tolerance threshold.",
        },
        {
            "name": "Within 15 min accuracy",
            "metric": "within_15min_accuracy",
            "value": parking_metrics["within_15min_accuracy"],
            "operator": ">=",
            "threshold": park_cfg.get("min_within_15min_accuracy", 0.0),
            "description": "Minimum share of predictions should be close enough for practical planning.",
        },
        {
            "name": "Critical early prediction rate",
            "metric": "critical_early_rate_10min",
            "value": parking_metrics["critical_early_rate_10min"],
            "operator": "<=",
            "threshold": park_cfg.get("max_critical_early_rate_10min", 1.0),
            "description": "Too-early predictions (>10 min optimistic) must stay controlled.",
        },
        {
            "name": "Severe late prediction rate",
            "metric": "severe_late_rate_20min",
            "value": parking_metrics["severe_late_rate_20min"],
            "operator": "<=",
            "threshold": park_cfg.get("max_severe_late_rate_20min", 1.0),
            "description": "Too-late predictions (>20 min pessimistic) must stay controlled.",
        },
        {
            "name": "Long-stay recall",
            "metric": "long_stay_recall",
            "value": parking_metrics["long_stay_recall"],
            "operator": ">=",
            "threshold": park_cfg.get("min_long_stay_recall", 0.0),
            "description": "Model should reliably identify long occupancy windows.",
        },
    ]

    for rule in rules:
        if rule["operator"] == "<=":
            rule["pass"] = rule["value"] <= rule["threshold"]
        else:
            rule["pass"] = rule["value"] >= rule["threshold"]

    overall_pass = all(rule["pass"] for rule in rules)
    return {
        "overall_pass": overall_pass,
        "rules": rules,
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def write_summary_markdown(path: Path, report: dict[str, Any]) -> None:
    std = report["standard_metrics"]
    park = report["parking_metrics"]
    gates = report["gates"]

    lines = [
        "# SmartPark Model Evaluation Summary",
        "",
        f"- Generated at (UTC): {report['meta']['generated_at_utc']}",
        f"- Model path: {report['meta']['model_path']}",
        f"- Dataset path: {report['meta']['dataset_path']}",
        f"- Test rows: {report['meta']['test_rows']}",
        "",
        "## Standard Metrics",
        "",
        f"- MAE (minutes): {std['mae_minutes']:.3f}",
        f"- RMSE (minutes): {std['rmse_minutes']:.3f}",
        f"- R2: {std['r2']:.4f}",
        f"- MAPE (%): {std['mape_percent']:.3f}",
        f"- P90 absolute error (minutes): {std['p90_abs_error_minutes']:.3f}",
        "",
        "## Parking Metrics",
        "",
        f"- Within 10 min accuracy: {park['within_10min_accuracy']:.3%}",
        f"- Within 15 min accuracy: {park['within_15min_accuracy']:.3%}",
        f"- Critical early rate (>10 min optimistic): {park['critical_early_rate_10min']:.3%}",
        f"- Severe late rate (>20 min pessimistic): {park['severe_late_rate_20min']:.3%}",
        f"- Long-stay recall: {park['long_stay_recall']:.3%}",
        "",
        "## Gate Result",
        "",
        f"- Overall pass: {'YES' if gates['overall_pass'] else 'NO'}",
        "",
        "## Gate Breakdown",
        "",
    ]

    for rule in gates["rules"]:
        status = "PASS" if rule["pass"] else "FAIL"
        lines.append(
            f"- [{status}] {rule['name']}: {rule['value']:.4f} {rule['operator']} {rule['threshold']:.4f}"
        )

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    args = parse_args()

    model_path = Path(args.model_path).resolve()
    dataset_path = Path(args.dataset_path).resolve()
    thresholds_path = Path(args.thresholds_path).resolve()
    output_dir = Path(args.output_dir).resolve()

    checkpoint = load_checkpoint(model_path)

    split = build_test_split(
        dataset_path=dataset_path,
        numeric_cols=checkpoint["numeric_cols"],
        categorical_cols=checkpoint["categorical_cols"],
        test_size=args.test_size,
        random_state=args.random_state,
        include_all_samples=args.include_all_samples,
    )

    y_pred = run_inference(checkpoint, split)
    y_true = split.y_test

    standard_metrics = compute_standard_metrics(y_true, y_pred)
    parking_metrics = compute_parking_metrics(y_true, y_pred)
    region_breakdown = compute_region_breakdown(split.regions_test, y_true, y_pred)

    thresholds = load_thresholds(thresholds_path)
    gates = run_gates(standard_metrics, parking_metrics, thresholds)

    report = {
        "meta": {
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "model_path": str(model_path),
            "dataset_path": str(dataset_path),
            "thresholds_path": str(thresholds_path),
            "test_size": args.test_size,
            "random_state": args.random_state,
            "include_all_samples": bool(args.include_all_samples),
            "total_rows": split.total_rows,
            "occupied_rows_used": split.occupied_rows,
            "train_rows": split.train_rows,
            "test_rows": split.test_rows,
            "model_training_mae": float(checkpoint.get("mae", float("nan"))),
            "model_training_r2": float(checkpoint.get("r2", float("nan"))),
        },
        "standard_metrics": standard_metrics,
        "parking_metrics": parking_metrics,
        "region_breakdown": region_breakdown,
        "gates": gates,
    }

    json_path = output_dir / "evaluation_report.json"
    md_path = output_dir / "EVALUATION_SUMMARY.md"

    write_json(json_path, report)
    write_summary_markdown(md_path, report)

    print("=" * 70)
    print("SmartPark Model Evaluation")
    print("=" * 70)
    print(f"MAE:                  {standard_metrics['mae_minutes']:.3f} minutes")
    print(f"RMSE:                 {standard_metrics['rmse_minutes']:.3f} minutes")
    print(f"R2:                   {standard_metrics['r2']:.4f}")
    print(f"Within 15 min acc:    {parking_metrics['within_15min_accuracy']:.3%}")
    print(f"Critical early rate:  {parking_metrics['critical_early_rate_10min']:.3%}")
    print(f"Overall gate pass:    {'YES' if gates['overall_pass'] else 'NO'}")
    print("-" * 70)
    print(f"JSON report:          {json_path}")
    print(f"Summary report:       {md_path}")
    print("=" * 70)


if __name__ == "__main__":
    main()
