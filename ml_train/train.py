"""
Smart Parking ML Training — CUDA-accelerated PyTorch model (Region Aware).

Predicts:
  1. time_to_free_minutes — how many minutes until a parked car leaves
  
Strictly uses PyTorch (CUDA if available, falls back to PyTorch CPU).
Sklearn fallback has been removed as per strict system requirements.
"""

import os
import sys
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from torch.utils.data import TensorDataset, DataLoader
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler, OneHotEncoder
from sklearn.metrics import mean_absolute_error, r2_score

# ── Feature columns ───────────────────────────────────────────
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
TARGET_COL = "time_to_free_minutes"

DATA_PATH = os.path.join(os.path.dirname(__file__), "training_data.csv")
MODEL_DIR = os.path.dirname(os.path.dirname(__file__))  # parking-dashboard/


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


def main():
    print("=" * 60)
    print("  Smart Parking -- PyTorch CUDA Training (Region-Aware)")
    print("=" * 60)

    # ── 1. Load data ──
    if not os.path.exists(DATA_PATH):
        print(f"\n  [!] Training data not found at {DATA_PATH}")
        print("  Run generate_data.py first!")
        sys.exit(1)

    df = pd.read_csv(DATA_PATH)
    print(f"\n  Loaded {len(df):,} samples from {DATA_PATH}")

    # Only train on occupied readings (predicting time-to-free)
    df_occ = df[df["is_occupied"] == 1].copy()
    print(f"  Occupied samples: {len(df_occ):,}")

    X_num = df_occ[NUMERIC_COLS].values
    X_cat = df_occ[CATEGORICAL_COLS].values
    y = df_occ[TARGET_COL].values.astype(np.float32)

    # ── 2. Split data ──
    X_num_train, X_num_test, X_cat_train, X_cat_test, y_train, y_test = train_test_split(
        X_num, X_cat, y, test_size=0.2, random_state=42
    )

    # ── 3. Scale & Encode ──
    scaler = StandardScaler()
    X_num_train_scaled = scaler.fit_transform(X_num_train)
    X_num_test_scaled = scaler.transform(X_num_test)

    encoder = OneHotEncoder(sparse_output=False, handle_unknown="ignore")
    X_cat_train_encoded = encoder.fit_transform(X_cat_train)
    X_cat_test_encoded = encoder.transform(X_cat_test)

    # Combine features
    X_train = np.hstack((X_num_train_scaled, X_cat_train_encoded)).astype(np.float32)
    X_test = np.hstack((X_num_test_scaled, X_cat_test_encoded)).astype(np.float32)

    print(f"  Train samples: {len(X_train):,} | Test samples: {len(X_test):,}")
    print(f"  Total Input Features: {X_train.shape[1]}")

    # ── 4. Hardware Setup ──
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"\n  PyTorch device: {device}")
    if device.type == "cuda":
        print(f"  GPU: {torch.cuda.get_device_name(0)}")
        print(f"  VRAM: {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")
    else:
        print("  [!] CUDA not found. Forcing CPU PyTorch execution.")

    X_tr = torch.FloatTensor(X_train).to(device)
    y_tr = torch.FloatTensor(y_train).to(device)
    X_te = torch.FloatTensor(X_test).to(device)
    y_te = torch.FloatTensor(y_test).to(device)

    train_ds = TensorDataset(X_tr, y_tr)
    train_loader = DataLoader(train_ds, batch_size=512, shuffle=True)

    # ── 5. Train Model ──
    model = ParkingNet(X_train.shape[1]).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3, weight_decay=1e-5)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(optimizer, patience=5, factor=0.5)
    criterion = nn.SmoothL1Loss()

    best_val_loss = float("inf")
    patience_counter = 0
    epochs = 150

    print(f"\n  Training for up to {epochs} epochs (early stopping patience=10)...\n")

    best_model_state = None

    for epoch in range(1, epochs + 1):
        model.train()
        epoch_loss = 0
        for xb, yb in train_loader:
            optimizer.zero_grad()
            pred = model(xb)
            loss = criterion(pred, yb)
            loss.backward()
            optimizer.step()
            epoch_loss += loss.item() * len(xb)

        avg_train_loss = epoch_loss / len(X_tr)

        model.eval()
        with torch.no_grad():
            val_pred = model(X_te)
            val_loss = criterion(val_pred, y_te).item()

        scheduler.step(val_loss)

        if epoch % 10 == 0 or epoch == 1:
            print(f"  Epoch {epoch:3d} | Train Loss: {avg_train_loss:.4f} | Val Loss: {val_loss:.4f}")

        if val_loss < best_val_loss:
            best_val_loss = val_loss
            patience_counter = 0
            best_model_state = model.state_dict()
        else:
            patience_counter += 1
            if patience_counter >= 10:
                print(f"\n  Early stopping at epoch {epoch}")
                break

    # ── 6. Evaluate & Save ──
    model.load_state_dict(best_model_state)
    model.eval()
    with torch.no_grad():
        preds = model(X_te).cpu().numpy()

    mae = mean_absolute_error(y_test, preds)
    r2 = r2_score(y_test, preds)
    
    print(f"\n  -- Final Validated Results --")
    print(f"  MAE:  {mae:.2f} minutes")
    print(f"  R2:   {r2:.4f}")

    save_path = os.path.join(MODEL_DIR, "parking_model.pt")
    
    # Save the strictly required artifacts for pure-PyTorch inference
    torch.save({
        "model_state": best_model_state,
        "scaler": scaler,
        "encoder": encoder,
        "numeric_cols": NUMERIC_COLS,
        "categorical_cols": CATEGORICAL_COLS,
        "in_features": X_train.shape[1],
        "mae": mae,
        "r2": r2
    }, save_path)

    # Delete sklearn fallback if it exists
    pkl_path = os.path.join(MODEL_DIR, "parking_model.pkl")
    if os.path.exists(pkl_path):
        os.remove(pkl_path)
        print(f"\n  [INFO] Deleted legacy sklearn fallback: {pkl_path}")

    print("\n" + "=" * 60)
    print("  [OK] Training complete!")
    print(f"  Model saved to: {save_path}")
    print("=" * 60)


if __name__ == "__main__":
    main()
