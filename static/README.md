# Static Frontend Module README

## Scope
This document explains all files in the `static` folder, the API/data flow between frontend and backend/Firebase, and function-level behavior for `admin.js` and `user.js`.

## Folder Contents

| Path | Purpose |
| --- | --- |
| `admin.js` | Admin dashboard logic: realtime slot table, admin actions, system health, notifications. |
| `user.js` | User dashboard logic: slot cards, booking flow, prediction panel, notifications. |
| `style.css` | Shared styling for login, user dashboard, and admin dashboard. |

## How Static Files Are Loaded
- `templates/admin_dashboard.html` loads:
  - Firebase SDK
  - `/static/admin.js`
  - `/static/style.css`
- `templates/user_dashboard.html` loads:
  - Firebase SDK
  - Chart.js CDN (currently not used directly in `user.js`)
  - `/static/user.js`
  - `/static/style.css`

## Frontend Data Flow
1. Dashboard JS requests `/api/firebase_config`.
2. If Firebase web config is valid:
   - JS subscribes to Firebase RTDB path `/slots` for realtime updates.
3. If Firebase web config is missing/invalid:
   - JS falls back to polling backend endpoint `/api/slots` every 5 seconds.
4. User/admin actions call Flask APIs (`/api/book`, `/api/add_slot`, etc.).
5. Backend writes to Firebase.
6. Firebase listener immediately updates UI state.

## Data Objects Consumed in JS
Each slot object is expected to include nested keys:
- `live.distance_cm`
- `live.status`
- `live.last_updated`
- `booking.booked_by`
- `booking.expires_at`
- `prediction.predicted_free_minutes`
- `prediction.predicted_free_time`
- `prediction.confidence`
- `prediction.model_type`
- `approved`
- `hardware.status`
- `region`

## API Endpoints Used by Static Files

### Used by `user.js`
- `GET /api/firebase_config`
- `GET /api/slots`
- `POST /api/book`

### Used by `admin.js`
- `GET /api/firebase_config`
- `GET /api/slots`
- `POST /api/cancel_booking`
- `POST /api/add_slot`
- `POST /api/approve_device`
- `POST /api/delete_device`
- `POST /api/assign_region`
- `GET /api/system_status`
- `POST /api/pair_device` (called by JS; backend route currently not present in `app.py`)

## Local Storage Keys

### User dashboard (`user.js`)
- `sp_notifications`
- `sp_notif_unread`

### Admin dashboard (`admin.js`)
- `sp_admin_notifications`
- `sp_admin_notif_unread`

## Function-by-Function: `admin.js`

### Realtime and data load

| Function | Inputs | Logic | Output / Side effects |
| --- | --- | --- | --- |
| `initFirebase()` | None | Fetches web config, connects Firebase, subscribes `/slots`, else enables polling. | Initializes `firebaseApp`, `db`, updates UI from live data. |
| `pollSlots()` | None | Calls `/api/slots` and updates local state. | Fallback data sync when realtime unavailable. |

### Rendering and state

| Function | Inputs | Logic | Output / Side effects |
| --- | --- | --- | --- |
| `renderTable()` | None (uses `slotsData`) | Builds admin table rows with status, booking, prediction, and approval controls. | Replaces table body HTML. |
| `updateStats()` | None | Computes counts for free/occupied/blocked from approved active slots. | Updates stat cards. |
| `renderSlotOptions(slots)` | `slots` array | Generates `<option>` nodes for admin action dropdowns. | Updates select elements. |
| `updateDropdowns()` | None | Rebuilds dropdowns from `slotsData`. | Keeps action selects in sync with slots. |

### Admin actions

| Function | Inputs | Logic | Output / Side effects |
| --- | --- | --- | --- |
| `pairDevice()` | Reads DOM values `pairSlot`, `deviceMac` | Sends POST `/api/pair_device` with `{slot_id, mac_address}`. | Toast + notification on result. |
| `clearBooking()` | Reads `clearSlot` | Sends POST `/api/cancel_booking` with `{slot_id}`. | Clears booking via backend and updates feedback. |
| `addNewSlot()` | Reads `newSlotId` | Sends POST `/api/add_slot` with `{slot_id}`. | Creates slot node in backend/Firebase. |
| `approveDevice(slotId)` | `slotId` string | Sends POST `/api/approve_device`. | Marks hardware approved in backend data model. |
| `deleteDevice(slotId)` | `slotId` string | Sends POST `/api/delete_device`. | Removes full slot node. |
| `assignRegion()` | Reads selected slot + region | Sends POST `/api/assign_region`. | Updates slot region label used by ML. |

### System health and notifications

