"""SmartPark — Flask application with real-time parking dashboard."""

import threading
import time
from datetime import datetime, timedelta, timezone
from flask import (
    Flask, render_template, request, redirect,
    url_for, jsonify, make_response,
)
from config import Config
from auth import authenticate, generate_token, login_required, get_current_user
import firebase_utils as fb
import ml_predict

IST = timezone(timedelta(hours=5, minutes=30))

app = Flask(__name__)
app.secret_key = Config.SECRET_KEY

# ── Initialize Firebase ───────────────────────────────────────
fb.init_firebase()


# ══════════════════════════════════════════════════════════════
#  Page Routes
# ══════════════════════════════════════════════════════════════

@app.route("/")
def index():
    user = get_current_user()
    if user:
        return redirect(url_for("admin_dashboard" if user["role"] == "admin" else "user_dashboard"))
    return redirect(url_for("login_page"))


@app.route("/login", methods=["GET", "POST"])
def login_page():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        role_hint = request.form.get("role", "user")

        user = authenticate(username, password)
        if user:
            token = generate_token(user["username"], user["role"])
            target = "admin_dashboard" if user["role"] == "admin" else "user_dashboard"
            resp = make_response(redirect(url_for(target)))
            resp.set_cookie("token", token, httponly=True, max_age=8 * 3600)
            return resp
        error = "Invalid username or password."

    return render_template("login.html", error=error)


@app.route("/register", methods=["GET", "POST"])
def register_page():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "").strip()
        role = request.form.get("role", "user")

        if fb.get_user(username):
            error = "Username already exists. Please login."
        else:
            success = fb.create_user(username, password, role)
            if success:
                token = generate_token(username, role)
                target = "admin_dashboard" if role == "admin" else "user_dashboard"
                resp = make_response(redirect(url_for(target)))
                resp.set_cookie("token", token, httponly=True, max_age=8 * 3600)
                return resp
            else:
                error = "Failed to create account. Please try again."

    return render_template("register.html", error=error)


@app.route("/logout")
def logout():
    resp = make_response(redirect(url_for("login_page")))
    resp.delete_cookie("token")
    return resp


@app.route("/user")
@login_required(role="user")
def user_dashboard():
    return render_template("user_dashboard.html", user=request.current_user)


@app.route("/admin")
@login_required(role="admin")
def admin_dashboard():
    return render_template("admin_dashboard.html", user=request.current_user)


# ══════════════════════════════════════════════════════════════
#  API Routes
# ══════════════════════════════════════════════════════════════

@app.route("/api/firebase_config")
def firebase_config():
    return jsonify(Config.firebase_web_config())


@app.route("/api/slots")
@login_required()
def api_slots():
    slots = fb.get_all_slots()
    return jsonify(slots)


@app.route("/api/slot/<slot_id>")
@login_required()
def api_slot(slot_id):
    slot = fb.get_slot(slot_id)
    if not slot:
        return jsonify({"error": "Slot not found"}), 404
    return jsonify(slot)


@app.route("/api/book", methods=["POST"])
@login_required(role="user")
def api_book():
    data = request.get_json(silent=True) or {}
    slot_id = data.get("slot_id")
    duration = int(data.get("duration", 30))
    username = request.current_user["username"]

    if not slot_id:
        return jsonify({"error": "slot_id required"}), 400
    if duration not in (15, 30):
        return jsonify({"error": "Duration must be 15 or 30 minutes"}), 400

    result = fb.book_slot(slot_id, username, duration)
    status = 200 if result["success"] else 409
    return jsonify(result), status


@app.route("/api/cancel_booking", methods=["POST"])
@login_required(role="admin")
def api_cancel_booking():
    data = request.get_json(silent=True) or {}
    slot_id = data.get("slot_id")
    if not slot_id:
        return jsonify({"error": "slot_id required"}), 400
    result = fb.clear_booking(slot_id)
    return jsonify(result)


@app.route("/api/approve_device", methods=["POST"])
@login_required(role="admin")
def api_approve_device():
    data = request.get_json(silent=True) or {}
    slot_id = data.get("slot_id")
    if not slot_id:
        return jsonify({"error": "slot_id required"}), 400
    
    try:
        fb.db.reference(f"/slots/{slot_id}/approved").set(True)
        # Default region mapping directly upon approval
        if not fb.db.reference(f"/slots/{slot_id}/region").get():
            fb.db.reference(f"/slots/{slot_id}/region").set("Middle")
        fb.log_event(slot_id, "Device approved by Admin.")
        return jsonify({"success": True, "message": f"Successfully approved {slot_id}"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})

@app.route("/api/assign_region", methods=["POST"])
@login_required(role="admin")
def api_assign_region():
    data = request.get_json(silent=True) or {}
    slot_id = data.get("slot_id")
    region = data.get("region")
    if not slot_id or not region:
        return jsonify({"error": "slot_id and region required"}), 400
    
    try:
        fb.db.reference(f"/slots/{slot_id}/region").set(region)
        fb.log_event(slot_id, f"Slot region assigned to {region}")
        return jsonify({"success": True, "message": f"Assigned {region}"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})

