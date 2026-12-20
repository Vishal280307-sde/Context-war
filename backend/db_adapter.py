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


def _translate_qmark_sql(sql: str) -> str:
    """Convert SQLite '?' placeholders to PostgreSQL '%s' outside single-quoted literals."""
    out: list[str] = []
    in_quote = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_quote and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_quote = not in_quote
        elif ch == "?" and not in_quote:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class _PostgresCompatCursor:
    """Thin wrapper matching sqlite3.Cursor ergonomics (.fetchone, .fetchall, .rowcount)."""

    def __init__(self, cur: Any) -> None:
        self._cur = cur

    @property
    def rowcount(self) -> int:
        return int(self._cur.rowcount)

    @property
    def lastrowid(self) -> Optional[int]:
        return getattr(self._cur, "lastrowid", None)

    def fetchone(self) -> Any:
        return self._cur.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cur.fetchall()

    def __iter__(self) -> Iterator[Any]:
        return iter(self._cur)


class _PostgresCompatConn:
    """Thin wrapper around a pooled psycopg connection matching sqlite3.Connection calls."""

    backend_name = "postgres"

    def __init__(self, pool: Any, conn: Any) -> None:
        self._pool = pool
        self._conn = conn
        self._closed = False

    def execute(self, sql: str, params: tuple[Any, ...] | list[Any] = ()) -> _PostgresCompatCursor:
        pg_sql = _translate_qmark_sql(sql)
        cur = self._conn.cursor()
        cur.execute(pg_sql, tuple(params) if params else None)
        return _PostgresCompatCursor(cur)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._pool.putconn(self._conn)


def insert_returning_id(
    conn: Any, sql: str, params: tuple[Any, ...] | list[Any] = ()
) -> int:
    """Execute an INSERT and return the generated primary-key id on both SQLite and PostgreSQL."""
    if getattr(conn, "backend_name", "sqlite") == "postgres":
        clean_sql = sql.rstrip().rstrip(";")
        if "RETURNING" not in clean_sql.upper():
            clean_sql = f"{clean_sql} RETURNING id"
        row = conn.execute(clean_sql, params).fetchone()
        if row is None:
            raise RuntimeError("PostgreSQL INSERT ... RETURNING id returned no row.")
        return int(row["id"] if isinstance(row, dict) else row[0])
    cur = conn.execute(sql, params)
    return int(cur.lastrowid)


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
        default_max = "2" if os.getenv("VERCEL") else str(max_size)
        self._min_size = max(1, int(os.getenv("CONTEXT_WAR_PG_POOL_MIN", str(min_size))))
        self._max_size = max(self._min_size, int(os.getenv("CONTEXT_WAR_PG_POOL_MAX", default_max)))
        self._pool: Any = None

    def _ensure_pool(self) -> Any:
        if self._pool is not None:
            return self._pool
        try:
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
        except ImportError as exc:
            raise RuntimeError(
                "PostgreSQL backend requires psycopg[binary] and psycopg_pool to be installed."
            ) from exc
        self._pool = ConnectionPool(
            conninfo=self._dsn,
            min_size=self._min_size,
            max_size=self._max_size,
            kwargs={"row_factory": dict_row},
            open=True,
        )
        return self._pool

    def connect(self) -> _PostgresCompatConn:
        pool = self._ensure_pool()
        return _PostgresCompatConn(pool, pool.getconn())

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
        """Explicitly apply pending versioned PostgreSQL migrations under an advisory lock."""
        migrations = list_postgres_migrations()
        applied_now: list[int] = []
        with self.transaction() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_xact_lock(72839104)")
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


_PG_ADAPTER_CACHE: dict[str, PostgresDatabaseAdapter] = {}


def get_database_adapter() -> DatabaseAdapter:
    """Instantiate the configured DatabaseAdapter based on environment variables."""
    backend = get_db_backend()
    if backend == "postgres":
        dsn = (os.getenv("DATABASE_URL") or "").strip()
        cached = _PG_ADAPTER_CACHE.get(dsn)
        if cached is not None:
            return cached
        adapter = PostgresDatabaseAdapter(dsn=dsn)
        _PG_ADAPTER_CACHE[dsn] = adapter
        return adapter
    return SQLiteDatabaseAdapter()


def initialize_configured_database() -> None:
    """Initialize SQLite (WAL + migrations) or PostgreSQL (advisory-locked migrations)."""
    adapter = get_database_adapter()
    if isinstance(adapter, PostgresDatabaseAdapter):
        adapter.apply_migrations()
    else:
        sqlite_db.initialize_database()


def db_connect() -> Any:
    """Open a connection via the configured database backend (SQLite default, or PostgreSQL)."""
    return get_database_adapter().connect()
