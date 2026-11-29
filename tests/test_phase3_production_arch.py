"""Phase 3 Production Architecture, Reverse-Proxy, Cookie/CSRF, & Isolation Tests."""

import re
import sys
from pathlib import Path, PurePosixPath

from fastapi.testclient import TestClient

from backend.app import __main__ as app_main
from backend.app.core.config import Settings, settings
from backend.app.main import app
from backend.app.services.auth_service import AuthService

REPO_ROOT = Path(__file__).resolve().parent.parent
DEPLOY_DIR = REPO_ROOT / "deploy"
OPERATIONAL_DEPLOY_FILES = (
    DEPLOY_DIR / "sonoaxis.service",
    DEPLOY_DIR / "nginx-sonoaxis.conf",
    DEPLOY_DIR / "env.production.example",
    DEPLOY_DIR / "deploy.sh",
    DEPLOY_DIR / "rollback.sh",
    DEPLOY_DIR / "healthcheck.sh",
    DEPLOY_DIR / "backup-sonoaxis.sh",
)


def _parse_env_file(path: Path) -> dict[str, str]:
    parsed: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        parsed[key.strip()] = value.strip()
    return parsed


def test_production_env_template_parses_and_enforces_safe_defaults():
    """Verify deploy/env.production.example keys match Settings and enforce TLS/loopback defaults."""
    env_path = DEPLOY_DIR / "env.production.example"
    assert env_path.is_file()
    raw_content = env_path.read_text(encoding="utf-8")

    # All SONOVOICE_* variables documented/active must exist on Settings
    keys = sorted(set(re.findall(r"SONOVOICE_([A-Z0-9_]+)", raw_content)))
    missing = [k for k in keys if k not in Settings.model_fields]
    assert not missing, f"Unknown Settings keys in env.production.example: {missing}"

    parsed = _parse_env_file(env_path)
    cfg = Settings(_env_file=str(env_path))

    assert cfg.HOST == "127.0.0.1"
    assert cfg.PORT == 8001
    assert cfg.DEBUG is False
    assert cfg.PROXY_HEADERS is True
    assert cfg.FORWARDED_ALLOW_IPS == "127.0.0.1"
    assert cfg.SECURE_COOKIES is True
    assert cfg.COOKIE_SAMESITE == "lax"
    assert cfg.ALLOWED_ORIGINS == ["https://sonoaxis.example.com"]
    assert cfg.MAX_UPLOAD_SIZE_MB == 50
    assert cfg.AUDIO_RETENTION_DAYS == 30
    assert cfg.TESSERACT_CMD == "/usr/bin/tesseract"
    assert cfg.PDF_BROWSER_PATH == "/usr/bin/chromium"

    # Check raw Linux target paths directly (POSIX paths preserved in template even when test runs on Windows)
    assert parsed["SONOVOICE_BASE_DIR"] == "/var/www/sonoaxis/current"
    assert parsed["SONOVOICE_DATA_DIR"] == "/var/lib/sonoaxis/data"
    assert parsed["SONOVOICE_CONFIG_DIR"] == "/var/lib/sonoaxis/config"
    assert parsed["SONOVOICE_DATABASE_PATH"] == "/var/lib/sonoaxis/data/sonovoice.db"
    assert parsed["SONOVOICE_AUTH_SECRET_FILE"] == "/var/lib/sonoaxis/config/auth_secret.key"
    assert PurePosixPath(parsed["SONOVOICE_FRONTEND_DIST_DIR"]).as_posix() == "/var/www/sonoaxis/current/frontend/dist"


def test_deploy_configs_never_reference_radaxis_or_secrets():
    """Verify operational deploy templates never reference RadAxis, reserved ports, or real secrets."""
    forbidden_patterns = (
        re.compile(r"radaxis", re.IGNORECASE),
        re.compile(r"\b5000\b"),
        re.compile(r"\b5434\b"),
        re.compile(r"\b3002\b"),
        re.compile(r"M@ngesh"),
        re.compile(r"docker\s+system\s+prune", re.IGNORECASE),
        re.compile(r"systemctl\s+(stop|disable)\s+nginx", re.IGNORECASE),
        re.compile(r"rm\s+-rf\s+/\s"),
    )

    for cfg_file in OPERATIONAL_DEPLOY_FILES:
        assert cfg_file.is_file(), f"Missing deploy file: {cfg_file}"
        text = cfg_file.read_text(encoding="utf-8")
        for pat in forbidden_patterns:
            assert not pat.search(text), f"{cfg_file.name} matched forbidden pattern: {pat.pattern}"


