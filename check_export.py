import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

FOLDER = Path("my_spotify_data")  # the folder holding the Streaming_History_Audio files
LATE_SECONDS = 600                # a play reported more than 10 minutes after it ended counts as "reported late"

stats = defaultdict(lambda: defaultdict(float))  # stats[year]["some total"] -> number
seen_times = set()        # every timestamp met so far
seen_time_track = set()   # every (timestamp, song) pair met so far

for path in sorted(FOLDER.glob("Streaming_History_Audio_*.json")):
    for entry in json.loads(path.read_text(encoding="utf-8")):
        ts = entry.get("ts")
        ms = entry.get("ms_played") or 0
        if not ts:
            continue
        year = stats[ts[:4]]  # the first four characters of the timestamp are the year
        if entry.get("spotify_episode_uri"):
            year["podcast_min"] += ms / 60000  # podcasts are reported apart; the app skips them
            continue
        uri = entry.get("spotify_track_uri")
        if not uri:
            continue
        year["plays"] += 1
        year["all_min"] += ms / 60000
        if ms >= 30000:
            year["min_30s"] += ms / 60000  # what the app counts today

        # 1) the app keeps one play per timestamp; a second play with the same timestamp is thrown away
        if ts in seen_times:
            year["lost_plays"] += 1
            year["lost_min"] += ms / 60000
        seen_times.add(ts)
        # the same check if the rule were "one play per timestamp AND song" instead
        if (ts, uri) in seen_time_track:
            year["true_dupes"] += 1
        seen_time_track.add((ts, uri))

        # 2) plays whose timestamp is long after the listening really happened (offline plays sent later)
        started = entry.get("offline_timestamp") or 0
        if started > 100_000_000_000:
            started /= 1000  # some exports give this in milliseconds
        if started > 1_000_000_000:  # ignore empty or nonsense values
            reported = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
            if reported - (started + ms / 1000) > LATE_SECONDS:
                year["late_plays"] += 1
                year["late_min"] += ms / 60000

print(f"{'year':<6}{'plays':>9}{'all min':>10}{'30s+ min':>10}{'lost plays':>12}{'lost min':>10}{'late plays':>12}{'late min':>10}{'podcast':>9}{'real dupes':>12}")
for name in sorted(stats):
    y = stats[name]
    print(f"{name:<6}{y['plays']:>9,.0f}{y['all_min']:>10,.0f}{y['min_30s']:>10,.0f}{y['lost_plays']:>12,.0f}"
          f"{y['lost_min']:>10,.0f}{y['late_plays']:>12,.0f}{y['late_min']:>10,.0f}{y['podcast_min']:>9,.0f}{y['true_dupes']:>12,.0f}")