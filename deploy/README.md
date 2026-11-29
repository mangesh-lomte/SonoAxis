# SonoAxis Production Architecture & Linux Deployment Design (Phase 3)

This directory contains production-ready deployment templates strictly isolated to **SonoAxis**. Do not modify unrelated services, databases, containers, web roots, or firewall rules during provisioning.

---

## 1. Target Production Architecture

```text
Internet
   ↓ HTTPS (TLS 1.2/1.3)
Nginx Server Block (sonoaxis.example.com)
   ├── Security headers, 55M body cap, 180s AI/OCR/PDF timeouts
   ├── Blocks /.env, /.git, /data, /backups, /config, /models, /uploads, /references
   ↓ http://127.0.0.1:8001 (loopback proxy + X-Forwarded-* headers)
systemd Service (sonoaxis.service, unprivileged user sonoaxis, --workers 1)
   ├── Built React SPA (frontend/dist served by FastAPI)
   ├── Database (SQLite WAL in staging; PostgreSQL required before public production)
   ├── Faster-Whisper (offline CTranslate2 CPU/GPU engine, local_files_only=True)
   ├── Tesseract OCR (/usr/bin/tesseract + pytesseract)
   ├── Headless PDF Renderer (/usr/bin/chromium or google-chrome --print-to-pdf)
   └── Private Clinical Storage (/var/lib/sonoaxis/* — backend auth enforced)
```

---

## 2. Database Decision

- **Initial Staging Decision:** `SQLite staging, PostgreSQL required before public production`
  - **Staging (1 worker process):** SQLite in WAL mode (`PRAGMA busy_timeout=5000`, `expected_revision_number` optimistic concurrency, `sqlite3.Connection.backup()`) is suitable for isolated Linux staging verification under single-worker Uvicorn (`--workers 1`).
  - **Public Production Mandatory Requirement:** PostgreSQL is mandatory before opening public multi-user production because public hosting introduces concurrent clinicians, competing report revision mutations, OCR/transcription updates alongside report edits, background/scheduled tasks, and potential multi-worker scaling where SQLite's single-writer database lock degrades latency and availability.
  - **Migration Timing:** Keep SQLite schema/repository compatibility during Phase 3 validation; implement Alembic + PostgreSQL repository migration + `pg_dump` backup validation prior to public launch (Phase 4/DB migration phase).

---

## 3. Linux Server Resource Allocation

| Resource | SonoAxis Target | Notes |
| :--- | :--- | :--- |
| **Application Identifier** | `sonoaxis` | Dedicated namespace |
| **Unix Service Account** | `sonoaxis:sonoaxis` | Unprivileged system account (`nologin` shell) |
| **Code & Releases** | `/var/www/sonoaxis/releases/<id>` + `/var/www/sonoaxis/current` | Read-only to service process after build |
| **Private Runtime Data** | `/var/lib/sonoaxis` (`data/`, `config/`, `audio/`, `ocr_uploads/`, `exports/`, `backups/`, `models/`, `references/`, `uploads/`) | Never exposed via Nginx alias/root |
| **Configuration** | `/etc/sonoaxis/sonoaxis.env` | Owned by `root:sonoaxis`, mode `0640` |
| **Logs** | `/var/log/sonoaxis/` | Service logs + `nginx.access.log` / `nginx.error.log` |
| **Systemd Unit** | `sonoaxis.service` | `/etc/systemd/system/sonoaxis.service` |
| **Loopback Bind** | `127.0.0.1:8001` | Never exposed directly on `0.0.0.0` |
| **Domain Placeholder** | `sonoaxis.example.com` | Replace during DNS & TLS certificate setup |

---

## 4. Storage Security Permissions

Nginx must never serve any runtime storage directory directly; every audio, OCR image, DOCX/PDF export, and template file passes through FastAPI session & role checks.

