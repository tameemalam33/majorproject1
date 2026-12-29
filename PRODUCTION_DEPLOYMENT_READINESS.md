# Mediqo production deployment preparation

This is a deployment plan only. No live database, Supabase setting, SMTP service, worker, or hosting resource was contacted or changed during this pass.

## Environment target gate

The recovered worktree currently contains `backend/.env.example` and `frontend/.env.example`, but not either local `.env` file. The example values are placeholders. Do not copy credentials from another checkout or connect until the project has restored both intended environment files locally and an owner has independently confirmed the staging/production project refs and database host.

Run the non-networking file checker after restoring the intended files:

```powershell
python backend/scripts/check_deployment_configuration.py --expected-db-host '<verified-host>' --expected-project-ref '<verified-ref>'
```

It prints no credentials and opens no connections. It must report `connection_may_proceed: true`; otherwise stop and fix target mismatch, HTTPS/SSL, production security, or missing-service configuration before any check that connects. The expected values are comparison inputs, not credentials.

## Supabase Auth and Storage gates

- Confirm backend and frontend Supabase project refs match the owner-confirmed target. Check Auth URL allow-list entries for the exact production origin and the callback origins the product still supports. Do not turn off email confirmation.
- Read current Auth confirmation, SMTP, template, redirect, hook, and rate-limit settings in the provider dashboard. Do not modify them without separate approval. Use one owned inbox for a synthetic end-to-end test; inspect only sanitized status/error codes in app logs.
- Check `profile-photos` metadata: public read is expected for doctor profile images, direct client insert/update/delete must be denied, bucket MIME allow-list must include only `image/webp` for the server-reencoded output, and maximum object size must be at most 5 MiB. The Django service credential is server-only.
- The doctor photo API requires an active verified doctor, decodes supported image bytes, caps upload size/dimensions, strips metadata through WebP re-encoding, writes a random UID-prefixed object, rejects arbitrary profile URL changes, and removes only a path under the caller's UID. Browser MIME checks are UX only. Production ingress must cap multipart request bodies slightly above 5 MiB to account for framing.
- Review Storage access policies as read-only metadata. Do not upload test bytes until the correct project is confirmed. Confirm service-key rotation and secret storage separately; no key is included in the browser bundle.

## Geoapify, ClamAV, email and workers

- Geoapify is optional. Add a public browser key only after restricting its origin and rate/quota. Verify Indian locality results using only synthetic locality searches and do not send patient information. The key is absent in this checkout.
- `VAULT_CLAMD_SOCKET` is unset in the local environment. The code has a fail-closed private Vault scanner, but this does not prove ClamAV is installed, current, reachable, or scheduled in production. Verify the Unix socket and worker health on the intended host without scanning patient files.
- Django SMTP variables are absent here. Check provider availability and policy from the approved account, then send a single synthetic delivery to an owned inbox. Never use a patient address for deployment checks.
- The job runner supports `python manage.py run_scheduled_jobs --status` for a read-only status snapshot after the database target gate. Production must run one supervised, continuously monitored worker instance per PostgreSQL database. Do not run the processing mode until the intended environment and all enabled jobs are reviewed.

## Migration, backup, rollback and rollout plan

1. Confirm the exact target and current migration state with the non-networking checker and an owner-approved read-only database connection. Capture `showmigrations core` and `migrate --plan`. This checkout contains additive migrations `0021_patientfavorite` and `0022_public_discovery_indexes`; do not assume the target is at 0020.
2. Take a provider-native backup or encrypted custom-format PostgreSQL dump to an access-controlled location outside the repository. Record its timestamp, target project ref, size, checksum, retention, and encryption key owner. Never store a production dump under `reports/` or commit it.
3. Restore that backup to a separate disposable PostgreSQL 17 database and rehearse the populated upgrade and full backend suite. The local verifier already passed 0016→0022 on disposable data; repeat from the exact production migration state and representative row volumes before rollout.
4. Review expected lock time for the four indexes in 0022 on production-sized tables. If ordinary index creation could block traffic, schedule a maintenance window or prepare a separately reviewed PostgreSQL concurrent-index migration; do not hand-edit the live schema.
5. Deploy the application and approved migrations as a coordinated change. Capture migration output and health status. Run read-only health and provider checks first; then execute only explicitly approved synthetic workflows.
6. Roll back application code independently if needed while preserving additive schema/data. Do not reverse 0021 automatically because that would drop patient-favorite data. If restoration is required, restore the backup to a separate verified target, validate it, and obtain a distinct approval before any traffic cutover or replacement.

## Synthetic cleanup inventory

`python backend/manage.py inventory_synthetic_accounts --email-domain mediqo.invalid --expected-database-host '<verified-host>'` performs a read-only Django query after exact host comparison and prints IDs, roles, linked profile IDs, Supabase UIDs, and organizations created by those synthetic local accounts. It has no delete mode and reports `delete_operations: 0`. The default domain is intentionally reserved for synthetic identities. This worktree has no `.env`, so the inventory was not run. Supabase Auth identities must be inventoried separately in the confirmed project using read-only provider tooling; do not infer that a local Django profile means a provider identity is safe to remove.

## Current deployment decision

Blocked pending owner restoration of the correct local environment files and confirmation of project refs/database host. Hosted Auth/Storage policies, Geoapify, SMTP delivery, ClamAV, workers, and cold/warm API latency have not been verified here. No live migrations, data cleanup, provider changes, or deployment were performed.
