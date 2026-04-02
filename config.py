"""Configuration loader — reads all settings from .env file."""

import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    # Firebase Admin SDK
    FIREBASE_SERVICE_ACCOUNT_PATH = os.getenv(
        "FIREBASE_SERVICE_ACCOUNT_PATH", "./firebase-service-account.json"
    )
    FIREBASE_DATABASE_URL = os.getenv("FIREBASE_DATABASE_URL", "")

    # Firebase Web Config (passed to frontend JS)
    FIREBASE_API_KEY = os.getenv("FIREBASE_API_KEY", "")
    FIREBASE_AUTH_DOMAIN = os.getenv("FIREBASE_AUTH_DOMAIN", "")
    FIREBASE_PROJECT_ID = os.getenv("FIREBASE_PROJECT_ID", "")

    # App secrets
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key")
    JWT_SECRET = os.getenv("JWT_SECRET", "dev-jwt-secret")

    @classmethod
    def firebase_web_config(cls):
        """Return Firebase config dict for the JS SDK."""
        return {
            "apiKey": cls.FIREBASE_API_KEY,
            "authDomain": cls.FIREBASE_AUTH_DOMAIN,
            "projectId": cls.FIREBASE_PROJECT_ID,
            "databaseURL": cls.FIREBASE_DATABASE_URL,
        }
