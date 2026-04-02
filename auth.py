"""JWT authentication utilities for SmartPark."""

import jwt
import datetime
from functools import wraps
from flask import request, redirect, url_for, jsonify, make_response
from config import Config

import firebase_utils as fb

TOKEN_EXPIRY_HOURS = 8


def authenticate(username: str, password: str) -> dict | None:
    """Validate credentials. Returns user dict or None."""
    user_data = fb.get_user(username)
    if user_data and user_data.get("password") == password:
        return {"username": username, "role": user_data.get("role", "user")}
    return None


def generate_token(username: str, role: str) -> str:
    """Create a JWT token."""
    payload = {
        "username": username,
        "role": role,
        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=TOKEN_EXPIRY_HOURS),
        "iat": datetime.datetime.utcnow(),
    }
    return jwt.encode(payload, Config.JWT_SECRET, algorithm="HS256")


def verify_token(token: str) -> dict | None:
    """Decode and verify a JWT. Returns payload or None."""
    try:
        return jwt.decode(token, Config.JWT_SECRET, algorithms=["HS256"])
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None


def get_current_user():
    """Get current user from cookie or Authorization header."""
    token = request.cookies.get("token")
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            token = auth_header[7:]
    if not token:
        return None
    return verify_token(token)


def login_required(role=None):
    """Decorator to protect routes. Optionally restrict to a specific role."""
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                # API routes return JSON, page routes redirect
                if request.path.startswith("/api/"):
                    return jsonify({"error": "Authentication required"}), 401
                return redirect(url_for("login_page"))
            if role and user.get("role") != role:
                if request.path.startswith("/api/"):
                    return jsonify({"error": f"Requires {role} role"}), 403
                return redirect(url_for("login_page"))
            request.current_user = user
            return f(*args, **kwargs)
        return wrapper
    return decorator
