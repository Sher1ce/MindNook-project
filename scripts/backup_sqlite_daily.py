#!/usr/bin/env python3
"""Publish one verified, consistent SQLite snapshot per server-local day."""

import argparse
import os
import re
import sqlite3
import sys
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

RETENTION_DAYS = 7
BACKUP_TIMEOUT_SECONDS = 120
SNAPSHOT_NAME = re.compile(r"study-daily-([0-9]{4}-[0-9]{2}-[0-9]{2})\.sqlite3")


def expired_snapshots(directory: Path, today: date, source: Path) -> list[Path]:
    cutoff = today - timedelta(days=RETENTION_DAYS - 1)
    expired = []
    if directory.is_dir():
        for path in directory.iterdir():
            match = SNAPSHOT_NAME.fullmatch(path.name)
            if not match or path == source or path.is_symlink() or not path.is_file():
                continue
            try:
                snapshot_date = date.fromisoformat(match[1])
            except ValueError:
                continue
            if snapshot_date < cutoff:
                expired.append(path)
    return sorted(expired)


def _copy_and_verify(source: Path, staging: Path) -> None:
    deadline = monotonic() + BACKUP_TIMEOUT_SECONDS

    def check_deadline(status, remaining, total):
        if monotonic() >= deadline:
            raise TimeoutError("SQLite snapshot exceeded the backup deadline")

    staging.touch(mode=0o600, exist_ok=False)
    with (
        closing(sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True, timeout=2)) as original,
        closing(sqlite3.connect(staging, timeout=2)) as target,
    ):
        original.backup(target, pages=256, progress=check_deadline, sleep=0.1)
        if target.execute("PRAGMA journal_mode=DELETE").fetchone() != ("delete",):
            raise RuntimeError("Snapshot could not be converted to a standalone SQLite file")
        if target.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("SQLite snapshot failed integrity_check")
    with staging.open("rb+") as handle:
        os.fsync(handle.fileno())


def snapshot(source: Path, directory: Path, *, today: date, dry_run: bool) -> Path:
    source = source.resolve(strict=True)
    directory = directory.resolve()
    destination = directory / f"study-daily-{today.isoformat()}.sqlite3"
    if not source.is_file():
        raise ValueError(f"SQLite source is not a regular file: {source}")
    if destination == source or destination.is_symlink():
        raise ValueError(f"Unsafe snapshot destination: {destination}")

    if dry_run:
        print(f"Would snapshot {source} to {destination}")
        for old in expired_snapshots(directory, today, source):
            print(f"Would remove expired snapshot {old}")
        return destination

    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".sqlite-daily-", dir=directory) as temporary:
        staging = Path(temporary) / "snapshot.sqlite3"
        _copy_and_verify(source, staging)
        os.replace(staging, destination)
    print(f"Published {destination}")
    for old in expired_snapshots(directory, today, source):
        old.unlink(missing_ok=True)
        print(f"Removed expired snapshot {old}")
    return destination


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path("/opt/mindnook/data/study.db"))
    parser.add_argument("--output-dir", type=Path, default=Path("/var/lib/mindnook/sqlite-snapshots"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", dest="dry_run", action="store_true", default=True,
                      help="Preview the destination and retention without opening SQLite (default)")
    mode.add_argument("--apply", dest="dry_run", action="store_false", help="Publish and prune snapshots")
    args = parser.parse_args(argv)
    try:
        snapshot(args.db, args.output_dir, today=date.today(), dry_run=args.dry_run)
    except (OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
        print(f"SQLite snapshot failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