| Asset Directory / File | Owner:Group | Recommended Mode | Backup Expectation |
| :--- | :--- | :--- | :--- |
| `/var/www/sonoaxis/current` | `root:sonoaxis` (or `deploy:sonoaxis`) | `0755` dirs / `0644` files | Reproducible from Git/CI |
| `/etc/sonoaxis/sonoaxis.env` | `root:sonoaxis` | `0640` | Encrypted config backup (contains runtime toggles) |
| `/var/lib/sonoaxis/config/auth_secret.key` | `sonoaxis:sonoaxis` | `0600` (dir `0700`) | Encrypted backup; rotation invalidates sessions |
| `/var/lib/sonoaxis/config/ocr_aliases.json` | `sonoaxis:sonoaxis` | `0640` | Included in runtime asset archive |
| `/var/lib/sonoaxis/data/sonovoice.db*` | `sonoaxis:sonoaxis` | `0640` (dir `0750`) | Daily/hourly online SQLite backup + off-host copy |
| `/var/lib/sonoaxis/audio/` | `sonoaxis:sonoaxis` | `0750` / `0640` | Archived per clinical retention policy (`30` days default) |
| `/var/lib/sonoaxis/ocr_uploads/` | `sonoaxis:sonoaxis` | `0750` / `0640` | Archived with case assets per retention rule |
| `/var/lib/sonoaxis/exports/` | `sonoaxis:sonoaxis` | `0750` / `0640` | Regenerable from report data (short retention or audit archive) |
| `/var/lib/sonoaxis/backups/` | `sonoaxis:sonoaxis` | `0700` / `0600` | Synced off-server (encrypted) |
| `/var/lib/sonoaxis/references/` & `uploads/templates/` | `sonoaxis:sonoaxis` | `0750` / `0640` | Confidential stationery DOCX; critical backup |
| `/var/lib/sonoaxis/models/whisper/` | `root:sonoaxis` | `0755` / `0644` | Re-provisionable offline CTranslate2 artifacts |

---

## 5. Logging & Log Rotation Policy (PHI-Safe)

- **Log Scope:** Startup/shutdown events, health probe status, unhandled exceptions, Whisper load/fallback telemetry, OCR runtime errors, headless browser exit/timeout warnings.
- **PHI Redaction Standard:** Application logs must never emit patient names, dictated transcripts, structured impression text, raw OCR text/measurements, raw audio data, passwords, session tokens, CSRF tokens, or `auth_secret.key`. Wait before merging any custom debug handlers that `uvicorn` request logging stays restricted to method, route path, and HTTP status (never log `POST` JSON bodies or `Cookie`/`Authorization` headers).
- **Log Rotation (`/etc/logrotate.d/sonoaxis` template):**

```text
/var/log/sonoaxis/*.log {
    daily
    rotate 14
    compress
    delaycompress
    missingok
    notifempty
    copytruncate
    create 0640 sonoaxis sonoaxis
}
```

---

## 6. Monitoring & Backup Operations

- `deploy/healthcheck.sh`: Queries `http://127.0.0.1:8001/api/health`, validates `status=healthy` & `database_reachable=true`, prints non-sensitive readiness flags (`whisper`, `tesseract`, `pdf`), enforces disk utilization `< 85%` on `/var/lib/sonoaxis`, and verifies verified SQLite backup freshness (`<= 26h`).
- `deploy/backup-sonoaxis.sh`: Uses `sqlite3.Connection.backup()` + `PRAGMA integrity_check`, archives private config/templates/audio/OCR uploads, prunes old local backups (`14` days default), and documents encrypted off-server transfer (e.g., `restic`/`rclone`).

---

## 7. HTTPS / Cookie / CSRF Reverse-Proxy Behavior

- Uvicorn binds loopback `127.0.0.1:8001` with `--proxy-headers --forwarded-allow-ips=127.0.0.1` so `X-Forwarded-For` (login rate limiting per real visitor IP) and `X-Forwarded-Proto` are accepted **only** from local Nginx.
- Production `.env` sets `SONOVOICE_SECURE_COOKIES=true`, `SONOVOICE_COOKIE_SAMESITE=lax`, and explicit `SONOVOICE_ALLOWED_ORIGINS=https://sonoaxis.example.com` (wildcard `*` rejected by `Settings`).
- Login sets `HttpOnly; Secure; SameSite=Lax` on `sonoaxis_session` and matching cookie attributes on `sonoaxis_csrf`, logout, and password rotation; cookie-authenticated writes enforce `X-CSRF-Token` constant-time HMAC comparison.

