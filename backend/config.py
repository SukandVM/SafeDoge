"""Backend configuration from environment variables.

Local dev: copy `.env.example` to `.env` and fill in.
Production (Render): set these in the dashboard — no .env file needed.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # no-op when env vars are injected (Render, Docker)

BACKEND_DIR = Path(__file__).resolve().parent


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


# ── Environment ──────────────────────────────────────────────
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
PORT = _int("PORT", 8000)
API_VERSION = "1.0.0-phase1"

# ── Model paths ──────────────────────────────────────────────
# Default: repo's models/ folder (sibling of backend/).
MODEL_DIR = Path(
    os.getenv("MODEL_DIR", str(BACKEND_DIR.parent / "models"))
)
ONNX_MODEL_FILE = os.getenv("ONNX_MODEL_FILE", "dog_risk_model.onnx")
ONNX_MODEL_PATH = MODEL_DIR / ONNX_MODEL_FILE

# ── API security ─────────────────────────────────────────────
# Empty in local dev (check disabled). Set in production.
BACKEND_API_KEY = os.getenv("BACKEND_API_KEY", "")
CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS", "http://localhost:8081,http://10.0.2.2:8081,exp://*"
    ).split(",")
    if o.strip()
]

# ── Request limits ───────────────────────────────────────────
MAX_IMAGE_BYTES = _int("MAX_IMAGE_BYTES", 10 * 1024 * 1024)
DOWNLOAD_TIMEOUT_SECONDS = _int("DOWNLOAD_TIMEOUT_SECONDS", 15)
