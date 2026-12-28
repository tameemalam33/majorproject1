from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection
from django.utils import timezone

from .worker_models import ScheduledJobState


@dataclass(frozen=True)
class ScheduledJob:
    name: str
    lock_id: int
    interval_seconds: int
    command: str
    options: dict = field(default_factory=dict)


JOBS = (
    ScheduledJob("patient_reminders", 1, 60, "process_patient_reminders"),
    ScheduledJob("home_care", 2, 60, "process_home_care_recurrences"),
    ScheduledJob("vault_reconciliation", 3, 300, "reconcile_vault_storage", {"apply": True, "limit": 5}),
    ScheduledJob("vault_scanning", 4, 60, "process_vault_scans", {"limit": 5}),
)


@contextmanager
def reserve_job(job):
    # Transaction-scoped advisory locks stay attached to the same connection
    # when PostgreSQL uses transaction pooling. The job commits its own work.
    guard = connection.copy(alias="scheduled_job_guard")
    try:
        guard.set_autocommit(False)
        with guard.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock(%s, %s)", [1302590361, job.lock_id])
            acquired = cursor.fetchone()[0]
        yield acquired
    finally:
        guard.close()


def run_scheduled_job(job):
    with reserve_job(job) as acquired:
        if not acquired:
            return "locked"
        row, _ = ScheduledJobState.objects.get_or_create(name=job.name)
        now = timezone.now()
        if row.last_started_at and now < row.last_started_at + timedelta(seconds=job.interval_seconds):
            return "not_due"
        row.last_started_at = now
        row.save(update_fields=["last_started_at"])
        try:
            call_command(job.command, stdout=StringIO(), stderr=StringIO(), **job.options)
        except CommandError:
            failure = "command_failed"
        except DatabaseError:
            failure = "database_error"
        except Exception:
            failure = "unexpected_error"
        else:
            row.last_succeeded_at = timezone.now()
            row.save(update_fields=["last_succeeded_at"])
            return "succeeded"

        row.last_failed_at = timezone.now()
        row.last_failure = failure
        row.save(update_fields=["last_failed_at", "last_failure"])
        return "failed"


def job_state(job, row, now):
    if not row or not row.last_started_at:
        return "never_run"
    if now >= row.last_started_at + timedelta(seconds=job.interval_seconds * 3):
        return "stale"
    if row.last_succeeded_at and row.last_succeeded_at >= row.last_started_at:
        return "healthy"
    if row.last_failed_at and row.last_failed_at >= row.last_started_at:
        return "failed"
    return "running"


def worker_health_data():
    states = ScheduledJobState.objects.in_bulk([job.name for job in JOBS])
    now = timezone.now()
    output = []
    for job in JOBS:
        row = states.get(job.name)
        output.append({
            "name": job.name,
            "interval_seconds": job.interval_seconds,
            "state": job_state(job, row, now),
            "last_started_at": row.last_started_at if row else None,
            "last_succeeded_at": row.last_succeeded_at if row else None,
            "last_failed_at": row.last_failed_at if row else None,
            "last_failure": row.last_failure if row else "",
        })
    return output
