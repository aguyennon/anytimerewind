import re
import sqlite3
from pathlib import Path
import os

DATA_DIR = Path(os.environ.get("AW_DATA_DIR", "data"))  # one database file per user lives in this folder
BACKUP_DIR = DATA_DIR / "backups" if "AW_DATA_DIR" in os.environ else Path("backups")
OWNER = "alexis"         # your own user: the hourly sync and the terminal tools write here
DEMO = "demo"            # the read-only snapshot visitors see
SHARED = "shared"        # facts every user can share, like cover art links


def db_path(user_id):
    # the id becomes part of a file name, so only allow characters that are safe in one
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", user_id):
        raise ValueError(f"Not a valid user id: {user_id!r}")
    return DATA_DIR / f"{user_id}.db"


def get_connection(user_id): # opens that user's db, the path is only built in db_path
    DATA_DIR.mkdir(parents=True, exist_ok=True)  # creates the folder the first time
    return sqlite3.connect(db_path(user_id), timeout=30)  # wait up to 30s if another visit is writing


PLAYS_COLUMNS = "played_at, track_id, track_name, artist_name, album_name, duration_ms, ms_played"
PLAYS_TABLE = """
    CREATE TABLE IF NOT EXISTS plays (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,  -- Row number, handled by SQLite
        played_at   TEXT NOT NULL,                      -- When it was played, in UTC
        track_id    TEXT NOT NULL,                      -- Spotify's ID for the song
        track_name  TEXT NOT NULL,
        artist_name TEXT NOT NULL,
        album_name  TEXT,                               -- Can be empty, just in case
        duration_ms INTEGER,                            -- Full length of the song
        ms_played   INTEGER,                            -- How long you actually listened (export only; NULL for API rows)
        private     INTEGER NOT NULL DEFAULT 0,         -- 1 when played in a private session, 0 when not (by default)
        UNIQUE (played_at, track_id)                    -- the same song at the same moment is a duplicate; two songs can share a moment
    )
"""


def _upgrade_plays_table(conn):
    # Older databases allowed only one play per timestamp, which threw away plays that shared one.
    # SQLite can't change that rule in place, so the table is rebuilt once and the rows copied across.
    made_with = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'plays'").fetchone()[0]
    leftover = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'plays_old'").fetchone()
    if "UNIQUE (played_at, track_id)" in made_with and not leftover:
        return  # already the new shape
    conn.execute("BEGIN")  # everything below happens completely or not at all
    if not leftover:
        conn.execute("ALTER TABLE plays RENAME TO plays_old")
        conn.execute(PLAYS_TABLE)
    conn.execute(f"INSERT OR IGNORE INTO plays ({PLAYS_COLUMNS}) SELECT {PLAYS_COLUMNS} FROM plays_old ORDER BY id")
    conn.execute("DROP TABLE plays_old")


def init_db(user_id): # 'with' closes the connection automatically when block ends
    with get_connection(user_id) as conn:
        conn.execute(PLAYS_TABLE)
        _upgrade_plays_table(conn)
        columns = [row[1] for row in conn.execute("PRAGMA table_info(plays)")]
        if "private" not in columns:
            conn.execute("ALTER TABLE plays ADD COLUMN private INTEGER NOT NULL DEFAULT 0")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS other_listening (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                played_at   TEXT NOT NULL,                      -- when, in UTC, same format as plays
                kind        TEXT NOT NULL,                      -- podcast, audiobook, local, video or unnamed
                title       TEXT NOT NULL DEFAULT '',           -- show, book or file name when Spotify gives one
                ms_played   INTEGER NOT NULL,                   -- how long it was listened to
                UNIQUE (played_at, kind, title, ms_played)      -- lets a re-upload be ignored
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS imports (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                file_name   TEXT NOT NULL,                      -- e.g. Streaming_History_Audio_2025_3.json
                plays_found INTEGER,                            -- songs in the file
                new_plays   INTEGER,                            -- how many of those weren't stored yet
                imported_at TEXT                                -- when, in UTC
            )
        """)


def save_play(user_id, played_at, track_id, track_name, artist_name, album_name, duration_ms, ms_played=None):
    with get_connection(user_id) as conn: # saves one play, returns true if its new/false if dupe
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO plays
                (played_at, track_id, track_name, artist_name, album_name, duration_ms, ms_played)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (played_at, track_id, track_name, artist_name, album_name, duration_ms, ms_played),
        )
        return cursor.rowcount == 1 # 1 means row was inserted, 0 if skipped due to dupe


def save_many_plays(user_id, plays):
    with get_connection(user_id) as conn:
        # to count rows before inserting, fetchone() returns one row as a tuple, so [0] grabs the number.
        before = conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0]
        # A play whose time was corrected may already be stored under its old, late timestamp
        # (from an import made before the correction existed). Remove that copy so it isn't counted twice.
        moved = [p for p in plays if p.get("reported_at")]
        if moved:
            conn.executemany(
                "DELETE FROM plays WHERE played_at = :reported_at AND track_id = :track_id AND ms_played IS :ms_played",
                moved,
            )
        # runs the same command once per item in list, but on one connection with one commit at the end hence the speedup.
        conn.executemany(
            """
            INSERT OR IGNORE INTO plays
                (played_at, track_id, track_name, artist_name, album_name, duration_ms, ms_played)
            VALUES
                (:played_at, :track_id, :track_name, :artist_name, :album_name, :duration_ms, :ms_played) 
            """, # :placeholders for the keys
            plays,  # Your list of dicts
        )
        private = [p for p in plays if p.get("private")]
        if private: 
            conn.executemany("UPDATE plays SET private = 1 WHERE played_at = :played_at AND track_id = :track_id", private)
        # count rows AFTER inserting, the difference being the new plays saved
        after = conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0]

    return after - before # to tell you how many of the plays are new, but not which ones


def save_other_listening(user_id, rows):
    # rows = dicts from importer.convert_other; returns how many were new
    with get_connection(user_id) as conn:
        before = conn.execute("SELECT COUNT(*) FROM other_listening").fetchone()[0]
        conn.executemany(
            "INSERT OR IGNORE INTO other_listening (played_at, kind, title, ms_played) VALUES (:played_at, :kind, :title, :ms_played)",
            rows,
        )
        after = conn.execute("SELECT COUNT(*) FROM other_listening").fetchone()[0]
    return after - before


def record_import(user_id, file_name, plays_found, new_plays):
    # notes that one export file was read, so Setup can list exactly which files made it in
    with get_connection(user_id) as conn:
        conn.execute(
            "INSERT INTO imports (file_name, plays_found, new_plays, imported_at) VALUES (?, ?, ?, datetime('now'))",
            (file_name, plays_found, new_plays),
        )


def import_log(user_id):
    # one row per file: (file name, songs in it, when it was last imported)
    with get_connection(user_id) as conn:
        cursor = conn.execute(
            """
            SELECT file_name, MAX(plays_found), MAX(imported_at)   -- a file imported twice is listed once
            FROM imports
            GROUP BY file_name
            ORDER BY file_name
            """
        )
        return cursor.fetchall()