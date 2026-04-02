# Backend Module README

## Scope
This document covers backend files:
- `app.py`
- `auth.py`
- `config.py`
- `firebase_utils.py`
- `ml_predict.py`

It explains:
- what each file is for
- what functions exist and what they do
- required input parameters
- output format
- backend data flow across Flask, Firebase, ML, and frontend

## Backend File Inventory

| File | Role |
| --- | --- |
| `app.py` | Flask app entrypoint: routes, page rendering, APIs, background prediction loop, app start. |
| `auth.py` | JWT authentication: login validation, token generation/verification, route protection decorator. |
| `config.py` | Environment configuration loader via `.env` and helper for Firebase web config payload. |
| `firebase_utils.py` | Firebase Admin helper layer for users, slots, booking, events, hardware mapping, predictions. |
| `ml_predict.py` | Runtime model loader and prediction function; falls back to heuristic when model unavailable. |

## End-to-End Backend Data Flow
1. Firmware writes live telemetry to Firebase:
   - `/slots/{slot_id}/live/distance_cm`
   - `/slots/{slot_id}/live/status`
   - `/slots/{slot_id}/live/last_updated`
2. Flask app starts and calls `fb.init_firebase()` once.
3. User/admin logs in through `/login` -> `auth.authenticate(...)` -> JWT cookie issued.
4. Frontend dashboards call `/api/firebase_config` then either:
   - subscribe directly to Firebase `/slots`, or
   - poll `/api/slots`.
5. User booking action (`/api/book`) calls `fb.book_slot(...)` transaction and writes booking node.
6. Background thread `prediction_loop()` runs every 30 seconds:
   - reads all slots from Firebase
   - handles approval defaults
   - sets inactive hardware status when stale
   - calls `ml_predict.predict_free_time(...)` for active occupied/reserved candidates
   - writes prediction into `/slots/{slot_id}/prediction`
7. Frontend reads updated slot data and displays prediction/confidence/status.

## Firebase Data Model Used by Backend

### `/users/{username}`
- `password` (string)
- `role` (`user` or `admin`)
- `created_at` (ISO datetime)

### `/slots/{slot_id}`
- `live`
  - `distance_cm`
  - `status`
  - `last_updated`
- `booking`
  - `booked_by`
  - `booked_at`
  - `expires_at`
  - `duration_minutes`
- `prediction`
  - `predicted_free_minutes`
  - `predicted_free_time`
  - `confidence`
  - `model_type`
  - `last_run`
- `events`
- `history`
- `approved` (bool)
- `region` (Entrance/Middle/Corner)
- `hardware`
  - `status`
  - optional `mac_address`, `last_seen`

### `/devices/{mac_address}`
- `slot_id`
- `paired_at`

## `app.py` Function and Route Reference

## Page routes

### `index()`
- Route: `GET /`
- Input: JWT in cookie/header (optional).
- Logic:
  - If authenticated: redirect to role-specific dashboard.
  - Else redirect to `/login`.
- Output:
  - HTTP redirect response.

### `login_page()`
- Route: `GET/POST /login`
- Input on POST (form):
  - `username`
  - `password`
  - `role` (read but not used for authorization decision)
- Logic:
  1. Calls `authenticate(username, password)`.
  2. On success creates JWT via `generate_token(...)`.
  3. Sets `token` cookie (`httponly`, max age 8h).
- Output:
  - Redirect to `/admin` or `/user` on success.
  - Login page with error message on failure.

### `register_page()`
- Route: `GET/POST /register`
- Input on POST:
  - `username`
  - `password`
  - `role`
- Logic:
  - Checks existing user with `fb.get_user`.
  - Creates user via `fb.create_user`.
  - Issues JWT cookie and redirects on success.
- Output:
  - Redirect on success or register page with error.

### `logout()`
- Route: `GET /logout`
- Input: none.
- Logic: deletes `token` cookie.
- Output: redirect to `/login`.

### `user_dashboard()`
- Route: `GET /user`
- Access: `@login_required(role="user")`
- Output: `user_dashboard.html` with `request.current_user`.

### `admin_dashboard()`
- Route: `GET /admin`
- Access: `@login_required(role="admin")`
- Output: `admin_dashboard.html` with `request.current_user`.

## API routes

### `firebase_config()`
- Route: `GET /api/firebase_config`
- Access: currently open (no auth decorator).
- Output: JSON from `Config.firebase_web_config()`.

### `api_slots()`
- Route: `GET /api/slots`
- Access: any logged-in user.
- Output: full slots dict from Firebase.

### `api_slot(slot_id)`
- Route: `GET /api/slot/<slot_id>`
- Access: any logged-in user.
- Input: path param `slot_id`.
- Output:
  - slot object JSON
  - 404 with `{ "error": "Slot not found" }` when missing.

### `api_book()`
- Route: `POST /api/book`
- Access: user role only.
- Input JSON:
  - `slot_id` (required)
  - `duration` (allowed: 15 or 30)
- Logic: calls `fb.book_slot(slot_id, username, duration)`.
- Output:
  - success/failure JSON from Firebase helper
  - HTTP 200 on success, 409 on conflict.

