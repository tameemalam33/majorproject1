from django.core.management.base import BaseCommand, CommandError

from core.vault_scan import SCAN_LIMIT, ScanError, process_vault_scans, scanner_socket_path


class Command(BaseCommand):
    help = "Scan a bounded batch of private Health Vault documents through local ClamAV."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=SCAN_LIMIT)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 100:
            raise CommandError("The scan limit must be between 1 and 100.")
        try:
            path = scanner_socket_path()
        except ScanError as error:
            raise CommandError(error.code) from None
        totals = process_vault_scans(path, limit)
        self.stdout.write("Vault scans " + " ".join(f"{outcome}={count}" for outcome, count in totals.items()))
        if totals["deferred"]:
            raise CommandError("One or more Vault scans were deferred for retry.")
