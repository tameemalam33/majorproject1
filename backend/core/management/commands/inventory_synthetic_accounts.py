"""Read-only inventory of locally linked synthetic accounts; never deletes data."""
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connection

from core.models import DoctorProfile, NurseProfile, Organization, User


class Command(BaseCommand):
    help = "Dry-run inventory for identities on an explicit synthetic email domain. This command never deletes data."

    def add_arguments(self, parser):
        parser.add_argument("--email-domain", default="mediqo.invalid")
        parser.add_argument("--expected-database-host", required=True)

    def handle(self, *args, **options):
        configured_host = connection.settings_dict.get("HOST") or ""
        expected_host = options["expected_database_host"]
        if connection.vendor != "postgresql":
            raise CommandError("Refusing inventory: configured database is not PostgreSQL.")
        if not configured_host or configured_host.casefold() != expected_host.casefold():
            raise CommandError("Refusing inventory: configured database host does not match the explicit expected host.")

        domain = options["email_domain"].strip().lstrip("@").casefold()
        if not domain or "." not in domain or "@" in domain or "/" in domain:
            raise CommandError("Use an exact email domain, for example mediqo.invalid.")
        users = User.objects.filter(email__iendswith=f"@{domain}").order_by("pk")
        user_ids = list(users.values_list("pk", flat=True))
        doctors = DoctorProfile.objects.filter(user_id__in=user_ids).order_by("user_id")
        nurses = NurseProfile.objects.filter(user_id__in=user_ids).order_by("user_id")
        organizations = Organization.objects.filter(created_by_id__in=user_ids).order_by("pk")
        result = {
            "dry_run": True,
            "database_vendor": connection.vendor,
            "database_target_verified": True,
            "email_domain": domain,
            "delete_operations": 0,
            "users": [{"id": row.pk, "role": row.role, "supabase_uid": str(row.supabase_uid) if row.supabase_uid else None}
                      for row in users.only("id", "role", "supabase_uid")],
            "doctors": [{"id": row.pk, "user_id": row.user_id} for row in doctors.only("id", "user_id")],
            "nurses": [{"id": row.pk, "user_id": row.user_id} for row in nurses.only("id", "user_id")],
            "organizations_created_by_synthetic_users": [
                {"id": row.pk, "created_by_id": row.created_by_id} for row in organizations.only("id", "created_by_id")
            ],
        }
        result["counts"] = {
            "users": len(result["users"]), "doctors": len(result["doctors"]), "nurses": len(result["nurses"]),
            "organizations": len(result["organizations_created_by_synthetic_users"]),
        }
        self.stdout.write(json.dumps(result, indent=2))