### `api_cancel_booking()`
- Route: `POST /api/cancel_booking`
- Access: admin only.
- Input JSON: `slot_id`.
- Output: JSON from `fb.clear_booking(slot_id)`.

### `api_approve_device()`
- Route: `POST /api/approve_device`
- Access: admin only.
- Input JSON: `slot_id`.
- Logic:
  - sets `/slots/{slot_id}/approved = true`
  - if region missing, sets default `Middle`
  - logs event
- Output:
  - `{success, message}` JSON.

### `api_assign_region()`
- Route: `POST /api/assign_region`
- Access: admin only.
- Input JSON:
  - `slot_id`
  - `region`
- Logic: writes region and event.
- Output: `{success, message}` JSON.

### `api_delete_device()`
- Route: `POST /api/delete_device`
- Access: admin only.
- Input JSON: `slot_id`.
- Logic: deletes `/slots/{slot_id}`.
- Output: `{success, message}` JSON.

### `api_add_slot()`
- Route: `POST /api/add_slot`
- Access: admin only.
- Input JSON: `slot_id`.
- Logic: calls `fb.add_slot(slot_id)`.
- Output: helper result JSON; 200 on success, 409 on duplicate.

### `api_predictions(slot_id)`
- Route: `GET /api/predictions/<slot_id>`
- Access: logged-in user.
- Output: prediction object for slot.

### `api_events(slot_id)`
- Route: `GET /api/events/<slot_id>`
- Access: logged-in user.
- Output: recent events for one slot.

### `api_all_events()`
- Route: `GET /api/events`
- Access: logged-in user.
- Output: recent events aggregated across slots.

### `api_system_status()`
- Route: `GET /api/system_status`
- Access: admin only.
- Output JSON:
  - `prediction_thread`
  - `firebase_connected`
  - `model_loaded`
  - `model_type`

## Background worker in `app.py`

### `prediction_loop()`
- Inputs: none (runs as daemon thread).
- Interval: every 30 seconds.
- Per-slot logic:
  1. If `approved` missing -> initialize to `False` and log pending-approval event.
  2. Check inactivity:
     - parse `live.last_updated` (timestamp or ISO)
     - if stale > 300 seconds, mark hardware `inactive` and set live status `inactive`.
  3. For approved + active slots:
     - derives booking state/duration from `booking.booked_at` and `booking.expires_at`
     - if slot status is occupied/blocked/ambiguous OR booked, run ML prediction.
  4. Write prediction using `fb.write_prediction(...)`.
- Output/side effects:
  - updates Firebase hardware status and prediction nodes.
  - updates `prediction_thread_status` diagnostics.

## `auth.py` Function Reference

### `authenticate(username: str, password: str) -> dict | None`
- Input:
  - `username`
  - `password`
- Logic:
  - Reads user from Firebase and compares password.
- Output:
  - `{username, role}` if valid, else `None`.

### `generate_token(username: str, role: str) -> str`
- Input:
  - username and role.
- Logic:
  - Builds JWT payload with `exp` and `iat`.
- Output:
  - HS256 JWT token string.

### `verify_token(token: str) -> dict | None`
- Input: JWT token string.
- Logic:
  - Decodes token with `Config.JWT_SECRET`.
- Output:
  - payload dict if valid, else `None` for expired/invalid token.

### `get_current_user()`
- Input source:
  - cookie `token`, fallback `Authorization: Bearer <token>`.
- Logic:
  - extracts token and calls `verify_token`.
- Output:
  - user payload dict or `None`.

### `login_required(role=None)`
- Input:
  - optional role restriction (`"user"` or `"admin"`).
- Logic:
  - Decorator checks auth and role.
  - API routes return JSON error codes.
  - Page routes redirect to login.
- Output:
  - wrapped route function with access control.

## `config.py` Reference

### `Config` class
Loads values from environment via `python-dotenv`:
- `FIREBASE_SERVICE_ACCOUNT_PATH`
- `FIREBASE_DATABASE_URL`
- `FIREBASE_API_KEY`
- `FIREBASE_AUTH_DOMAIN`
- `FIREBASE_PROJECT_ID`
- `SECRET_KEY`
- `JWT_SECRET`

### `Config.firebase_web_config()`
- Input: none.
- Logic: returns Firebase web SDK config dict.
- Output JSON keys:
  - `apiKey`
  - `authDomain`
  - `projectId`
  - `databaseURL`

## `firebase_utils.py` Function Reference

### Initialization and health

#### `init_firebase()`
- Input: none (uses config values).
- Logic:
  - checks service account path
  - initializes Firebase Admin app once
  - auto-creates default users if `/users` empty (`admin/admin`, `user/user123`)
- Output/side effects:
  - global admin app initialized.

#### `is_connected() -> bool`
- Output: `True` if Firebase app initialized.

### User helpers

#### `get_user(username: str) -> dict`
- Input: username.
- Output: user object or `{}`.

#### `create_user(username: str, password: str, role: str) -> bool`
- Input: username/password/role.
- Output: success flag.
- Side effect: writes `/users/{username}`.

