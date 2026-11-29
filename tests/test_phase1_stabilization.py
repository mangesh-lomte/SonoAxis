import io
import sqlite3
from pathlib import Path
import pytest
from fastapi import HTTPException

from backend.app.api.endpoints import _read_upload_bounded
from backend.app.core.config import Settings, settings
from backend.app.db.connection import get_db
from backend.app.db.repositories.report_repo import ReportRepository
from backend.app.services.audio_storage import AudioStorageService


def _assert_latest_revision_attribution(client, report_id: str, expected_rev: int, expected_user: str):
    revs_res = client.get(f"/api/reports/{report_id}/revisions")
    assert revs_res.status_code == 200
    revs = revs_res.json()
    match = [r for r in revs if r["revision_number"] == expected_rev]
    assert match, f"Revision {expected_rev} not found in {revs}"
    assert match[0]["changed_by"] == expected_user


def test_p1_optimistic_concurrency_and_clinician_attribution_across_mutations(client):
    me_res = client.get("/api/auth/me")
    assert me_res.status_code == 200
    display_name = me_res.json()["display_name"]

    # Create report (rev 1)
    create_res = client.post("/api/reports", json={"template_id": "usg-abdomen-pelvis-male"})
    assert create_res.status_code == 201
    rep = create_res.json()
    report_id = rep["id"]
    assert rep["revision_number"] == 1
    _assert_latest_revision_attribution(client, report_id, 1, display_name)

    # Structure (rev 2) + stale rev conflict check
    struct_res = client.post(
        f"/api/reports/{report_id}/structure",
        json={
            "transcript_text": "Liver is normal in size. A small cyst measuring 8 mm is noted. Another hyperechoic focus 6 mm is seen.",
            "force_regenerate": True,
            "expected_revision_number": 1,
        },
    )
    assert struct_res.status_code == 200
    assert struct_res.json()["revision_number"] == 2
    _assert_latest_revision_attribution(client, report_id, 2, display_name)

    stale_struct = client.post(
        f"/api/reports/{report_id}/structure",
        json={
            "transcript_text": "Stale overwrite",
            "force_regenerate": True,
            "expected_revision_number": 1,
        },
    )
    assert stale_struct.status_code == 409

    # Apply preset (rev 3) + stale rev conflict check
    stale_preset = client.post(
        f"/api/reports/{report_id}/apply-preset",
        json={"section_key": "spleen", "expected_revision_number": 1},
    )
    assert stale_preset.status_code == 409

    preset_res = client.post(
        f"/api/reports/{report_id}/apply-preset",
        json={"section_key": "spleen", "expected_revision_number": 2},
    )
    assert preset_res.status_code == 200
    assert preset_res.json()["revision_number"] == 3
    _assert_latest_revision_attribution(client, report_id, 3, display_name)

    # Remove preset (rev 4) + stale rev conflict check
    stale_remove = client.post(
        f"/api/reports/{report_id}/remove-preset",
        json={"section_key": "spleen", "expected_revision_number": 2},
    )
    assert stale_remove.status_code == 409

    remove_res = client.post(
        f"/api/reports/{report_id}/remove-preset",
        json={"section_key": "spleen", "expected_revision_number": 3},
    )
    assert remove_res.status_code == 200
    assert remove_res.json()["revision_number"] == 4

    # Recalculate (rev 5) + stale rev conflict check
    stale_recalc = client.post(
        f"/api/reports/{report_id}/recalculate",
        json={"expected_revision_number": 3},
    )
    assert stale_recalc.status_code == 409

    recalc_res = client.post(
        f"/api/reports/{report_id}/recalculate",
        json={"expected_revision_number": 4},
    )
    assert recalc_res.status_code == 200
    rep = recalc_res.json()
    assert rep["revision_number"] == 5
    current_rev = 5

    # Resolve any unassigned findings (or check conflict directly on synthetic/real ID)
    unassigned = (rep.get("structured_findings") or {}).get("unassigned_findings") or []
    if len(unassigned) >= 1:
        uid1 = unassigned[0]["id"]
        stale_assign = client.post(
            f"/api/reports/{report_id}/assign-unassigned",
            json={
                "unassigned_id": uid1,
                "target_organ_key": "liver",
                "expected_revision_number": current_rev - 1,
            },
        )
        assert stale_assign.status_code == 409

        assign_res = client.post(
            f"/api/reports/{report_id}/assign-unassigned",
            json={
                "unassigned_id": uid1,
                "target_organ_key": "liver",
                "expected_revision_number": current_rev,
            },
        )
        assert assign_res.status_code == 200
        current_rev = assign_res.json()["revision_number"]
        _assert_latest_revision_attribution(client, report_id, current_rev, display_name)

        if len(unassigned) >= 2:
            uid2 = unassigned[1]["id"]
            stale_excl = client.post(
                f"/api/reports/{report_id}/exclude-unassigned",
                json={
                    "unassigned_id": uid2,
                    "exclusion_reason": "Clinically insignificant artifact",
                    "expected_revision_number": current_rev - 1,
                },
            )
            assert stale_excl.status_code == 409

            excl_res = client.post(
                f"/api/reports/{report_id}/exclude-unassigned",
                json={
                    "unassigned_id": uid2,
                    "exclusion_reason": "Clinically insignificant artifact",
                    "expected_revision_number": current_rev,
                },
            )
            assert excl_res.status_code == 200
            current_rev = excl_res.json()["revision_number"]

    # Exclude all remaining unassigned findings so review sign-off succeeds cleanly
    latest_rep = client.get(f"/api/reports/{report_id}").json()
    for item in (latest_rep.get("structured_findings") or {}).get("unassigned_findings") or []:
        if not item.get("is_resolved"):
            excl_rest = client.post(
                f"/api/reports/{report_id}/exclude-unassigned",
                json={
                    "unassigned_id": item["id"],
                    "exclusion_reason": "Reviewed and excluded",
                    "expected_revision_number": current_rev,
                },
            )
            assert excl_rest.status_code == 200
            current_rev = excl_rest.json()["revision_number"]

    # OCR confirm concurrency + attribution
    stale_ocr = client.post(
        f"/api/reports/{report_id}/ocr/confirm",
        json={
            "source_document_id": "doc-ocr-test",
            "items": [],
            "expected_revision_number": current_rev - 1,
        },
    )
    assert stale_ocr.status_code == 409

    ocr_res = client.post(
        f"/api/reports/{report_id}/ocr/confirm",
        json={
            "source_document_id": "doc-ocr-test",
            "items": [],
            "expected_revision_number": current_rev,
        },
    )
    assert ocr_res.status_code == 200
    current_rev = ocr_res.json()["revision_number"]
    _assert_latest_revision_attribution(client, report_id, current_rev, display_name)

    # Review + Revert Draft concurrency + attribution
    stale_review = client.post(
        f"/api/reports/{report_id}/review",
        json={
            "reviewed_by": display_name,
            "acknowledge_unresolved": False,
            "expected_revision_number": current_rev - 1,
        },
    )
    assert stale_review.status_code == 409

    review_res = client.post(
        f"/api/reports/{report_id}/review",
        json={
            "reviewed_by": display_name,
            "acknowledge_unresolved": False,
            "expected_revision_number": current_rev,
        },
    )
    assert review_res.status_code == 200
    current_rev = review_res.json()["revision_number"]

    stale_revert = client.post(
        f"/api/reports/{report_id}/revert-draft",
        json={"expected_revision_number": current_rev - 1},
    )
    assert stale_revert.status_code == 409

    revert_res = client.post(
        f"/api/reports/{report_id}/revert-draft",
        json={"expected_revision_number": current_rev},
    )
    assert revert_res.status_code == 200
    current_rev = revert_res.json()["revision_number"]
    _assert_latest_revision_attribution(client, report_id, current_rev, display_name)


