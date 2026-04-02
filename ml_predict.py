"""ML prediction module — loads trained model and provides predictions (Region Aware)."""

import os
import sys
import numpy as np
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
MODEL_DIR = os.path.dirname(__file__)

_model = None
_scaler = None
_encoder = None
_model_type = None  # strictly 'pytorch' or 'heuristic'

NUMERIC_COLS = [
    "distance_cm",
    "hour_of_day",
    "day_of_week",
    "is_weekend",
    "duration_occupied_minutes",
    "avg_distance_last_5",
    "distance_variance",
]
CATEGORICAL_COLS = ["region"]


def load_model():
    """Load the trained PyTorch model with Scaler and OneHotEncoder."""
    global _model, _scaler, _encoder, _model_type

    pt_path = os.path.join(MODEL_DIR, "parking_model.pt")

    if os.path.exists(pt_path):
        try:
            import torch
            import torch.nn as nn

            checkpoint = torch.load(pt_path, map_location="cpu", weights_only=False)

            class ParkingNet(nn.Module):
                def __init__(self, in_features):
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
                def forward(self, x):
                    return self.net(x).squeeze(-1)

            model = ParkingNet(checkpoint["in_features"])
            model.load_state_dict(checkpoint["model_state"])
            model.eval()

            _model = model
            _scaler = checkpoint["scaler"]
            _encoder = checkpoint["encoder"]
            _model_type = "pytorch"
            print(f"  ✅ Loaded PyTorch model (MAE: {checkpoint.get('mae', 0):.2f})")
            return True
        except Exception as e:
            print(f"  [!] Failed to load PyTorch model: {e}")

    print("  ⚠ No trained PyTorch model found. Predictions will use heuristics.")
    return False


def predict_free_time(
    distance_cm: float,
    hour_of_day: float,
    day_of_week: int,
    duration_occupied_minutes: float,
    region: str = "Middle",
    avg_distance_last_5: float = None,
    distance_variance: float = None,
) -> dict:
    """
    Predict when a parked car will leave based on location behavior (Region).
    """
    if avg_distance_last_5 is None:
        avg_distance_last_5 = distance_cm
    if distance_variance is None:
        distance_variance = 0.0

    is_weekend = 1 if day_of_week >= 5 else 0

    if _model is not None and _scaler is not None and _encoder is not None:
        import torch

        # Build raw numeric array
        X_num = np.array([[
            distance_cm,
            hour_of_day,
            day_of_week,
            is_weekend,
            duration_occupied_minutes,
            avg_distance_last_5,
            distance_variance
        ]], dtype=np.float32)

        # Build raw categorical array
        X_cat = np.array([[region]])

        # Transform inputs exactly as trained
        scaled_num = _scaler.transform(X_num)
        encoded_cat = _encoder.transform(X_cat)

        # Combine
        features = np.hstack((scaled_num, encoded_cat)).astype(np.float32)

        with torch.no_grad():
            tensor = torch.FloatTensor(features)
            pred = _model(tensor).item()

        predicted_minutes = max(0, pred)

        # Confidence tuning
        base_confidence = 0.85
        if distance_variance > 50:
            base_confidence -= 0.15
        if duration_occupied_minutes < 5:
            base_confidence -= 0.10
        if 30 <= distance_cm <= 100:
            base_confidence -= 0.20
        confidence = max(0.15, min(0.95, base_confidence))
        model_used = _model_type
    else:
        # Heuristic fallback based on Region
        if duration_occupied_minutes > 0:
            if region == "Entrance":
                predicted_minutes = max(5, 60 - duration_occupied_minutes * 1.2)
            elif region == "Corner":
                predicted_minutes = max(30, 300 - duration_occupied_minutes * 0.8)
            else:
                predicted_minutes = max(10, 150 - duration_occupied_minutes * 0.9)
        else:
            predicted_minutes = 60
        confidence = 0.35
        model_used = "heuristic"

    now = datetime.now(IST)
    free_time = now + timedelta(minutes=predicted_minutes)

    return {
        "predicted_free_minutes": round(predicted_minutes, 1),
        "predicted_free_time": free_time.strftime("%I:%M %p"),
        "confidence": round(confidence, 2),
        "model_type": model_used,
        "last_run": now.isoformat(),
    }

# Attempt initial load
load_model()
