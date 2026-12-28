import json
from time import sleep

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import DatabaseError, close_old_connections, connection

from core.worker_operations import JOBS, run_scheduled_job, worker_health_data


class Command(BaseCommand):
    help = "Process due Mediqo jobs and report schedule health. Requires PostgreSQL for execution."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--watch", action="store_true", help="Run due jobs continuously.")
        mode.add_argument("--status", action="store_true", help="Read worker health without running jobs.")
        parser.add_argument("--include-storage", action="store_true", help="Enable private Storage reconciliation in this environment.")

    def handle(self, *args, **options):
        if options["status"]:
            self.stdout.write(json.dumps(worker_health_data(), cls=DjangoJSONEncoder))
            return
        if connection.vendor != "postgresql":
            raise CommandError("Scheduled jobs require PostgreSQL locking.")
        enabled = {"patient_reminders", "home_care"}
        if options["include_storage"]:
            enabled.add("vault_reconciliation")
            if getattr(settings, "VAULT_CLAMD_SOCKET", None):
                enabled.add("vault_scanning")
        jobs = [job for job in JOBS if job.name in enabled]
        while True:
            close_old_connections()
            failed = False
            for job in jobs:
                try:
                    outcome = run_scheduled_job(job)
                except DatabaseError:
                    outcome = "database_error"
                if outcome in ("failed", "database_error"):
                    failed = True
                    self.stderr.write(f"{job.name}: {outcome}")
                elif outcome == "succeeded":
                    self.stdout.write(f"{job.name}: {outcome}")
            if not options["watch"]:
                if failed:
                    raise CommandError("A scheduled job failed. Inspect sanitized worker status before replay.")
                return
            sleep(15)
