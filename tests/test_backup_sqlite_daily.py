from contextlib import closing
from datetime import date
import sqlite3

import pytest

from scripts import backup_sqlite_daily as daily

TODAY = date(2026, 12, 9)


def recent(directory, day):
    return directory / f"study-daily-2026-12-{day:02}.sqlite3"


def test_online_snapshot_excludes_uncommitted_and_replaces_atomically(tmp_path, monkeypatch):
    source = tmp_path / "study #1.db"
    directory = tmp_path / "snapshots"
    published = recent(directory, 9)
    replace = daily.os.replace
    observed = []

    def observe_replace(staged, destination):
        with closing(sqlite3.connect(f"{staged.as_uri()}?mode=ro", uri=True)) as db:
            assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
            observed.append(db.execute("SELECT value FROM example").fetchall())
        assert destination == published
        replace(staged, destination)

    monkeypatch.setattr(daily.os, "replace", observe_replace)
    with closing(sqlite3.connect(source)) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        db.execute("PRAGMA wal_autocheckpoint=0")
        db.execute("CREATE TABLE example(value TEXT)")
        db.execute("INSERT INTO example VALUES ('committed')")
        db.commit()
        assert source.with_name(source.name + "-wal").stat().st_size > 0
        db.execute("INSERT INTO example VALUES ('pending')")
        assert daily.snapshot(source, directory, today=TODAY, dry_run=False) == published
        db.rollback()
        db.execute("INSERT INTO example VALUES ('later')")
        db.commit()
        daily.snapshot(source, directory, today=TODAY, dry_run=False)
        assert db.execute("PRAGMA journal_mode").fetchone() == ("wal",)

    assert observed == [[("committed",)], [("committed",), ("later",)]]
    assert list(directory.iterdir()) == [published]
    with closing(sqlite3.connect(f"{published.as_uri()}?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA journal_mode").fetchone() == ("delete",)
        assert db.execute("SELECT value FROM example").fetchall() == observed[-1]


def test_default_dry_run_and_retention_touch_only_owned_snapshot_names(tmp_path, capsys):
    source = tmp_path / "study.db"
    with closing(sqlite3.connect(source)) as db:
        db.execute("CREATE TABLE example(value TEXT)")
    directory = tmp_path / "new-directory"
    assert daily.main(["--db", str(source), "--output-dir", str(directory)]) == 0
    assert "Would snapshot" in capsys.readouterr().out and not directory.exists()

    directory.mkdir()
    expired = recent(directory, 2)
    kept = recent(directory, 3)
    unrelated = directory / "study-daily-2026-12-01.sqlite3-wal"
    invalid_date = directory / "study-daily-2026-11-31.sqlite3"
    similar_directory = directory / "study-daily-2026-12-01.sqlite3"
    for path in (expired, kept, unrelated, invalid_date):
        path.touch()
    similar_directory.mkdir()
    daily.snapshot(source, directory, today=TODAY, dry_run=True)
    assert str(expired) in capsys.readouterr().out
    assert expired.exists() and not recent(directory, 9).exists()
    daily.snapshot(source, directory, today=TODAY, dry_run=False)
    assert not expired.exists()
    assert all(path.exists() for path in (kept, unrelated, invalid_date, similar_directory))


def test_copy_or_integrity_failure_leaves_published_snapshot_and_retention_untouched(tmp_path, monkeypatch):
    source = tmp_path / "study.db"
    with closing(sqlite3.connect(source)) as db:
        db.execute("CREATE TABLE example(value TEXT)")
    directory = tmp_path / "snapshots"
    published = daily.snapshot(source, directory, today=TODAY, dry_run=False)
    previous = published.read_bytes()
    expired = recent(directory, 2)
    expired.touch()

    def invalid_staging(source, staging):
        staging.write_bytes(b"partial")
        raise RuntimeError("SQLite snapshot failed integrity_check")

    monkeypatch.setattr(daily, "_copy_and_verify", invalid_staging)
    with pytest.raises(RuntimeError, match="integrity_check"):
        daily.snapshot(source, directory, today=TODAY, dry_run=False)
    assert published.read_bytes() == previous
    assert set(directory.iterdir()) == {published, expired}


def test_retention_never_removes_the_database_used_as_source(tmp_path):
    source = recent(tmp_path, 1)
    with closing(sqlite3.connect(source)) as db:
        db.execute("CREATE TABLE example(value TEXT)")
    original = source.read_bytes()
    with pytest.raises(ValueError, match="Unsafe snapshot destination"):
        daily.snapshot(source, tmp_path, today=TODAY.replace(day=1), dry_run=False)
    daily.snapshot(source, tmp_path, today=TODAY, dry_run=False)
    assert source.read_bytes() == original