def test_p1_repository_atomic_revision_check():
    with get_db() as conn:
        rep = ReportRepository.create(conn, {"template_id": "usg-abdomen-pelvis-male"}, changed_by="Dr. Test")
        with pytest.raises(ValueError, match="Concurrency conflict"):
            ReportRepository.update(
                conn,
                rep["id"],
                {"impression": "Stale", "expected_revision_number": 99},
                changed_by="Dr. Test",
            )
        with pytest.raises(ValueError, match="Concurrency conflict"):
            ReportRepository.mark_reviewed(
                conn,
                rep["id"],
                reviewed_by="Dr. Test",
                expected_revision_number=99,
            )
        with pytest.raises(ValueError, match="Concurrency conflict"):
            ReportRepository.revert_to_draft(
                conn,
                rep["id"],
                changed_by="Dr. Test",
                expected_revision_number=99,
            )


def test_p2_backup_test_restore_rejects_path_traversal(admin_client):
    traversal_payloads = [
        "../sonovoice.db",
        "..\\sonovoice.db",
        "subdir/evil.db",
        "subdir\\evil.db",
        "C:/Windows/win.ini",
        "/etc/passwd",
        "..",
        ".",
        "not_a_database.txt",
        "../../data/backups/test.db",
    ]
    for payload in traversal_payloads:
        res = admin_client.post("/api/backups/test-restore", params={"filename": payload})
        assert res.status_code == 400, f"Expected 400 for payload {payload!r}, got {res.status_code}: {res.text}"

    create_res = admin_client.post("/api/backups")
    assert create_res.status_code == 200
    backup_name = create_res.json()["backup_filename"]

    ok_res = admin_client.post("/api/backups/test-restore", params={"filename": backup_name})
    assert ok_res.status_code == 200
    assert ok_res.json().get("status") == "success"

    # Confirm no leftover temp_restore files inside BACKUP_DIR
    leftovers = list(Path(settings.BACKUP_DIR).glob("temp_restore_*"))
    assert leftovers == []


