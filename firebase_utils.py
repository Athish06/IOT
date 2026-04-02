"""Firebase Admin SDK helpers for SmartPark."""

import firebase_admin
from firebase_admin import credentials, db
from datetime import datetime, timedelta, timezone
from config import Config
import os

IST = timezone(timedelta(hours=5, minutes=30))

_app = None


def init_firebase():
    """Initialize Firebase Admin SDK. Call once at startup."""
    global _app
    if _app:
        return

    sa_path = Config.FIREBASE_SERVICE_ACCOUNT_PATH
    if not os.path.exists(sa_path):
        print(f"  [!] Firebase service account not found: {sa_path}")
        return

    cred = credentials.Certificate(sa_path)
    _app = firebase_admin.initialize_app(cred, {
        "databaseURL": Config.FIREBASE_DATABASE_URL,
    })
    print(f"  [OK] Firebase initialized: {Config.FIREBASE_DATABASE_URL}")

    # Auto-create admin user if users table is empty
    try:
        users = db.reference("/users").get()
        if not users:
            print("  [INIT] Users table empty. Creating default admin.")
            create_user("admin", "admin", "admin")
            create_user("user", "user123", "user")
    except Exception as e:
        print(f"  [!] Error checking users on init: {e}")


def is_connected() -> bool:
    return _app is not None


# ── User Auth Operations ──────────────────────────────────────

def get_user(username: str) -> dict:
    if not is_connected():
        return {}
    try:
        return db.reference(f"/users/{username}").get() or {}
    except Exception as e:
        print(f"  Firebase error (get_user): {e}")
        return {}


def create_user(username: str, password: str, role: str) -> bool:
    if not is_connected():
        return False
    try:
        db.reference(f"/users/{username}").set({
            "password": password,
            "role": role,
            "created_at": datetime.now(IST).isoformat()
        })
        return True
    except Exception as e:
        print(f"  Firebase error (create_user): {e}")
        return False


# ── Slot Operations ───────────────────────────────────────────

def get_all_slots() -> dict:
    """Get all slots data."""
    if not is_connected():
        return {}
    try:
        data = db.reference("/slots").get() or {}
        return data
    except Exception as e:
        print(f"  Firebase error (get_all_slots): {e}")
        return {}


def get_slot(slot_id: str) -> dict:
    """Get a single slot's full data."""
    if not is_connected():
        return {}
    try:
        return db.reference(f"/slots/{slot_id}").get() or {}
    except Exception as e:
        print(f"  Firebase error (get_slot): {e}")
        return {}


def classify_status(distance_cm: float) -> str:
    """Classify distance into status."""
    if distance_cm < 30:
        return "occupied"
    elif distance_cm > 100:
        return "free"
    return "ambiguous"


def book_slot(slot_id: str, username: str, duration_minutes: int = 30) -> dict:
    """Book a slot using Firebase transaction (race-condition safe)."""
    if not is_connected():
        return {"success": False, "message": "Firebase not connected"}

    ref = db.reference(f"/slots/{slot_id}")

    def transaction_update(current_data):
        if current_data is None:
            return current_data  # slot doesn't exist
            
        # Ensure we're dealing with dicts
        live = current_data.get("live") or {}
        booking = current_data.get("booking") or {}

        # Check if slot is free using explicit string comparison to avoid type errors
        status = live.get("status", "free")
        if status != "free":
            # Just to be 100% sure, fallback to distance check if status is somehow missing
            dist = live.get("distance_cm", 999)
            if isinstance(dist, (int, float)) and dist < 100:
                return current_data

        # Check if already booked
        if booking.get("booked_by"):
            expires = booking.get("expires_at", "")
            if expires:
                try:
                    exp_time = datetime.fromisoformat(str(expires).replace("Z", "+00:00"))
                    if exp_time > datetime.now(IST):
                        return current_data  # still booked
                except (ValueError, TypeError):
                    pass

        # Book it
        now = datetime.now(IST)
        new_booking = {
            "booked_by": username,
            "booked_at": now.isoformat(),
            "expires_at": (now + timedelta(minutes=duration_minutes)).isoformat(),
            "duration_minutes": duration_minutes,
        }
        current_data["booking"] = new_booking
        
        if "live" not in current_data or not isinstance(current_data["live"], dict):
            current_data["live"] = {}
        current_data["live"]["status"] = "reserved"
        return current_data

    try:
        result = ref.transaction(transaction_update)
        if result and result.get("booking", {}).get("booked_by") == username:
            log_event(slot_id, f"Booked by {username} for {duration_minutes} min")
            return {"success": True, "message": f"Booked for {duration_minutes} minutes"}
        return {"success": False, "message": "Slot unavailable or already booked"}
    except Exception as e:
        return {"success": False, "message": str(e)}


