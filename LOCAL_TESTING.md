# Local Mediqo testing

## Start and stop

From the repository root in PowerShell:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\START_MEDIQO.ps1
```

The script checks the existing Python virtual environment and frontend dependencies, validates required environment variable names without printing values, runs Django checks and a read-only migration status check, then starts both servers only when ports 8000 and 5173 are free.

- Frontend: <http://127.0.0.1:5173>
- Backend readiness: <http://127.0.0.1:8000/api/health/ready/>
- Stop only the processes owned by the startup script: `.START_MEDIQO.ps1 -Action Stop`
- Inspect status: `.START_MEDIQO.ps1 -Action Status`

Logs are written under `%TEMP%\mediqo-local-dev`. Treat backend logs as private and redact them before sharing.

The current configured database reports core migrations 0001–0013 applied and 0014–0020 pending. Startup reports this state and never applies migrations. New Sprint 2–5 pages may fail until an authorized migration rollout is completed.

## Environment

Keep values in `backend/.env` and `frontend/.env`; never paste them into reports or chat. Django requires its database configuration, `SUPABASE_URL`, and `SUPABASE_PUBLISHABLE_KEY`. Vite requires `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, and `VITE_API_BASE_URL=http://127.0.0.1:8000`.

The Auth page uses the current browser origin for email confirmation and password recovery redirects. The configured Supabase project must allow `http://127.0.0.1:5173` in its Auth redirect URL settings. The project currently requires email confirmation, so a successful signup does not sign the user in until that inbox link is opened.

## Login troubleshooting

1. Open `http://127.0.0.1:5173/sign-in` and choose “Create a patient account”.
2. After signup, check the address used for the confirmation message. Confirm the account before attempting password login.
3. If the confirmation link reports an invalid redirect, add the exact local origin to Supabase Auth redirect URLs. Do not disable email confirmation to work around it.
4. For a login that succeeds at Supabase but does not open a workspace, inspect the browser Network request to `POST http://127.0.0.1:8000/api/profile/sync/`. Its response determines whether token validation, local profile synchronization, or database schema blocked the next step.
5. Check `%TEMP%\mediqo-local-dev\backend.stderr.log` and `backend.stdout.log`. Redact tokens, email addresses, query values, and provider responses before sharing.
6. Password recovery sends a link to the account email. Open the link from the same local origin.

Do not create staff or Super Admin accounts through public signup. Staff roles require an authorized invitation or existing authorized account. Professional verification, organization approval, and platform permissions remain enforced.

## Local verification

Run the frontend unit suite:

```powershell
cd frontend
npm test
npm run build
npm run lint
npm run test:browser
```

The browser check uses the installed Google Chrome, captures public/login screenshots at 390, 768, and 1440 pixels, checks signup client-side validation without sending a request, records page/API server errors, and runs axe-core. It does not create accounts.

Run the backend suite only through the fresh disposable PostgreSQL verifier. It never applies migrations to the configured development database:

```powershell
.\backend\scripts\verify_sprint5_postgres.ps1 -BackendTestLabels core
```

The verifier may need the narrowly scoped execution approval required for Windows PostgreSQL startup. Never run `manage.py test` directly against the normal configured database.

## Current auth and database findings

The configured Supabase Auth settings endpoint is reachable, signups are enabled, and email auto-confirm is disabled. A user-controlled inbox is required to complete the synthetic registration/login check. The connected development database has core migrations 0001–0013 applied; 0014–0020 are not applied. No migration has been applied by this closeout work.