def test_systemd_and_nginx_production_directives():
    """Verify systemd unit and Nginx virtual host enforce required security and proxy isolation."""
    service_text = (DEPLOY_DIR / "sonoaxis.service").read_text(encoding="utf-8")
    assert "User=sonoaxis" in service_text
    assert "Group=sonoaxis" in service_text
    assert "WorkingDirectory=/var/www/sonoaxis/current" in service_text
    assert "EnvironmentFile=/etc/sonoaxis/sonoaxis.env" in service_text
    assert "--host 127.0.0.1 --port 8001 --workers 1" in service_text
    assert "--proxy-headers" in service_text
    assert "--forwarded-allow-ips=127.0.0.1" in service_text
    assert "Restart=on-failure" in service_text
    assert "ReadOnlyPaths=/etc/sonoaxis" in service_text

    nginx_text = (DEPLOY_DIR / "nginx-sonoaxis.conf").read_text(encoding="utf-8")
    assert "server_name sonoaxis.example.com;" in nginx_text
    assert "server 127.0.0.1:8001" in nginx_text
    assert "listen 443 ssl" in nginx_text
    assert "proxy_set_header X-Forwarded-Proto $scheme;" in nginx_text
    assert "proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;" in nginx_text
    assert "Strict-Transport-Security" in nginx_text
    assert "client_max_body_size" in nginx_text
    assert "proxy_read_timeout" in nginx_text
    assert "deny all;" in nginx_text


def test_module_entrypoint_passes_loopback_single_worker_and_proxy_flags(monkeypatch):
    """Verify python -m backend.app invokes uvicorn single-worker with trusted proxy headers."""
    captured: dict[str, object] = {}

    def fake_run(app_str: str, **kwargs):
        captured["app_str"] = app_str
        captured.update(kwargs)

    monkeypatch.setattr(app_main.uvicorn, "run", fake_run)
    monkeypatch.setattr(settings, "HOST", "127.0.0.1")
    monkeypatch.setattr(settings, "PORT", 8001)
    monkeypatch.setattr(settings, "PROXY_HEADERS", True)
    monkeypatch.setattr(settings, "FORWARDED_ALLOW_IPS", "127.0.0.1")
    monkeypatch.setattr(sys, "argv", ["backend.app"])

    app_main.main()

    assert captured["app_str"] == "backend.app.main:app"
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 8001
    assert captured["workers"] == 1
    assert captured["proxy_headers"] is True
    assert captured["forwarded_allow_ips"] == "127.0.0.1"


