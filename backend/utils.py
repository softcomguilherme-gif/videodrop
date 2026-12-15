"""Utility helpers for LAN IP discovery, path sanitization, and file listing."""

from datetime import datetime
import re
import socket
import unicodedata
from pathlib import Path

from backend.config import ALLOWED_VIDEO_EXTENSIONS

_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_TAG_SAFE_CHARS = re.compile(r"[^a-zA-Z0-9_-]+")


def get_local_ip() -> str:
    """Discover the PC's active LAN IPv4 address without sending network traffic."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"
    finally:
        sock.close()


def sanitize_tag(tag: str) -> str:
    """Normalize an optional folder/campaign tag into a safe single directory name."""
    if not tag:
        return ""
    normalized = unicodedata.normalize("NFKD", tag.strip())
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    cleaned = _TAG_SAFE_CHARS.sub("_", ascii_text).strip("_-")
    return cleaned[:60]


def sanitize_filename(filename: str) -> str:
    """Strip directory components and OS-invalid characters from an uploaded filename."""
    base_name = Path(filename or "").name.strip()
    cleaned = _INVALID_FILENAME_CHARS.sub("_", base_name).strip(". ")
    return cleaned or "video.mp4"


def is_valid_video_file(filename: str, content_type: str | None) -> bool:
    """Accept video/* MIME types or known video extensions (handles mobile octet-stream)."""
    if content_type and content_type.lower().startswith("video/"):
        return True
    ext = Path(filename or "").suffix.lower()
    return ext in ALLOWED_VIDEO_EXTENSIONS


def build_target_dir(
    base_dir: Path, tag: str, when: datetime | None = None
) -> Path:
    """Build `<base_dir>/<tag>/YYYY-MM-DD` (or `<base_dir>/YYYY-MM-DD` if no tag)."""
    date_folder = (when or datetime.now()).strftime("%Y-%m-%d")
    clean_tag = sanitize_tag(tag)
    if clean_tag:
        return base_dir / clean_tag / date_folder
    return base_dir / date_folder


def resolve_unique_path(target_dir: Path, filename: str) -> Path:
    """Return a non-colliding file path in `target_dir`, appending `_1`, `_2`, ... if needed."""
    candidate = target_dir / filename
    if not candidate.exists() and not candidate.with_name(candidate.name + ".part").exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    counter = 1
    while True:
        numbered = target_dir / f"{stem}_{counter}{suffix}"
        part = numbered.with_name(numbered.name + ".part")
        if not numbered.exists() and not part.exists():
            return numbered
        counter += 1


def list_recent_files(base_dir: Path, limit: int = 20) -> list[dict]:
    """Return the most recently modified uploaded files under `base_dir`."""
    if not base_dir.exists():
        return []

    entries: list[tuple[float, Path]] = []
    for path in base_dir.rglob("*"):
        if not path.is_file() or path.name.endswith(".part"):
            continue
        try:
            stat = path.stat()
        except OSError:
            continue
        entries.append((stat.st_mtime, path))

    entries.sort(key=lambda item: item[0], reverse=True)

    recent: list[dict] = []
    for mtime, path in entries[:limit]:
        rel = path.relative_to(base_dir)
        parts = rel.parts
        # Tag exists when relative path is <tag>/<YYYY-MM-DD>/<filename>
        tag = parts[0] if len(parts) >= 3 else ""
        dt = datetime.fromtimestamp(mtime)
        recent.append(
            {
                "name": path.name,
                "size_bytes": path.stat().st_size,
                "uploaded_at": dt.strftime("%d/%m/%Y %H:%M:%S"),
                "relative_path": str(rel).replace("\\", "/"),
                "tag": tag,
            }
        )
    return recent


def resolve_safe_download_path(base_dir: Path, relative_path: str) -> Path | None:
    """Resolve `relative_path` strictly inside `base_dir`, blocking traversal and `.part` files."""
    if not relative_path:
        return None
    resolved_base = base_dir.resolve()
    try:
        candidate = (resolved_base / relative_path).resolve()
    except (OSError, ValueError):
        return None
    if not candidate.is_relative_to(resolved_base):
        return None
    if not candidate.is_file() or candidate.name.endswith(".part"):
        return None
    return candidate
