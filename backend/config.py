"""Application configuration loaded from environment variables with safe defaults."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR / "frontend"

DEFAULT_UPLOAD_DIR = Path.home() / "Desktop" / "videos" / "drop"

UPLOAD_BASE_DIR = Path(
    os.getenv("VIDEO_UPLOAD_DIR", str(DEFAULT_UPLOAD_DIR))
).resolve()

DATA_DIR = Path(os.getenv("VIDEO_DATA_DIR", str(BASE_DIR / "data"))).resolve()
DB_PATH = Path(os.getenv("VIDEO_DB_PATH", str(DATA_DIR / "videodrop.db"))).resolve()

HOST = os.getenv("VIDEO_HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", os.getenv("VIDEO_PORT", "8000")))

# 1 MB server write chunks keep RAM usage flat even for 200 MB+ video uploads.
CHUNK_SIZE = int(os.getenv("VIDEO_CHUNK_SIZE", str(1024 * 1024)))
RECENT_LIMIT = int(os.getenv("VIDEO_RECENT_LIMIT", "20"))
SESSION_TTL_DAYS = int(os.getenv("VIDEO_SESSION_DAYS", "7"))
SESSION_COOKIE_NAME = "videodrop_session"

ALLOWED_VIDEO_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".m4v",
    ".avi",
    ".mkv",
    ".webm",
    ".3gp",
    ".mts",
    ".ts",
}
