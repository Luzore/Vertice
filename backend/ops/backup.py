"""Daily backups of the database (ROADMAP section 15).

One compressed copy per market day, ``vertice-AAAA-MM-DD.db.gz``, of which the newest
14 are kept. The copy uses SQLite's online backup, so it is consistent even while the
API and the worker keep writing, and it is checked with ``PRAGMA integrity_check``
before it replaces anything. A copy is written to a temporary name and renamed at the
end: a backup interrupted halfway never looks like a good one.

    python -m ops.backup now          # the backup of today (or --date AAAA-MM-DD)
    python -m ops.backup list         # the backups there are, newest first
    python -m ops.backup restore FILE --yes

Restoring replaces the database: stop the API and the worker first. The current
database is kept beside it as ``vertice.db.antes-de-restaurar-<hora>``.
"""

from __future__ import annotations

import argparse
import contextlib
import gzip
import os
import re
import shutil
import sqlite3
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy.engine import make_url

from core import clock, settings
from core.logging import get_logger

log = get_logger(__name__)

PATTERN = re.compile(r"^vertice-(\d{4}-\d{2}-\d{2})\.db\.gz$")
CHUNK = 1024 * 1024


class BackupError(RuntimeError):
    """A backup that could not be made or a restore that could not be done."""


@dataclass(frozen=True)
class Backup:
    day: date
    path: Path
    size_bytes: int

    @property
    def size_label(self) -> str:
        if self.size_bytes < 1024 * 1024:
            return f"{max(self.size_bytes / 1024, 1):,.0f} KB"
        return f"{self.size_bytes / 1024 / 1024:,.1f} MB"


def backups_dir(url: str | None = None) -> Path:
    """Beside the database: ``data/backups`` with the default configuration."""
    return database_path(url).parent / "backups"


def database_path(url: str | None = None) -> Path:
    """The file of the configured SQLite database."""
    parsed = make_url(url or settings.database_url())
    if parsed.get_backend_name() != "sqlite" or not parsed.database:
        raise BackupError("los respaldos solo saben copiar una base SQLite")
    if parsed.database == ":memory:":
        raise BackupError("una base en memoria no se puede respaldar")
    return Path(parsed.database)


def name_for(day: date) -> str:
    return f"vertice-{day.isoformat()}.db.gz"


def existing(directory: Path | None = None) -> list[Backup]:
    """The backups in ``directory``, newest first. Files with other names are ignored."""
    directory = directory or backups_dir()
    if not directory.is_dir():
        return []
    found = []
    for path in directory.iterdir():
        match = PATTERN.match(path.name)
        if match and path.is_file():
            found.append(Backup(date.fromisoformat(match.group(1)), path, path.stat().st_size))
    return sorted(found, key=lambda backup: backup.day, reverse=True)


def _check(path: Path) -> None:
    try:
        with contextlib.closing(sqlite3.connect(path)) as connection:
            result = connection.execute("PRAGMA integrity_check").fetchone()[0]
    except sqlite3.DatabaseError as error:
        raise BackupError(f"la copia no es una base SQLite válida: {error}") from error
    if result != "ok":
        raise BackupError(f"la copia no pasó la revisión de integridad: {result}")


def make_backup(
    *,
    day: date | None = None,
    url: str | None = None,
    directory: Path | None = None,
    keep: int = 14,
) -> Backup:
    """Copy the database to ``vertice-<day>.db.gz`` and keep the newest ``keep`` copies.

    Making the backup of a day again replaces it with a fresh copy."""
    if keep < 1:
        raise BackupError("hay que conservar al menos un respaldo")
    source = database_path(url)
    if not source.exists():
        raise BackupError(f"no existe la base {source}")
    day = day or clock.market_date(clock.now())
    directory = directory or backups_dir(url)
    directory.mkdir(parents=True, exist_ok=True)
    raw = directory / f".{name_for(day)}.copia"
    packed = directory / f".{name_for(day)}.parcial"
    target = directory / name_for(day)
    try:
        # SQLite's online backup: a consistent snapshot while others keep writing.
        with (
            contextlib.closing(sqlite3.connect(source)) as origin,
            contextlib.closing(sqlite3.connect(raw)) as copy,
        ):
            origin.backup(copy)
        _check(raw)
        with raw.open("rb") as plain, gzip.open(packed, "wb", compresslevel=6) as zipped:
            shutil.copyfileobj(plain, zipped, CHUNK)
        os.replace(packed, target)
    finally:
        for leftover in (raw, packed):
            leftover.unlink(missing_ok=True)
    for old in existing(directory)[keep:]:
        old.path.unlink(missing_ok=True)
    backup = Backup(day, target, target.stat().st_size)
    log.info("backup_done", file=target.name, size=backup.size_label, kept=keep)
    return backup


def restore(file: Path, *, url: str | None = None) -> Path:
    """Put a backup in place of the database. The current one is moved aside first.

    Returns where the previous database was left."""
    target = database_path(url)
    if not file.exists():
        raise BackupError(f"no existe el respaldo {file}")
    staging = target.with_name(f"{target.name}.restaurando")
    with gzip.open(file, "rb") as zipped, staging.open("wb") as plain:
        shutil.copyfileobj(zipped, plain, CHUNK)
    try:
        _check(staging)
    except Exception:
        staging.unlink(missing_ok=True)
        raise
    stamp = clock.now().strftime("%Y%m%d-%H%M%S")  # UTC
    previous = target.with_name(f"{target.name}.antes-de-restaurar-{stamp}")
    if target.exists():
        os.replace(target, previous)
    for suffix in ("-wal", "-shm"):  # the journal of the old database must not be replayed
        journal = target.with_name(target.name + suffix)
        if journal.exists():
            os.replace(journal, previous.with_name(previous.name + suffix))
    os.replace(staging, target)
    log.info("backup_restored", file=file.name, previous=previous.name)
    return previous


def main(argv: list[str] | None = None) -> int:
    from core.logging import configure_logging

    parser = argparse.ArgumentParser(
        prog="python -m ops.backup", description="Respaldos diarios de la base de datos."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    now = commands.add_parser("now", help="hace el respaldo de hoy")
    now.add_argument("--date", type=date.fromisoformat, default=None, metavar="AAAA-MM-DD")
    commands.add_parser("list", help="muestra los respaldos, del más nuevo al más viejo")
    back = commands.add_parser("restore", help="pone un respaldo en lugar de la base")
    back.add_argument("file", type=Path)
    back.add_argument(
        "--yes", action="store_true", help="confirma que la API y el worker están detenidos"
    )
    args = parser.parse_args(argv)
    configure_logging("WARNING", stream=sys.stderr)
    try:
        if args.command == "now":
            keep = settings.get_config().ops.backup_keep
            backup = make_backup(day=args.date, keep=keep)
            print(f"Respaldo listo: {backup.path} ({backup.size_label}); se conservan {keep}.")
        elif args.command == "list":
            found = existing()
            if not found:
                print(f"Todavía no hay respaldos en {backups_dir()}.")
            for backup in found:
                print(f"{backup.day.isoformat()}  {backup.size_label:>10}  {backup.path}")
        else:
            if not args.yes:
                print("Restaurar reemplaza la base. Detén la API y el worker y repite con --yes.")
                return 1
            previous = restore(args.file)
            print(f"Base restaurada desde {args.file}. La anterior quedó en {previous}.")
    except BackupError as problem:
        print(f"No se pudo: {problem}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
