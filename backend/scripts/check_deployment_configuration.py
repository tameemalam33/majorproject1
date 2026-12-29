"""Read local deployment configuration without connecting or printing secrets."""
import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[2]


def read_env(path):
    values = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        item = line.strip()
        if not item or item.startswith("#") or "=" not in item:
            continue
        key, value = item.split("=", 1)
        values[key.strip()] = value.strip().strip("\"'")
    return values


def project_ref(value):
    host = (urlsplit(value).hostname or "").lower()
    match = re.fullmatch(r"([a-z0-9-]+)\.supabase\.co", host)
    return match.group(1) if match else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-db-host", help="Expected database host, supplied after independent project verification")
    parser.add_argument("--expected-project-ref", help="Expected Supabase project ref, supplied after independent project verification")
    args = parser.parse_args()
    backend_path = ROOT / "backend" / ".env"
    frontend_path = ROOT / "frontend" / ".env"
    backend = read_env(backend_path)
    frontend = read_env(frontend_path)
    db_url = urlsplit(backend.get("DATABASE_URL", ""))
    db_host = backend.get("DB_HOST") or db_url.hostname
    db_name = backend.get("DB_NAME") or db_url.path.removeprefix("/") or None
    backend_ref = project_ref(backend.get("SUPABASE_URL", ""))
    frontend_ref = project_ref(frontend.get("VITE_SUPABASE_URL", ""))
    host_match = bool(args.expected_db_host and db_host and db_host.lower() == args.expected_db_host.lower())
    project_match = bool(args.expected_project_ref and backend_ref == args.expected_project_ref)
    checks = {
        "backend_env_present": backend_path.is_file(),
        "frontend_env_present": frontend_path.is_file(),
        "database_host_matches_explicit_expectation": host_match,
        "supabase_project_matches_explicit_expectation": project_match,
        "frontend_backend_supabase_match": bool(backend_ref and backend_ref == frontend_ref),
        "database_ssl_required": (backend.get("DATABASE_URL", "").lower().find("sslmode=require") >= 0
            or backend.get("PGSSLMODE", "").lower() in {"require", "verify-ca", "verify-full"}),
        "django_debug_disabled": backend.get("DJANGO_DEBUG", "").lower() in {"false", "0", "no"},
        "django_secret_present": len(backend.get("DJANGO_SECRET_KEY", "")) >= 50
            and "your-django-secret-key" not in backend.get("DJANGO_SECRET_KEY", "").lower(),
        "supabase_publishable_key_present": bool(backend.get("SUPABASE_PUBLISHABLE_KEY")),
        "supabase_server_secret_present": bool(backend.get("SUPABASE_SECRET_KEY")),
        "smtp_configured": all(backend.get(name) for name in ("EMAIL_HOST", "EMAIL_HOST_USER", "EMAIL_HOST_PASSWORD")),
        "clamav_socket_configured_and_present": bool(backend.get("VAULT_CLAMD_SOCKET")
            and Path(backend["VAULT_CLAMD_SOCKET"]).exists()),
        "geoapify_key_present": bool(frontend.get("VITE_GEOAPIFY_API_KEY")),
    }
    result = {
        "mode": "local-file-inspection-only; no network or database connection attempted",
        "database_name": db_name,
        "database_target_verified": host_match,
        "supabase_target_verified": project_match and checks["frontend_backend_supabase_match"],
        "connection_may_proceed": bool(host_match and project_match and checks["frontend_backend_supabase_match"]),
        "checks": checks,
    }
    print(json.dumps(result, indent=2))
    return 0 if result["connection_may_proceed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
