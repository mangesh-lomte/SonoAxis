# Installation & Cross-Platform Provisioning Guide

## 1. Prerequisites (Windows & Linux)

Runtime dependencies verified directly against `requirements.txt` and runtime service discovery:

| Component | Windows Requirement | Linux Server Requirement | Purpose |
| :--- | :--- | :--- | :--- |
| **Operating System** | Windows 10 / 11 (64-bit) | Ubuntu / Debian / RHEL 64-bit | Supports both local desktop workstation and headless Linux hosting |
| **Python** | Python 3.12+ (`.venv`) | Python 3.12+ (`python3-venv` + `pip`) | Runs FastAPI (`fastapi>=0.115.0`), Uvicorn (`uvicorn[standard]>=0.32.0`), SQLite |
| **Node.js & npm** | Node.js 20 LTS+ / npm 10+ | Node.js 20 LTS+ / npm 10+ (build host) | Builds `frontend/dist/` (`npm run build`); not required on runtime host if prebuilt |
| **Audio Decoding & Whisper** | Bundled via `faster-whisper>=1.0.3` & `av==13.1.0` wheels | `libsndfile1` (for `soundfile>=0.12.1`) and FFmpeg libraries if building `av` | Local offline transcription (`CTranslate2`) and audio inspection |
| **Tesseract OCR** | Tesseract 5.x binary (`PATH`, default `Program Files`, or `SONOVOICE_TESSERACT_CMD`) | `tesseract-ocr` package (`tesseract` on `PATH` or `SONOVOICE_TESSERACT_CMD`) | Local worksheet image OCR via `pytesseract>=0.3.13` |
| **Headless PDF Browser** | Microsoft Edge or Chrome (`PATH`, standard Windows paths, or `SONOVOICE_PDF_BROWSER_PATH`) | `chromium`, `chromium-browser`, `google-chrome`, or `microsoft-edge` (`PATH`, `/usr/bin/`, or `SONOVOICE_PDF_BROWSER_PATH`) | US Letter headless HTML-to-PDF rendering via `--headless --print-to-pdf` |
| **Native Build Toolchain** | Prebuilt wheels normally suffice | `build-essential` / Python dev headers only if source builds are needed | Fallback compilation for native extensions (`argon2-cffi`, `numpy`) |

---

## 2. Setup Steps

### Windows (PowerShell)

```powershell
git clone https://github.com/mangesh-lomte/SonoAxis.git
cd SonoAxis

# 1. Python environment setup
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

# 2. Frontend production bundle
cd frontend
npm install
npm run build
cd ..

# 3. Optional environment configuration
Copy-Item .env.example .env
```

### Linux (Bash)

```bash
# Example Ubuntu/Debian runtime packages
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip libsndfile1 tesseract-ocr chromium

git clone https://github.com/mangesh-lomte/SonoAxis.git
cd SonoAxis

# 1. Python environment setup
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt

# 2. Frontend production bundle (or deploy prebuilt dist and set SONOVOICE_FRONTEND_DIST_DIR)
cd frontend
npm install
npm run build
cd ..

# 3. Optional environment configuration
cp .env.example .env
```

---

## 3. External Local Assets Provisioning

### A. Tesseract OCR Binary
`backend/app/ocr/engine.py` resolves Tesseract in this order:
1. `SONOVOICE_TESSERACT_CMD` (if set; fails readiness cleanly when invalid without silent fallback)
2. `tesseract` on system `PATH`
3. Standard Windows install directories (evaluated on Windows `os.name == "nt"` only)

Verify:
```bash
tesseract --version
```

### B. Headless PDF Browser Binary
`backend/app/export/pdf_service.py` resolves a headless Chromium-family renderer in this order:
1. `SONOVOICE_PDF_BROWSER_PATH` (if set; fails readiness cleanly when invalid without silent fallback)
2. On Windows (`os.name == "nt"`): Edge (`msedge.exe`), Chrome (`chrome.exe`), or Chromium (`PATH` and standard install paths)
3. On Linux/POSIX: `microsoft-edge`, `microsoft-edge-stable`, `google-chrome`, `google-chrome-stable`, `chromium`, or `chromium-browser` via `PATH` or `/usr/bin/`

### C. Faster-Whisper Offline Models
Local transcription models are excluded from Git (`models/` in `.gitignore`). Place CTranslate2 Whisper models (`base.en`, `small.en`) under `models/whisper/<model_name>/` (or override `SONOVOICE_MODELS_DIR` / `SONOVOICE_DEFAULT_MODEL` with a model name, relative path, or absolute path) containing `model.bin` and `config.json`:

```text
models/
└── whisper/
    ├── base.en/
    │   ├── config.json
    │   ├── model.bin
    │   └── tokenizer.json
    └── small.en/
        ├── config.json
        ├── model.bin
        └── tokenizer.json
```

