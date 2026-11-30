"""Phase 4 security, database configuration, and migration regression tests."""

from pathlib import Path
import secrets
import sqlite3
import uuid

from fastapi.testclient import TestClient

from backend.app.core.config import Settings
from backend.app.db.migrate_sqlite_to_postgres import EXCLUDED_SECURITY_TABLES, TABLES, migrate
from backend.app.db.schema import init_db
from backend.app.main import app
from backend.app.services.auth_service import AuthService
from backend.app.services.patient_service import PatientService
from backend.app.services.report_service import ReportService

REPO_ROOT = Path(__file__).resolve().parent.parent


def _login_account(db_path: str, role: str, is_demo: bool) -> tuple[TestClient, str]:
    suffix = secrets.token_hex(4)
    username = f"phase4_{role.lower()}_{suffix}"
    password = "Phase4Regression!123"
    AuthService.upsert_account_with_password(
        user_id=f"usr-{suffix}", username=username, password=password,
        full_name="Phase 4 Demo" if is_demo else "Phase 4 Administrator",
        role=role, designation=role, department="Test", email=f"{username}@example.invalid",
        is_demo=is_demo, db_path=db_path,
    )
    client = TestClient(app)
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    client.headers.update({
        "Authorization": f"Bearer {response.json()['access_token']}",
        "X-CSRF-Token": response.json()["csrf_token"],
    })
    return client, password


def test_demo_cannot_rotate_password_or_delete_clinical_data(isolated_pytest_database):
    tc, password = _login_account(isolated_pytest_database, "Radiologist", True)
    try:
        patient = tc.post("/api/patients", json={"full_name": "Synthetic Demo Patient", "patient_id": f"DEMO-{secrets.token_hex(3)}"})
        assert patient.status_code == 201
        report = tc.post("/api/reports", json={"patient_id": patient.json()["id"], "template_id": "usg-abdomen-pelvis-male"})
        assert report.status_code == 201
        own_update = tc.put(
            f"/api/reports/{report.json()['id']}",
            json={"referral_doctor": "Synthetic Demo Referrer"},
        )
        assert own_update.status_code == 200

        baseline_patient = PatientService.create_patient(
            {"full_name": "Protected Synthetic Baseline", "patient_id": f"BASE-{secrets.token_hex(3)}"},
            db_path=isolated_pytest_database,
        )
        baseline_report = ReportService.create_report(
            {"patient_id": baseline_patient["id"], "template_id": "usg-abdomen-pelvis-male"},
            db_path=isolated_pytest_database,
        )
        assert tc.put(
            f"/api/patients/{baseline_patient['id']}", json={"full_name": "Blocked Baseline Edit"}
        ).status_code == 403
        assert tc.put(
            f"/api/reports/{baseline_report['id']}", json={"referral_doctor": "Blocked Baseline Edit"}
        ).status_code == 403

        blocked = (
            tc.post("/api/auth/change-password", json={"current_password": password, "new_password": "DifferentPhase4!123"}),
            tc.delete(f"/api/reports/{report.json()['id']}"),
            tc.delete(f"/api/patients/{patient.json()['id']}"),
            tc.delete(f"/api/patients/{patient.json()['id']}", params={"force": "true"}),
        )
        assert all(response.status_code == 403 for response in blocked)
        assert all("demo" in response.json()["detail"].lower() for response in blocked)
    finally:
        tc.close()


def test_demo_cannot_access_administrative_operations(isolated_pytest_database):
    tc, _ = _login_account(isolated_pytest_database, "Radiologist", True)
    try:
        for method, path in (("GET", "/api/auth/users"), ("PUT", "/api/settings"), ("GET", "/api/backups"), ("POST", "/api/backups")):
            response = tc.request(method, path, json={} if method in ("PUT", "POST") else None)
            assert response.status_code == 403
    finally:
        tc.close()


def test_administrator_is_separated_from_phi_routes(isolated_pytest_database):
    tc, _ = _login_account(isolated_pytest_database, "Administrator", False)
    try:
        for method, path in (
            ("GET", "/api/patients"), ("GET", "/api/reports"), ("GET", "/api/dashboard/stats"),
            ("GET", "/api/audio/not-a-real-id"), ("GET", "/api/reports/not-real/preview"),
            ("GET", "/api/reports/not-real/ocr/images/scan.png"),
            ("GET", "/api/reports/not-real/export/docx"), ("GET", "/api/reports/not-real/export/pdf"),
        ):
            response = tc.request(method, path)
            assert response.status_code == 403, (method, path, response.text)
        assert tc.get("/api/settings").status_code == 200
        assert tc.get("/api/auth/users").status_code == 200
    finally:
        tc.close()


