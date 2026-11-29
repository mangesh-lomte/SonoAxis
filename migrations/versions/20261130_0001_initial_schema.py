"""Create the complete SonoAxis schema for PostgreSQL and disposable SQLite."""

from alembic import op
import sqlalchemy as sa

revision = "20261130_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("schema_version", sa.Column("version", sa.Integer(), primary_key=True), sa.Column("applied_at", sa.Text(), nullable=False))
    op.create_table(
        "patients",
        sa.Column("id", sa.Text(), primary_key=True), sa.Column("patient_id", sa.Text(), nullable=False, unique=True),
        sa.Column("full_name", sa.Text(), nullable=False), sa.Column("age_years", sa.Integer()), sa.Column("gender", sa.Text()),
        sa.Column("contact_number", sa.Text()), sa.Column("clinical_notes", sa.Text()), sa.Column("created_by_user_id", sa.Text()),
        sa.Column("created_at", sa.Text(), nullable=False), sa.Column("updated_at", sa.Text(), nullable=False),
    )
    op.create_table(
        "examination_templates",
        sa.Column("id", sa.Text(), primary_key=True), sa.Column("name", sa.Text(), nullable=False),
        sa.Column("gender", sa.Text(), nullable=False), sa.Column("examination_type", sa.Text(), nullable=False),
        sa.Column("canonical_sections", sa.Text(), nullable=False), sa.Column("version", sa.Integer(), server_default="1"),
        sa.Column("created_at", sa.Text(), nullable=False), sa.Column("category", sa.Text(), server_default="abdomen_pelvis"),
        sa.Column("laterality", sa.Text(), server_default="not_applicable"), sa.Column("file_name", sa.Text()), sa.Column("file_path", sa.Text()),
        sa.Column("status", sa.Text(), server_default="APPROVED"), sa.Column("table_type", sa.Text(), server_default="none"),
        sa.Column("table_config_json", sa.Text()), sa.Column("repeatable_config_json", sa.Text()), sa.Column("approved_by", sa.Text()),
        sa.Column("approved_at", sa.Text()), sa.Column("is_built_in", sa.Integer(), server_default="0"),
        sa.Column("is_shared", sa.Integer(), server_default="0"), sa.Column("created_by_user_id", sa.Text()),
        sa.Column("created_by_name", sa.Text()), sa.Column("updated_at", sa.Text()), sa.Column("doc_structure_json", sa.Text()),
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Text(), primary_key=True), sa.Column("username", sa.Text(), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False), sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("credentials", sa.Text()), sa.Column("designation", sa.Text()), sa.Column("role", sa.Text(), nullable=False, server_default="Radiologist"),
        sa.Column("department", sa.Text()), sa.Column("email", sa.Text()), sa.Column("is_active", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_demo", sa.Integer(), nullable=False, server_default="0"), sa.Column("created_at", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.Text(), nullable=False), sa.Column("last_login_at", sa.Text()),
        sa.CheckConstraint("role IN ('Radiologist', 'Administrator')", name="ck_users_role"),
    )
    op.create_table(
        "reports",
        sa.Column("id", sa.Text(), primary_key=True), sa.Column("patient_id", sa.Text(), sa.ForeignKey("patients.id", ondelete="SET NULL")),
        sa.Column("template_id", sa.Text(), sa.ForeignKey("examination_templates.id"), nullable=False), sa.Column("report_number", sa.Text()),
        sa.Column("report_date", sa.Text(), nullable=False), sa.Column("referral_doctor", sa.Text()), sa.Column("status", sa.Text(), nullable=False, server_default="DRAFT"),
        sa.Column("patient_snapshot", sa.Text()), sa.Column("original_transcript", sa.Text()), sa.Column("edited_transcript", sa.Text()),
        sa.Column("structured_findings", sa.Text()), sa.Column("impression", sa.Text()), sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_reviewed", sa.Integer(), nullable=False, server_default="0"), sa.Column("reviewed_by", sa.Text()), sa.Column("reviewed_at", sa.Text()),
        sa.Column("created_by_user_id", sa.Text()),
        sa.Column("created_at", sa.Text(), nullable=False), sa.Column("updated_at", sa.Text(), nullable=False),
        sa.CheckConstraint("status IN ('DRAFT', 'REVIEWED')", name="ck_reports_status"),
    )
    op.create_table(
        "user_sessions", sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("user_id", sa.Text(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True), sa.Column("csrf_token", sa.Text()),
        sa.Column("created_at", sa.Text(), nullable=False), sa.Column("expires_at", sa.Text(), nullable=False),
        sa.Column("revoked", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "audio_recordings", sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("report_id", sa.Text(), sa.ForeignKey("reports.id", ondelete="CASCADE")), sa.Column("file_path", sa.Text(), nullable=False),
        sa.Column("filename", sa.Text(), nullable=False), sa.Column("mime_type", sa.Text()), sa.Column("file_size", sa.Integer()),
        sa.Column("duration_seconds", sa.Float()), sa.Column("recorded_at", sa.Text(), nullable=False), sa.Column("transcription_model", sa.Text()),
        sa.Column("transcription_status", sa.Text(), server_default="completed"), sa.Column("retention_policy", sa.Text(), server_default="retain"),
    )
    op.create_table(
        "structured_findings", sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("report_id", sa.Text(), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("organ_key", sa.Text(), nullable=False), sa.Column("current_text", sa.Text(), nullable=False), sa.Column("source_text", sa.Text()),
        sa.Column("measurements_json", sa.Text()), sa.Column("laterality", sa.Text()), sa.Column("is_negation", sa.Integer(), server_default="0"),
        sa.Column("is_uncertain", sa.Integer(), server_default="0"), sa.Column("review_flags_json", sa.Text()), sa.Column("char_start", sa.Integer()),
        sa.Column("char_end", sa.Integer()), sa.Column("audio_timestamp_start", sa.Float()), sa.Column("audio_timestamp_end", sa.Float()),
        sa.Column("is_superseded", sa.Integer(), server_default="0"), sa.Column("superseded_by_id", sa.Text()),
        sa.Column("created_at", sa.Text(), nullable=False), sa.Column("updated_at", sa.Text(), nullable=False),
    )
    op.create_table(
        "unassigned_findings", sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("report_id", sa.Text(), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("raw_text", sa.Text(), nullable=False), sa.Column("reason", sa.Text(), nullable=False), sa.Column("suggested_organs_json", sa.Text()),
        sa.Column("is_resolved", sa.Integer(), server_default="0"), sa.Column("resolved_organ_key", sa.Text()), sa.Column("created_at", sa.Text(), nullable=False),
    )
    op.create_table(
        "report_revisions", sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("report_id", sa.Text(), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False), sa.Column("change_type", sa.Text(), nullable=False),
        sa.Column("report_snapshot", sa.Text(), nullable=False), sa.Column("changed_by", sa.Text(), server_default="clinician"),
        sa.Column("is_reviewed", sa.Integer(), server_default="0"), sa.Column("created_at", sa.Text(), nullable=False),
        sa.UniqueConstraint("report_id", "revision_number", name="uq_report_revision_number"),
    )
    op.create_table("app_settings", sa.Column("key", sa.Text(), primary_key=True), sa.Column("value", sa.Text(), nullable=False), sa.Column("description", sa.Text()), sa.Column("updated_at", sa.Text(), nullable=False))
    op.create_table("login_attempts", sa.Column("id", sa.Text(), primary_key=True), sa.Column("client_key_hash", sa.Text(), nullable=False), sa.Column("attempted_at", sa.Text(), nullable=False))

    for name, table, columns in (
        ("idx_patients_patient_id", "patients", ["patient_id"]), ("idx_patients_full_name", "patients", ["full_name"]),
        ("idx_reports_patient_id", "reports", ["patient_id"]), ("idx_reports_status", "reports", ["status"]),
        ("idx_reports_template_id", "reports", ["template_id"]), ("idx_reports_report_date", "reports", ["report_date"]),
        ("idx_findings_report_organ", "structured_findings", ["report_id", "organ_key"]),
        ("idx_revisions_report", "report_revisions", ["report_id", "revision_number"]),
        ("idx_audio_report", "audio_recordings", ["report_id"]), ("idx_users_username", "users", ["username"]),
        ("idx_sessions_token", "user_sessions", ["token_hash"]),
        ("idx_login_attempts_key_time", "login_attempts", ["client_key_hash", "attempted_at"]),
    ):
        op.create_index(name, table, columns)
    op.execute("INSERT INTO schema_version (version, applied_at) VALUES (2, CAST(CURRENT_TIMESTAMP AS TEXT))")


def downgrade() -> None:
    for table in (
        "login_attempts", "app_settings", "report_revisions", "unassigned_findings", "structured_findings",
        "audio_recordings", "user_sessions", "reports", "users", "examination_templates", "patients", "schema_version",
    ):
        op.drop_table(table)
