"""Logging engine: Loguru + Rich console + DuckDB persistence."""

import atexit
from pathlib import Path

import duckdb
from loguru import logger
from rich.console import Console
from rich.logging import RichHandler

from log_analyzer.classes import AppSettings

console = Console()

_duckdb_conn: duckdb.DuckDBPyConnection | None = None


def _get_duckdb_conn(db_path: str) -> duckdb.DuckDBPyConnection:
    """Get or create the module-level DuckDB connection.

    Args:
        db_path: Path to the DuckDB database file.

    Returns:
        Active DuckDB connection.
    """
    global _duckdb_conn
    if _duckdb_conn is None:
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        _duckdb_conn = duckdb.connect(db_path)
        _duckdb_conn.execute("""
            CREATE TABLE IF NOT EXISTS app_logs (
                timestamp TIMESTAMPTZ,
                level     VARCHAR,
                module    VARCHAR,
                function  VARCHAR,
                line      INTEGER,
                message   VARCHAR
            )
        """)
    return _duckdb_conn


def _close_duckdb() -> None:
    """Close the DuckDB connection at exit."""
    global _duckdb_conn
    if _duckdb_conn is not None:
        _duckdb_conn.close()
        _duckdb_conn = None


def _make_duckdb_sink(db_path: str):
    """Create a loguru sink function that writes to DuckDB.

    Args:
        db_path: Path to the DuckDB database file.

    Returns:
        A callable sink for loguru.
    """

    def sink(message) -> None:
        record = message.record
        conn = _get_duckdb_conn(db_path)
        conn.execute(
            "INSERT INTO app_logs VALUES (?, ?, ?, ?, ?, ?)",
            [
                record["time"].isoformat(),
                record["level"].name,
                record["module"],
                record["function"],
                record["line"],
                record["message"].strip(),
            ],
        )

    return sink


def setup_logging(settings: AppSettings) -> None:
    """Configure loguru with Rich console output and DuckDB persistence.

    Args:
        settings: Application settings with log_level and duckdb_log_path.
    """
    logger.remove()

    logger.add(
        RichHandler(
            console=console,
            rich_tracebacks=True,
            markup=True,
            show_path=False,
        ),
        format="{message}",
        level=settings.log_level,
    )

    logger.add(
        _make_duckdb_sink(settings.duckdb_log_path),
        level="DEBUG",
        format="{message}",
    )

    atexit.register(_close_duckdb)
    logger.debug("Logging initialized — DuckDB sink: {}", settings.duckdb_log_path)
