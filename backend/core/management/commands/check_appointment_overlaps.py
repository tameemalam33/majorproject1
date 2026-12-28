import json

from django.core.management.base import BaseCommand, CommandError
from django.db import DEFAULT_DB_ALIAS, connections, transaction

from core.scheduling_integrity import scheduling_preflight


class Command(BaseCommand):
    help = "Report active scheduling conflicts without changing rows or printing record identifiers."

    def add_arguments(self, parser):
        parser.add_argument("--require-clean", action="store_true", help="Fail when the preflight finds conflicts or invalid intervals.")
        parser.add_argument("--database", default=DEFAULT_DB_ALIAS, choices=list(connections))

    def handle(self, *args, **options):
        database = options["database"]
        connection = connections[database]
        set_snapshot = connection.vendor == "postgresql" and not connection.in_atomic_block
        with transaction.atomic(using=database):
            if set_snapshot:
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            result = scheduling_preflight(database)
        self.stdout.write(json.dumps(result, sort_keys=True))
        if options["require_clean"] and (
            result["unusable_intervals"] or result["staff_conflicts"] or result["patient_conflicts"]
        ):
            raise CommandError("Scheduling conflicts require authorized review before database overlap protection is enabled.")
