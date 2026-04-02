# ML Training Module README

## Scope
This document explains all files in the `ml_train` folder, the dataset format, model architecture, training parameters, and how trained artifacts flow into runtime inference.

## Folder Contents

| Path | Purpose |
| --- | --- |
| `generate_data.py` | Synthetic dataset generator for parking sensor behavior with region-specific traffic patterns. |
| `train.py` | PyTorch training script that trains a regression model and exports `parking_model.pt` to project root. |
| `training_data.csv` | Generated dataset used by `train.py`. |
| `requirements.txt` | Python dependencies for training environment. |

## Dataset Summary (`training_data.csv`)
Computed from the current file in this workspace:
- Total rows: `51,840`
- Occupied rows (`is_occupied == 1`): `10,176`
- Non-occupied rows (`is_occupied == 0`): `41,664`
- Status distribution:
  - `free`: `40,419`
  - `occupied`: `9,621`
  - `blocked`: `1,800`

Important training detail:
- `train.py` trains only on occupied rows (`is_occupied == 1`).
- Therefore model training input size is `10,176` rows (not full `51,840`).

## Train/Test Split Used in `train.py`
Code path:
- `train_test_split(..., test_size=0.2, random_state=42)`

Given 10,176 occupied rows:
- Test rows: `2,036`
- Train rows: `8,140`

Split behavior:
- Random split with fixed seed (`42`) for reproducibility.
- No explicit stratification is used.

## Input Features and Target

Numeric features (`NUMERIC_COLS`):
1. `distance_cm`
2. `hour_of_day`
3. `day_of_week`
4. `is_weekend`
5. `duration_occupied_minutes`
6. `avg_distance_last_5`
7. `distance_variance`

Categorical features (`CATEGORICAL_COLS`):
1. `region`

Target (`TARGET_COL`):
- `time_to_free_minutes`

## Model Used (`train.py`)
Model class:
- `ParkingNet` (PyTorch `nn.Module`)

Architecture:
- Input -> Linear( in_features -> 128 )
- ReLU -> BatchNorm1d(128) -> Dropout(0.2)
- Linear(128 -> 64)
- ReLU -> BatchNorm1d(64) -> Dropout(0.1)
- Linear(64 -> 32)
- ReLU
- Linear(32 -> 1)

Problem type:
- Regression (predicts remaining minutes until slot becomes free)

Loss and optimization:
- Loss: `SmoothL1Loss`
- Optimizer: `Adam(lr=1e-3, weight_decay=1e-5)`
- LR scheduler: `ReduceLROnPlateau(patience=5, factor=0.5)`
- Max epochs: `150`
- Early stopping patience: `10`
- Batch size: `512`

Hardware usage:
- Uses CUDA if available, otherwise CPU.

## Exported Training Artifact
Output file (saved by `train.py`):
- `../parking_model.pt` (project root, same level as `app.py`)

Saved fields:
- `model_state`
- `scaler` (`StandardScaler` for numeric features)
- `encoder` (`OneHotEncoder` for region)
- `numeric_cols`
- `categorical_cols`
- `in_features`
- `mae`
- `r2`

Runtime usage:
- `ml_predict.py` loads this `.pt` file and uses the bundled scaler/encoder for inference.

## Data Flow Across ML Files
1. `generate_data.py` creates synthetic samples and writes `training_data.csv`.
2. `train.py` reads `training_data.csv`.
3. `train.py` filters occupied rows and trains `ParkingNet`.
4. `train.py` saves `parking_model.pt` into project root.
5. `ml_predict.py` (backend runtime) loads `parking_model.pt` and returns prediction dicts.
6. `app.py` writes those predictions back into Firebase (`/slots/{slot_id}/prediction`).

## Function-by-Function Reference

## `generate_data.py`

### `arrival_probability(hour: float) -> float`
- Input:
  - `hour`: fractional hour of day (`0.0` to `<24.0`).
- Logic:
  - Returns a probability based on time windows (rush hours, lunch, evening, night).
- Output:
  - Float probability between `0` and `1`.

### `generate_slot_data(slot_id: int, profile: dict) -> pandas.DataFrame`
- Inputs:
  - `slot_id`: slot number (example: `1`, `2`, ...).
  - `profile`: region behavior dictionary with keys:
    - `region`
    - `busy_factor`
    - `avg_park_hrs`
- Logic:
  1. Simulates 30 days at 5-minute granularity.
  2. Creates stochastic arrivals/departures.
  3. Adds noisy ultrasonic distance behavior.
  4. Injects occasional blocked-range readings.
  5. Builds temporal rolling features:
     - `avg_distance_last_5`
     - `distance_variance`
- Output:
  - DataFrame for one slot.

### `main()`
- Inputs: none (configured by file constants).
- Logic:
  1. Iterates all slot profiles.
  2. Generates per-slot dataframes.
  3. Concatenates + shuffles data.
  4. Saves to `training_data.csv`.
- Output:
  - File write side effect: dataset CSV.

## `train.py`

### `ParkingNet.__init__(in_features)`
- Input:
  - `in_features`: number of transformed input features after scaling + one-hot encoding.
- Logic:
  - Defines the feed-forward network layers.
- Output:
  - Initialized neural network object.

### `ParkingNet.forward(x)`
- Input:
  - `x`: tensor shaped `(batch_size, in_features)`.
- Logic:
  - Runs tensor through network stack.
- Output:
  - Tensor of predicted minutes (shape `(batch_size,)`).

### `main()`
- Inputs: none (file constant `DATA_PATH` points to CSV).
- Logic:
  1. Loads CSV.
  2. Filters occupied rows.
  3. Builds `X_num`, `X_cat`, and `y`.
  4. Splits train/test (`20%` test).
  5. Scales numerics (`StandardScaler`) and one-hot encodes region (`OneHotEncoder`).
  6. Trains model with early stopping.
  7. Evaluates (`MAE`, `R2`).
  8. Saves `parking_model.pt`.
- Output:
  - Console metrics and model artifact write.

## What Parameters You Should Change (If Needed)
This project does not use CLI arguments for ML scripts currently. You customize via constants inside files:
- In `generate_data.py`:
  - `NUM_SLOTS`
  - `DAYS`
  - `READINGS_PER_HOUR`
  - `SLOT_PROFILES`
- In `train.py`:
  - feature column lists
  - train parameters (`epochs`, batch size, optimizer settings)
  - test split ratio

## Dependency File (`requirements.txt`)
Current contents:
- `torch`
- `scikit-learn==1.6.1`
- `numpy==2.2.3`
- `pandas==2.2.3`
- `joblib==1.4.2`

Note:
- Runtime backend prediction path (`ml_predict.py`) also depends on `torch`, `numpy`, and model artifact compatibility.