def test_reverse_proxy_https_cookies_csrf_and_change_password(isolated_pytest_database, monkeypatch):
    """Verify HTTPS reverse-proxy cookies, CSRF validation, and cookie clearing on password change."""
    username = "phase3_proxy_user"
    pw1 = "Phase3ProxyPass!1"
    pw2 = "Phase3ProxyPass!2"

    AuthService.upsert_account_with_password(
        user_id="usr-phase3-proxy",
        username=username,
        password=pw1,
        full_name="Dr. Proxy Tester",
        role="Radiologist",
        designation="Radiologist",
        department="Radiology",
        email="phase3_proxy@sonoaxis.test",
        is_demo=False,
        db_path=isolated_pytest_database,
    )

    monkeypatch.setattr(settings, "SECURE_COOKIES", True)
    monkeypatch.setattr(settings, "COOKIE_SAMESITE", "lax")

    # Over insecure HTTP, browser/httpx must withhold Secure cookies (401 on protected endpoint)
    with TestClient(app, base_url="http://sonoaxis.example.com") as http_tc:
        res_http_login = http_tc.post("/api/auth/login", json={"username": username, "password": pw1})
        assert res_http_login.status_code == 200
        assert http_tc.post("/api/patients", json={"name": "Blocked HTTP Cookie"}).status_code == 401

    # Over HTTPS reverse proxy, Secure cookie is sent and CSRF enforcement applies (403 -> 200)
    with TestClient(app, base_url="https://sonoaxis.example.com") as tc:
        res_login = tc.post(
            "/api/auth/login",
            json={"username": username, "password": pw1},
            headers={"X-Forwarded-Proto": "https", "X-Forwarded-For": "203.0.113.25"},
        )
        assert res_login.status_code == 200
        csrf_token = res_login.json()["csrf_token"]
        login_cookies = res_login.headers.get_list("set-cookie")
        assert len(login_cookies) >= 2
        assert all("; secure" in c.lower() for c in login_cookies)
        assert all("samesite=lax" in c.lower() for c in login_cookies)

        # Cookie-authenticated POST without X-CSRF-Token must fail closed with 403
        res_no_csrf = tc.post("/api/patients", json={"name": "Blocked CSRF Patient"})
        assert res_no_csrf.status_code == 403

        # Password rotation with valid CSRF must succeed and delete cookies with Secure/SameSite flags
        res_pw = tc.post(
            "/api/auth/change-password",
            json={"current_password": pw1, "new_password": pw2},
            headers={"X-CSRF-Token": csrf_token, "X-Forwarded-Proto": "https"},
        )
        assert res_pw.status_code == 200
        pw_cookies = res_pw.headers.get_list("set-cookie")
        assert len(pw_cookies) >= 2
        assert all("; secure" in c.lower() for c in pw_cookies)
        assert all("samesite=lax" in c.lower() for c in pw_cookies)


def test_demo_radiologist_cannot_access_admin_endpoints_and_login_prefill_preserved(
    isolated_pytest_database,
):
    """Verify demo Radiologist role stays blocked from admin operations while prefill stays intact."""
    login_page = REPO_ROOT / "frontend" / "src" / "features" / "auth" / "LoginPage.tsx"
    login_text = login_page.read_text(encoding="utf-8")
    assert "asharma" in login_text
    assert "M@ngesh20021231" in login_text

    username = "phase3_demo_rad"
    pw = "DemoRoleAuditPass!1"
    AuthService.upsert_account_with_password(
        user_id="usr-phase3-demo-rad",
        username=username,
        password=pw,
        full_name="Dr. Demo Audit",
        role="Radiologist",
        designation="Consultant Radiologist (Demo)",
        department="Radiology",
        email="phase3_demo@sonoaxis.test",
        is_demo=True,
        db_path=isolated_pytest_database,
    )

    with TestClient(app) as tc:
        login = tc.post("/api/auth/login", json={"username": username, "password": pw})
        assert login.status_code == 200
        headers = {
            "Authorization": f"Bearer {login.json()['access_token']}",
            "X-CSRF-Token": login.json()["csrf_token"],
        }

        for method, path in (
            ("GET", "/api/auth/users"),
            ("PUT", "/api/settings"),
            ("GET", "/api/backups"),
            ("POST", "/api/backups"),
            ("POST", "/api/backups/test-restore"),
        ):
            kwargs = {"headers": headers}
            if method in ("PUT", "POST"):
                kwargs["json"] = {}
            res = tc.request(method, path, **kwargs)
            assert res.status_code == 403, f"Expected 403 for Radiologist on {method} {path}, got {res.status_code}"


def test_health_payload_safety_and_spa_static_fallback(unauth_client, tmp_path, monkeypatch):
    """Verify /api/health hides secrets/host paths and SPA dist serves cleanly without API hijacking."""
    dist_dir = tmp_path / "prod_dist"
    dist_dir.mkdir()
    (dist_dir / "index.html").write_text("<html><body>SONOAXIS_PROD_DIST</body></html>", encoding="utf-8")
    monkeypatch.setattr(settings, "FRONTEND_DIST_DIR", str(dist_dir))

    health = unauth_client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "healthy"
    assert body["database_reachable"] is True
    for sensitive in ("secret", "password", "sonovoice.db", str(settings.BASE_DIR).lower()):
        assert sensitive not in health.text.lower()

    spa = unauth_client.get("/templates")
    assert spa.status_code == 200
    assert "SONOAXIS_PROD_DIST" in spa.text

    miss_api = unauth_client.get("/api/nonexistent-phase3-endpoint")
    assert miss_api.status_code == 404
    assert miss_api.json()["detail"] == "Not Found"