### D. Institutional DOCX Reference Templates (`references/`)
Original clinical letterhead `.docx` files are excluded from Git for confidentiality (`references/*.docx` in `.gitignore`).
Place matching hospital `.docx` files under `references/` (or set `SONOVOICE_REFERENCES_DIR`).

---

## 4. Clinician Account Initialization

SonoAxis never creates default plaintext passwords in source code. Initialize accounts locally using `backend/app/cli_accounts.py`:

```bash
# Initialize demonstration Radiologist (asharma) and Administrator (sysadmin) accounts with interactive password prompts:
python -m backend.app.cli_accounts init-demo

# Register a clinical user directly:
python -m backend.app.cli_accounts create-user --username doctor1 --full-name "Dr. Jane Smith" --role Radiologist

# List accounts:
python -m backend.app.cli_accounts list-users

# Rotate password and revoke active sessions:
python -m backend.app.cli_accounts reset-password --username doctor1
```

Passwords must be at least 8 characters.

---

## 5. Running the Application

By default, SonoAxis binds strictly to loopback **`127.0.0.1:8000`** (`SONOVOICE_HOST=127.0.0.1`, `SONOVOICE_PORT=8000`).

### Option 1: Cross-Platform Python Module Launcher (`backend/app/__main__.py`)
```bash
# Windows (.venv active) or Linux (.venv active)
python -m backend.app

# Optional custom host/port override (or set SONOVOICE_HOST / SONOVOICE_PORT in .env):
python -m backend.app --host 127.0.0.1 --port 8000
```

### Option 2: Direct Uvicorn Launch
```powershell
# Windows
.\.venv\Scripts\uvicorn.exe backend.app.main:app --host 127.0.0.1 --port 8000
```
```bash
# Linux (single worker required when backed by SQLite)
./.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```
Open `http://127.0.0.1:8000/`.

### Option 3: Windows Convenience Launcher (`start_sonoaxis.bat`)
Double-click `start_sonoaxis.bat` (or run it in PowerShell) to launch Uvicorn minimized on `127.0.0.1:8000` and open the default browser.

---

## 6. SQLite Deployment Suitability & Linux Permissions

### SQLite Concurrency Assessment (`backend/app/db/connection.py`)
SonoAxis opens SQLite connections with `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = NORMAL`, `PRAGMA busy_timeout = 5000`, and `timeout=10.0`:

| Deployment Scenario | SQLite Suitability | Guidance |
| :--- | :--- | :--- |
| **Single Windows Workstation** | **Recommended** | Ideal for local single-clinician dictation, OCR, and report sign-off |
| **Small Clinic LAN (Single Server Process)** | **Workable with limits** | Run **one Uvicorn worker process (`--workers 1`)** on local NVMe/SSD storage behind a TLS reverse proxy; WAL + `busy_timeout=5000` + revision checks handle light concurrent use (~2–10 clinicians), provided SQLite files are never placed on SMB/NFS shares |
| **Multi-User / High Concurrency / Public Internet** | **Migrate to PostgreSQL** | Required before multi-worker backend scaling, concurrent high-throughput transcription/OCR writes, or multi-tenant cloud/VPS hosting |

### Recommended Linux Server File Permissions
Run SonoAxis under a dedicated unprivileged service user (for example `sonoaxis:sonoaxis`) and never commit or serve runtime storage publicly:

| Asset (`SONOVOICE_*`) | Recommended Owner / Mode | Notes |
| :--- | :--- | :--- |
| `DATA_DIR` / `DATABASE_PATH` (`sonovoice.db*`) | `sonoaxis:sonoaxis`, dir `0750` (or `0700`), files `0640` (or `0600`) | Protects patient records and WAL/SHM sidecar files |
| `CONFIG_DIR` / `AUTH_SECRET_FILE` (`auth_secret.key`) | `sonoaxis:sonoaxis`, dir `0700`, file `0600` | Prevents unauthorized local users from reading the HMAC session secret |
| `AUDIO_DIR`, `OCR_UPLOAD_DIR`, `EXPORT_DIR`, `BACKUP_DIR`, `TEMPLATE_UPLOADS_DIR` | `sonoaxis:sonoaxis`, dirs `0750` (or `0700`), files `0640` (or `0600`) | Protects clinical voice recordings, machine printouts, exported PHI, and backups |
| `REFERENCES_DIR` | `sonoaxis:sonoaxis`, dir `0750`, `.docx` `0640` | Protects hospital letterhead templates |
| `FRONTEND_DIST_DIR` | Deploy user readable by `sonoaxis`, dirs `0755`, files `0644` | Static frontend assets only; service user does not need write access |
| `.env` (if used) | `root:sonoaxis`, `0640` (or `sonoaxis:sonoaxis`, `0600`) | Readable only by service account; excluded from Git |
