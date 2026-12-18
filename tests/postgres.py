"""A disposable PostgreSQL server for tests.

Uses `ADRENALINE_TEST_DATABASE_URL` when set (CI service containers, a shared
dev database). Otherwise starts a throwaway cluster from the local PostgreSQL
binaries, so integration tests need neither Docker nor a running server.
"""

import glob
import os
import shutil
import socket
import subprocess
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

URL_VARIABLE = "ADRENALINE_TEST_DATABASE_URL"


def _find_pg_bin() -> Path | None:
    on_path = shutil.which("pg_ctl")
    if on_path:
        return Path(on_path).parent
    candidates = sorted(glob.glob("/usr/lib/postgresql/*/bin/pg_ctl"), reverse=True)
    candidates += sorted(glob.glob("/opt/homebrew/opt/postgresql*/bin/pg_ctl"), reverse=True)
    return Path(candidates[0]).parent if candidates else None


def unavailable_reason() -> str | None:
    if os.environ.get(URL_VARIABLE) or _find_pg_bin():
        return None
    return f"needs {URL_VARIABLE} or local PostgreSQL binaries (pg_ctl, initdb)"


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@contextmanager
def postgres_url() -> Generator[str]:
    """Yield a SQLAlchemy URL for an empty database that is dropped afterwards."""
    if url := os.environ.get(URL_VARIABLE):
        yield url
        return
    bin_dir = _find_pg_bin()
    if bin_dir is None:
        raise RuntimeError(unavailable_reason())
    with tempfile.TemporaryDirectory(prefix="adrenaline-pg-") as tmp:
        data, port = Path(tmp) / "data", _free_port()
        subprocess.run(
            [bin_dir / "initdb", "-D", data, "-U", "postgres", "--auth=trust", "-E", "UTF8"],
            check=True,
            capture_output=True,
        )
        options = f"-k '' -p {port} -c listen_addresses=127.0.0.1 -c fsync=off"
        subprocess.run(
            [bin_dir / "pg_ctl", "-D", data, "-o", options, "-l", Path(tmp) / "log", "-w", "start"],
            check=True,
            capture_output=True,
        )
        try:
            yield f"postgresql+psycopg://postgres@127.0.0.1:{port}/postgres"
        finally:
            subprocess.run(
                [bin_dir / "pg_ctl", "-D", data, "-m", "immediate", "stop"],
                check=False,
                capture_output=True,
            )
