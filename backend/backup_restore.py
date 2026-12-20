"""Online SQLite backup, integrity verification, and controlled restore utilities.

Uses SQLite's native online backup API (`sqlite3.Connection.backup`) so backups
remain consistent even while the application is serving requests in WAL mode.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .db import PROJECT_ROOT, connect, get_db_path, reset_init_cache

DEFAULT_BACKUP_DIR = PROJECT_ROOT / "data" / "backups"
LIBRARY_FILES_DIR = PROJECT_ROOT / "data" / "library_files"


def get_backup_dir() -> Path:
    raw = (os.getenv("CONTEXT_WAR_BACKUP_DIR") or "").strip()
    if raw:
        p = Path(raw).expanduser()
        return p.resolve() if p.is_absolute() else (PROJECT_ROOT / p).resolve()
    return DEFAULT_BACKUP_DIR.resolve()


def verify_sqlite_integrity(db_path: Path) -> tuple[bool, str]:
    """Run PRAGMA integrity_check on a standalone SQLite file."""
    if not db_path.is_file():
        return False, "Backup file does not exist."
    try:
        conn = sqlite3.connect(str(db_path), timeout=5.0)
        try:
            row = conn.execute("PRAGMA integrity_check").fetchone()
            msg = str(row[0]) if row else "empty_result"
            return msg.lower() == "ok", msg
        finally:
            conn.close()
    except sqlite3.Error as exc:
        return False, f"SQLite error: {exc}"


def _safe_op_counter(name: str) -> None:
    try:
        from .observability import record_op_counter

        record_op_counter(name)
    except Exception:
        pass


def create_backup(
    source_db: Optional[Path] = None,
    backup_dir: Optional[Path] = None,
) -> dict[str, Any]:
    """Create a timestamped online backup using SQLite's backup API and verify its integrity."""
    src_path = (source_db or get_db_path()).resolve()
    dest_dir = (backup_dir or get_backup_dir()).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    dest_path = dest_dir / f"context_war_backup_{ts}.db"
    if dest_path.exists():
        _safe_op_counter("backup_failure")
        raise FileExistsError(f"Refusing to overwrite existing backup: {dest_path.name}")

    src_conn = connect(src_path)
    dst_conn = sqlite3.connect(str(dest_path), timeout=10.0)
    try:
        src_conn.backup(dst_conn)
    except Exception:
        dst_conn.close()
        src_conn.close()
        if dest_path.exists():
            dest_path.unlink(missing_ok=True)
        _safe_op_counter("backup_failure")
        raise
    else:
        dst_conn.close()
        src_conn.close()

    ok, detail = verify_sqlite_integrity(dest_path)
    if not ok:
        dest_path.unlink(missing_ok=True)
        _safe_op_counter("backup_failure")
        raise RuntimeError(f"Created backup failed integrity check: {detail}")

    _safe_op_counter("backup_success")

    lib_files_count = 0
    if LIBRARY_FILES_DIR.is_dir():
        lib_files_count = sum(1 for p in LIBRARY_FILES_DIR.rglob("*") if p.is_file())

    return {
        "status": "ok",
        "backup_file": dest_path.name,
        "size_bytes": dest_path.stat().st_size,
        "integrity_check": detail,
        "library_files_present": lib_files_count,
        "note": "Back up data/library_files alongside the SQLite backup for full evidence recovery.",
    }


def restore_backup(
    backup_file: Path,
    target_db: Path,
) -> dict[str, Any]:
    """Safely restore a verified backup into target_db via atomic temp-file replacement.

    Operators must stop active writers before restoring onto a live production DB path.
    """
    src = backup_file.resolve()
    ok, detail = verify_sqlite_integrity(src)
    if not ok:
        raise ValueError(f"Refusing to restore corrupt or invalid backup: {detail}")

    dst = target_db.resolve()
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.restore_tmp")
    if tmp.exists():
        tmp.unlink()

    src_conn = sqlite3.connect(str(src), timeout=5.0)
    tmp_conn = sqlite3.connect(str(tmp), timeout=10.0)
    try:
        src_conn.backup(tmp_conn)
    except Exception:
        tmp_conn.close()
        src_conn.close()
        tmp.unlink(missing_ok=True)
        raise
    else:
        tmp_conn.close()
        src_conn.close()

    ok_tmp, detail_tmp = verify_sqlite_integrity(tmp)
    if not ok_tmp:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Restored temp DB failed integrity check: {detail_tmp}")

    # Remove stale WAL/SHM companions for the target path before atomic replace
    for suffix in ("-wal", "-shm"):
        companion = Path(f"{dst}{suffix}")
        if companion.exists():
            companion.unlink()

    os.replace(str(tmp), str(dst))
    reset_init_cache(dst)
    return {
        "status": "ok",
        "restored_to": dst.name,
        "size_bytes": dst.stat().st_size,
        "integrity_check": detail_tmp,
    }


def _main() -> None:
    parser = argparse.ArgumentParser(description="Context War SQLite backup & restore utility")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("backup", help="Create a verified timestamped online backup")
    restore_p = sub.add_parser("restore", help="Restore a verified backup to a target DB")
    restore_p.add_argument("--backup", required=True, help="Path to backup .db file")
    restore_p.add_argument("--target", required=True, help="Target SQLite DB path")
    args = parser.parse_args()
    if args.cmd == "backup":
        print(json.dumps(create_backup(), indent=2))
    elif args.cmd == "restore":
        print(json.dumps(restore_backup(Path(args.backup), Path(args.target)), indent=2))


if __name__ == "__main__":
    _main()
