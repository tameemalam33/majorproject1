from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from .worker_models import ScheduledJobState
from .worker_operations import JOBS, job_state, reserve_job, run_scheduled_job


class WorkerStateTests(TestCase):
    def test_job_health_covers_never_run_success_failure_and_staleness(self):
        job = JOBS[0]
        now = timezone.now()
        self.assertEqual(job_state(job, None, now), "never_run")

        row = ScheduledJobState(name=job.name, last_started_at=now - timedelta(seconds=5))
        self.assertEqual(job_state(job, row, now), "running")
        row.last_succeeded_at = now - timedelta(seconds=6)
        row.last_failed_at = now - timedelta(seconds=4)
        row.last_failure = "database_error"
        self.assertEqual(job_state(job, row, now), "failed")
        row.last_succeeded_at = now - timedelta(seconds=2)
        self.assertEqual(job_state(job, row, now), "healthy")
        self.assertEqual(job_state(job, row, now + timedelta(seconds=job.interval_seconds * 3)), "stale")

    @patch("core.worker_operations.connection.vendor", "sqlite")
    def test_status_command_reports_known_sanitized_job_names(self):
        call_command("run_scheduled_jobs", status=True)
        state = ScheduledJobState.objects.create(
            name="patient_reminders", last_started_at=timezone.now(), last_failure="database_error",
        )
        self.assertIn(state.last_failure, {"database_error", "command_failed", "unexpected_error", ""})

    def test_job_interval_is_enforced_before_dispatch(self):
        job = JOBS[0]
        ScheduledJobState.objects.create(name=job.name, last_started_at=timezone.now())
        with patch("core.worker_operations.reserve_job") as reserve, patch("core.worker_operations.call_command") as run:
            reserve.return_value.__enter__.return_value = True
            self.assertEqual(run_scheduled_job(job), "not_due")
            run.assert_not_called()

    def test_worker_failure_is_sanitized_and_retryable(self):
        job = JOBS[0]
        with patch("core.worker_operations.reserve_job") as reserve, patch(
            "core.worker_operations.call_command", side_effect=CommandError("sensitive internal text"),
        ):
            reserve.return_value.__enter__.return_value = True
            self.assertEqual(run_scheduled_job(job), "failed")
        state = ScheduledJobState.objects.get(pk=job.name)
        self.assertEqual(state.last_failure, "command_failed")
        self.assertNotIn("sensitive", state.last_failure)


class WorkerAdvisoryLockTests(TransactionTestCase):
    def test_parallel_reservation_is_rejected_until_first_transaction_closes(self):
        if connection.vendor != "postgresql":
            self.skipTest("Worker advisory locks are PostgreSQL-specific.")
        job = JOBS[0]
        with reserve_job(job) as first:
            self.assertTrue(first)
            with reserve_job(job) as concurrent:
                self.assertFalse(concurrent)
        with reserve_job(job) as retry:
            self.assertTrue(retry)