@app.route("/api/delete_device", methods=["POST"])
@login_required(role="admin")
def api_delete_device():
    data = request.get_json(silent=True) or {}
    slot_id = data.get("slot_id")
    if not slot_id:
        return jsonify({"error": "slot_id required"}), 400
    try:
        fb.db.reference(f"/slots/{slot_id}").delete()
        return jsonify({"success": True, "message": f"Successfully removed {slot_id}"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


@app.route("/api/add_slot", methods=["POST"])
@login_required(role="admin")
def api_add_slot():
    data = request.get_json(silent=True) or {}
    slot_id = data.get("slot_id", "").strip()
    if not slot_id:
        return jsonify({"error": "slot_id required"}), 400
    result = fb.add_slot(slot_id)
    status = 200 if result["success"] else 409
    return jsonify(result), status





@app.route("/api/predictions/<slot_id>")
@login_required()
def api_predictions(slot_id):
    slot = fb.get_slot(slot_id)
    return jsonify(slot.get("prediction", {}))


@app.route("/api/events/<slot_id>")
@login_required()
def api_events(slot_id):
    events = fb.get_events(slot_id)
    return jsonify(events)


@app.route("/api/events")
@login_required()
def api_all_events():
    events = fb.get_all_events()
    return jsonify(events)


# ══════════════════════════════════════════════════════════════
#  Background ML Prediction Thread
# ══════════════════════════════════════════════════════════════

prediction_thread_status = {"running": False, "last_run": None, "error": None}


def prediction_loop():
    """Every 30 seconds: read slots → run ML → write predictions back."""
    prediction_thread_status["running"] = True
    while True:
        try:
            slots = fb.get_all_slots()
            if not slots:
                time.sleep(30)
                continue

            now = datetime.now(IST)
            for slot_id, sdata in slots.items():
                # --- 1. Pending Approval Handling ---
                if "approved" not in sdata:
                    fb.db.reference(f"/slots/{slot_id}/approved").set(False)
                    fb.log_event(slot_id, "New hardware device detected. Pending Admin approval.")
                    continue

                # --- 2. Inactivity Monitoring (3 minutes) ---
                live = sdata.get("live", {})
                last_updated = live.get("last_updated")
                
                is_inactive = False
                if last_updated:
                    try:
                        if isinstance(last_updated, (int, float)):
                            l_time = datetime.fromtimestamp(last_updated / 1000.0, IST)
                        else:
                            l_time = datetime.fromisoformat(str(last_updated).replace("Z", "+00:00"))
                        
                        if (now - l_time).total_seconds() > 300:
                            is_inactive = True
                    except Exception:
                        pass
                else:
                    is_inactive = True # No live data at all
                
                current_hw_status = sdata.get("hardware", {}).get("status")
                status_to_write = "inactive" if is_inactive else "online"
                
                if current_hw_status != status_to_write:
                    fb.db.reference(f"/slots/{slot_id}/hardware/status").set(status_to_write)
                    if status_to_write == "inactive":
                        fb.db.reference(f"/slots/{slot_id}/live/status").set("inactive")

                # --- 3. ML Prediction (Only if active and approved) ---
                if sdata.get("approved") and not is_inactive:
                    distance = live.get("distance_cm", 999)
                    status = live.get("status", "free")
                    
                    is_booked = False
                    duration = 0
                    booking = sdata.get("booking", {})
                    if booking.get("booked_at"):
                        try:
                            booked_time = datetime.fromisoformat(str(booking["booked_at"]).replace("Z", "+00:00"))
                            expires_time = datetime.fromisoformat(str(booking["expires_at"]).replace("Z", "+00:00"))
                            if expires_time > now:
                                is_booked = True
                                duration = (now - booked_time).total_seconds() / 60
                        except (ValueError, TypeError, KeyError):
                            pass

                    if status in ("occupied", "blocked", "ambiguous") or is_booked:
                        region = sdata.get("region", "Middle")

                        prediction = ml_predict.predict_free_time(
                            distance_cm=distance,
                            hour_of_day=now.hour + now.minute / 60,
                            day_of_week=now.weekday(),
                            region=region,
                            duration_occupied_minutes=duration,
                        )
                        fb.write_prediction(slot_id, prediction)

            prediction_thread_status["last_run"] = datetime.now(IST).isoformat()
            prediction_thread_status["error"] = None
        except Exception as e:
            prediction_thread_status["error"] = str(e)
            print(f"  Prediction thread error: {e}")

        time.sleep(30)


@app.route("/api/system_status")
@login_required(role="admin")
def api_system_status():
    return jsonify({
        "prediction_thread": prediction_thread_status,
        "firebase_connected": fb.is_connected(),
        "model_loaded": ml_predict._model is not None,
        "model_type": ml_predict._model_type or "none",
    })


# ── Start background thread ──────────────────────────────────
bg_thread = threading.Thread(target=prediction_loop, daemon=True)
bg_thread.start()


# ══════════════════════════════════════════════════════════════
#  Run
# ══════════════════════════════════════════════════════════════
if __name__ == "__main__":
    app.run(debug=True, port=5000, use_reloader=False)
