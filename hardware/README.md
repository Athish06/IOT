# Hardware Module README

## Scope
This document explains the hardware-side firmware in the `hardware` folder, what each file does, function-level behavior, and how sensor data flows into Firebase and then into the backend and UI.

## Folder Contents

| Path | Purpose |
| --- | --- |
| `esp32_sensor/` | ESP32 firmware project folder. |
| `esp32_sensor/esp32_sensor.ino` | Main Arduino sketch that reads ultrasonic distance and writes slot status to Firebase RTDB. |

## High-Level Data Flow
1. ESP32 boots and runs `setup()`.
2. `connectToWiFi()` tries configured Wi-Fi networks.
3. Firmware initializes Firebase client using `FIREBASE_HOST` + `FIREBASE_SECRET`.
4. In `loop()`, firmware reads ultrasonic distance via `readDistance()`.
5. Firmware classifies the reading:
   - `distance_cm > 100` -> `free`
   - `distance_cm < 30` -> `occupied`
   - `30 <= distance_cm <= 100` -> `blocked`
6. Firmware writes payload to RTDB path `/slots/{SLOT_ID}/live` via `updateFirebase(dist, status)`.
7. Backend (`app.py` prediction thread) reads these values from Firebase and updates hardware status + ML prediction.
8. Frontend dashboards read updated Firebase/REST data and render live slot cards/tables.

## Firebase Payload Written by Firmware
Path:
- `/slots/{SLOT_ID}/live`

JSON keys written:
- `distance_cm` (float): latest ultrasonic distance in cm.
- `status` (string): one of `free`, `occupied`, `blocked`.
- `last_updated` (server timestamp object): Firebase server-side timestamp (`.sv: "timestamp"`).

Example logical payload:
```json
{
  "distance_cm": 24.7,
  "status": "occupied",
  "last_updated": 1712042400000
}
```

## Config Values You Must Set in `esp32_sensor.ino`

| Constant | What to set | Why it matters |
| --- | --- | --- |
| `FIREBASE_HOST` | Your Firebase RTDB host URL | Required to send sensor updates to the correct database. |
| `FIREBASE_SECRET` | Legacy database secret (as implemented in current code) | Used for RTDB authentication in firmware. |
| `SLOT_ID` | Slot node name (example: `slot1`) | Determines which slot path receives this sensor's data. |
| `wifi_networks` | SSID/password pairs | Enables field deployment across multiple known Wi-Fi networks. |
| `TRIG_PIN`, `ECHO_PIN` | GPIO pins connected to ultrasonic sensor | Hardware pin mapping. |
| `DIST_FREE_MIN`, `DIST_OCCUPIED_MAX` | Distance thresholds in cm | Controls occupancy classification behavior. |

## Function-by-Function Reference (`esp32_sensor.ino`)

### `void setup()`
- Inputs: none.
- Internal dependencies: `connectToWiFi()`, Firebase config globals.
- Logic:
  1. Starts serial logging (`115200`).
  2. Sets ultrasonic GPIO pin modes.
  3. Connects to Wi-Fi.
  4. Initializes Firebase RTDB client.
- Output/side effects:
  - ESP32 becomes ready for periodic sensing and RTDB updates.

### `void loop()`
- Inputs: none.
- Logic:
  1. Reads distance from sensor.
  2. Maps distance to status (`free`/`occupied`/`blocked`).
  3. Decides whether to push update:
     - if status changed, or
     - if 30 seconds elapsed, or
     - if first run (`previousStatus == "unknown"`).
  4. Calls `updateFirebase(distance_cm, currentStatus)` when needed.
- Output/side effects:
  - Writes fresh slot telemetry to Firebase when state changes or periodic timer triggers.

### `float readDistance()`
- Inputs: none.
- Logic:
  1. Sends ultrasonic trigger pulse.
  2. Measures echo pulse duration via `pulseIn(...)` with 30 ms timeout.
  3. Converts duration to cm using speed-of-sound formula.
  4. Returns `400.0` on timeout (treated as out-of-range / likely empty).
- Output:
  - Float distance in cm.

### `void connectToWiFi()`
- Inputs: none.
- Logic:
  1. Iterates over configured network credentials.
  2. For each network, tries up to 10 attempts.
  3. On success, prints IP and returns.
  4. If all networks fail, restarts device.
- Output/side effects:
  - Maintains connectivity resilience across known networks.

### `void updateFirebase(float dist, String status)`
- Inputs:
  - `dist`: current measured distance in cm.
  - `status`: classified slot state (`free`, `occupied`, `blocked`).
- Logic:
  1. Reconnects Wi-Fi if disconnected.
  2. Builds JSON payload with distance, status, and server timestamp.
  3. Sends JSON to `/slots/{SLOT_ID}/live` using `Firebase.RTDB.setJSON`.
- Output/side effects:
  - RTDB write success/failure logged to serial monitor.

## Operational Notes
- The firmware samples every 2 seconds (`delay(2000)`), but pushes to Firebase only on state change or 30-second heartbeat.
- This design reduces Firebase write volume while preserving responsive state transitions.
- The backend marks a slot hardware node `inactive` if no fresh `last_updated` arrives for > 3 minutes.

## Integration Dependencies
- Arduino/ESP32 dependencies in sketch:
  - `WiFi.h`
  - `Firebase_ESP_Client.h`
  - `addons/TokenHelper.h`
  - `addons/RTDBHelper.h`
- Backend expectation:
  - Slot paths under `/slots/{slot_id}/live` must exist and match naming conventions.
