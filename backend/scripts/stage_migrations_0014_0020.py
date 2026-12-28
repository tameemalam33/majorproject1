"""Back up and apply the authorized Sprint 5 migration chain to staging.

This command never resets or drops a database. It requires an explicit command
line authorization switch, writes the backup outside the repository, applies
through 0016, requires a clean read-only scheduling preflight, then advances to
0020. Any failure stops the sequence and leaves the backup in place.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.conf import settings
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor


TARGET = ("core", "0020_verificationevidence_content_bytes_and_more")
PRELIGHT_TARGET = ("core", "0016_sprint4_home_care")


def run_backup() -> Path:
    params = connection.settings_dict
    if connection.vendor != "postgresql":
        raise RuntimeError("Configured staging database is not PostgreSQL; refusing migration.")
    if not params.get("HOST") or str(params.get("HOST")).lower() in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("Configured database is local; this staging migration helper refuses to target it.")

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user, inet_server_addr()::text, inet_server_port(), version()")
        database_name, role, address, port, version = cursor.fetchone()
    if not database_name or not role or not version.startswith("PostgreSQL"):
        raise RuntimeError("Configured database identity could not be verified; refusing migration.")

    temp_root = Path(os.environ.get("TEMP") or os.environ.get("TMP") or Path.home())
    backup_root = temp_root / f"mediqo-staging-backup-{uuid.uuid4().hex}"
    backup_root.mkdir(mode=0o700, parents=True, exist_ok=False)
    if os.name == "nt":
        identity = subprocess.check_output(["whoami.exe"], text=True, stderr=subprocess.DEVNULL).strip()
        acl = subprocess.run(
            ["icacls.exe", str(backup_root), "/inheritance:r", "/grant:r", f"{identity}:(OI)(CI)F"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if acl.returncode:
            backup_root.rmdir()
            raise RuntimeError("Could not restrict the staging backup folder to the current Windows user; no migration was applied.")
    backup_path = backup_root / "pre-0014-custom.dump"

    binary_root = Path(os.environ.get("MEDIQO_POSTGRES_BIN", r"C:\Users\tamee\AppData\Local\Temp\mediqo-sprint4-pg17-b63b3f0afb8345c082f35577d900a777\pgsql\bin"))
    pg_dump = binary_root / "pg_dump.exe"
    pg_restore = binary_root / "pg_restore.exe"
    if not pg_dump.is_file() or not pg_restore.is_file():
        raise RuntimeError("PostgreSQL 17 dump tools are unavailable; no migration was applied.")

    env = os.environ.copy()
    password = params.get("PASSWORD")
    if password:
        env["PGPASSWORD"] = str(password)
    options = params.get("OPTIONS", {}) or {}
    if options.get("sslmode"):
        env["PGSSLMODE"] = str(options["sslmode"])
    arguments = [
        str(pg_dump), "--format=custom", "--no-owner", "--no-acl", "--verbose",
        "--host", str(params["HOST"]), "--port", str(params.get("PORT") or 5432),
        "--username", str(params.get("USER") or ""), "--dbname", str(database_name),
        "--file", str(backup_path),
    ]
    result = subprocess.run(arguments, env=env, capture_output=True, text=True, timeout=1800)
    if result.returncode:
        backup_path.unlink(missing_ok=True)
        raise RuntimeError(f"Staging backup failed (pg_dump exit {result.returncode}); no migration was applied.")

    validation = subprocess.run(
        [str(pg_restore), "--list", str(backup_path)],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if validation.returncode or not validation.stdout.strip():
        raise RuntimeError("Staging backup archive validation failed; backup was preserved and no migration was applied.")

    print(json.dumps({
        "backup": "created_and_archive_validated",
        "backup_path": str(backup_path),
        "backup_bytes": backup_path.stat().st_size,
        "database_name": database_name,
        "database_role": role,
        "server_address_present": bool(address),
        "server_port": port,
        "server_major": version.split()[1].split(".")[0],
        "workspace_copy": False,
    }, sort_keys=True))
    return backup_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authorize-staging-write", action="store_true")
    args = parser.parse_args()
    if not args.authorize_staging_write:
        parser.error("pass --authorize-staging-write only after explicit staging migration approval")

    executor = MigrationExecutor(connection)
    plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
    pending_keys = [(migration.app_label, migration.name) for migration, _backwards in plan]
    if TARGET not in pending_keys:
        print("Configured staging core schema is already current through 0020; no backup or write was needed.")
        return 0

    run_backup()
    print("Applying only through core 0016 before read-only scheduling preflight.")
    call_command("migrate", "core", "0016_sprint4_home_care", interactive=False, verbosity=1)
    print("Running authorized read-only scheduling preflight; any conflict stops before governance migrations.")
    call_command("check_appointment_overlaps", require_clean=True, verbosity=1)
    print("Scheduling preflight is clean. Applying remaining core migrations through 0020.")
    call_command("migrate", "core", "0020_verificationevidence_content_bytes_and_more", interactive=False, verbosity=1)
    call_command("check", verbosity=1)

    final = MigrationExecutor(connection)
    remaining = [
        (migration.app_label, migration.name)
        for migration, _backwards in final.migration_plan(final.loader.graph.leaf_nodes())
    ]
    if remaining:
        raise RuntimeError(f"Migration verification found {len(remaining)} pending operations.")
    print("Authorized staging migrations through core 0020 completed and verified. No database was dropped or reset.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Staging migration stopped safely: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