def test_file_routes_require_authentication(unauth_client):
    assert unauth_client.get("/api/audio/predictable-id").status_code == 401
    assert unauth_client.get("/api/reports/report-id/ocr/images/../../secret.png").status_code in (401, 404)
    assert unauth_client.get("/api/reports/report-id/export/docx").status_code == 401
    assert unauth_client.get("/api/backups").status_code == 401


def test_unexpected_errors_are_sanitized(client, monkeypatch):
    def fail(_data):
        raise RuntimeError("SELECT password_hash FROM users; C:\\private\\secret.db")

    monkeypatch.setattr(PatientService, "create_patient", fail)
    response = client.post("/api/patients", json={"full_name": "Synthetic", "patient_id": "ERR-SAFE"})
    assert response.status_code == 500
    assert response.json() == {"detail": "Failed to create patient."}
    assert "password_hash" not in response.text
    assert "secret.db" not in response.text


def test_database_backend_configuration_and_health(unauth_client):
    assert Settings().DATABASE_BACKEND == "sqlite"
    pg = Settings(DATABASE_BACKEND="POSTGRES", DATABASE_URL="postgresql://example.invalid/sonoaxis")
    assert pg.DATABASE_BACKEND == "postgresql"
    assert pg.DATABASE_URL.startswith("postgresql://")
    health = unauth_client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["database_backend"] == "sqlite"
    assert "database_url" not in health.text.lower()
    assert "example.invalid" not in health.text.lower()


def test_migration_history_and_one_way_tool_security_contract():
    revision = REPO_ROOT / "migrations" / "versions" / "20261130_0001_initial_schema.py"
    migration_tool = REPO_ROOT / "backend" / "app" / "db" / "migrate_sqlite_to_postgres.py"
    assert revision.is_file() and migration_tool.is_file()
    revision_text = revision.read_text(encoding="utf-8")
    for table in (
        "users", "user_sessions", "patients", "reports", "report_revisions", "audio_recordings",
        "examination_templates", "app_settings", "login_attempts",
    ):
        assert f'"{table}"' in revision_text
    tool_text = migration_tool.read_text(encoding="utf-8")
    assert '"user_sessions", "login_attempts"' in tool_text
    assert "destination.rollback()" in tool_text
    assert "--dry-run" in tool_text
    assert "Refusing the conventional live database path" in tool_text


