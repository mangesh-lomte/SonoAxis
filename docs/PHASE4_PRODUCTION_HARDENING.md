# Phase 4 production hardening

## Public demo data policy

The `asharma` login remains prefilled and never auto-logs in. Accounts marked `is_demo=1` are denied password changes, all DELETE requests, user administration, settings mutation, and backup access by backend policy. Existing baseline records have no demo creator ID and cannot be mutated by a demo account; newly created demo patients/reports are tagged to that account and remain usable through the full workflow.

Allowed demo mutations are temporary clinical demonstrations: synthetic patient/report creation, dictation, OCR, structuring, preview, and export. A public demo database must contain synthetic data only. The recommended operating model is a dedicated demo database restored on a schedule (for example nightly) while the service is stopped, never a reset on every application start. Per-session databases provide stronger isolation but add cleanup and storage complexity and are not needed for the initial portfolio preview.

No automatic reset is implemented in Phase 4. When `SONOVOICE_PUBLIC_DEMO_MODE=true`, demo uploads are also constrained by `SONOVOICE_DEMO_STORAGE_QUOTA_MB` (250 MB by default). Any future reset must require demo mode, identify rows with explicit synthetic ownership metadata, and refuse the normal clinic database. The existing broad `demo_seed` cleanup is a development utility and must not be scheduled against real data.

## Mutation classification

- Allowed: create synthetic patients and reports; edit demo-created workflow data; upload bounded audio/OCR; dictate, structure, recalculate, preview, and export; create personal temporary templates.
- Restricted: password rotation, patient/report deletion (including force deletion), user/role management, settings changes, backups, institutional/shared template destruction, and every Administrator clinical route.

## PostgreSQL operation

Workstations default to `SONOVOICE_DATABASE_BACKEND=sqlite`. Public production sets `postgresql` and a secret `SONOVOICE_DATABASE_URL`. Apply `alembic upgrade head` before service startup. The app checks schema readiness and does not auto-create PostgreSQL tables.

For onboarding, copy a SQLite database to a disposable private path and run the migration tool in dry-run mode first. It requires exact schema parity, inserts in foreign-key order in one transaction, preserves IDs/timestamps/revisions/settings/templates, verifies row-count deltas, and rolls back on any error. `user_sessions` and `login_attempts` are deliberately not migrated; all users must sign in again. Never point it at `data/sonovoice.db`.

## Backup and restore

- SQLite: continue the online `sqlite3.Connection.backup()` flow and test `PRAGMA integrity_check` in an isolated restore path.
- PostgreSQL: run private, access-controlled custom-format backups, for example `pg_dump --format=custom --no-owner --file "$BACKUP/sonoaxis.dump" "$SONOVOICE_DATABASE_URL"`. Validate by restoring into a disposable database with `createdb sonoaxis_restore_test`, `pg_restore --exit-on-error --clean --if-exists --no-owner --dbname sonoaxis_restore_test`, running row-count/integrity smoke tests, and dropping only that disposable database.
- Retention: daily backups for 14 days, weekly backups for 8 weeks, encrypted off-host copy, quarterly restore drill. Use `umask 077`; never place dumps below a web root.

## Multi-process authentication

Password hashing is Argon2id. Raw session tokens have 288 bits of URL-safe entropy and only HMAC-SHA256 digests are stored. Sessions expire after eight hours, logout revokes the server row, password changes revoke all sessions, cookie writes use CSRF validation, and production requires Secure/SameSite cookies. Failed-login state is stored in `login_attempts` using a hash of client IP plus username, so workers share the same five-attempt/five-minute policy without Redis.

## Linux validation checklist

Run only on a disposable Linux/WSL host: create a venv, install requirements, import `backend.app.main`, run Uvicorn on loopback, validate Tesseract/Chromium discovery, apply Alembic to a disposable PostgreSQL database, perform upgrade/downgrade/upgrade, run migration dry-run using a generated SQLite fixture, run `systemd-analyze verify deploy/sonoaxis.service`, `nginx -t -c <isolated config>`, and `bash -n deploy/*.sh`. No production host access is part of this phase.
