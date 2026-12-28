# Mediqo Sprint 4 progress

Phase 6E implements organization-managed Home Care in the existing Mediqo workspaces. The brief is in the Sprint 4 attachment at `C:/Users/tamee/.codex/attachments/cd10a32b-47f7-4336-92bc-e0f13b8d338e/Pasted text.txt`. Preserve the existing working tree and use disposable PostgreSQL for verification.

## Implemented

- Public discovery, address and coverage matching, the patient request wizard, organization service configuration, and verified eligibility are in `backend/core/home_catalogue_*` and `frontend/src/features/homecare`.
- Clinical review, slot and travel checks, expiring proposals, patient price consent, replacements, identity confirmation, visit history and role-scoped dispatch are in `backend/core/homecare_*`. The shared appointment and roster services check Home Care reservations before committing. New Home Care requests enter through the organization workflow.
- The identity-confirmed visit creates one managed clinical projection. Doctor documentation reuses the shared encounter and consultation draft. Nursing uses the shared task and vitals workspace, with a dedicated authorized medication outcome and escalation. Patient history, charges, feedback and private complaints use the existing record and feedback infrastructure.
- Recurring plans and occurrences use the workflow's consent and review steps. The idempotent worker manages upcoming requests, reminders and provisional reservation expiry. The organization and Super Admin analytics summarize actual data.
- `0016_sprint4_home_care` adds nine models and the managed appointment marker, for 50 core models and 16 core migrations. The populated 0015 upgrade preserved the existing home appointment and its feedback, and the migration check found no drift.

## Verification

The final disposable PostgreSQL run passed 266 tests, including 21 Home Care tests and four existing PostgreSQL invariants. Chromium passed catalogue configuration, patient request, assignment, nursing documentation, feedback and recurrence at 390, 768 and 1440 px. The frontend passed 18 tests, TypeScript, production build and lint with 23 existing warnings. `git diff --check` and the credential scan passed. Captures are in `reports/phase-6e/screenshots`.

Final review tightened existing generic encounter authorization for managed clinical projections. The assessing doctor retains the dedicated Home Care clinical view on a nurse-performed visit while generic encounter access checks the actual performer and current service eligibility. Focused tests and the final regression passed after this change.

## Verification handoff

The [Sprint 4 checkpoint](reports/phase-6e/sprint-4-checkpoint.md) contains the final results. The disposable test databases were removed and the verified PostgreSQL instance was stopped.

To rerun verification, use disposable PostgreSQL. For the Sprint 4 cluster at `$env:TEMP/mediqo-sprint4-pg17-b63b3f0afb8345c082f35577d900a777/data`, verify `SHOW data_directory` after restarting it on port 56851. Set `PYTHONPATH` to the data directory and `DJANGO_SETTINGS_MODULE` to `sprint_settings`. From `backend`, run the virtual environment's Python with `manage.py test core --pattern '*test*.py' --noinput`. The Chromium scripts under `frontend/tests` accept `--browser`, `--cluster`, `--dist`, `--output` and `--width`. The controlled Vite build in `$env:TEMP/mediqo-sprint4-browser-dist` uses `https://auth.mediqo.test`.

Deployment checkpoints remain open for the historical Vault HTTP 503, hosted worker execution, invitation email, live migration authorization, legacy overlap preflight, hosted performance and full accessibility conformance. Sprint 5 remains outside the current scope.
