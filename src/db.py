"""SQLite Metadata & Delta Sync State Registry manager (data/registry.db)."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
INIT_SQL_PATH = Path(__file__).resolve().parent / "init_db.sql"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "registry.db"
REQUIRED_TABLES: tuple[str, ...] = ("promotions", "chunk_states", "sync_logs")


def resolve_db_path(db_path: Path | None = None) -> Path:
    """Resolve the SQLite database path from explicit argument, env var, or default."""
    if db_path is not None:
        return Path(db_path)

    env_path = os.getenv("SQLITE_DB_PATH")
    if env_path:
        candidate = Path(env_path)
        return candidate if candidate.is_absolute() else PROJECT_ROOT / candidate

    return DEFAULT_DB_PATH


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys enabled and dict-like row access."""
    target_path = resolve_db_path(db_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(target_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(
    db_path: Path | None = None,
    sql_path: Path = INIT_SQL_PATH,
) -> Path:
    """Initialize or verify the SQLite registry database using src/init_db.sql."""
    target_path = resolve_db_path(db_path)
    ddl_sql = sql_path.read_text(encoding="utf-8")

    with get_connection(target_path) as conn:
        conn.executescript(ddl_sql)
        conn.commit()

    return target_path


def verify_db_schema(db_path: Path | None = None) -> dict[str, list[str]]:
    """Verify that all required tables exist and return their column definitions."""
    target_path = resolve_db_path(db_path)
    if not target_path.exists():
        raise FileNotFoundError(f"SQLite database not found: {target_path}")

    table_columns: dict[str, list[str]] = {}
    with get_connection(target_path) as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        ).fetchall()
        existing_tables = {row["name"] for row in rows}

        missing = [t for t in REQUIRED_TABLES if t not in existing_tables]
        if missing:
            raise RuntimeError(
                f"Missing required SQLite tables in {target_path}: {', '.join(missing)}"
            )

        for table in REQUIRED_TABLES:
            col_rows = conn.execute(f"PRAGMA table_info({table});").fetchall()
            table_columns[table] = [row["name"] for row in col_rows]

    return table_columns


if __name__ == "__main__":
    db_file = init_db()
    schema_summary = verify_db_schema(db_file)

    print(f"[OK] SQLite registry initialized at: {db_file}")
    print(f"[OK] Verified tables ({len(schema_summary)}/{len(REQUIRED_TABLES)}):")
    for table_name, columns in schema_summary.items():
        print(f"  - {table_name} ({len(columns)} columns): {', '.join(columns)}")
