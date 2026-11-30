import os
import sqlite3
import logging
from contextlib import contextmanager
from typing import Any, Generator, Iterator, Mapping, Optional
from backend.app.core.config import settings

logger = logging.getLogger("sonovoice.db")

def configure_connection(conn: sqlite3.Connection) -> sqlite3.Connection:
    """
    Applies production SQLite pragmas:
    - Enforce foreign key constraints
    - Enable Write-Ahead Logging (WAL) for concurrency
    - Set busy timeout to prevent locking errors under load
    - Return rows as dictionary-like Row objects
    """
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


class CompatRow(Mapping[str, Any]):
    """Mapping row that also preserves sqlite3.Row-style numeric access."""

    def __init__(self, values: Mapping[str, Any]):
        self._values = dict(values)

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self._values.values())[key]
        return self._values[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)


def _translate_qmark(sql: str) -> str:
    """Translate DB-API qmark placeholders without touching quoted literals."""
    out = []
    quoted: Optional[str] = None
    index = 0
    while index < len(sql):
        char = sql[index]
        if quoted:
            out.append(char)
            if char == quoted:
                if index + 1 < len(sql) and sql[index + 1] == quoted:
                    out.append(sql[index + 1])
                    index += 1
                else:
                    quoted = None
        elif char in ("'", '"'):
            quoted = char
            out.append(char)
        elif char == "?":
            out.append("%s")
        else:
            out.append(char)
        index += 1
    return "".join(out)


class PostgresCursorAdapter:
    def __init__(self, cursor):
        self._cursor = cursor

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    def fetchone(self):
        row = self._cursor.fetchone()
        return CompatRow(row) if row is not None else None

    def fetchall(self):
        return [CompatRow(row) for row in self._cursor.fetchall()]

    def __iter__(self):
        for row in self._cursor:
            yield CompatRow(row)


class PostgresConnectionAdapter:
    """Small DB-API compatibility layer preserving existing repository calls."""

    backend = "postgresql"

    def __init__(self, connection):
        self._connection = connection

    def execute(self, sql: str, params=()):
        cursor = self._connection.execute(_translate_qmark(sql), params)
        return PostgresCursorAdapter(cursor)

    def commit(self) -> None:
        self._connection.commit()

    def rollback(self) -> None:
        self._connection.rollback()

    def close(self) -> None:
        self._connection.close()


def get_database_backend(db_path: Optional[str] = None) -> str:
    # Explicit paths are used heavily by isolated tests and always mean SQLite.
    return "sqlite" if db_path is not None else settings.DATABASE_BACKEND

def get_db_connection(db_path: Optional[str] = None):
    """
    Creates and returns a single configured SQLite connection.
    Caller is responsible for closing.
    """
    backend = get_database_backend(db_path)
    if backend == "sqlite":
        path = db_path or settings.DATABASE_PATH
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        conn = sqlite3.connect(path, timeout=10.0, check_same_thread=False)
        return configure_connection(conn)

    if not settings.DATABASE_URL:
        raise RuntimeError("SONOVOICE_DATABASE_URL is required for the PostgreSQL backend.")
    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        raise RuntimeError(
            "PostgreSQL backend requires the 'psycopg' package; install project requirements."
        ) from exc
    psycopg_url = settings.DATABASE_URL.replace("postgresql+psycopg://", "postgresql://", 1)
    return PostgresConnectionAdapter(psycopg.connect(psycopg_url, row_factory=dict_row))

@contextmanager
def get_db(db_path: Optional[str] = None) -> Generator[Any, None, None]:
    """
    Transactional context manager for database operations.
    Automatically commits on success and rolls back on exception.
    """
    conn = get_db_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error("Database transaction rolled back (%s).", type(e).__name__)
        raise
    finally:
        conn.close()

def get_db_dep() -> Generator[sqlite3.Connection, None, None]:
    """
    FastAPI dependency that yields a managed database connection.
    """
    with get_db() as conn:
        yield conn
