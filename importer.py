import io
import json
import zipfile

MAX_FILE_BYTES = 300 * 1024 * 1024  # no single history file is anywhere near this; guards against a fake zip


class ImportProblem(Exception):
    # raised with a message that is safe to show the person who uploaded the file
    pass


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
    return {
        "played_at": played_at,
        "track_id": uri.split(":")[-1],  # "spotify:track:abc" -> "abc"
        "track_name": track,
        "artist_name": artist,
        "album_name": entry.get("master_metadata_album_album_name"),
        "duration_ms": None,  # the export doesn't include the song's length
        "ms_played": ms_played if isinstance(ms_played, int) else None,
    }


def plays_from_json(raw):
    # raw = the contents of one Streaming_History_Audio file; returns (plays, how many were skipped)
    try:
        data = json.loads(raw)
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


def is_history_file(name):
    # only the file's own name matters, whatever folder it sits in inside the zip
    base = name.replace("\\", "/").split("/")[-1]
    return base.startswith("Streaming_History_Audio_") and base.endswith(".json")


def plays_from_upload(name, raw):
    # name and raw = an uploaded file's name and bytes; accepts Spotify's zip or a single history file
    if name.lower().endswith(".zip"):
        try:
            archive = zipfile.ZipFile(io.BytesIO(raw))  # opened in memory; nothing is unpacked to disk
        except zipfile.BadZipFile:
            raise ImportProblem(f"{name} isn't a readable zip file.")
        members = [m for m in archive.infolist() if is_history_file(m.filename)]
        if not members:
            if any("StreamingHistory_music" in m.filename for m in archive.infolist()):
                raise ImportProblem(
                    "That's Spotify's smaller Account data package. AnytimeWrapped needs the "
                    "Extended streaming history, which you request separately on the same page."
                )
            raise ImportProblem(f"{name} has no Streaming_History_Audio files in it.")
        plays, skipped = [], 0
        for member in members:
            if member.file_size > MAX_FILE_BYTES:
                raise ImportProblem(f"{member.filename} is too large to be a streaming history file.")
            yield plays_from_json(archive.read(member))  # hand this file over, then move to the next
        return
    if is_history_file(name):
        yield plays_from_json(raw)
        return
    raise ImportProblem(f"{name} isn't a streaming history file. Upload the zip from Spotify, or the Streaming_History_Audio files inside it.")