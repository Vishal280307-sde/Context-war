"""Minimal database backend adapter supporting SQLite (default/local) and PostgreSQL (production).

Preserves backend/db.py as the default SQLite implementation for local development
and automated tests while providing a clean, connection-pooled PostgreSQL adapter
selected explicitly via CONTEXT_WAR_DB_BACKEND=postgres and DATABASE_URL.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from . import db as sqlite_db

MIGRATIONS_PG_DIR = Path(__file__).resolve().parent / "migrations" / "postgres"


def get_db_backend() -> str:
    """Resolve and validate configured database backend ('sqlite' or 'postgres')."""
    raw = (os.getenv("CONTEXT_WAR_DB_BACKEND") or "sqlite").strip().lower()
    if raw not in {"sqlite", "postgres", "postgresql"}:
        raise ValueError(
            f"Unsupported CONTEXT_WAR_DB_BACKEND={raw!r}. Use 'sqlite' or 'postgres'."
        )
    return "postgres" if raw in {"postgres", "postgresql"} else "sqlite"


def list_postgres_migrations() -> list[tuple[int, str, Path]]:
    """Return ordered list of (version, name, sql_path) for PostgreSQL migrations."""
    if not MIGRATIONS_PG_DIR.is_dir():
        return []
    found: list[tuple[int, str, Path]] = []
    for path in sorted(MIGRATIONS_PG_DIR.glob("*.sql")):
        prefix = path.stem.split("_", 1)[0]
        if prefix.isdigit():
            found.append((int(prefix), path.stem, path))
    found.sort(key=lambda item: item[0])
    return found


class DatabaseAdapter(ABC):
    backend_name: str

    @abstractmethod
    def connect(self) -> Any:
        """Return a DB connection compatible with this backend."""

    @abstractmethod
    @contextmanager
    def transaction(self) -> Iterator[Any]:
        """Yield a connection inside an explicit commit/rollback transaction."""

    @abstractmethod
    def diagnostics(self, deep_integrity: bool = False) -> dict[str, Any]:
        """Return safe diagnostics without exposing secrets or full connection URLs."""


class SQLiteDatabaseAdapter(DatabaseAdapter):
    backend_name = "sqlite"

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self._db_path = db_path

    def connect(self) -> Any:
        return sqlite_db.connect(self._db_path)

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        conn = self.connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def diagnostics(self, deep_integrity: bool = False) -> dict[str, Any]:
        diag = sqlite_db.get_db_diagnostics(
            deep_integrity=deep_integrity, db_path=self._db_path
        )
        diag["backend"] = self.backend_name
        return diag


class PostgresDatabaseAdapter(DatabaseAdapter):
    """Pooled PostgreSQL adapter using lazily imported psycopg_pool / psycopg."""

    backend_name = "postgres"

    def __init__(
        self,
        dsn: Optional[str] = None,
        min_size: int = 1,
        max_size: int = 10,
    ) -> None:
        resolved = (dsn if dsn is not None else os.getenv("DATABASE_URL") or "").strip()
        if not resolved:
            raise ValueError("DATABASE_URL is required when CONTEXT_WAR_DB_BACKEND=postgres.")
        if not (resolved.startswith("postgres://") or resolved.startswith("postgresql://")):
            raise ValueError("DATABASE_URL must use a postgres:// or postgresql:// scheme.")
        self._dsn = resolved
        self._min_size = max(1, int(os.getenv("CONTEXT_WAR_PG_POOL_MIN", str(min_size))))
        self._max_size = max(self._min_size, int(os.getenv("CONTEXT_WAR_PG_POOL_MAX", str(max_size))))
        self._pool: Any = None

    def _ensure_pool(self) -> Any:
        if self._pool is not None:
            return self._pool
        try:
            from psycopg_pool import ConnectionPool
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL backend requires psycopg[binary] and psycopg_pool to be installed."
            ) from exc
        self._pool = ConnectionPool(
            conninfo=self._dsn,
            min_size=self._min_size,
            max_size=self._max_size,
            open=True,
        )
        return self._pool

    def connect(self) -> Any:
        return self._ensure_pool().getconn()

    @contextmanager
    def transaction(self) -> Iterator[Any]:
        pool = self._ensure_pool()
        with pool.connection() as conn:
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise

    def apply_migrations(self) -> list[int]:
        """Explicitly apply pending versioned PostgreSQL migrations (never auto-run at import)."""
        migrations = list_postgres_migrations()
        applied_now: list[int] = []
        with self.transaction() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version INTEGER PRIMARY KEY,
                        name TEXT NOT NULL,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute("SELECT version FROM schema_migrations ORDER BY version ASC")
                existing = {int(r[0]) for r in cur.fetchall()}
                max_supported = migrations[-1][0] if migrations else 0
                if existing and max(existing) > max_supported:
                    raise RuntimeError(
                        f"Unsupported PostgreSQL schema version {max(existing)} "
                        f"(maximum supported is {max_supported})."
                    )
                for version, name, sql_path in migrations:
                    if version in existing:
                        continue
                    cur.execute(sql_path.read_text(encoding="utf-8"))
                    cur.execute(
                        "INSERT INTO schema_migrations (version, name) VALUES (%s, %s)",
                        (version, name),
                    )
                    applied_now.append(version)
        return applied_now

    def diagnostics(self, deep_integrity: bool = False) -> dict[str, Any]:
        try:
            with self.transaction() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
                    cur.execute(
                        "SELECT MAX(version) FROM schema_migrations"
                    )
                    row = cur.fetchone()
            return {
                "status": "ok",
                "backend": self.backend_name,
                "accessible": True,
                "schema_version": int(row[0]) if row and row[0] is not None else 0,
            }
        except Exception as exc:
            return {
                "status": "error",
                "backend": self.backend_name,
                "accessible": False,
                "error": type(exc).__name__,
            }

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None


def get_database_adapter() -> DatabaseAdapter:
    """Instantiate the configured DatabaseAdapter based on environment variables."""
    backend = get_db_backend()
    if backend == "postgres":
        return PostgresDatabaseAdapter()
    return SQLiteDatabaseAdapter()
