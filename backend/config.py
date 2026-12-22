"""
Configuration Module
====================
Centralized configuration loaded from environment variables with sensible defaults.
Copy .env.example to .env and fill in your values before running.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file from project root
env_path = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=env_path, override=True)


def reload_config():
    """Reload configuration from .env file."""
    load_dotenv(dotenv_path=env_path, override=True)


# ============================================================
# ESP32 Configuration
# ============================================================
ESP32_IP = os.getenv("ESP32_IP", "172.20.10.7")
ESP32_PORT = int(os.getenv("ESP32_PORT", "80"))
ESP32_API_SECRET = os.getenv("ESP32_API_SECRET", "change-this-to-a-strong-secret-key")
ESP32_TIMEOUT = int(os.getenv("ESP32_TIMEOUT", "3"))

# ============================================================
# Database Configuration
# ============================================================
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite:///" + str(Path(__file__).resolve().parent.parent / "database" / "smartdoor.db")
)

# ============================================================
# Backend Configuration
# ============================================================
BACKEND_HOST = os.getenv("BACKEND_HOST", "0.0.0.0")
BACKEND_PORT = int(os.getenv("BACKEND_PORT", "8000"))
SECRET_KEY = os.getenv("SECRET_KEY", "change-this-jwt-secret-key")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")  # Change in production!
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

# ============================================================
# Face Recognition Configuration
# ============================================================
FACE_DATA_DIR = os.getenv("FACE_DATA_DIR", str(Path(__file__).parent / "face_data"))
FACE_MATCH_THRESHOLD = float(os.getenv("FACE_MATCH_THRESHOLD", "0.6"))

# ============================================================
# QR / Session Configuration
# ============================================================
QR_SESSION_EXPIRY_SECONDS = int(os.getenv("QR_SESSION_EXPIRY_SECONDS", "300"))  # 5 minutes
BASE_URL = os.getenv("BASE_URL", "http://localhost:8000")

# ============================================================
# Blynk Configuration (for reference — actual Blynk runs on ESP32)
# ============================================================
BLYNK_AUTH_TOKEN = os.getenv("BLYNK_AUTH_TOKEN", "YOUR_BLYNK_AUTH_TOKEN")
