"""
Generate realistic ultrasonic parking sensor data for ML training.

Simulates real-world parking patterns:
- Rush hour arrivals (8-9 AM, 5-6 PM)
- Lunch break turnover (12-1 PM)  
- Overnight empty periods
- Per-slot location behavior (Entrance slots busier than Corner slots)
- Realistic ultrasonic distance noise and variance
"""

import numpy as np
import pandas as pd
from datetime import datetime, timedelta
import os

np.random.seed(42)

# ---------- Configuration ----------
NUM_SLOTS = 6
DAYS = 30  # 30 days of data
READINGS_PER_HOUR = 12  # every 5 min
TOTAL_READINGS = DAYS * 24 * READINGS_PER_HOUR

# Distance ranges (cm)
EMPTY_DISTANCE_RANGE = (120, 400)   # no car: sensor sees far wall / ground
OCCUPIED_DISTANCE_RANGE = (5, 29)    # car present: short distance
BLOCKED_DISTANCE_RANGE = (30, 100)  # partial / tall vehicle edge cases

# Slot profiles: Region-based mapping
SLOT_PROFILES = {
    1: {"region": "Entrance", "busy_factor": 1.4,  "avg_park_hrs": 1.0},
    2: {"region": "Entrance", "busy_factor": 1.35, "avg_park_hrs": 1.1},
    3: {"region": "Middle",   "busy_factor": 1.0,  "avg_park_hrs": 2.5},
    4: {"region": "Middle",   "busy_factor": 0.95, "avg_park_hrs": 2.8},
    5: {"region": "Corner",   "busy_factor": 0.7,  "avg_park_hrs": 5.0},
    6: {"region": "Corner",   "busy_factor": 0.65, "avg_park_hrs": 6.0},
}


def arrival_probability(hour: float) -> float:
    """Probability a car arrives in a given hour (0-1). Models real rush/lunch patterns."""
    if 7 <= hour < 9: return 0.35
    elif 9 <= hour < 12: return 0.15
    elif 12 <= hour < 13: return 0.25
    elif 13 <= hour < 17: return 0.12
    elif 17 <= hour < 19: return 0.20
    elif 19 <= hour < 22: return 0.08
    else: return 0.02

def generate_slot_data(slot_id: int, profile: dict) -> pd.DataFrame:
    """Generate time-series data for a single slot."""
    records = []
    start_time = datetime(2026, 2, 23, 0, 0, 0)

    is_occupied = False
    occupied_since = None
    park_duration_target = 0

    for i in range(TOTAL_READINGS):
        timestamp = start_time + timedelta(minutes=5 * i)
        hour = timestamp.hour + timestamp.minute / 60.0
        day_of_week = timestamp.weekday()

        weekend_factor = 0.4 if day_of_week >= 5 else 1.0

        if is_occupied:
            elapsed_min = (timestamp - occupied_since).total_seconds() / 60
            leave_prob = max(0, (elapsed_min - park_duration_target * 60) / (30)) * 0.3
            if np.random.random() < leave_prob or elapsed_min > park_duration_target * 60 * 1.5:
                is_occupied = False
                occupied_since = None
        
        if not is_occupied:
            prob = arrival_probability(hour) * profile["busy_factor"] * weekend_factor
            if np.random.random() < prob * (5 / 60):
                is_occupied = True
                occupied_since = timestamp
                park_duration_target = max(0.25, np.random.exponential(profile["avg_park_hrs"]))

        if is_occupied:
            base_dist = np.random.uniform(*OCCUPIED_DISTANCE_RANGE)
            noise = np.random.normal(0, 3)
            distance = max(2, base_dist + noise)
            elapsed_min = (timestamp - occupied_since).total_seconds() / 60
            remaining_min = max(0, park_duration_target * 60 - elapsed_min)
        else:
            base_dist = np.random.uniform(*EMPTY_DISTANCE_RANGE)
            noise = np.random.normal(0, 5)
            distance = max(201, base_dist + noise)
            elapsed_min = 0
            remaining_min = 0

        # Inject blocked readings
        if np.random.random() < 0.03:
            distance = np.random.uniform(*BLOCKED_DISTANCE_RANGE)

        if distance < 30:
            status = "occupied"
        elif distance > 100:
            status = "free"
        else:
            status = "blocked"

        records.append({
            "timestamp": timestamp.isoformat(),
            "slot_id": slot_id,
            "region": profile["region"],
            "distance_cm": round(distance, 1),
            "hour_of_day": round(hour, 2),
            "day_of_week": day_of_week,
            "is_weekend": int(day_of_week >= 5),
            "status": status,
            "duration_occupied_minutes": round(elapsed_min, 1) if is_occupied else 0,
            "time_to_free_minutes": round(remaining_min, 1),
            "is_occupied": int(is_occupied),
        })

    df = pd.DataFrame(records)
    df["avg_distance_last_5"] = df["distance_cm"].rolling(window=5, min_periods=1).mean().round(1)
    df["distance_variance"] = df["distance_cm"].rolling(window=5, min_periods=1).var().fillna(0).round(2)

    return df


def main():
    print("=" * 60)
    print("  Smart Parking — Realistic Sensor Data Generator (Region-Aware)")
    print("=" * 60)

    all_data = []
    for slot_id, profile in SLOT_PROFILES.items():
        print(f"  Generating data for Slot {slot_id} ({profile['region']})...")
        slot_df = generate_slot_data(slot_id, profile)
        all_data.append(slot_df)
        print(f"    -> {len(slot_df)} readings | "
              f"Occupied: {slot_df['is_occupied'].mean():.1%} | "
              f"Blocked: {(slot_df['status'] == 'blocked').mean():.1%}")

    df = pd.concat(all_data, ignore_index=True)
    
    # Shuffle
    df = df.sample(frac=1, random_state=42).reset_index(drop=True)

    out_path = os.path.join(os.path.dirname(__file__), "training_data.csv")
    df.to_csv(out_path, index=False)

    print(f"\n  Total samples: {len(df):,}")
    print(f"  Saved to: {out_path}")
    print(f"  Columns: {list(df.columns)}")
    print("=" * 60)


if __name__ == "__main__":
    main()
