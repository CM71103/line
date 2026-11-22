"""Import a read-only SQLite snapshot into an empty staging account."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sqlite3

from psycopg import sql

from app import consolidate, db, embeddings, knowledge, recover, schedules, shortcuts
from app.postgres import Postgres

TABLES = (
    "profile", "entities", "memories", "sessions", "session_turns", "tasks",
    "agent_runs", "approvals", "events", "memory_vectors", "relations",
    "user_model", "commitments", "turn_vectors", "intent_shortcuts", "task_resumes", "schedules",
)


def migrate(snapshot: Path) -> dict[str, int]:
    target = db.conn()
    if os.environ.get("STAGING_MODE") != "1" or not isinstance(target, Postgres):
        raise RuntimeError("The target must be a staging Postgres account.")
    consolidate.init()
    knowledge.init()
    schedules.init()
    recover._init()
    for schema in (embeddings.SCHEMA, shortcuts.SCHEMA):
        target.executescript(schema)
    source = sqlite3.connect(snapshot.resolve().as_uri() + "?mode=ro", uri=True)
    with source, target.connection.transaction():
        if source.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("SQLite snapshot failed integrity check.")
        if target.connection.execute("SELECT current_database() AS name").fetchone()["name"] != "unequal_owner":
            raise RuntimeError("Import requires the owner database.")
        counts = {}
        for table in TABLES:
            if not source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                continue
            name = sql.Identifier(table)
            if target.connection.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(name)).fetchone():
                raise RuntimeError(f"Target table already contains data: {table}")
            cursor = source.execute(f'SELECT * FROM "{table}"')
            columns = [column[0] for column in cursor.description]
            clause = sql.SQL("COPY {} ({}) FROM STDIN").format(name, sql.SQL(", ").join(map(sql.Identifier, columns)))
            count = 0
            with target.connection.cursor().copy(clause) as copy:
                for row in cursor:
                    copy.write_row(row)
                    count += 1
            counts[table] = count
        for table in ("events", "session_turns"):
            target.connection.execute(
                sql.SQL("SELECT setval(pg_get_serial_sequence(%s, 'seq'), COALESCE(MAX(seq), 1), MAX(seq) IS NOT NULL) FROM {}").format(sql.Identifier(table)),
                (table,),
            )
        target.connection.execute("UPDATE approvals SET status = 'expired' WHERE status = 'pending'")
    source.close()
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    print(migrate(parser.parse_args().snapshot))