def test_p3_settings_derived_paths_override(tmp_path, monkeypatch):
    real_db = (Path(settings.BASE_DIR) / "data" / "sonovoice.db").resolve()
    custom_data = tmp_path / "portable_data"
    s_data = Settings(DATA_DIR=str(custom_data))
    assert Path(s_data.AUDIO_DIR) == (custom_data / "audio").resolve()
    assert Path(s_data.OCR_UPLOAD_DIR) == (custom_data / "ocr_uploads").resolve()
    assert Path(s_data.BACKUP_DIR) == (custom_data / "backups").resolve()
    assert Path(s_data.EXPORT_DIR) == (custom_data / "exports").resolve()
    assert Path(s_data.DATABASE_PATH) == (custom_data / "sonovoice.db").resolve()
    assert Path(s_data.DATABASE_PATH).resolve() != real_db
    assert Path(s_data.CONFIG_DIR) == (custom_data / "config").resolve()
    assert Path(s_data.AUTH_SECRET_FILE) == (custom_data / "config" / "auth_secret.key").resolve()
    assert Path(s_data.OCR_ALIASES_FILE) == (custom_data / "config" / "ocr_aliases.json").resolve()

    custom_base = tmp_path / "portable_root"
    s_base = Settings(BASE_DIR=str(custom_base))
    assert Path(s_base.DATA_DIR) == (custom_base / "data").resolve()
    assert Path(s_base.MODELS_DIR) == (custom_base / "models" / "whisper").resolve()
    assert Path(s_base.REFERENCES_DIR) == (custom_base / "references").resolve()
    assert Path(s_base.TEMPLATE_UPLOADS_DIR) == (custom_base / "uploads" / "templates").resolve()
    assert Path(s_base.DATABASE_PATH).resolve() != real_db

    # Verify environment overrides propagate cleanly without falling back to real database
    env_data = tmp_path / "env_data"
    monkeypatch.setenv("SONOVOICE_DATA_DIR", str(env_data))
    s_env = Settings()
    assert Path(s_env.DATABASE_PATH) == (env_data / "sonovoice.db").resolve()
    assert Path(s_env.DATABASE_PATH).resolve() != real_db


def test_p4_audio_stream_media_type(client):
    create_res = client.post("/api/reports", json={"template_id": "usg-abdomen-pelvis-male"})
    report_id = create_res.json()["id"]

    rec_webm = AudioStorageService.save_audio_file(
        report_id=report_id,
        file_bytes=b"\x1a\x45\xdf\xa3dummy_webm",
        original_filename="take_2.webm",
    )
    res_webm = client.get(f"/api/audio/{rec_webm['id']}")
    assert res_webm.status_code == 200
    assert "audio/webm" in res_webm.headers["content-type"].lower()

    rec_wav = AudioStorageService.save_audio_file(
        report_id=report_id,
        file_bytes=b"RIFF\x00\x00\x00\x00WAVE",
        original_filename="take_1.wav",
    )
    res_wav = client.get(f"/api/audio/{rec_wav['id']}")
    assert res_wav.status_code == 200
    assert "audio/wav" in res_wav.headers["content-type"].lower()