def test_sqlite_to_postgres_migration_dry_run_commit_and_rollback(tmp_path, monkeypatch):
    source_path = tmp_path / "fixture_source.db"
    init_db(str(source_path))
    user = AuthService.upsert_account_with_password(
        user_id="usr-migrate", username="migration_user", password="MigrationPass!123",
        full_name="Migration User", role="Radiologist", designation="Radiologist",
        department="Test", email="migration@example.invalid", is_demo=False,
        db_path=str(source_path),
    )
    patient = PatientService.create_patient(
        {"patient_id": "MIG-001", "full_name": "Synthetic Migration Patient", "_created_by_user_id": user["id"]},
        db_path=str(source_path),
    )
    report = ReportService.create_report(
        {"patient_id": patient["id"], "template_id": "usg-abdomen-pelvis-male", "_created_by_user_id": user["id"]},
        db_path=str(source_path),
    )
    with sqlite3.connect(source_path) as source:
        source.execute(
            "INSERT INTO user_sessions (id,user_id,token_hash,csrf_token,created_at,expires_at,revoked) VALUES (?,?,?,?,?,?,0)",
            (str(uuid.uuid4()), user["id"], "excluded-token-hash", "excluded-csrf", "2026-01-01T00:00:00+00:00", "2027-01-01T00:00:00+00:00"),
        )
        source.execute(
            "INSERT INTO login_attempts (id,client_key_hash,attempted_at) VALUES (?,?,?)",
            (str(uuid.uuid4()), "excluded-rate-key", "2026-01-01T00:00:00+00:00"),
        )
        expected_patient = source.execute("SELECT id,created_at,updated_at FROM patients WHERE id=?", (patient["id"],)).fetchone()
        expected_revision = source.execute("SELECT id,report_id,created_at FROM report_revisions WHERE report_id=?", (report["id"],)).fetchone()

    class Rows:
        def __init__(self, rows): self.rows = rows
        def fetchall(self): return self.rows

    class FakePostgres:
        def cursor(self):
            parent = self

            class _Cursor:
                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, tb):
                    return False

                def executemany(self, sql, rows):
                    return parent.executemany(sql, rows)

            return _Cursor()

        def __init__(self, path):
            init_db(str(path))
            self.conn = sqlite3.connect(path)
            for table in reversed(TABLES + EXCLUDED_SECURITY_TABLES):
                self.conn.execute(f'DELETE FROM "{table}"')
            self.conn.commit()
            self.committed = False
            self.rolled_back = False

        def execute(self, sql, params=()):
            if "information_schema.columns" in sql:
                columns = self.conn.execute(f'PRAGMA table_info("{params[0]}")').fetchall()
                return Rows([(row[1],) for row in columns])
            return self.conn.execute(sql.replace("%s", "?"), params)

        def executemany(self, sql, rows):
            return self.conn.executemany(sql.replace("%s", "?"), rows)

        def commit(self): self.conn.commit(); self.committed = True
        def rollback(self): self.conn.rollback(); self.rolled_back = True
        def close(self): pass

    import psycopg

    dry_destination = FakePostgres(tmp_path / "dry_destination.db")
    monkeypatch.setattr(psycopg, "connect", lambda _url: dry_destination)
    dry_result = migrate(source_path, "postgresql://offline.invalid/sonoaxis", dry_run=True)
    assert dry_result["committed"] is False and dry_destination.rolled_back
    assert all(dry_destination.conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0] == 0 for table in TABLES)

    committed_destination = FakePostgres(tmp_path / "committed_destination.db")
    monkeypatch.setattr(psycopg, "connect", lambda _url: committed_destination)
    committed_result = migrate(source_path, "postgresql://offline.invalid/sonoaxis", dry_run=False)
    assert committed_result["committed"] is True and committed_destination.committed
    assert committed_result["excluded_security_tables"] == list(EXCLUDED_SECURITY_TABLES)
    assert committed_destination.conn.execute("SELECT id,created_at,updated_at FROM patients WHERE id=?", (patient["id"],)).fetchone() == expected_patient
    assert committed_destination.conn.execute("SELECT id,report_id,created_at FROM report_revisions WHERE id=?", (expected_revision[0],)).fetchone() == expected_revision
    assert committed_destination.conn.execute("SELECT patient_id FROM reports WHERE id=?", (report["id"],)).fetchone()[0] == patient["id"]
    assert committed_destination.conn.execute("SELECT COUNT(*) FROM user_sessions").fetchone()[0] == 0
    assert committed_destination.conn.execute("SELECT COUNT(*) FROM login_attempts").fetchone()[0] == 0

    conflict_destination = FakePostgres(tmp_path / "conflict_destination.db")
    conflict_destination.conn.execute(
        "INSERT INTO patients (id,patient_id,full_name,created_at,updated_at) VALUES (?,?,?,?,?)",
        (patient["id"], "CONFLICT", "Conflict", "2026-01-01", "2026-01-01"),
    )
    conflict_destination.conn.commit()
    monkeypatch.setattr(psycopg, "connect", lambda _url: conflict_destination)
    try:
        migrate(source_path, "postgresql://offline.invalid/sonoaxis", dry_run=False)
        raise AssertionError("Expected integrity failure")
    except sqlite3.IntegrityError:
        assert conflict_destination.rolled_back
        assert conflict_destination.conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 0


def test_upload_security_limits_are_present():
    template_service = (REPO_ROOT / "backend" / "app" / "services" / "template_service.py").read_text(encoding="utf-8")
    image_validation = (REPO_ROOT / "backend" / "app" / "ocr" / "preprocessing.py").read_text(encoding="utf-8")
    audio_storage = (REPO_ROOT / "backend" / "app" / "services" / "audio_storage.py").read_text(encoding="utf-8")
    assert "total_uncompressed" in template_service and "compression ratio" in template_service
    assert "Image.MAX_IMAGE_PIXELS" in image_validation and "img.verify()" in image_validation
    assert "validate_audio_payload" in audio_storage and "declared file type" in audio_storage