### Slot helpers

#### `get_all_slots() -> dict`
- Output: full `/slots` tree or `{}`.

#### `get_slot(slot_id: str) -> dict`
- Input: slot id.
- Output: one slot object or `{}`.

#### `classify_status(distance_cm: float) -> str`
- Input: distance in cm.
- Logic: `<30 occupied`, `>100 free`, else `ambiguous`.
- Output: status string.

#### `book_slot(slot_id: str, username: str, duration_minutes: int = 30) -> dict`
- Inputs:
  - slot id
  - booking username
  - duration minutes
- Logic:
  - Firebase transaction checks availability and active booking expiration.
  - writes booking info and sets `live.status = reserved`.
- Output:
  - `{success, message}`.

#### `clear_booking(slot_id: str) -> dict`
- Input: slot id.
- Logic: resets `/booking` to `{}` and logs event.
- Output: `{success, message}`.

#### `pair_device(slot_id: str, mac_address: str) -> dict`
- Input:
  - slot id
  - device MAC string
- Logic:
  - writes `/devices/{mac}` mapping
  - writes `/slots/{slot_id}/hardware` details
  - logs event
- Output: `{success, message}`.

#### `add_slot(slot_id: str) -> dict`
- Input: slot id.
- Logic:
  - creates new slot if absent with default live/booking/prediction/history/events nodes.
- Output: `{success, message}`.

#### `write_prediction(slot_id: str, prediction: dict)`
- Input:
  - slot id
  - prediction dict from `ml_predict`.
- Output/side effect:
  - writes `/slots/{slot_id}/prediction`.

#### `get_history(slot_id: str, limit: int = 288) -> list`
- Input: slot id and optional limit.
- Output: list of recent history records.

#### `get_events(slot_id: str, limit: int = 50) -> list`
- Input: slot id and optional limit.
- Output: event list for slot.

#### `get_all_events(limit: int = 100) -> list`
- Input: optional limit.
- Logic: aggregates events from all slots and sorts descending by timestamp.
- Output: list of events including added `slot_id` field.

#### `log_event(slot_id: str, message: str)`
- Input:
  - slot id
  - message text
- Output/side effect:
  - pushes event object with timestamp to `/slots/{slot_id}/events`.

## `ml_predict.py` Function Reference

### Global model state
- `_model`: loaded PyTorch model or `None`
- `_scaler`: numeric `StandardScaler`
- `_encoder`: categorical `OneHotEncoder`
- `_model_type`: `pytorch` or `heuristic`

### `load_model()`
- Input: none.
- Logic:
  1. looks for `parking_model.pt` in project root
  2. reconstructs `ParkingNet` architecture
  3. loads model weights + scaler + encoder
  4. switches to eval mode
- Output:
  - `True` if model loaded
  - `False` if load failed or file missing
- Side effect:
  - sets global inference state.

### `predict_free_time(...) -> dict`
Signature:
- `distance_cm: float`
- `hour_of_day: float`
- `day_of_week: int`
- `duration_occupied_minutes: float`
- `region: str = "Middle"`
- `avg_distance_last_5: float | None = None`
- `distance_variance: float | None = None`

Logic:
1. Fills defaults:
   - `avg_distance_last_5 = distance_cm` if missing
   - `distance_variance = 0.0` if missing
2. Computes `is_weekend` from `day_of_week`.
3. If model+preprocessors are loaded:
   - scales numeric features
   - one-hot encodes region
   - concatenates features
   - predicts minutes via PyTorch model
   - clamps predicted minutes to non-negative
   - derives confidence from variance/duration/distance heuristics.
4. If model not loaded:
   - uses region-based heuristic estimate.
5. Returns prediction dict with time formatting.

Output dict keys:
- `predicted_free_minutes` (float)
- `predicted_free_time` (human-readable time string)
- `confidence` (float 0-1)
- `model_type` (`pytorch` or `heuristic`)
- `last_run` (ISO datetime)

## Runtime Parameters You Usually Need to Provide

### Through APIs
- Booking:
  - `slot_id` (required)
  - `duration` (must be 15 or 30)
- Admin operations:
  - `slot_id` for approve/delete/clear
  - `slot_id` + `region` for region assignment

### Through environment (`.env`)
- `FIREBASE_SERVICE_ACCOUNT_PATH`
- `FIREBASE_DATABASE_URL`
- `FIREBASE_API_KEY`
- `FIREBASE_AUTH_DOMAIN`
- `FIREBASE_PROJECT_ID`
- `SECRET_KEY`
- `JWT_SECRET`

## Observed Integration Note
- Frontend `admin.js` calls `/api/pair_device`, but `app.py` currently does not define this route.
- `firebase_utils.py` has `pair_device(...)` ready, so only Flask route wiring is missing.

## Security and correctness notes
- Current auth implementation stores plaintext passwords in Firebase.
- For production, migrate to password hashing and safer user provisioning.
- Default bootstrap users (`admin/admin`, `user/user123`) are convenient for development but should be removed in production.
