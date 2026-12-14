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
    return sqlite3.connect(db_path(user_id))


def init_db(user_id): # 'with' closes the connection automatically when block ends
    with get_connection(user_id) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS plays (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,  -- Row number, handled by SQLite
                played_at   TEXT NOT NULL UNIQUE,               -- When it was played; UNIQUE blocks duplicate plays
                track_id    TEXT NOT NULL,                      -- Spotify's ID for the song
                track_name  TEXT NOT NULL,
                artist_name TEXT NOT NULL,
                album_name  TEXT,                               -- Can be empty, just in case
                duration_ms INTEGER,                            -- Full length of the song
                ms_played   INTEGER                             -- How long you actually listened (export only; NULL for API rows)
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

        # count rows AFTER inserting, the difference being the new plays saved
        after = conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0]

    return after - before # to tell you how many of the plays are new, but not which ones