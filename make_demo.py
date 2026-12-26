from db import DEMO, OWNER, db_path, get_connection, init_db
from stats import _local_to_utc

START = "2024-01-01"  # first day included
END = "2027-01-01"    # first day NOT included, so this keeps everything through November 30


def rebuild_demo(start=START, end=END):
    # copies your plays between the two dates into the demo database and returns how many there are
    init_db(DEMO)
    init_db(OWNER)
    conn = get_connection(DEMO)
    # ATTACH lets one connection read a second database file, here under the name "src"
    conn.execute("ATTACH DATABASE ? AS src", (str(db_path(OWNER)),))
    with conn:  # one transaction: the demo is either fully rebuilt or left as it was
        conn.execute("DELETE FROM plays")  # start clean, so rerunning this never doubles the data
        conn.execute(
            """
            INSERT INTO plays (played_at, track_id, track_name, artist_name, album_name, duration_ms, ms_played, private)
            SELECT played_at, track_id, track_name, artist_name, album_name, duration_ms, ms_played, private
            FROM src.plays
            WHERE played_at >= ? AND played_at < ?
            """,
            (_local_to_utc(start), _local_to_utc(end)),
        )
        conn.execute("DELETE FROM other_listening")  # the same again for podcasts, audiobooks and the rest
        conn.execute(
            """
            INSERT INTO other_listening (played_at, kind, title, ms_played, private)
            SELECT played_at, kind, title, ms_played, private
            FROM src.other_listening
            WHERE played_at >= ? AND played_at < ?
            """,
            (_local_to_utc(start), _local_to_utc(end)),
        )
    count = conn.execute("SELECT COUNT(*) FROM plays").fetchone()[0]
    conn.close()
    return count


if __name__ == "__main__":  # only runs for "python make_demo.py", not when the app imports this file
    print(f"Demo rebuilt with {rebuild_demo():,} plays, {START} up to but not including {END}.")