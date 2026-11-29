"""Phase 2 Server Portability & Cross-Platform Readiness Tests."""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.core.config import Settings, settings
from backend.app.export.pdf_service import PDFExportService
from backend.app.main import app
from backend.app.ocr.engine import discover_tesseract_status, find_tesseract_binary, ocr_engine
from backend.app.services.auth_service import AuthService
from backend.app.services.speech_service import SpeechRecognitionService


def _make_dummy_whisper_dir(target_dir: Path) -> Path:
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / "model.bin").write_bytes(b"dummy-ct2-weights")
    (target_dir / "config.json").write_text("{}", encoding="utf-8")
    return target_dir


def test_no_hardcoded_machine_paths_in_runtime_code():
    """Verify runtime backend code contains zero hardcoded D:/sovoice or user-home paths."""
    backend_root = Path(__file__).resolve().parent.parent / "backend"
    forbidden_patterns = (
        re.compile(r"d:[/\\]sovoice", re.IGNORECASE),
        re.compile(r"c:[/\\]users[/\\]", re.IGNORECASE),
    )
    violations = []
    for py_file in backend_root.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        for pat in forbidden_patterns:
            if pat.search(content):
                violations.append(f"{py_file}: matched {pat.pattern}")
    assert not violations, f"Hardcoded workspace/home paths found: {violations}"


def test_settings_storage_paths_derived_cross_platform(tmp_path):
    """Verify BASE_DIR and DATA_DIR overrides derive all storage paths cleanly."""
    custom_base = tmp_path / "sonoaxis_srv"
    cfg = Settings(_env_file=None, BASE_DIR=str(custom_base))

    assert Path(cfg.BASE_DIR) == custom_base.resolve()
    assert Path(cfg.MODELS_DIR) == (custom_base / "models" / "whisper").resolve()
    assert Path(cfg.DATA_DIR) == (custom_base / "data").resolve()
    assert Path(cfg.CONFIG_DIR) == (custom_base / "data" / "config").resolve()
    assert Path(cfg.DATABASE_PATH) == (custom_base / "data" / "sonovoice.db").resolve()
    assert Path(cfg.AUDIO_DIR) == (custom_base / "data" / "audio").resolve()
    assert Path(cfg.OCR_UPLOAD_DIR) == (custom_base / "data" / "ocr_uploads").resolve()
    assert Path(cfg.BACKUP_DIR) == (custom_base / "data" / "backups").resolve()
    assert Path(cfg.EXPORT_DIR) == (custom_base / "data" / "exports").resolve()
    assert Path(cfg.AUTH_SECRET_FILE) == (custom_base / "data" / "config" / "auth_secret.key").resolve()
    assert Path(cfg.OCR_ALIASES_FILE) == (custom_base / "data" / "config" / "ocr_aliases.json").resolve()
    assert Path(cfg.REFERENCES_DIR) == (custom_base / "references").resolve()
    assert Path(cfg.TEMPLATE_UPLOADS_DIR) == (custom_base / "uploads" / "templates").resolve()
    assert Path(cfg.FRONTEND_DIST_DIR) == (custom_base / "frontend" / "dist").resolve()

    explicit_db = tmp_path / "external_db" / "clinical.sqlite3"
    custom_data = tmp_path / "custom_var_data"
    cfg_override = Settings(
        _env_file=None,
        BASE_DIR=str(custom_base),
        DATA_DIR=str(custom_data),
        DATABASE_PATH=str(explicit_db),
    )
    assert Path(cfg_override.DATA_DIR) == custom_data.resolve()
    assert Path(cfg_override.BACKUP_DIR) == (custom_data / "backups").resolve()
    assert Path(cfg_override.DATABASE_PATH) == explicit_db.resolve()


def test_default_network_binding_and_override(monkeypatch):
    """Verify server binding defaults strictly to 127.0.0.1:8000 and allows env override."""
    default_cfg = Settings(_env_file=None)
    assert default_cfg.HOST == "127.0.0.1"
    assert default_cfg.PORT == 8000

    monkeypatch.setenv("SONOVOICE_HOST", "0.0.0.0")
    monkeypatch.setenv("SONOVOICE_PORT", "9123")
    override_cfg = Settings(_env_file=None)
    assert override_cfg.HOST == "0.0.0.0"
    assert override_cfg.PORT == 9123