| Function | Inputs | Logic | Output / Side effects |
| --- | --- | --- | --- |
| `loadSystemStatus()` | None | Calls `/api/system_status` and maps values to UI indicators. | Shows Firebase/model/thread status and last run. |
| `setDot(id, active)` | `id` string, `active` bool | Toggles dot class between active/inactive. | Visual status marker update. |
| `addNotification(message, type)` | message string, color type | Pushes notification to local array + localStorage. | Updates badge/dropdown. |
| `updateNotifBadge()` | None | Shows/hides unread count. | Badge state update. |
| `renderNotifications()` | None | Renders latest notifications in dropdown. | Dropdown content update. |
| `toggleNotifications()` | None | Toggles dropdown open/closed; clears unread when opened. | Interaction state update. |
| `clearNotifications(event)` | click event | Clears saved notifications and unread count. | Storage reset and rerender. |
| `detectChanges(oldData, newData)` | previous and current slot maps | Detects status transitions per slot and emits toast + notifications. | User feedback for state transitions. |
| `showToast(message, type)` | message string, type string | Creates toast DOM element and auto-removes it. | Temporary popup notification. |

### Helpers

| Function | Inputs | Logic | Output |
| --- | --- | --- | --- |
| `classifyStatus(d)` | distance number | Converts distance to `occupied/free/blocked`. | status string |
| `formatSlotName(slotId)` | slot id string | Extracts numeric component and formats `Slot X`. | display name string |
| `formatTime(iso)` | ISO string or number | Converts timestamp to localized short time. | formatted time string |
| `setText(id, text)` | element id, text | Writes textContent if element exists. | None |

## Function-by-Function: `user.js`

### Realtime and load

| Function | Inputs | Logic | Output / Side effects |
| --- | --- | --- | --- |
| `initFirebase()` | None | Fetches Firebase config, starts realtime `/slots` listener or polling fallback. | Keeps `slotsData` updated. |
| `pollSlots()` | None | GET `/api/slots` and refreshes local state/UI. | Poll mode sync. |

### Rendering and dashboard state

| Function | Inputs | Logic | Output / Side effects |
| --- | --- | --- | --- |
| `renderSlots()` | None | Draws slot cards (approved slots only), including status and booking UI. | Updates slot grid markup. |
| `updateStats()` | None | Recomputes total/free/occupied/blocked counts. | Updates stat cards/labels. |
| `selectSlot(slotId)` | slot id string | Focuses a slot and updates prediction panel based on status, booking, and confidence. | Prediction section display/update. |

### Booking flow

| Function | Inputs | Logic | Output / Side effects |
| --- | --- | --- | --- |
| `openBookingModal(event, slotId)` | click event, slot id | Opens modal and initializes selection to 15 min. | Booking modal visible. |
| `closeBookingModal()` | None | Hides booking modal. | Modal closed. |
| `selectDuration(el)` | clicked duration element | Toggles selected duration option. | Sets `bookingDuration` integer. |
| `confirmBooking()` | None (uses selected slot + duration) | POST `/api/book` payload `{slot_id, duration}`. | Shows success/error feedback and closes modal on success. |

### Notifications and change detection

| Function | Inputs | Logic | Output / Side effects |
| --- | --- | --- | --- |
| `addNotification(message, type)` | message and type | Stores notification in memory + localStorage. | Badge and dropdown update. |
| `updateNotifBadge()` | None | Updates unread badge visibility/count. | Badge UI update. |
| `renderNotifications()` | None | Renders list of recent notifications. | Dropdown content update. |
| `toggleNotifications()` | None | Opens/closes dropdown and resets unread on open. | UI interaction state. |
| `clearNotifications(event)` | click event | Clears notification store. | Storage reset + rerender. |
| `detectChanges(oldData, newData)` | previous/current slot maps | Detects hardware/status transitions and emits toasts/notifications, including booked-by-current-user branch logic. | Event-driven user alerts. |
| `showToast(message, type)` | message and type | Displays temporary toast message. | Popup alert. |

### Helpers

| Function | Inputs | Logic | Output |
| --- | --- | --- | --- |
| `classifyStatus(distance)` | number | Distance to status mapping. | status string |
| `formatSlotName(slotId)` | string | Pretty slot naming. | display name string |
| `formatTime(isoString)` | string/number | Safe timestamp formatting with invalid-date fallback. | time string |
| `setText(id, text)` | element id and text | Updates element text safely. | None |

## `style.css` Notes
- This file contains no JS-style callable functions; it is pure stylesheet logic.
- It defines shared tokens/variables, layout components, card/grid systems, badges, modals, toasts, and responsive behavior for all pages.
- The visual system is designed for a light dashboard theme and reused by login, user, and admin templates.

## Known Integration Mismatch
- `admin.js` includes `pairDevice()` calling `POST /api/pair_device`.
- The current `app.py` does not expose `/api/pair_device` route.
- Result: this button path will fail unless backend route is added.
