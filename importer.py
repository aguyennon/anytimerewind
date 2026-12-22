import io
import json
import zipfile
from datetime import datetime, timezone

MAX_FILE_BYTES = 300 * 1024 * 1024  # no single history file is anywhere near this; guards against a fake zip
LATE_SECONDS = 600           # a play reported more than 10 minutes after it ended was sent late (listened to offline)
EARLIEST_START = 1136073600  # 1 Jan 2006 as seconds; anything before that is an empty or broken value


# the only fields of an export entry the app uses
WANTED = (
    "ts", "spotify_track_uri", "master_metadata_track_name",
    "master_metadata_album_artist_name", "master_metadata_album_album_name", "ms_played", "offline_timestamp",
)


class ImportProblem(Exception):
    # raised with a message that is safe to show the person who uploaded the file
    pass


def real_end_time(ts, started, ms_played):
    # ts is when Spotify's server heard about the play. For offline listening that can be days later,
    # and a whole batch can share one ts. offline_timestamp is when the song started on the device.
    # Returns the corrected end time as text, or None when ts can be trusted as it is.
    if isinstance(started, bool) or not isinstance(started, (int, float)):
        return None
    if started > 100_000_000_000:
        started = started / 1000  # some exports give this in milliseconds
    if started < EARLIEST_START:
        return None
    try:
        reported = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None
    ended = started + (ms_played or 0) / 1000
    if reported - ended <= LATE_SECONDS:
        return None  # reported on time, so ts is already right
    return datetime.fromtimestamp(ended, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def convert_entry(entry):
    # turns one line of Spotify's export into the dict save_many_plays expects, or None to skip it
    if not isinstance(entry, dict):
        return None
    uri = entry.get("spotify_track_uri")
    track = entry.get("master_metadata_track_name")
    artist = entry.get("master_metadata_album_artist_name")
    played_at = entry.get("ts")
    # podcast episodes have no track uri; a few songs have no name or artist and can't be stored
    if not (isinstance(uri, str) and uri.startswith("spotify:track:") and track and artist and isinstance(played_at, str)):
        return None
    ms_played = entry.get("ms_played")
    ms_played = ms_played if isinstance(ms_played, int) else None
    corrected = real_end_time(played_at, entry.get("offline_timestamp"), ms_played)
    return {
        "played_at": corrected or played_at,
        "reported_at": played_at if corrected else None,  # the old timestamp, so an earlier copy of this play can be replaced
        "track_id": uri.split(":")[-1],  # "spotify:track:abc" -> "abc"
        "track_name": track,
        "artist_name": artist,
        "album_name": entry.get("master_metadata_album_album_name"),
        "duration_ms": None,  # the export doesn't include the song's length
        "ms_played": ms_played,
    }


def _slim(entry):
    # json.loads calls this for every entry as it reads the file. Keeping only the fields the app uses
    # means the unused ones (IP address, device, country...) are dropped at once and never fill up memory.
    return {key: entry.get(key) for key in WANTED}


def plays_from_json(raw):
    # raw = the contents of one Streaming_History_Audio file; returns (plays, how many were skipped)
    try:
        data = json.loads(raw, object_hook=_slim)
    except ValueError:
        raise ImportProblem("That file isn't valid JSON.")
    if not isinstance(data, list):
        raise ImportProblem("That file doesn't look like a Spotify streaming history file.")
    plays, skipped = [], 0
    for entry in data:
        play = convert_entry(entry)
        if play:
            plays.append(play)
        else:
            skipped += 1
    return plays, skipped


def base_name(name):
    # the file's own name, whatever folder it sits in inside the zip
    return name.replace("\\", "/").split("/")[-1]


def is_history_file(name):
    base = base_name(name)
    return base.startswith("Streaming_History_Audio_") and base.endswith(".json")


def is_video_file(name):
    # Spotify also sends video and podcast history; the app has no use for it
    return base_name(name).startswith("Streaming_History_Video_")


def plays_from_upload(name, raw):
    # name and raw = an uploaded file's name and bytes; accepts Spotify's zip or a single history file
    # yields (file name, plays, skipped) one history file at a time, so only one file's worth is ever held in memory
    if name.lower().endswith(".zip"):
        try:
            archive = zipfile.ZipFile(io.BytesIO(raw))  # opened in memory; nothing is unpacked to disk
        except zipfile.BadZipFile:
            raise ImportProblem(f"{name} isn't a readable zip file.")
        members = [m for m in archive.infolist() if is_history_file(m.filename)]
        if not members:
            if any("StreamingHistory_music" in m.filename for m in archive.infolist()):
                raise ImportProblem(
                    "That's Spotify's smaller Account data package. This app needs the "
                    "Extended streaming history, which you request separately on the same page."
                )
            raise ImportProblem(f"{name} has no Streaming_History_Audio files in it.")
        for member in sorted(members, key=lambda m: m.filename):  # oldest year first
            if member.file_size > MAX_FILE_BYTES:
                raise ImportProblem(f"{member.filename} is too large to be a streaming history file.")
            plays, skipped = plays_from_json(archive.read(member))
            yield base_name(member.filename), plays, skipped  # hand this file over, then move to the next
        return
    if is_video_file(name):
        return  # nothing to import and nothing wrong: skipped without a message
    if is_history_file(name):
        plays, skipped = plays_from_json(raw)
        yield base_name(name), plays, skipped
        return
    raise ImportProblem(f"{name} isn't a streaming history file. Upload the zip from Spotify, or the Streaming_History_Audio files inside it.")