def clear_booking(slot_id: str) -> dict:
    """Clear a slot booking (admin only)."""
    if not is_connected():
        return {"success": False, "message": "Firebase not connected"}
    try:
        ref = db.reference(f"/slots/{slot_id}/booking")
        ref.set({})
        log_event(slot_id, "Booking cleared by admin")
        return {"success": True, "message": "Booking cleared"}
    except Exception as e:
        return {"success": False, "message": str(e)}


def pair_device(slot_id: str, mac_address: str) -> dict:
    """Pair an ESP32 hardware device MAC address to a slot."""
    if not is_connected():
        return {"success": False, "message": "Firebase not connected"}
    try:
        now = datetime.now(IST)
        # Register the device mapping
        db.reference(f"/devices/{mac_address}").set({
            "slot_id": slot_id,
            "paired_at": now.isoformat()
        })
        # Update the slot to show it has a paired device
        db.reference(f"/slots/{slot_id}/hardware").set({
            "mac_address": mac_address,
            "status": "online",
            "last_seen": now.isoformat()
        })
        
        log_event(slot_id, f"Paired hardware device: {mac_address}")
        return {"success": True, "message": f"Successfully paired device {mac_address}"}
    except Exception as e:
        return {"success": False, "message": str(e)}


def add_slot(slot_id: str) -> dict:
    """Create a new slot entry in Firebase."""
    if not is_connected():
        return {"success": False, "message": "Firebase not connected"}
    try:
        now = datetime.now(IST)
        ref = db.reference(f"/slots/{slot_id}")
        existing = ref.get()
        if existing:
            return {"success": False, "message": f"Slot {slot_id} already exists"}
        ref.set({
            "live": {
                "distance_cm": 350,
                "status": "free",
                "last_updated": now.isoformat(),
            },
            "booking": {},
            "prediction": {},
            "history": {},
            "events": {},
        })
        log_event(slot_id, f"Slot {slot_id} created")
        return {"success": True, "message": f"Slot {slot_id} created"}
    except Exception as e:
        return {"success": False, "message": str(e)}


def write_prediction(slot_id: str, prediction: dict):
    """Write ML prediction to Firebase."""
    if not is_connected():
        return
    try:
        db.reference(f"/slots/{slot_id}/prediction").set(prediction)
    except Exception as e:
        print(f"  Firebase error (write_prediction): {e}")


def get_history(slot_id: str, limit: int = 288) -> list:
    """Get history entries (default: last 24h at 5-min intervals = 288)."""
    if not is_connected():
        return []
    try:
        ref = db.reference(f"/slots/{slot_id}/history")
        data = ref.order_by_key().limit_to_last(limit).get() or {}
        return [v for v in data.values()]
    except Exception as e:
        print(f"  Firebase error (get_history): {e}")
        return []


def get_events(slot_id: str, limit: int = 50) -> list:
    """Get recent events for a slot."""
    if not is_connected():
        return []
    try:
        ref = db.reference(f"/slots/{slot_id}/events")
        data = ref.order_by_key().limit_to_last(limit).get() or {}
        return list(data.values())
    except Exception as e:
        print(f"  Firebase error (get_events): {e}")
        return []


def get_all_events(limit: int = 100) -> list:
    """Get events across all slots."""
    if not is_connected():
        return []
    try:
        slots = db.reference("/slots").get() or {}
        all_events = []
        for sid, sdata in slots.items():
            events = sdata.get("events", {})
            if isinstance(events, dict):
                for evt in events.values():
                    evt["slot_id"] = sid
                    all_events.append(evt)
        all_events.sort(key=lambda e: e.get("timestamp", ""), reverse=True)
        return all_events[:limit]
    except Exception as e:
        print(f"  Firebase error (get_all_events): {e}")
        return []


def log_event(slot_id: str, message: str):
    """Log an event to Firebase."""
    if not is_connected():
        return
    try:
        now = datetime.now(IST)
        db.reference(f"/slots/{slot_id}/events").push({
            "message": message,
            "timestamp": now.isoformat(),
        })
    except Exception as e:
        print(f"  Firebase error (log_event): {e}")