def test_allowed_origins_parsing_and_wildcard_rejection(monkeypatch):
    """Verify ALLOWED_ORIGINS supports comma-separated/JSON lists and blocks wildcard '*'."""
    monkeypatch.setenv("SONOVOICE_ALLOWED_ORIGINS", "https://sono.clinic.org/, http://localhost:8443 ")
    cfg = Settings(_env_file=None)
    assert cfg.ALLOWED_ORIGINS == ["https://sono.clinic.org", "http://localhost:8443"]

    monkeypatch.setenv("SONOVOICE_ALLOWED_ORIGINS", '["https://app.clinic.org"]')
    cfg_json = Settings(_env_file=None)
    assert cfg_json.ALLOWED_ORIGINS == ["https://app.clinic.org"]

    with pytest.raises(ValidationError):
        Settings(_env_file=None, ALLOWED_ORIGINS=["*"])

    monkeypatch.setenv("SONOVOICE_ALLOWED_ORIGINS", "https://sono.clinic.org, *")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_secure_cookies_and_samesite_enforced_on_auth(isolated_pytest_database, monkeypatch):
    """Verify SECURE_COOKIES and COOKIE_SAMESITE propagate cleanly to login & logout cookies."""
    username = "phase2_cookie_user"
    password = "PortabilityCookieTest!9"
    AuthService.upsert_account_with_password(
        user_id="usr-phase2-cookie",
        username=username,
        password=password,
        full_name="Dr. Cookie Portable",
        role="Radiologist",
        designation="Radiologist",
        department="Radiology",
        email="phase2_cookie@sonoaxis.test",
        is_demo=False,
        db_path=isolated_pytest_database,
    )

    with TestClient(app) as tc:
        # Default local HTTP mode: Secure omitted, SameSite=lax
        res_default = tc.post("/api/auth/login", json={"username": username, "password": password})
        assert res_default.status_code == 200
        cookies_default = res_default.headers.get_list("set-cookie")
        assert len(cookies_default) >= 2
        assert all("samesite=lax" in c.lower() for c in cookies_default)
        assert all("; secure" not in c.lower() for c in cookies_default)

        # HTTPS reverse-proxy mode: Secure + SameSite=strict on both login and logout
        monkeypatch.setattr(settings, "SECURE_COOKIES", True)
        monkeypatch.setattr(settings, "COOKIE_SAMESITE", "strict")

        res_secure = tc.post("/api/auth/login", json={"username": username, "password": password})
        assert res_secure.status_code == 200
        cookies_secure = res_secure.headers.get_list("set-cookie")
        assert len(cookies_secure) >= 2
        assert all("; secure" in c.lower() for c in cookies_secure)
        assert all("samesite=strict" in c.lower() for c in cookies_secure)

        res_logout = tc.post("/api/auth/logout")
        assert res_logout.status_code == 200
        cookies_logout = res_logout.headers.get_list("set-cookie")
        assert len(cookies_logout) >= 2
        assert all("; secure" in c.lower() for c in cookies_logout)
        assert all("samesite=strict" in c.lower() for c in cookies_logout)


def test_tesseract_discovery_cross_platform_and_misconfigured_fail(tmp_path, monkeypatch):
    """Verify portable Tesseract discovery across POSIX, configured binary, and invalid override."""
    fake_tess = tmp_path / "tesseract"
    fake_tess.write_text("#!/bin/sh\necho tesseract\n", encoding="utf-8")

    # 1. Explicit TESSERACT_CMD succeeds
    monkeypatch.setattr(settings, "TESSERACT_CMD", str(fake_tess))
    status_cfg = discover_tesseract_status()
    assert status_cfg["available"] is True
    assert status_cfg["ready"] is True
    assert status_cfg["source"] == "config"
    assert find_tesseract_binary() == str(fake_tess)
    assert ocr_engine.is_tesseract_available() is True

    # 2. Invalid explicit TESSERACT_CMD must fail clearly without silently falling back to PATH
    bad_tess = tmp_path / "missing_tesseract_bin"
    monkeypatch.setattr(settings, "TESSERACT_CMD", str(bad_tess))
    monkeypatch.setattr(shutil, "which", lambda cmd: str(fake_tess) if cmd == "tesseract" else None)
    status_bad = discover_tesseract_status()
    assert status_bad["available"] is False
    assert status_bad["ready"] is False
    assert status_bad["source"] == "config"
    assert find_tesseract_binary() is None
    public_ocr = ocr_engine.get_status()
    assert public_ocr["ready"] is False
    assert str(tmp_path) not in public_ocr["reason"]

    # 3. Simulated POSIX host discovers PATH without checking Windows default directories
    monkeypatch.setattr(settings, "TESSERACT_CMD", None)
    monkeypatch.setattr("backend.app.ocr.engine.os.name", "posix")
    monkeypatch.setattr(shutil, "which", lambda cmd: str(fake_tess) if cmd == "tesseract" else None)
    status_posix = discover_tesseract_status()
    assert status_posix["available"] is True
    assert status_posix["source"] == "path"

    # Simulated POSIX host with no tesseract in PATH returns clean unavailable status
    monkeypatch.setattr(shutil, "which", lambda cmd: None)
    status_none = discover_tesseract_status()
    assert status_none["available"] is False
    assert status_none["source"] == "none"


