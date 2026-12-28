from django.core.management.base import BaseCommand, CommandError
from django.db import DatabaseError
from django.utils import timezone

from core.home_recurring_services import complete_elapsed_plans, generate_due_occurrences, send_visit_reminders


class Command(BaseCommand):
    help = "Process Home Care holds, recurring requests and reminders in bounded transactions."

    def add_arguments(self, parser):
        parser.add_argument("--batch-size", type=int, default=75)
        parser.add_argument("--max-batches", type=int, default=10)

    def handle(self, *args, **options):
        from core.homecare_services import expire_homecare_reservations

        limit = options["batch_size"]
        batches = options["max_batches"]
        if not 1 <= limit <= 250 or not 1 <= batches <= 50:
            raise CommandError("Choose a batch size from 1 to 250 and a batch count from 1 to 50.")
        total_expired = total_generated = total_reminded = total_closed = 0
        try:
            for _ in range(batches):
                now = timezone.now()
                expired = expire_homecare_reservations(limit=limit)
                processed, generated = generate_due_occurrences(limit=limit, now=now)
                reminded = send_visit_reminders(limit=limit, now=now)
                closed = complete_elapsed_plans(limit=limit, now=now)
                total_expired += expired
                total_generated += generated
                total_reminded += reminded
                total_closed += closed
                if max(expired, processed, reminded, closed) < limit:
                    break
        except DatabaseError:
            raise CommandError("Home Care processing paused after a database error. Retry at the next scheduled run.") from None
        self.stdout.write(
            f"Expired holds: {total_expired}. Created requests: {total_generated}. "
            f"Reminded visits: {total_reminded}. Closed plans: {total_closed}."
        )
