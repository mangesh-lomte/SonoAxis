# SonoAxis database migrations

The workstation default remains SQLite and is initialized by the application for backward compatibility. PostgreSQL deployments must set both `SONOVOICE_DATABASE_BACKEND=postgresql` and a private `SONOVOICE_DATABASE_URL`, then run `alembic upgrade head` before starting the service.

Use only a disposable database while validating migrations. Alembic reads the URL from the environment; no credential belongs in `alembic.ini`. The initial revision is reversible and is also runnable against a disposable SQLite URL for migration-logic testing.

Examples:

```bash
export SONOVOICE_DATABASE_URL='postgresql+psycopg://sonoaxis_app:REDACTED@127.0.0.1:5432/sonoaxis_test'
alembic upgrade head
alembic downgrade base
```