@pytest.mark.anyio
async def test_p8_bounded_upload_aborts_early():
    class _FakeUpload:
        def __init__(self, total_chunks: int, chunk_bytes: int):
            self.remaining = total_chunks
            self.chunk_bytes = chunk_bytes
            self.read_calls = 0
            self.closed = False

        async def read(self, n: int = -1):
            self.read_calls += 1
            if self.remaining <= 0:
                return b""
            self.remaining -= 1
            return b"a" * self.chunk_bytes

        async def close(self):
            self.closed = True

    fake_big = _FakeUpload(total_chunks=20, chunk_bytes=1024 * 1024)  # 20 MB stream
    with pytest.raises(HTTPException) as exc_info:
        await _read_upload_bounded(fake_big, max_bytes=3 * 1024 * 1024, label="DOCX template")
    assert exc_info.value.status_code == 413
    assert fake_big.read_calls == 4  # aborted at chunk 4 without reading remaining 16 MB
    assert fake_big.closed is True


def test_pdf_export_uses_isolated_edge_profile_and_cleans_up(monkeypatch):
    from backend.app.export.pdf_service import PDFExportService
    import subprocess

    captured_cmds = []
    real_popen = subprocess.Popen

    def spy_popen(cmd, *args, **kwargs):
        captured_cmds.append(list(cmd))
        return real_popen(cmd, *args, **kwargs)

    if not PDFExportService.is_available():
        pytest.skip("Microsoft Edge is not installed on this host")

    monkeypatch.setattr(subprocess, "Popen", spy_popen)
    sample_report = {
        "report_number": "RPT-EDGE-ISO-1",
        "template_id": "usg-abdomen-pelvis-male",
        "report_date": "2026-11-30",
        "referral_doctor": "Dr. Isolated Profile",
        "is_reviewed": False,
        "patient_snapshot": {
            "patient_id": "PT-EDGE-1",
            "full_name": "Fictional Edge Test",
            "age_years": 40,
            "gender": "Male",
        },
        "structured_findings": {
            "template_id": "usg-abdomen-pelvis-male",
            "sections": [
                {"key": "liver", "title": "Liver", "is_present": True, "text": "Normal size and echotexture."}
            ],
            "impression": "Normal scan.",
        },
    }
    pdf_bytes = PDFExportService.generate_pdf(sample_report)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(captured_cmds) == 1
    user_data_args = [arg for arg in captured_cmds[0] if arg.startswith("--user-data-dir=")]
    assert len(user_data_args) == 1
    profile_path = Path(user_data_args[0].split("=", 1)[1])
    assert "sonoaxis_edge_profile_" in profile_path.name
    assert not profile_path.exists(), f"Expected temporary Edge profile {profile_path} to be cleaned up"


def test_pdf_export_recovers_if_browser_teardown_stalls_after_pdf_write(monkeypatch, tmp_path):
    """If Edge completes writing a valid PDF file but stalls during exit, recover cleanly instead of hanging."""
    import sys
    import subprocess
    from backend.app.export.pdf_service import PDFExportService

    helper_script = tmp_path / "fake_edge_stall.py"
    helper_script.write_text(
        "import sys, time\n"
        "pdf_path = next(a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--print-to-pdf='))\n"
        "payload = b'%PDF-1.4\\n1 0 obj<<>>endobj\\n%%EOF\\n'\n"
        "open(pdf_path, 'wb').write(payload)\n"
        "sys.stderr.write(f'{len(payload)} bytes written to file {pdf_path}\\n')\n"
        "sys.stderr.flush()\n"
        "time.sleep(30)\n",
        encoding="utf-8",
    )

    real_popen = subprocess.Popen

    def fake_popen(cmd, *args, **kwargs):
        forwarded = [sys.executable, str(helper_script), *cmd[1:]]
        return real_popen(forwarded, *args, **kwargs)

    monkeypatch.setattr(PDFExportService, "get_edge_path", classmethod(lambda cls: sys.executable))
    monkeypatch.setattr(subprocess, "Popen", fake_popen)

    sample_report = {
        "report_number": "RPT-EDGE-STALL-1",
        "template_id": "usg-abdomen-pelvis-male",
        "report_date": "2026-11-30",
        "is_reviewed": False,
        "patient_snapshot": {"patient_id": "PT-STALL", "full_name": "Stall Recovery Test", "age_years": 35, "gender": "Male"},
        "structured_findings": {"template_id": "usg-abdomen-pelvis-male", "sections": [], "impression": None},
    }
    pdf_bytes = PDFExportService.generate_pdf(sample_report, timeout_seconds=15)
    assert pdf_bytes.startswith(b"%PDF-")
    assert b"%%EOF" in pdf_bytes