---

## 8. Public Demo Account (`asharma`) Security Assessment

The login screen prefills `asharma` (`role=Radiologist`, `is_demo=True`) for evaluator frictionless demo login. Audit of current route permissions in `backend/app/api/endpoints.py`:
- **Already Blocked (`HTTP 403`):** User management (`/api/auth/users`), system settings (`PUT /api/settings`), backups (`/api/backups*`), built-in institutional template edits (`is_built_in=1`), shared template edits, and other clinicians' custom templates.
- **Residual Risks on a Public Internet Site:**
  1. `POST /api/auth/change-password` allows any public visitor logged in as `asharma` to change the demo password and lock out all subsequent evaluators.
  2. `DELETE /api/patients/{patient_id}` and `DELETE /api/reports/{report_id}` permit `Radiologist` role (and therefore `asharma`) to permanently wipe demo records (`force=true` cascades patient reports).
  3. Uncapped demo uploads/report mutations allow anonymous visitors to fill disk or leave stale `REVIEWED` reports unless periodically reset.
  4. **Mandatory Pre-Launch Controls:** Never place real PHI in the public demo database; never reuse `asharma`'s password on OS/DB/SSH/other accounts; before public internet launch, either disable password-change/destructive deletes for `is_demo=True` accounts or place the demo behind scheduled synthetic DB resets / separate staging domain.

---

## 9. RadAxis Co-Hosting Collision Audit

| Dimension | Existing RadAxis Production | SonoAxis Allocation | Collision Risk |
| :--- | :--- | :--- | :--- |
| App Directory | `/var/www/radaxis-ris` | `/var/www/sonoaxis` | None — disjoint paths |
| Process Manager | PM2 (`radaxis-api`) | `systemd` (`sonoaxis.service`) | None — separate supervisors |
| Backend Port | `5000` | `127.0.0.1:8001` | None — distinct loopback port |
| PostgreSQL / DB | `127.0.0.1:5434` (`radaxis-db`) | SQLite in `/var/lib/sonoaxis/data` (future isolated `sonoaxis_prod` DB on separate instance/DB role) | None — zero shared DB/schema |
| Auxiliary Web UIs | OHIF (`3002`), Orthanc (`radaxis-orthanc`) | Built-in React SPA served from FastAPI (`8001`) | None — ports `5000`, `5434`, `3002` avoided |
| Docker Stack | `radaxis-*` containers & volumes | Native Python/systemd (no Docker in Phase 3) | None |
| Nginx & Domain | Separate RadAxis site & server block | Standalone `/etc/nginx/sites-available/sonoaxis.conf` (`sonoaxis.example.com`) | None |
| Logs & Backups | RadAxis log/backup paths | `/var/log/sonoaxis/` & `/var/lib/sonoaxis/backups/` | None |

---

## 10. Deploy & Rollback Flow

- **Deploy (`deploy/deploy.sh <staged-src>`):** Preflight → SQLite online pre-deploy backup → stage release under `/var/www/sonoaxis/releases/<id>` → build isolated `.venv` & `frontend/dist` → verify Python FastAPI import → atomic symlink flip `/var/www/sonoaxis/current` → `systemctl restart sonoaxis.service` → poll `http://127.0.0.1:8001/api/health` (auto-invokes `rollback.sh` on failure).
- **Rollback (`deploy/rollback.sh`):** Validates target inside `/var/www/sonoaxis/releases/` → flips `/var/www/sonoaxis/current` back to `.previous_release` → `systemctl restart sonoaxis.service` → confirms `http://127.0.0.1:8001/api/health` returns `healthy`.