def test_pdf_browser_discovery_cross_platform_and_misconfigured_fail(tmp_path, monkeypatch):
    """Verify Edge/Chrome/Chromium discovery across Windows/POSIX and safe readiness errors."""
    fake_chromium = tmp_path / "chromium"
    fake_chromium.write_text("#!/bin/sh\n", encoding="utf-8")

    # 1. Explicit PDF_BROWSER_PATH discovers Chromium
    monkeypatch.setattr(settings, "PDF_BROWSER_PATH", str(fake_chromium))
    browser_cfg = PDFExportService.discover_browser()
    assert browser_cfg["available"] is True
    assert browser_cfg["renderer_name"] == "Chromium Headless"
    assert PDFExportService.get_edge_path() == str(fake_chromium)
    public_pdf = PDFExportService.get_status()
    assert public_pdf["ready"] is True
    assert "path" not in public_pdf

    # 2. Misconfigured PDF_BROWSER_PATH fails without falling back to Edge/Chrome
    monkeypatch.setattr(settings, "PDF_BROWSER_PATH", str(tmp_path / "no-such-browser"))
    monkeypatch.setattr(shutil, "which", lambda cmd: str(fake_chromium))
    browser_bad = PDFExportService.discover_browser()
    assert browser_bad["available"] is False
    assert browser_bad["ready"] is False
    assert str(tmp_path) not in browser_bad["reason"]
    with pytest.raises(RuntimeError, match="PDF_BROWSER_PATH"):
        PDFExportService.generate_pdf({"study_id": "test", "sections": []})

    # 3. POSIX fallback via chromium / google-chrome on PATH
    monkeypatch.setattr(settings, "PDF_BROWSER_PATH", None)
    monkeypatch.setattr("backend.app.export.pdf_service.os.name", "posix")
    monkeypatch.setattr("backend.app.export.pdf_service.POSIX_BROWSER_PATHS", ())
    monkeypatch.setattr(
        shutil,
        "which",
        lambda cmd: str(fake_chromium) if cmd == "chromium" else None,
    )
    posix_status = PDFExportService.get_status()
    assert posix_status["ready"] is True
    assert posix_status["renderer_name"] == "Chromium Headless"

    # Simulated Linux host with no browser installed
    monkeypatch.setattr(shutil, "which", lambda cmd: None)
    missing_status = PDFExportService.get_status()
    assert missing_status["available"] is False
    assert missing_status["ready"] is False


