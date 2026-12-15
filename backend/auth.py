"""SQLite-backed user registration, password hashing, and session management."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets
import sqlite3
from pathlib import Path

from backend.config import SESSION_TTL_DAYS

_USERNAME_RE = re.compile(r"^[a-zA-Z0-9_-]{3,32}$")
_PBKDF2_ITERATIONS = 310_000


@dataclass(frozen=True)
class User:
    id: int
    username: str
    display_name: str


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), _PBKDF2_ITERATIONS
    ).hex()
    return f"pbkdf2_sha256${salt}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt, expected = stored_hash.split("$", 2)
    except ValueError:
        return False
    if scheme != "pbkdf2_sha256":
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), _PBKDF2_ITERATIONS
    ).hex()
    return hmac.compare_digest(digest, expected)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class AuthStore:
    """Thread-safe SQLite store for users and session tokens."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                """
            )

    @staticmethod
    def validate_username(username: str) -> str:
        cleaned = (username or "").strip().lower()
        if not _USERNAME_RE.match(cleaned):
            raise ValueError(
                "Usuário deve ter entre 3 e 32 caracteres (apenas letras, números, _ ou -)."
            )
        return cleaned

    @staticmethod
    def validate_password(password: str) -> str:
        if not password or len(password) < 6:
            raise ValueError("A senha deve ter pelo menos 6 caracteres.")
        if len(password) > 128:
            raise ValueError("A senha deve ter no máximo 128 caracteres.")
        return password

    def register_user(
        self, username: str, password: str, display_name: str = ""
    ) -> User:
        clean_user = self.validate_username(username)
        clean_pass = self.validate_password(password)
        clean_display = (display_name or "").strip()[:50] or clean_user
        pw_hash = _hash_password(clean_pass)
        now = datetime.now(timezone.utc).isoformat()

        try:
            with self._connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO users (username, display_name, password_hash, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (clean_user, clean_display, pw_hash, now),
                )
                return User(
                    id=cur.lastrowid,
                    username=clean_user,
                    display_name=clean_display,
                )
        except sqlite3.IntegrityError as exc:
            raise ValueError("Este nome de usuário já está em uso.") from exc

    def authenticate(self, username: str, password: str) -> User | None:
        clean_user = (username or "").strip().lower()
        if not clean_user or not password:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, username, display_name, password_hash FROM users WHERE username = ?",
                (clean_user,),
            ).fetchone()
        if not row or not _verify_password(password, row["password_hash"]):
            return None
        return User(
            id=row["id"],
            username=row["username"],
            display_name=row["display_name"],
        )

    def create_session(self, user_id: int) -> str:
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_token(raw_token)
        now = datetime.now(timezone.utc)
        expires = now + timedelta(days=SESSION_TTL_DAYS)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (token_hash, user_id, created_at, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (token_hash, user_id, now.isoformat(), expires.isoformat()),
            )
        return raw_token

    def get_user_by_session(self, raw_token: str | None) -> User | None:
        if not raw_token:
            return None
        token_hash = _hash_token(raw_token)
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.username, u.display_name, s.expires_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] <= now_iso:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
                return None
            return User(
                id=row["id"],
                username=row["username"],
                display_name=row["display_name"],
            )

    def delete_session(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        token_hash = _hash_token(raw_token)
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
