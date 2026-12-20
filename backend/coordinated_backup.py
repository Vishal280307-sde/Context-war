"""Coordinated online backup & atomic restore bundling SQLite DB + library_files + SHA-256 manifest.

Keeps backend/backup_restore.py intact while adding a single-archive recovery set
so database rows and uploaded evidence files remain consistent across restarts.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from .backup_restore import LIBRARY_FILES_DIR, get_backup_dir, verify_sqlite_integrity
from .db import connect, get_db_path, reset_init_cache

BACKUP_FORMAT_VERSION = "1.0"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_op_counter(name: str) -> None:
    try:
        from .observability import record_op_counter

        record_op_counter(name)
    except Exception:
        pass


def create_coordinated_backup(
    source_db: Optional[Path] = None,
    library_dir: Optional[Path] = None,
    backup_dir: Optional[Path] = None,
) -> dict[str, Any]:
    """Create a verified .tar.gz bundle containing SQLite snapshot + library_files + manifest.json."""
    src_db = (source_db or get_db_path()).resolve()
    src_lib = (library_dir or LIBRARY_FILES_DIR).resolve()
    dest_dir = (backup_dir or get_backup_dir()).resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup_id = f"cw_full_{ts}"
    archive_path = dest_dir / f"{backup_id}.tar.gz"
    tmp_archive = dest_dir / f".{backup_id}.tar.gz.tmp"

    try:
        with tempfile.TemporaryDirectory(prefix="cw_bk_") as work_str:
            work = Path(work_str)
            snap_db = work / "database.db"

            src_conn = connect(src_db)
            dst_conn = sqlite3.connect(str(snap_db), timeout=10.0)
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()

            ok, detail = verify_sqlite_integrity(snap_db)
            if not ok:
                raise RuntimeError(f"Snapshot DB failed integrity check: {detail}")

            file_manifest: list[dict[str, Any]] = []
            if src_lib.is_dir():
                for fpath in sorted(p for p in src_lib.rglob("*") if p.is_file()):
                    rel = fpath.relative_to(src_lib).as_posix()
                    file_manifest.append(
                        {
                            "rel_path": rel,
                            "size_bytes": fpath.stat().st_size,
                            "sha256": _sha256_file(fpath),
                        }
                    )

            manifest = {
                "backup_id": backup_id,
                "format_version": BACKUP_FORMAT_VERSION,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "db_sha256": _sha256_file(snap_db),
                "db_size_bytes": snap_db.stat().st_size,
                "file_count": len(file_manifest),
                "file_manifest": file_manifest,
            }
            manifest_path = work / "manifest.json"
            manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            with tarfile.open(str(tmp_archive), "w:gz") as tar:
                tar.add(str(manifest_path), arcname="manifest.json")
                tar.add(str(snap_db), arcname="database.db")
                for item in file_manifest:
                    tar.add(
                        str(src_lib / item["rel_path"]),
                        arcname=f"library_files/{item['rel_path']}",
                    )
            os.replace(str(tmp_archive), str(archive_path))
    except Exception:
        tmp_archive.unlink(missing_ok=True)
        _safe_op_counter("backup_failure")
        raise

    _safe_op_counter("backup_success")
    return {
        "status": "ok",
        "backup_id": backup_id,
        "archive_file": archive_path.name,
        "archive_size_bytes": archive_path.stat().st_size,
        "db_sha256": manifest["db_sha256"],
        "file_count": manifest["file_count"],
        "integrity_check": detail,
    }


def _safe_extract_tar(tar: tarfile.TarFile, dest: Path) -> None:
    """Prevent path traversal (Zip Slip) when extracting backup archives."""
    base = dest.resolve()
    for member in tar.getmembers():
        if not member.isfile():
            continue
        target = (base / member.name).resolve()
        if not str(target).startswith(str(base) + os.sep):
            raise ValueError(f"Unsafe path inside backup archive: {member.name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        src = tar.extractfile(member)
        if src is not None:
            with src, target.open("wb") as out:
                shutil.copyfileobj(src, out)


def restore_coordinated_backup(
    archive_path: Path,
    target_db: Path,
    target_library_dir: Path,
    preserve_rollback: bool = True,
) -> dict[str, Any]:
    """Validate manifest, checksums, and SQLite integrity before restoring DB + files atomically."""
    arc = archive_path.resolve()
    if not arc.is_file():
        raise FileNotFoundError("Backup archive does not exist.")

    with tempfile.TemporaryDirectory(prefix="cw_rst_") as work_str:
        work = Path(work_str)
        try:
            with tarfile.open(str(arc), "r:gz") as tar:
                _safe_extract_tar(tar, work)
        except (tarfile.TarError, OSError) as exc:
            raise ValueError(f"Corrupt or unreadable backup archive: {exc}") from exc

        manifest_path = work / "manifest.json"
        snap_db = work / "database.db"
        if not manifest_path.is_file() or not snap_db.is_file():
            raise ValueError("Backup archive is incomplete (missing manifest.json or database.db).")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if _sha256_file(snap_db) != manifest.get("db_sha256"):
            raise ValueError("Backup database checksum mismatch.")

        ok, detail = verify_sqlite_integrity(snap_db)
        if not ok:
            raise ValueError(f"Backup database failed integrity check: {detail}")

        extracted_lib = work / "library_files"
        for item in manifest.get("file_manifest", []):
            rel = item["rel_path"]
            fpath = extracted_lib / rel
            if not fpath.is_file():
                raise ValueError(f"Backup archive is missing document file: {rel}")
            if _sha256_file(fpath) != item["sha256"]:
                raise ValueError(f"Checksum mismatch for document file: {rel}")

        dst_db = target_db.resolve()
        dst_db.parent.mkdir(parents=True, exist_ok=True)
        rollback_name: Optional[str] = None
        if preserve_rollback and dst_db.exists():
            rb_ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            rb_path = dst_db.with_name(f"{dst_db.name}.pre_restore_{rb_ts}.bak")
            shutil.copy2(str(dst_db), str(rb_path))
            rollback_name = rb_path.name

        for suffix in ("-wal", "-shm"):
            Path(f"{dst_db}{suffix}").unlink(missing_ok=True)

        tmp_db = dst_db.with_name(f".{dst_db.name}.restore_tmp")
        shutil.copy2(str(snap_db), str(tmp_db))
        os.replace(str(tmp_db), str(dst_db))
        reset_init_cache(dst_db)

        dst_lib = target_library_dir.resolve()
        dst_lib.mkdir(parents=True, exist_ok=True)
        for item in manifest.get("file_manifest", []):
            rel = item["rel_path"]
            out_path = dst_lib / rel
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(extracted_lib / rel), str(out_path))

    return {
        "status": "ok",
        "backup_id": manifest.get("backup_id"),
        "restored_files": len(manifest.get("file_manifest", [])),
        "integrity_check": detail,
        "rollback_file": rollback_name,
    }