def test_whisper_model_path_resolution_variants(tmp_path, monkeypatch):
    """Verify Whisper resolution handles plain names, relative paths, and absolute paths cleanly."""
    svc = SpeechRecognitionService.get_instance()
    models_root = tmp_path / "whisper_models"
    plain_dir = _make_dummy_whisper_dir(models_root / "base.en")
    nested_dir = _make_dummy_whisper_dir(tmp_path / "custom" / "nested-whisper")
    external_dir = _make_dummy_whisper_dir(tmp_path / "external" / "portable.en")

    monkeypatch.setattr(settings, "BASE_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "MODELS_DIR", str(models_root))
    monkeypatch.setattr(settings, "DEFAULT_MODEL", "base.en")

    assert Path(svc.get_model_path("base.en")) == plain_dir
    assert Path(svc.get_model_path("custom/nested-whisper")) == nested_dir
    assert Path(svc.get_model_path(str(external_dir))) == external_dir

    # POSIX absolute path must NOT be stripped via basename to match models_root/base.en
    with pytest.raises(FileNotFoundError, match="not downloaded locally"):
        svc.get_model_path("/opt/unavailable/whisper/base.en")

    readiness = svc.get_readiness()
    assert readiness["ready"] is True
    assert readiness["default_model"] == "base.en"
    assert readiness["available_models"] == ["base.en"]

    # When configured DEFAULT_MODEL is missing, readiness cleanly reports False without host paths
    monkeypatch.setattr(settings, "DEFAULT_MODEL", str(tmp_path / "missing" / "clinical-model.en"))
    missing_readiness = svc.get_readiness()
    assert missing_readiness["ready"] is False
    assert missing_readiness["default_model"] == "clinical-model.en"
    assert str(tmp_path) not in missing_readiness["reason"]


def test_spa_static_serving_uses_configured_dist_and_blocks_traversal_and_api(
    unauth_client, tmp_path, monkeypatch
):
    """Verify FRONTEND_DIST_DIR serves SPA cleanly while isolating /api/* and blocking '../'."""
    dist_dir = tmp_path / "custom_frontend_dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html><body>PORTABLE_SONOAXIS_SPA</body></html>", encoding="utf-8")
    (dist_dir / "manifest.json").write_text('{"name":"SonoAxis"}', encoding="utf-8")
    (tmp_path / "outside_secret.txt").write_text("TOP_SECRET_PHI", encoding="utf-8")

    monkeypatch.setattr(settings, "FRONTEND_DIST_DIR", str(dist_dir))

    res_root = unauth_client.get("/")
    assert res_root.status_code == 200
    assert "PORTABLE_SONOAXIS_SPA" in res_root.text

    res_client_route = unauth_client.get("/reports/rep-portable-123")
    assert res_client_route.status_code == 200
    assert "PORTABLE_SONOAXIS_SPA" in res_client_route.text

    res_asset = unauth_client.get("/manifest.json")
    assert res_asset.status_code == 200
    assert res_asset.json()["name"] == "SonoAxis"

    # Unmatched /api/* path must return 404 JSON, never HTML fallback
    res_api_miss = unauth_client.get("/api/nonexistent-phase2-route")
    assert res_api_miss.status_code == 404
    assert res_api_miss.json()["detail"] == "Not Found"

    # Path traversal attempt must never leak parent directory files
    res_traversal = unauth_client.get("/%2e%2e/outside_secret.txt")
    assert "TOP_SECRET_PHI" not in res_traversal.text


def test_health_engine_and_export_readiness_omit_host_paths(client, unauth_client):
    """Verify readiness endpoints report accurate flags without leaking host paths or secrets."""
    health_res = unauth_client.get("/api/health")
    assert health_res.status_code == 200
    health = health_res.json()
    assert health["status"] == "healthy"
    assert health["database_reachable"] is True
    for flag in ("whisper_ready", "tesseract_ready", "pdf_ready"):
        assert isinstance(health[flag], bool)

    eng_res = client.get("/api/engine/status")
    assert eng_res.status_code == 200
    eng = eng_res.json()
    assert "default_model" in eng
    assert isinstance(eng["ready"], bool)
    assert "ocr" in eng and isinstance(eng["ocr"]["ready"], bool)
    for model_item in eng["available_models"]:
        assert "path" not in model_item

    models_res = client.get("/api/engine/models")
    assert models_res.status_code == 200
    for model_item in models_res.json()["models"]:
        assert "path" not in model_item

    exp_res = client.get("/api/exports/status")
    assert exp_res.status_code == 200
    exp = exp_res.json()
    assert exp["docx_export"] is True
    assert isinstance(exp["pdf_ready"], bool)
    assert "pdf_reason" in exp

    # Ensure host filesystem base path never leaks into any readiness endpoint JSON
    host_base = str(settings.BASE_DIR).lower()
    for payload_text in (health_res.text, eng_res.text, models_res.text, exp_res.text):
        assert host_base not in payload_text.lower()


def test_module_launcher_help_runs():
    """Verify cross-platform python -m backend.app entrypoint parses CLI options cleanly."""
    repo_root = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        [sys.executable, "-m", "backend.app", "--help"],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert proc.returncode == 0
    assert "--host" in proc.stdout
    assert "--port" in proc.stdout


def test_env_example_keys_match_settings():
    """Verify every SONOVOICE_* variable in .env.example corresponds to a real Settings field."""
    env_example = Path(__file__).resolve().parent.parent / ".env.example"
    content = env_example.read_text(encoding="utf-8")
    documented_vars = sorted(set(re.findall(r"SONOVOICE_([A-Z0-9_]+)", content)))
    assert documented_vars, "Expected SONOVOICE_* settings documented in .env.example"

    missing = [name for name in documented_vars if name not in Settings.model_fields]
    assert not missing, f".env.example references unknown Settings fields: {missing}"
