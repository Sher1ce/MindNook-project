"""shared domain: SQLite snapshots, atomic repair application and guarded rollback."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sqlite3
from contextlib import closing, contextmanager

TABLES = ("knowledge_points", "kp_documents", "kp_questions", "lesson_points",
          "lecture_blocks", "knowledge_evidence")


@contextmanager
def connect(path, *, readonly=False):
    connection = sqlite3.connect(Path(path).resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw"), uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=10000")
    try:
        yield connection
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def fingerprint(connection):
    """Hash schema and every persisted value, including changes outside repair tables."""
    digest = hashlib.sha256()
    schema = list(connection.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name"))
    digest.update(repr([tuple(r) for r in schema]).encode())
    for row in schema:
        if row[0] != "table":
            continue
        name = row[1].replace('"', '""')
        values = sorted(repr(tuple(r)) for r in connection.execute(f'SELECT * FROM "{name}"'))
        digest.update(repr((row[1], values)).encode())
    return digest.hexdigest()


def snapshot(connection):
    return {table: {row["id"]: dict(row) for row in connection.execute(f'SELECT * FROM "{table}"')}
            for table in TABLES}


def changes(before, after):
    return [{"table": table, "id": identifier, "before": before[table].get(identifier),
             "after": after[table].get(identifier)}
            for table in TABLES for identifier in sorted(before[table].keys() | after[table].keys())
            if before[table].get(identifier) != after[table].get(identifier)]


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def validate_paths(database, *, journal=None, backup=None, output=None):
    """Protect database files, SQLite sidecars and JSON atomic-write temporary paths."""
    def overlaps(left, right):
        return left == right or (left.exists() and right.exists() and left.samefile(right))
    database = Path(database).resolve()
    data = [database]
    if backup is not None:
        data.append(Path(backup).resolve())
    suffixes = ("", "-wal", "-shm", "-journal")
    if len(data) == 2 and any(overlaps(Path(str(data[0]) + first), Path(str(data[1]) + second))
                             for first in suffixes for second in suffixes):
        raise ValueError("Paths must be distinct: database/backup overlaps a SQLite sidecar")
    protected = [Path(str(path) + suffix) for path in data for suffix in suffixes]
    writes = []
    for path in (journal, output):
        if path is not None:
            path = Path(path).resolve()
            writes.extend([path, path.with_name(path.name + ".tmp")])
    for index, path in enumerate(writes):
        if any(overlaps(path, other) for other in protected + writes[:index]):
            raise ValueError("Paths must be distinct: JSON artifacts/temporary files overlap a database or another artifact")


def patch_rows(connection, rows, *, reverse=False):
    """FK order: remove dependents, update parents, insert parents then dependents."""
    rows = [{**row, "before": row["after"], "after": row["before"]} if reverse else row for row in rows]
    for row in reversed(rows):
        if row["after"] is None:
            connection.execute(f'DELETE FROM "{row["table"]}" WHERE id=?', (row["id"],))
    for row in rows:
        target = row["after"]
        if target is None:
            continue
        columns = list(target)
        if row["before"] is None:
            names = ",".join('"' + key + '"' for key in columns)
            placeholders = ",".join("?" for _ in columns)
            connection.execute(f'INSERT INTO "{row["table"]}" ({names}) VALUES ({placeholders})',
                               tuple(target[key] for key in columns))
        else:
            fields = [key for key in columns if key != "id"]
            assignment = ",".join('"' + key + '"=?' for key in fields)
            connection.execute(f'UPDATE "{row["table"]}" SET {assignment} WHERE id=?',
                               tuple(target[key] for key in fields) + (row["id"],))


def backup_database(database, destination):
    """Consistent sqlite backup-API copy of the live database, verified by fingerprint.

    Used for the mandatory pre-execution safety copy in ``data/backups``. A stable
    snapshot is retried when concurrent writers move the source mid-copy.
    """
    database, destination = Path(database).resolve(), Path(destination).resolve()
    if destination.exists():
        raise ValueError("Backup already exists; choose a new name")
    destination.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(3):
        with connect(database, readonly=True) as source:
            expected = fingerprint(source)
            # A separate destination connection keeps the source read-only copy valid.
            with closing(sqlite3.connect(destination)) as target:
                source.backup(target)
        with connect(destination, readonly=True) as saved:
            if fingerprint(saved) == expected:
                return destination
        destination.unlink()
    raise ValueError("Could not capture a stable backup snapshot")


def apply(database, audit, journal, backup):
    validate_paths(database, journal=journal, backup=backup)
    if not audit["changes"]:
        return {**audit, "status": "noop"}
    if Path(journal).exists() or Path(backup).exists():
        raise ValueError("Journal/backup already exists; retain the original rollback artifact")
    with connect(database) as connection:
        connection.execute("BEGIN IMMEDIATE")
        if fingerprint(connection) != audit["before_fingerprint"]:
            raise ValueError("Database changed since planning; rerun dry-run")
        # A separate reader can back up while this connection holds the reserved writer lock.
        Path(backup).parent.mkdir(parents=True, exist_ok=True)
        with connect(database, readonly=True) as source, closing(sqlite3.connect(backup)) as destination:
            source.backup(destination)
        with connect(backup, readonly=True) as saved:
            if fingerprint(saved) != audit["before_fingerprint"]:
                raise ValueError("Backup does not match the planned snapshot")
        artifact = {**audit, "status": "prepared", "database": str(Path(database).resolve()),
                    "backup": str(Path(backup).resolve())}
        write_json(journal, artifact)
        patch_rows(connection, audit["changes"])
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Foreign key validation failed")
        if fingerprint(connection) != audit["after_fingerprint"]:
            raise ValueError("Unexpected mutation outside the audited repair")
        connection.commit()
    artifact["status"] = "applied"
    write_json(journal, artifact)
    return artifact


def rollback(database, journal):
    validate_paths(database, journal=journal)
    audit = json.loads(Path(journal).read_text(encoding="utf-8"))
    if audit["database"] != str(Path(database).resolve()):
        raise ValueError("Journal belongs to a different database")
    with connect(database) as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = fingerprint(connection)
        if current == audit["before_fingerprint"]:
            return {"status": "already_restored"}
        if current != audit["after_fingerprint"]:
            raise ValueError("Database changed after repair; rollback refused to protect subsequent data")
        patch_rows(connection, audit["changes"], reverse=True)
        if fingerprint(connection) != audit["before_fingerprint"]:
            raise ValueError("Rollback did not exactly restore the original snapshot")
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("Rollback foreign key validation failed")
        connection.commit()
    audit["status"] = "rolled_back"
    write_json(journal, audit)
    return {"status": "rolled_back", "restored_changes": len(audit["changes"])}
