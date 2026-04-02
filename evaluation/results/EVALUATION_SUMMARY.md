# SmartPark Model Evaluation Summary

- Generated at (UTC): 2026-04-02T17:28:28.993780+00:00
- Model path: N:\IOT\parking-dashboard\parking_model.pt
- Dataset path: N:\IOT\parking-dashboard\ml_train\training_data.csv
- Test rows: 2036

## Standard Metrics

- MAE (minutes): 65.937
- RMSE (minutes): 106.899
- R2: 0.8240
- MAPE (%): 220.308
- P90 absolute error (minutes): 167.859

## Parking Metrics

- Within 10 min accuracy: 17.092%
- Within 15 min accuracy: 25.049%
- Critical early rate (>10 min optimistic): 49.656%
- Severe late rate (>20 min pessimistic): 24.509%
- Long-stay recall: 76.832%

## Gate Result

- Overall pass: NO

## Gate Breakdown

- [FAIL] MAE ceiling: 65.9367 <= 12.0000
- [FAIL] RMSE ceiling: 106.8995 <= 18.0000
- [FAIL] R2 floor: 0.8240 >= 0.8500
- [FAIL] P90 absolute error: 167.8591 <= 28.0000
- [FAIL] Within 15 min accuracy: 0.2505 >= 0.8200
- [FAIL] Critical early prediction rate: 0.4966 <= 0.1500
- [FAIL] Severe late prediction rate: 0.2451 <= 0.1200
- [FAIL] Long-stay recall: 0.7683 >= 0.8000