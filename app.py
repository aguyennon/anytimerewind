import base64
import calendar
import hashlib
import html
import re
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path
import requests
import os

import pandas as pd
import streamlit as st
import altair as alt


from db import DEMO, OWNER, SHARED, get_connection, init_db, save_many_plays, BACKUP_DIR, import_log, record_import, save_other_listening
from make_demo import rebuild_demo
from importer import ImportProblem, plays_from_upload
from playlists import add_tracks, backup_playlist, create_playlist, least_played, remove_tracks
from spotify_client import sp
import spotify_auth
from stats import (
    artist_trends,
    artists_plays,
    month_range,
    monthly_minutes,
    _local_to_utc,
    previous_month,
    top_artists,
    top_tracks_between,
    total_minutes,
    year_range,
    week_range, 
    artists_plays_between,
    minutes_between,
    daily_minutes,
    weekly_trends,
    day_range,
    hourly_minutes,
    daily_trends,
    heatmap_minutes,
    skipped_songs,
    forgotten_favs,
    song_obsessions,
    yearly_summary,
    minutes_by_kind,
)

ASSETS = Path(__file__).parent / "assets"  # folder holding the two logo files
GREEN = "#1ED760"  # the exact green from the logo
RED = "#FF7A6B"  # used for falling artists
TABS = ["Create playlist", "Delete from playlist", "View your data"]
# temporary stand-in for sign-in: the ids the switcher offers and how each is labelled
APP_NAME = "AnytimeRewind"  # the one place the name is written; change it here to rename the app (need a name change because of Spotify)
USERS = {OWNER: "Alexis (you)", DEMO: "Demo snapshot", "test": "Empty test user"}

# paste your own links back in here; an empty one is simply not shown
LINKS = {
    "GitHub": "https://github.com/aguyennon/anytimerewind",
    "LinkedIn": "https://www.linkedin.com/in/alexis-guyennon-3854aa328/",
    "Email": "mailto:guyennon.alexis@gmail.com",  # write it as mailto:you@example.com
}

# has to be the first Streamlit call in the script
st.set_page_config(
    page_title=APP_NAME,
    page_icon=str(ASSETS / "aw-circle.png"),
    layout="wide",
)

# Everything Streamlit has no setting for is plain CSS.
# Classes starting with aw- are my own HTML, so they can't break when Streamlit updates.
st.markdown(
    f"""
<style>
[data-testid="stSidebar"] {{ background: #000000; }}
[data-testid="stSidebar"] a {{ color: #B3B3B3; }}
/* less empty space above the title */
[data-testid="stMainBlockContainer"], .block-container {{ padding-top: 3rem !important; }}
/* Streamlit's top bar sits over the page; see-through, so it can't cover the logo */
[data-testid="stHeader"] {{ background: transparent; }}

.stButton > button, .stLinkButton > a {{ border-radius: 999px; font-weight: 700; min-height: 44px; }}
.stButton > button[kind="primary"], .stButton > button[kind="primary"] p {{ color: #000000; }}
/* a switched-off green button: grey text, so the label stays readable on the dark background */
.stButton > button[kind="primary"]:disabled, .stButton > button[kind="primary"]:disabled p {{ color: #8A8A8A; }}
/* tertiary buttons look like plain text links */
.stButton > button[kind="tertiary"] {{ min-height: 0; padding: 0; font-weight: 400; color: #B3B3B3; }}
.stButton > button[kind="tertiary"]:hover {{ color: #FFFFFF; text-decoration: underline; }}
[data-testid="stMetric"] {{ background: #181818; border-radius: 16px; padding: 18px 22px; }}

/* the word Hide beside the sidebar's collapse arrows */
[data-testid="stSidebarCollapseButton"] button {{ width: auto; padding: 0 8px; }}
[data-testid="stSidebarCollapseButton"] button::after {{ content: "Hide"; margin-left: 6px; font-size: 13px; }}

/* the tab bar: three buttons inside one rounded strip (key="aw_tabs" below gives this class) */
.st-key-aw_tabs {{ background: #181818; border-radius: 999px; padding: 6px; }}
.st-key-aw_tabs button {{ border: none; min-height: 48px; transition: background .3s ease; }}
.st-key-aw_tabs button[kind="secondary"] {{ background: transparent; }}

.aw-head {{ display: flex; align-items: center; justify-content: center; gap: 10px; }}
.aw-title {{ font-size: 36px; font-weight: 800; line-height: 1.1; }}
.aw-sub {{ text-align: center; color: #B3B3B3; margin: 4px 0 16px; }}
.aw-label {{ font-size: 12px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: #B3B3B3; margin: 18px 0 6px; }}
.aw-kv {{ display: flex; justify-content: space-between; font-size: 14px; padding: 3px 0; }}
.aw-kv span:first-child {{ color: #B3B3B3; }}
.aw-user {{ color: #FFFFFF !important; font-weight: 700; text-decoration: none; }}
.aw-user:hover {{ text-decoration: underline; }}
.aw-side-logo {{ margin-top: -40px; }}
/* a real link dressed as the green button, used to leave for Spotify's sign-in page */
.aw-linkbtn {{ display: inline-block; background: {GREEN}; color: #000000 !important; font-weight: 700; text-decoration: none;
  border-radius: 999px; padding: 11px 22px; }}
/* the two exit buttons at the top of the setup page, larger than normal buttons */
.st-key-aw_setup_nav button {{ min-height: 52px; padding: 0 28px; }}
.st-key-aw_setup_nav button p {{ font-size: 17px; font-weight: 700; }}
/* the demo switch: a larger, pill-shaped box so it's the first thing people notice */
.st-key-aw_demo_toggle {{ zoom: 1.2; width: fit-content; background: #181818; border: 1px solid {GREEN}; border-radius: 999px; padding: 8px 20px; }}
.st-key-aw_demo_toggle label p {{ font-weight: 600; }}
.aw-setup-title {{ font-size: 34px; font-weight: 800; line-height: 1.2; margin: 8px 0 32px; }}

/* contact links: pinned to the bottom left, one per line */
.aw-contact {{ position: fixed; bottom: 20px; left: 24px; background: #000000; padding-top: 8px; }}
.aw-contact a {{ display: block; padding: 4px 0; font-size: 14px; }}
[data-testid="stSidebar"][aria-expanded="false"] .aw-contact {{ display: none; }}

/* lists: every row and its header share one grid, so the columns line up */
.aw-row {{ display: grid; gap: 12px; align-items: center; padding: 8px 4px; border-bottom: 1px solid #282828; }}
.aw-songs {{ grid-template-columns: 28px 40px minmax(0, 1fr) 64px; }}
.aw-skips {{ grid-template-columns: 28px 40px minmax(0, 1fr) 84px; }}  /* same as songs, with a wider last column */
.aw-obs {{ grid-template-columns: 28px 40px minmax(0, 1fr) 110px; }}  /* last column wide enough for a full date */
.aw-artists {{ grid-template-columns: 28px minmax(0, 1fr) 64px; }}
.aw-trends {{ grid-template-columns: minmax(0, 1fr) 44px 44px 60px; }}
.aw-th {{ font-size: 11px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: #B3B3B3; }}
.aw-num {{ text-align: right; color: #B3B3B3; font-size: 14px; }}
.aw-name {{ font-size: 15px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.aw-sm {{ font-size: 13px; color: #B3B3B3; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.aw-cover {{ width: 40px; height: 40px; border-radius: 4px; background: #282828; display: block; object-fit: cover; }}
.aw-track {{ display: flex; align-items: center; gap: 12px; min-width: 0; }}
.aw-card {{ background: #181818; border-radius: 16px; padding: 18px 22px; margin-bottom: 24px; }} 
.aw-card h3 {{ margin: 0 0 6px; padding: 0; font-size: 18px; }}
.aw-cards {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 24px; }}  /* two equal columns; grid stretches both cards to the same height */
.aw-cards .aw-card {{ margin-bottom: 0; }}  /* the grid handles the spacing below now */
@media (max-width: 800px) {{ .aw-cards {{ grid-template-columns: 1fr; }} }}  /* on a phone the cards stack */
</style>
""",
    unsafe_allow_html=True,
)


def img_tag(filename, width):
    # embeds a logo straight into HTML, so it can sit on the same line as the title
    data = base64.b64encode((ASSETS / filename).read_bytes()).decode()
    return f'<img src="data:image/png;base64,{data}" width="{width}" alt="">'


def esc(value):
    # stops a song title containing < or & from breaking the page
    return html.escape(str(value))


def cover_tag(url):
    # a grey square stands in when a cover isn't known
    if url:
        return f'<img class="aw-cover" src="{esc(url)}" alt="">'
    return '<div class="aw-cover"></div>'


def songs_html(rows, covers):
    # rows = (track_id, name, artist, plays)
    out = [
        '<div class="aw-row aw-songs aw-th"><span class="aw-num">#</span><span></span>'
        '<span>Track</span><span class="aw-num">Plays</span></div>'
    ]
    for i, (track_id, track, artist, plays) in enumerate(rows, start=1):
        out.append(
            f'<div class="aw-row aw-songs"><span class="aw-num">{i}</span>{cover_tag(covers.get(track_id))}'
            f'<div style="min-width:0"><div class="aw-name">{esc(track)}</div><div class="aw-sm">{esc(artist)}</div></div>'
            f'<span class="aw-num">{plays:,}</span></div>'
        )
    return "".join(out)


def skipped_html(rows, covers):
    out = [
        '<div class="aw-row aw-skips aw-th"><span class="aw-num">#</span><span></span>'
        '<span>Track</span><span class="aw-num">Skipped</span></div>'
    ]
    for i, (track_id, track, artist, skips, plays, rate) in enumerate(rows, start=1):
        out.append(
            f'<div class="aw-row aw-skips"><span class="aw-num">{i}</span>{cover_tag(covers.get(track_id))}'
            f'<div style="min-width:0"><div class="aw-name">{esc(track)}</div><div class="aw-sm">{esc(artist)}</div></div>'
            # the percentage is the headline; "11 of 13" underneath shows what it's based on
            f'<div class="aw-num">{rate:.0f}%<div class="aw-sm">{skips:,} of {plays:,}</div></div></div>'
        )
    return "".join(out)


def forgotten_html(rows, covers):
    out = [
        '<div class="aw-row aw-skips aw-th"><span class="aw-num">#</span><span></span>'
        '<span>Track</span><span class="aw-num">Plays</span></div>'
    ]
    for i, (track_id, track, artist, plays, last_played) in enumerate(rows, start=1):
        last = datetime.fromisoformat(last_played).astimezone().strftime("%b %Y")  # "2023-03-27T00:00:53Z" becomes "Mar 2023"
        out.append(
            f'<div class="aw-row aw-skips"><span class="aw-num">{i}</span>{cover_tag(covers.get(track_id))}'
            f'<div style="min-width:0"><div class="aw-name">{esc(track)}</div><div class="aw-sm">{esc(artist)}</div></div>'
            f'<div class="aw-num">{plays:,}<div class="aw-sm">last {last}</div></div></div>'
        )
    return "".join(out)


def obsessions_html(rows, covers):
    # rows = (track_id, name, artist, day, plays), biggest day first
    out = [
        '<div class="aw-row aw-obs aw-th"><span class="aw-num">#</span><span></span>'
        '<span>Track</span><span class="aw-num">In one day</span></div>'
    ]
    for i, (track_id, track, artist, day, plays) in enumerate(rows, start=1):
        when = date.fromisoformat(day).strftime("%b %d, %Y")  # "2022-08-11" becomes "Aug 11, 2022"
        out.append(
            f'<div class="aw-row aw-obs"><span class="aw-num">{i}</span>{cover_tag(covers.get(track_id))}'
            f'<div style="min-width:0"><div class="aw-name">{esc(track)}</div><div class="aw-sm">{esc(artist)}</div></div>'
            f'<div class="aw-num">{plays:,} plays<div class="aw-sm">{when}</div></div></div>'
        )
    return "".join(out)


def artists_html(rows):
    # rows = (artist, plays)
    out = [
        '<div class="aw-row aw-artists aw-th"><span class="aw-num">#</span>'
        '<span>Artist</span><span class="aw-num">Plays</span></div>'
    ]
    for i, (artist, plays) in enumerate(rows, start=1):
        out.append(
            f'<div class="aw-row aw-artists"><span class="aw-num">{i}</span>'
            f'<div class="aw-name">{esc(artist)}</div><span class="aw-num">{plays:,}</span></div>'
        )
    return "".join(out)


def trends_html(trends, before_label, now_label):
    # trends = (artist, last_month, this_month, change), biggest rise first
    risers = [t for t in trends if t[3] > 0][:5]
    fallers = [t for t in trends if t[3] < 0][-5:][::-1]  # biggest drop first
    if not risers and not fallers:
        return '<div class="aw-sm">Not enough plays to compare yet.</div>'
    out = [
        f'<div class="aw-row aw-trends aw-th"><span>Artist</span><span class="aw-num">{before_label}</span>'
        f'<span class="aw-num">{now_label}</span><span class="aw-num">Change</span></div>'
    ]
    for artist, before, now, change in risers + fallers:
        color = GREEN if change > 0 else RED
        out.append(
            f'<div class="aw-row aw-trends"><div class="aw-name">{esc(artist)}</div>'
            f'<span class="aw-num">{before}</span><span class="aw-num">{now}</span>'
            f'<span class="aw-num" style="color:{color};font-weight:700">{change:+}</span></div>'
        )
    return "".join(out)


def card_html(title, body_html):
    return f'<div class="aw-card"><h3>{title}</h3>{body_html}</div>'  # builds the card's HTML without drawing it


def card(title, body_html):
    st.markdown(card_html(title, body_html), unsafe_allow_html=True)  # a single card on its own, as before


def card_row(*cards):
    # several cards side by side in one grid, so they all end up the same height
    st.markdown(f'<div class="aw-cards">{"".join(cards)}</div>', unsafe_allow_html=True)


def label(text):
    st.markdown(f'<div class="aw-label">{text}</div>', unsafe_allow_html=True)


def playlist_id_from(text):
    # accepts a share link, a spotify:playlist: URI, or a bare ID
    text = text.strip()
    if "playlist/" in text:
        text = text.split("playlist/")[1]
    if "playlist:" in text:
        text = text.split("playlist:")[1]
    return text.split("?")[0].strip("/")  # drops the ?si=... share tracking part


def with_retry(action, *args, **kwargs):
    try:
        return action(*args, **kwargs)

    except requests.exceptions.ConnectionError:
        return action(*args, **kwargs)



KIND_NAMES = {"music": "Songs", "podcast": "Podcasts", "audiobook": "Audiobooks", "video": "Video", "unnamed": "Unidentified"}

DAYS = [("Mon", 1), ("Tue", 2), ("Wed", 3), ("Thu", 4), ("Fri", 5), ("Sat", 6), ("Sun", 0)]


def heatmap_grid(rows):
    # rows = (weekday, hour, minutes) for slots with plays; returns all 168 slots
    by_slot = {(weekday, hour): minutes for weekday, hour, minutes in rows}  # (6, 23) -> 554.0
    grid = []
    for name, number in DAYS:
        for hour in range(24):
            grid.append((name, f"{hour:02}", by_slot.get((number, hour), 0)))  # 0 for an empty slot
    return grid


def heatmap_chart(grid):
    df = pd.DataFrame(grid, columns=["Day", "Hour", "Minutes"])
    return (
        alt.Chart(df)
        .mark_rect(stroke="#121212", strokeWidth=2)  
        .encode(
            x=alt.X("Hour:O", title=None, axis=alt.Axis(labelAngle=0)), 
            y=alt.Y("Day:O", title=None, sort=[name for name, _ in DAYS]),  
            color=alt.Color("Minutes:Q", scale=alt.Scale(domain=[0, max(df["Minutes"].max(), 1)], range=["#181818", GREEN]), legend=None),  # :Q = a quantity
            tooltip=["Day", "Hour", "Minutes"], 
        )
        .properties(height=260)
        .configure_view(strokeWidth=0) 
    )
    


def token_file():
    # where spotipy keeps the login token (the .cache file)
    handler = getattr(getattr(sp, "auth_manager", None), "cache_handler", None)
    return Path(getattr(handler, "cache_path", ".cache"))


# Streamlit reruns this whole file on every click.
# cache_data keeps each query's result for 5 minutes so the page stays fast.
cache = st.cache_data(ttl=300, show_spinner="Loading your stats...")
get_top_artists = cache(top_artists)
get_tracks_between = cache(top_tracks_between)
get_total_minutes = cache(total_minutes)
get_monthly_minutes = cache(monthly_minutes)
get_artists_plays = cache(artists_plays)
get_artist_trends = cache(artist_trends)
get_minutes_between = cache(minutes_between)
get_daily_minutes = cache(daily_minutes)
get_artists_between = cache(artists_plays_between)
get_weekly_trends = cache(weekly_trends)
get_hourly_minutes = cache(hourly_minutes)
get_daily_trends = cache(daily_trends)
get_heatmap_minutes = cache(heatmap_minutes)
get_skipped_songs = cache(skipped_songs)
get_forgotten_favs = cache(forgotten_favs)
get_song_obsessions = cache(song_obsessions)
get_yearly_summary = cache(yearly_summary)
get_minutes_by_kind = cache(minutes_by_kind)

@st.cache_data(ttl=300, show_spinner="Loading your stats...")
def library_stats(user_id):
    # one query for the sidebar: how many plays, the oldest and the newest
    with get_connection(user_id) as conn:
        return conn.execute("SELECT COUNT(*), MIN(played_at), MAX(played_at) FROM plays").fetchone()


@st.cache_data(ttl=600, show_spinner="Loading your stats...")
def spotify_user():
    try:
        me = sp.current_user()
        return {"name": me.get("display_name") or me.get("id"), "url": me.get("external_urls", {}).get("spotify")}
    except Exception:
        return None  # offline, or the token was refused


def sync_status():
    log = Path("sync.log")
    if not log.exists():
        return None  # no log yet, so nothing to show
    when = datetime.fromtimestamp(log.stat().st_mtime)  # file's last-modified time = last run
    lines = log.read_text(encoding="utf-8").strip().splitlines()
    failed = bool(lines) and lines[-1].startswith("ERROR")  # did the newest entry fail?
    return when, failed


def cover_urls(track_ids, client=None):
    # returns {track_id: image url}. Spotify removed the "several tracks" endpoint,
    # so each new song costs one request. They're saved in the database and asked for only once.
    ids = list(dict.fromkeys(track_ids))  # removes duplicates, keeps the order
    if not ids:
        return {}
    marks = ", ".join(["?"] * len(ids))
    with get_connection(SHARED) as conn:  # covers are the same for every user, so they're stored once
        conn.execute("CREATE TABLE IF NOT EXISTS covers (track_id TEXT PRIMARY KEY, url TEXT)")
        known = dict(conn.execute(f"SELECT track_id, url FROM covers WHERE track_id IN ({marks})", ids).fetchall())

    missing = [i for i in ids if i not in known]
    if missing and client:  # only someone connected to Spotify can fetch pictures
        fetched = []
        with st.spinner(f"Fetching {len(missing)} covers from Spotify..."):
            for track_id in missing:
                try:
                    images = client.track(track_id)["album"]["images"]
                except Exception:
                    break  # offline or rate limited: stop asking, grey squares show instead
                url = images[-1]["url"] if images else ""  # the last image is the smallest (64px)
                known[track_id] = url
                fetched.append((track_id, url))
        if fetched:
            with get_connection(SHARED) as conn:
                conn.executemany("INSERT OR REPLACE INTO covers (track_id, url) VALUES (?, ?)", fetched)
    return known


def cancel_logout():
    st.query_params.clear()  # removes ?logout=1 from the address


def log_out():
    token_file().unlink(missing_ok=True)  # forgetting the token is what logging out means here
    spotify_user.clear()  # drop the cached name
    st.query_params.clear()


def connect():
    try:
        sp.current_user()  # with no token, spotipy opens the Spotify login page
    except Exception as e:
        st.session_state["connect_error"] = str(e)
    spotify_user.clear()


def open_setup(user_id):
    st.session_state[f"show_setup_{user_id}"] = True


def close_setup(user_id):
    st.session_state[f"show_setup_{user_id}"] = False


def open_setup_from_demo():
    st.session_state["as_demo"] = False  # leave the demo
    st.session_state[f"show_setup_{signed_in_user_id()}"] = True  # and open Setup for your own account


def open_privacy():
    st.session_state["show_privacy"] = True


def close_privacy():
    st.session_state["show_privacy"] = False


def privacy_page():
    # every claim here describes what the code does; update it whenever what is stored changes
    contact = LINKS.get("Email", "").replace("mailto:", "")
    st.markdown("## Privacy")
    st.markdown(
        f"{APP_NAME} is a personal project by Alexis Guyennon. It is not affiliated with or endorsed by Spotify. "
        "Song, artist and album details and album covers come from Spotify."
    )
    st.markdown(
        "#### What is stored\n"
        "- **Your sign-in.** An account number from Google, used to keep your data apart from everyone else's. "
        "Your name and email address are not saved.\n"
        "- **Your listening history.** From the file you upload, one line per play: when it was played, the song, "
        "artist and album, and how long you listened. For podcasts and audiobooks, only the title and how long you listened. The file itself is read and then thrown away. Everything else "
        "in it, such as IP addresses, devices and countries, is never saved.\n"
        "- **Your Spotify connection, if you add one.** Your Client ID and the keys Spotify issues when you approve "
        "access. They let this site read a playlist you paste in, create a playlist, remove songs from a playlist and "
        "fetch album covers. It has no access to your password, your email or what you are listening to.\n"
        "- **Playlist backups.** Before songs are removed from a playlist, a copy of its song list is saved so the "
        "change can be undone."
    )
    st.markdown(
        "#### Who can see it\n"
        "Each person's data sits in its own file, and other visitors cannot open yours. Alexis runs the server and so "
        "has technical access to the files on it. Nothing is sold, shared, or used for advertising or tracking."
    )
    st.markdown(
        "#### Deleting it\n"
        "Open **Setup** in the sidebar and choose **Delete my data**. That removes your plays, your Spotify connection "
        "and your playlist backups. To cut the connection from Spotify's side as well, remove the app under "
        "[Apps in your Spotify account](https://www.spotify.com/account/apps/)."
    )
    st.markdown(
        "#### The demo\n"
        "The demo shows Alexis's own listening history, shared by choice. Nobody else's data appears in it."
    )
    if contact:
        st.markdown(f"#### Questions\nWrite to [{contact}](mailto:{contact}).")


def auth_configured():
    # sign-in is switched on by an [auth] section in .streamlit/secrets.toml
    try:
        return "auth" in st.secrets
    except Exception:
        return False  # no secrets file at all, so run with the test dropdown instead


def signed_in_user_id():
    # turns the signed-in Google account into the id used for that person's database file
    info = st.user.to_dict()
    email = (info.get("email") or "").lower()
    owner_email = (st.secrets.get("app", {}).get("owner_email") or "").lower()
    if email and email == owner_email:
        return OWNER  # your own Google account maps to your existing data
    sub = re.sub(r"[^A-Za-z0-9_-]", "", str(info.get("sub") or ""))  # Google's permanent id for the account
    if sub:
        return f"g{sub}"[:64]
    # no id from the provider: fall back to a fingerprint of the email, so the address never becomes a file name
    return "e" + hashlib.sha256(email.encode()).hexdigest()[:40]


def disconnect_spotify(user_id):
    spotify_auth.disconnect(user_id)
    st.session_state.pop(f"auth_url_{user_id}", None)


AUTH_ON = auth_configured()

HOSTED = bool(os.environ.get("AW_HOSTED"))  # set on the server, never on your laptop
if HOSTED and not AUTH_ON:
    # without sign-in the app falls back to the "Viewing as" dropdown, which would show your data to anyone
    st.error("Sign-in isn't set up on this server yet, so the site is closed.")
    st.stop()

# ---------- coming back from Spotify's sign-in page ----------
# Spotify returns people to this app with ?state=...&code=... in the address.
# The state says whose sign-in it was, so this works even though the trip started a fresh session.
if "state" in st.query_params and ("code" in st.query_params or "error" in st.query_params):
    try:
        # with Google sign-in on, the person coming back has to be the one who started the sign-in
        expected = None
        if AUTH_ON:
            expected = signed_in_user_id() if st.user.is_logged_in else "nobody"
        connected_user = spotify_auth.finish_auth(
            st.query_params["state"], st.query_params.get("code"), st.query_params.get("error"), expected
        )
        st.session_state["import_msg"] = "Spotify is connected. The playlist tools are switched on."
        st.session_state[f"show_setup_{connected_user}"] = False
        if not AUTH_ON:
            st.session_state["viewer"] = connected_user  # put the dropdown back on the user who connected
    except spotify_auth.AuthProblem as e:
        st.session_state["connect_problem"] = str(e)
    st.query_params.clear()  # remove the one-time code from the address


# ---------- who is using the app ----------
with st.sidebar:
    # my own <img> instead of st.image, so the CSS can pull it (and everything under it) upward
    st.markdown(f'<div class="aw-side-logo">{img_tag("aw-mark.png", 90)}</div>', unsafe_allow_html=True)
    if AUTH_ON:
        signed_in = st.user.is_logged_in
        # visitors who aren't signed in, or who chose to look at the demo, see the demo user
        if signed_in and not st.session_state.get("as_demo"):
            user_id = signed_in_user_id()
        else:
            user_id = DEMO
    else:
        signed_in = False
        # no sign-in configured: this dropdown stands in for it while developing
        user_id = st.selectbox("Viewing as", list(USERS), format_func=USERS.get, key="viewer")

is_owner = user_id == OWNER  # only your own user is connected to Spotify for now
uses_env = is_owner and sp is not None
read_only = user_id == DEMO  # the demo can be looked at but not changed
init_db(user_id)  # creates this user's database file the first time they show up

# the Spotify connection this user's actions go through, or None when they have none
if read_only:
    client = None  # the demo can never create or edit playlists
elif uses_env:
    client = sp if token_file().exists() else None  # your own user keeps using the .env connection
else:
    client = spotify_auth.client_for(user_id)  # everyone else connects through their own Client ID
can_use_spotify = client is not None

# covers are fetched through whoever is connected; the demo borrows the owner's connection for pictures only
cover_client = client
if read_only:
    cover_client = spotify_auth.client_for(OWNER)  # None until you've connected on this server

total_plays, first_play, last_play = library_stats(user_id)
today = date.today()
if read_only and last_play:
    # the demo is a frozen snapshot, so "today" is its last day; otherwise this week and today would be empty
    today = datetime.fromisoformat(last_play).astimezone().date()

# ---------- sidebar ----------
with st.sidebar:
    label("Account")
    if AUTH_ON and signed_in:
        st.markdown(f"**{esc(st.user.to_dict().get('name') or 'Signed in')}**", unsafe_allow_html=True)
        st.button(f"Log out of {APP_NAME}", type="tertiary", on_click=st.logout)
    elif AUTH_ON:
        st.button("Sign in with Google", type="primary", on_click=st.login)
    user = spotify_user() if uses_env and token_file().exists() else None
    if read_only:
        st.markdown("Demo data, read-only")
    elif not uses_env:
        st.markdown("Spotify connected" if client else "Not connected to Spotify")
    elif user:
        name = esc(user["name"])
        if user["url"]:
            # target="_blank" opens the profile in a new browser tab
            name = f'<a class="aw-user" href="{esc(user["url"])}" target="_blank" title="Open your Spotify profile">{name}</a>'
        # ?logout=1 reloads the page with that flag in the address; the code below reacts to it
        st.markdown(
            f'Signed in as {name}<div class="aw-sm">Not you? <a href="?logout=1" target="_self">Log out</a></div>',
            unsafe_allow_html=True,
        )
        if st.query_params.get("logout"):
            st.caption("Log out? The hourly sync stops until you connect again.")
            yes, no = st.columns(2)
            yes.button("Yes, log out", type="tertiary", on_click=log_out)
            no.button("Cancel", type="tertiary", on_click=cancel_logout)
    else:
        st.markdown("Not signed in")
        st.button("Connect Spotify", type="primary", on_click=connect)
        if st.session_state.get("connect_error"):
            st.error(st.session_state.pop("connect_error"))

    if not read_only:
        st.button("Setup", on_click=open_setup, args=(user_id,))
    elif AUTH_ON and signed_in:
        st.button("Setup", on_click=open_setup_from_demo)  # in the demo while signed in: leaves the demo and opens your Setup
    elif AUTH_ON:
        st.button("Setup", on_click=st.login)  # not signed in yet: Setup starts with signing in

    label("Your library")
    since = first_play[:4] if first_play else "–"
    if last_play is not None:
        formatted_last_play = datetime.fromisoformat(last_play)
        display_local_tz = formatted_last_play.astimezone()  # set to local
        formatted_text = display_local_tz.strftime("%Y-%m-%d %H:%M")  # back to text
        latest = formatted_text
    else:
        latest = "-"

    sync_html = ""
    sync = sync_status() if is_owner else None  # the sync log belongs to your own user
    if sync:
        when, failed = sync
        fresh = datetime.now() - when < timedelta(hours=2)  # the task runs hourly, so 2h means it's alive
        if failed:
            state, color = "Last sync failed", RED
        elif fresh:
            state, color = "Hourly sync on", GREEN
        else:
            state, color = "Sync looks paused", "#B3B3B3"
        sync_html = (
            f'<div class="aw-kv"><span>Last sync</span><span>{when:%b %d, %I:%M %p}</span></div>'
            f'<div style="color:{color};font-size:13px;margin-top:6px">● {state}</div>'
        )
    st.markdown(
        '<div class="aw-card">'
        f'<div class="aw-kv"><span>Plays stored</span><span>{total_plays:,}</span></div>'
        f'<div class="aw-kv"><span>History since</span><span>{since}</span></div>'
        f'<div class="aw-kv"><span>Latest play</span><span>{latest}</span></div>'
        f"{sync_html}</div>",
        unsafe_allow_html=True,
    )
    st.caption("Songs count after 30 seconds, podcasts and audiobooks after 60.")
    st.button("Privacy", type="tertiary", on_click=open_privacy)
    # white-space:normal lets this line wrap; aw-sm normally cuts text off with "..."
    st.markdown('<div class="aw-sm" style="white-space:normal">Not affiliated with or endorsed by Spotify.</div>', unsafe_allow_html=True)

    shown = {text: url for text, url in LINKS.items() if url}
    if shown:
        links = "".join(f'<a href="{esc(url)}" target="_blank">{esc(text)}</a>' for text, url in shown.items())
        st.markdown(
            f'<div class="aw-contact"><div class="aw-label" style="margin-top:0">Contact</div>{links}</div>',
            unsafe_allow_html=True,
        )


# ---------- header ----------
if AUTH_ON:
    with st.container(key="aw_demo_toggle"):  # the key gives this box a CSS class, used to enlarge it
        if signed_in:
            st.toggle("View with demo data", key="as_demo")  # flips between your data and the demo
        else:
            # not signed in: the demo is all there is, so the switch starts on; turning it off starts Google sign-in
            st.toggle("View with demo data", value=True, key="demo_signed_out", on_change=st.login)

st.markdown(
    f'<div class="aw-head"><div class="aw-title" role="heading" aria-level="1">{APP_NAME}</div>'
    f'{img_tag("aw-circle.png", 48)}</div><p class="aw-sub">Work with your data</p>'
    # small grey line under the subtitle, so it shows even when the sidebar is closed
    '<p class="aw-sm" style="white-space:normal;margin-top:-8px">An independent project, not affiliated with or endorsed by Spotify.</p>',
    unsafe_allow_html=True,
)

if st.session_state.get("show_privacy"):
    privacy_page()
    st.button("Back to the app", on_click=close_privacy)
    st.stop()  # the privacy page replaces the rest of the app while it's open

if read_only:
    span = "2025 and 2026"
    if first_play and last_play:
        # read the real first and last month from the snapshot, so the banner can't go out of date
        first_month = datetime.fromisoformat(first_play).astimezone().strftime("%B %Y")
        last_month = datetime.fromisoformat(last_play).astimezone().strftime("%B %Y")
        span = f"{first_month} to {last_month}"
    banner = f"You're viewing the demo: Alexis's real listening history, {span}. It's read-only, so creating and editing playlists is switched off."
    if AUTH_ON and not signed_in:
        banner += " Switch off View with demo data to sign in and load your own."
    st.info(banner)
    if AUTH_ON and not signed_in:
        st.button("Use my own data", type="primary", on_click=st.login)  # signing in is the first step

# ---------- setup page ----------
import_msg = st.session_state.pop("import_msg", None)  # set by an import, shown once after the rerun
if import_msg:
    st.success(import_msg)
connect_problem = st.session_state.pop("connect_problem", None)
if connect_problem:
    st.error(connect_problem)

# a user with no plays lands here automatically; anyone else opens it from the sidebar
show_setup = st.session_state.get(f"show_setup_{user_id}", total_plays == 0) and not read_only
if show_setup:
        # the way out sits at the top, so nobody has to scroll past the whole page to leave it
    with st.container(horizontal=True, key="aw_setup_nav"):
                st.button("Back to Main Grid", on_click=close_setup, args=(user_id,))
    st.markdown(
        f'<div class="aw-setup-title" role="heading" aria-level="2">To get full access to {APP_NAME} and its features</div>',
        unsafe_allow_html=True,
    )
    left, right = st.columns(2, gap="large")  # large = the widest space Streamlit offers between columns

    with left:
        st.markdown("#### 1. Upload your Spotify export")
        if total_plays:
            st.markdown(f"Loaded: **{total_plays:,} plays**. Upload a newer export any time to add what's missing.")
            # what is stored, year by year, so a missing or half-imported year is easy to spot
            summary = pd.DataFrame(get_yearly_summary(user_id), columns=["Year", "Song plays", "Minutes", "From", "To"])
            st.dataframe(summary, hide_index=True, width="stretch")
            st.caption("Check the From and To dates. If a year stops early or is missing, upload that year's files again.")
        else:
            st.markdown("Not uploaded yet.")
        st.caption(
            f"{APP_NAME} builds every stat from your listening history, and Spotify only hands the full "
            "history over as a download. Ask for the Extended streaming history, not Account data. "
        )
        st.caption('IMPORTANT: Make sure to tick the "Extended streaming history" box before requesting data. It usually arrives by email within a few days.')
        st.link_button("Request your data from Spotify", "https://www.spotify.com/account/privacy/")
        # the key changes after each import, which empties the box and frees the memory the files were using
        upload_round = st.session_state.get("upload_round", 0)
        uploads = st.file_uploader(
            "The zip Spotify sent you, or the Streaming_History_Audio files inside it",
            type=["zip", "json"],
            accept_multiple_files=True,
            key=f"uploads_{upload_round}",
        )
        st.caption("If you still have the zip, upload that as it is. It's smaller and more reliable than the separate files.")
        imported = False
        if st.button("Import", type="primary", disabled=not uploads):  # nothing below runs until this is clicked
            new, found, other_found, skipped, files_done, problems = 0, 0, 0, 0, 0, []
            bar = st.progress(0.0, text="Starting the import...")
            for number, upload in enumerate(uploads, start=1):
                try:
                    # plays_from_upload hands over one history file at a time; each is saved before the next is read
                    for file_name, file_plays, file_others, file_skipped in plays_from_upload(upload.name, upload.getvalue()):
                        bar.progress((number - 1) / len(uploads), text=f"Importing {file_name} ({number} of {len(uploads)})")
                        file_new = save_many_plays(user_id, file_plays)  # duplicates are ignored, so re-uploading is safe
                        save_other_listening(user_id, file_others)
                        record_import(user_id, file_name, len(file_plays), file_new)  # remembered, so Setup can list it
                        new += file_new
                        found += len(file_plays)
                        other_found += len(file_others)
                        skipped += file_skipped
                        files_done += 1
                except ImportProblem as e:
                    problems.append(str(e))  # these messages are written to be shown as they are
            bar.empty()  # remove the progress bar now that it's done
            for message in problems:
                st.error(message)
            if found or other_found:
                st.cache_data.clear()  # the cached stats were for the old data
                st.session_state["import_msg"] = (
                    f"Imported {files_done} file{'s' if files_done != 1 else ''}: {new:,} new song plays, {found - new:,} already stored, "
                    f"plus {other_found:,} stretches of podcasts, audiobooks and other listening. "
                    f"{skipped:,} entries were too short to count. Check the table below against your years."
                )
                st.session_state["upload_round"] = upload_round + 1  # a fresh, empty upload box next time
                open_setup(user_id)  # stay on Setup, so the per-year table is the next thing they see
                imported = True
            elif not problems:
                st.error("Those files had no songs in them.")
        if imported:
            st.rerun()  # kept outside any try: rerun works by raising an exception

        log = import_log(user_id)
        if log:
            with st.expander(f"Files imported ({len(log)})"):
                st.dataframe(pd.DataFrame(log, columns=["File", "Songs in file", "Imported (UTC)"]), hide_index=True, width="stretch")

    with right:
        st.markdown("#### 2. Add your own Spotify Client ID (optional)")
        if uses_env:
            st.markdown(
                "Connected through the Client ID in your `.env` file."
                if client else "Not connected. Use Connect Spotify in the sidebar."
            )
        elif client:
            st.markdown("**Spotify is connected.** Creating playlists, cleaning them up and album covers are switched on.")
            st.button("Disconnect Spotify", on_click=disconnect_spotify, args=(user_id,))
        else:
            st.caption(
                "Spotify limits an app like this one to five connected accounts. With your own free Client ID, "
                f"{APP_NAME} can create playlists, clean up playlists and show album covers on your account."
            )
            st.markdown(
                "1. Open the [Spotify developer dashboard](https://developer.spotify.com/dashboard) and choose "
                "**Create app**. This needs Spotify Premium.\n"
                "2. Give it any name and description, tick **Web API**, and paste this as the **Redirect URI**:"
            )
            st.code(spotify_auth.REDIRECT_URI, language=None)  # st.code comes with a copy button
            st.markdown("3. Save the app, open its settings and copy the **Client ID** into the box below. Not the Client secret, which looks the same.")
            typed = st.text_input("Client ID", key=f"client_id_{user_id}", placeholder="32 letters and numbers")
            if st.button("Save Client ID", disabled=not typed):
                if spotify_auth.valid_client_id(typed):
                    # start_auth returns Spotify's sign-in address; kept in session_state so reruns reuse it
                    st.session_state[f"auth_url_{user_id}"] = spotify_auth.start_auth(user_id, typed)
                else:
                    st.session_state.pop(f"auth_url_{user_id}", None)
                    st.error("That doesn't look like a Client ID. It's 32 characters, numbers and the letters a to f.")
            auth_url = st.session_state.get(f"auth_url_{user_id}")
            if auth_url:
                # target="_self" keeps it in this tab, so Spotify brings the person back to the same place
                st.markdown(
                    f'<a class="aw-linkbtn" href="{esc(auth_url)}" target="_self">Continue to Spotify</a>',
                    unsafe_allow_html=True,
                )
                st.caption("Spotify asks you to approve access, then sends you back here. The link works for 10 minutes.")

    st.caption("With only an export you can see all your stats and preview playlists, but not create or edit them on Spotify.")
    st.caption("What gets stored, and how to delete it, is on the Privacy page in the sidebar.")

    if is_owner:
        with st.expander("Demo snapshot (only you see this)"):
            st.caption("Copies your plays from 2025 and 2026 into the demo every visitor sees. Run it after you upload a newer export.")
            rebuilt = False
            if st.button("Rebuild the demo from my data"):
                count = rebuild_demo()
                st.cache_data.clear()  # the demo's numbers changed, so drop the saved ones
                st.session_state["import_msg"] = f"Demo rebuilt with {count:,} plays."
                rebuilt = True
            if rebuilt:
                st.rerun()

    with st.expander("Delete my data"):
        if is_owner:
            st.caption("Switched off for your own user, because the hourly sync writes here.")
        sure = st.checkbox(f"Yes, delete my plays, my Spotify connection and my playlist backups from {APP_NAME}", key=f"delete_sure_{user_id}")
        deleted = False
        if st.button("Delete my data", disabled=is_owner or not sure):
            with get_connection(user_id) as conn:
                conn.execute("DELETE FROM plays")
                conn.execute("DELETE FROM imports")  # the list of imported files goes with them
                conn.execute("DELETE FROM other_listening")
            disconnect_spotify(user_id)  # the saved Spotify sign-in goes too
            shutil.rmtree(BACKUP_DIR / user_id, ignore_errors=True)  # and this user's playlist backups
            st.cache_data.clear()
            st.session_state["import_msg"] = "Your data was deleted."
            deleted = True
        if deleted:
            st.rerun()
    st.stop()  # the setup page replaces the rest of the app while it's open

if total_plays == 0 and not read_only:
    st.info("No listening history here yet. Open Setup in the sidebar to upload yours, or switch to the demo.")

# ---------- tab bar ----------
# Built from three buttons instead of st.tabs, so there are no underlines to fight with.
if "tab" not in st.session_state:
    st.session_state["tab"] = TABS[0]


def pick_tab(name):
    st.session_state["tab"] = name


with st.container(key="aw_tabs"):
    for col, name in zip(st.columns(3), TABS):
        kind = "primary" if st.session_state["tab"] == name else "secondary"  # primary = the green one
        col.button(name, key=f"tab_{name}", type=kind, width="stretch", on_click=pick_tab, args=(name,))

tab = st.session_state["tab"]

# --------- one slot ----------
slot = st.empty() # create placeholder for when page loads
with slot.container():   
    # ---------- create playlist ----------
    if tab == TABS[0]:
        st.subheader("Create a playlist from your top songs")

        created = st.session_state.get("created")
        if created:
            made_name, made_count, made_id = created
            st.success(f"{made_name} was created with {made_count} songs.")
            st.link_button("Open in Spotify", f"https://open.spotify.com/playlist/{made_id}")

        label("Range")
        c1, c2, c3 = st.columns(3)
        start = c1.date_input("Start date", value=date(today.year, 1, 1))
        end = c2.date_input("End date", value=today)
        count = c3.number_input("Number of songs", min_value=1, max_value=100, value=25, step=1)

        # a horizontal container puts its children side by side, each only as wide as it needs
        problem = None  # errors are shown under the row instead of being squeezed into it
        done = False
        with st.container(horizontal=True, vertical_alignment="center"):
            if st.button("Preview", key="preview_create"):
                st.session_state.pop("created", None)
                if end < start:
                    problem = "The start date has to be before the end date."
                    st.session_state.pop("create_preview", None)
                else:
                    # the SQL uses < end, so pass the day after to include the whole last day;
                    # _local_to_utc turns both local dates into the UTC text the database stores
                    end_plus_one = (end + timedelta(days=1)).isoformat()
                    rows = get_tracks_between(user_id, _local_to_utc(start.isoformat()), _local_to_utc(end_plus_one), limit=int(count))
                    # session_state survives reruns; a normal variable would be gone on the next click
                    st.session_state["create_preview"] = {
                        "rows": rows,
                        "covers": cover_urls([r[0] for r in rows], cover_client),
                        "name": f"Top {len(rows)} · {start.isoformat()} to {end.isoformat()}",
                    }

            # read after the Preview click was handled, so the Create button sees the new list
            preview = st.session_state.get("create_preview")
            rows = preview["rows"] if preview else []  # (track_id, name, artist, plays)

            if st.button("Create playlist", type="primary", disabled=not rows or not can_use_spotify):
                try:
                    new_id = with_retry(create_playlist, client, preview["name"], f"Made with {APP_NAME}")
                    with_retry(add_tracks, client, new_id, [r[0] for r in rows])
                    st.session_state["created"] = (preview["name"], len(rows), new_id)
                    st.session_state.pop("create_preview", None)
                    done = True
                except Exception as e:
                    problem = f"Spotify refused the request: {e}"
            if rows and not done:
                st.markdown(f"Will be saved as **{preview['name']}**")
        if done:
            st.rerun()  # kept outside the try: rerun works by raising an exception
        if problem:
            st.error(problem)
        if read_only:
            st.caption("Creating playlists is switched off in the demo. The preview still works.")
        elif not can_use_spotify:
            st.caption("Creating the playlist needs a Spotify connection. Add your Client ID in Setup. The preview still works.")

        if rows:
            label("Preview")
            st.markdown(songs_html(rows, preview["covers"]), unsafe_allow_html=True)
        elif preview:
            st.info("No plays found in that range.")

    # ---------- delete from playlist ----------
    elif tab == TABS[1]:
        st.subheader("Rejuvenate a playlist")
        if not can_use_spotify:
            if read_only:
                st.info("This tool reads and edits a Spotify playlist, so it's switched off in the demo.")
            else:
                st.info("This tool reads and edits a Spotify playlist. Add your Client ID in Setup to switch it on.")
            st.stop()  # ends this run here, so nothing below is drawn

        if total_plays == 0:
            st.info("Upload your listening history in Setup first. THis tool ranks  playlist songs by how often you've played them.")
            st.stop()

        removed = st.session_state.get("removed")
        if removed:
            st.success(f"{removed[0]} songs were removed. Backup saved at {removed[1]}")

        label("Playlist")
        link = st.text_input("Playlist link or ID", placeholder="https://open.spotify.com/playlist/...")
        d1, d2 = st.columns(2)
        how_many = d1.number_input("Songs to suggest", min_value=1, max_value=50, value=5, step=1)
        min_age = d2.number_input("Skip songs added in the last (days)", min_value=0, max_value=365, value=30, step=1)

        # a horizontal container puts its children side by side, each only as wide as it needs
        problem = None  # errors are shown under the row instead of being squeezed into it
        done = False
        with st.container(horizontal=True, vertical_alignment="center"):
            if st.button("Find least played"):
                st.session_state.pop("removed", None)
                pid = playlist_id_from(link)
                if not pid:
                    problem = "Paste a playlist link first."
                else:
                    try:
                        found = with_retry(least_played, client, user_id, pid, limit=int(how_many), min_age_days=int(min_age))
                        # nonce = a fresh number per search, used in the widget keys below,
                        # so ticks from an older search can never carry over to this one
                        st.session_state["removal"] = {
                            "pid": pid,
                            "cands": found,
                            "covers": cover_urls([c[0] for c in found], cover_client),
                            "nonce": datetime.now().timestamp(),
                        }
                    except Exception as e:
                        problem = f"Could not read that playlist. It has to be one you own. ({e})"

            removal = st.session_state.get("removal")
            cands = removal["cands"] if removal else []  # (track_id, name, artist, plays, added_at)
            nonce = removal["nonce"] if removal else 0

            # The ticks are drawn further down, but their values already sit in session_state
            # from the last click. Reading them here lets the button above the list show the count.
            to_remove = [c[0] for i, c in enumerate(cands) if st.session_state.get(f"rm_{nonce}_{i}", True)]

            if cands:
                # the button stays disabled until this is ticked: the UI version of your y/n question
                sure = st.checkbox(f"Yes, remove {len(to_remove)} songs from this playlist", key=f"sure_{nonce}")
                if st.button("Remove selected songs", type="primary", disabled=not (sure and to_remove)):
                    try:
                        backup_path = with_retry(backup_playlist, client, removal["pid"], str(BACKUP_DIR/user_id))
                        with_retry(remove_tracks, client, removal["pid"], to_remove)
                        st.session_state["removed"] = (len(to_remove), str(backup_path))
                        st.session_state.pop("removal", None)
                        done = True
                    except Exception as e:
                        problem = f"Spotify refused the request: {e}"
        if done:
            st.rerun()  # kept outside the try: rerun works by raising an exception
        if problem:
            st.error(problem)

        if cands:
            st.caption("A backup of the playlist is saved before anything is removed.")

            label("Least played")
            widths = [7, 1, 1.6, 1]  # track, plays, added, remove
            h1, h2, h3, h4 = st.columns(widths)
            h1.markdown('<div class="aw-th">Track</div>', unsafe_allow_html=True)
            h2.markdown('<div class="aw-th">Plays</div>', unsafe_allow_html=True)
            h3.markdown('<div class="aw-th">Added</div>', unsafe_allow_html=True)
            h4.markdown('<div class="aw-th">Remove</div>', unsafe_allow_html=True)
            for i, (track_id, track, artist, plays, added) in enumerate(cands):
                r1, r2, r3, r4 = st.columns(widths, vertical_alignment="center")
                r1.markdown(
                    f'<div class="aw-track">{cover_tag(removal["covers"].get(track_id))}'
                    f'<div style="min-width:0"><div class="aw-name">{esc(track)}</div>'
                    f'<div class="aw-sm">{esc(artist)}</div></div></div>',
                    unsafe_allow_html=True,
                )
                r2.markdown(f"{plays:,}")
                r3.markdown(added[:10])
                # i is in the key because the same song can sit in a playlist twice
                r4.checkbox("Remove", value=True, key=f"rm_{nonce}_{i}", label_visibility="collapsed")
        elif removal:
            st.info("No songs old enough to judge yet.")

    # ---------- view your data ----------
    else:
        first_year = int(first_play[:4]) if first_play else today.year
        years = list(range(today.year, first_year - 1, -1))  # newest first

        v1, v2, v3 = st.columns(3, vertical_alignment="bottom")
        period = v1.radio("Period", ["Yearly", "Monthly", "Weekly", "Daily"], horizontal=True)

        data_start = datetime.fromisoformat(first_play).astimezone().date() if first_play else None
        data_end = datetime.fromisoformat(last_play).astimezone().date() if last_play else None
        if data_start and data_end:
            st.caption(f"Listening history on file: {data_start:%b %d, %Y} to {data_end:%b %d, %Y}. Anything played after that isn't included until a newer export is uploaded.")

        if period == "Yearly":
            year = v2.selectbox("Year", years) # year dropdown since year uses it
            # on: every card below stops at Nov 15, the last day Wrapped counts
            match_wrapped = v3.toggle("Match Wrapped dates", key="match_wrapped", help="Stops the year at November 15 so the numbers can be compared with Wrapped. Spotify confirmed that date for 2026; for earlier years it's an estimate.")
            if match_wrapped and year != '2026':
                st.caption("Unlike 2026, this year's Wrapped cut-off was never disclosed by Spotify, November 15 is a rough estimate ")
                

            start, end = year_range(year)  # the whole year, as UTC text
            last_day = date(year, 12, 31)
            if match_wrapped:
                end = _local_to_utc(f"{year}-11-16")  # the range stops just before its end, so Nov 15 is the last day in
                last_day = date(year, 11, 15)
            if year == today.year:
                last_day = min(last_day, today)  # a year still running is only averaged over the days so far
            if data_end and data_end.year == year and data_end < last_day:
                missing = (last_day - data_end).days  # days in this view that the export doesn't reach
                if missing > 7:  # a few days behind is normal; more than a week changes the totals
                    st.warning(
                        f"Your history stops on {data_end:%b %d}, so the last {missing} days of this view ({data_end + timedelta(days=1):%b %d} to {last_day:%b %d}) "
                        "are missing. Totals here will be lower than Wrapped until you upload a newer export."
                    )
                last_day = data_end  # average only over the days that have data
            days = (last_day - date(year, 1, 1)).days + 1  # +1 because both the first and last day count

            minutes = get_minutes_between(user_id, start, end)
            daily = minutes / days
            m1, m2, m3 = st.columns(3)
            m1.metric(f"Minutes, Jan 1 to Nov 15, {year}" if match_wrapped else f"Minutes listened in {year}", f"{minutes:,}")
            if year == today.year and not match_wrapped:
                days_in_year = 366 if calendar.isleap(year) else 365
                m2.metric("Projected by Dec 31", f"{round(daily * days_in_year):,}")  # daily average x days in the year
            else:
                m2.metric("Hours listened", f"{minutes / 60:,.0f}")  # a finished year or a fixed window has nothing to project
            m3.metric("Daily average", f"{daily / 60:.2f} h")

            months = get_monthly_minutes(user_id, year)  # ("2026-01", minutes) pairs
            if match_wrapped:
                # keep January to October, then add November counted only up to the 15th
                months = [m for m in months if m[0] < f"{year}-11"]
                november = get_minutes_between(user_id, _local_to_utc(f"{year}-11-01"), end)
                if november:
                    months.append((f"{year}-11", november))
            if months:
                label("Minutes per month")
                st.bar_chart(pd.DataFrame(months, columns=["Month", "Minutes"]), x="Month", y="Minutes", color=GREEN)

            artists = get_artists_between(user_id, start, end)[:10]  # (artist, plays)
            # top_tracks_between instead of top_tracks, because the covers need the track ID
            songs = get_tracks_between(user_id, start, end, limit=10)
            if match_wrapped:
                trend_month = 11  # December is outside the window, so compare October with November
            else:
                trend_month = today.month if year == today.year else 12
            trends_title = "Where it's headed" if year == today.year and not match_wrapped else "How the year ended"
            before_label = calendar.month_abbr[previous_month(year, trend_month)[1]]
            now_label = calendar.month_abbr[trend_month]
            trends = get_artist_trends(user_id, year, trend_month)
            trends_note = f"Plays per artist, {before_label} compared with {now_label}"
            heat_range = (start, end)
            skip_range, skip_min = (start, end), 10
        elif period == "Monthly":
            year = v2.selectbox("Year", years) # year dropdown since month uses it
            month = v3.selectbox(
                "Month",
                list(range(1, 13)),
                index=today.month - 1,
                format_func=lambda m: calendar.month_name[m],  # shows "November" but returns 11
            )
            minutes = int(dict(get_monthly_minutes(user_id, year)).get(f"{year}-{month:02}", 0))
            # a month still in progress is averaged over the days so far
            if (year, month) == (today.year, today.month):
                days = today.day
            else:
                days = calendar.monthrange(year, month)[1]
            m1, m2, m3 = st.columns(3)
            m1.metric(f"Minutes in {calendar.month_name[month]}", f"{minutes:,}")
            m2.metric("Hours listened", f"{minutes / 60:,.0f}")
            m3.metric("Daily average", f"{minutes / days / 60:.2f} h")

            artists = get_artists_plays(user_id, year, month)[:10]
            songs = get_tracks_between(user_id, *month_range(year, month), limit=10)
            trend_month = month
            trends_title = "Where it's headed"
            before_label = calendar.month_abbr[previous_month(year, trend_month)[1]]
            now_label = calendar.month_abbr[trend_month]
            trends = get_artist_trends(user_id, year, trend_month)
            trends_note = f"Plays per artist, {before_label} compared with {now_label}"
            heat_range = month_range(year, month)
            skip_range, skip_min = month_range(year, month), 5
        elif period == "Weekly":
            day = v3.date_input("Any day in the week", value=today)
            start, end = week_range(day)  # UTC text for the queries
            monday = day - timedelta(days=day.weekday())  # the same Monday, as a date, for the chart

            # a week still in progress is averaged over the days so far
            if monday <= today < monday + timedelta(days=7):
                days = today.weekday() + 1  # Monday is 0, so add 1 to count it
            else:
                days = 7

            minutes = int(get_minutes_between(user_id, start, end))
            m1, m2, m3 = st.columns(3)
            m1.metric(f"Minutes, week of {monday:%b %d}", f"{minutes:,}")
            m2.metric("Hours listened", f"{minutes / 60:,.1f}")
            m3.metric("Daily average", f"{minutes / days / 60:.2f} h")

            by_day = dict(get_daily_minutes(user_id, start, end))  # {"2026-11-16": 245.0, ...}
            week = []
            for i in range(7):
                key = (monday + timedelta(days=i)).isoformat()  # same text format as the dict's keys
                week.append((key, by_day.get(key, 0)))  # 0 for a day with no plays
            label("Minutes per day")
            st.bar_chart(pd.DataFrame(week, columns=["Day", "Minutes"]), x="Day", y="Minutes", color=GREEN)

            artists = get_artists_between(user_id, start, end)[:10]
            songs = get_tracks_between(user_id, start, end, limit=10)
            trends = get_weekly_trends(user_id, day)
            trends_title = "Where it's headed"
            before_label = "Last week"
            now_label = "This week"
            trends_note = "Plays per artist, last week compared with this week"
            heat_range = (start, end)
            skip_range, skip_min = (start, end), 3
        else:
            day = v3.date_input("Day", value=today)
            start, end = day_range(day)  # UTC text for the queries

            minutes = int(get_minutes_between(user_id, start, end))
            by_hour = dict(get_hourly_minutes(user_id, start, end))  # {9: 34.0, 10: 51.0, ...}

            # the hour with the most minutes; a day with no plays has none
            if by_hour:
                peak = max(by_hour, key=by_hour.get)  # compares the hours by their minutes
                peak_text = f"{peak:02}:00"  # 9 becomes "09:00"
            else:
                peak_text = "–"

            m1, m2, m3 = st.columns(3)
            m1.metric(f"Minutes on {day:%b %d}", f"{minutes:,}")
            m2.metric("Hours listened", f"{minutes / 60:,.1f}")
            m3.metric("Peak hour", peak_text)

            # all 24 hours, with 0 where nothing was played
            hours = [(f"{hour:02}", by_hour.get(hour, 0)) for hour in range(24)]
            label("Minutes per hour")
            st.bar_chart(pd.DataFrame(hours, columns=["Hour", "Minutes"]), x="Hour", y="Minutes", color=GREEN)

            artists = get_artists_between(user_id, start, end)[:10]
            songs = get_tracks_between(user_id, start, end, limit=10)
            trends = get_daily_trends(user_id, day)
            trends_title = "Where it's headed"
            before_label = "Prev"
            now_label = "Day"
            trends_note = "Plays per artist, the day before compared with this day"
            heat_range = None # since hourly chart alr covers it
            skip_range, skip_min = (start, end), 2


        # what the minutes above are made of; shown only when there is more than songs in them
        kinds = get_minutes_by_kind(user_id, *skip_range)
        if len(kinds) > 1:
            st.caption("Minutes by type: " + " · ".join(f"{KIND_NAMES.get(kind, kind)} {minutes:,}" for kind, minutes in kinds))
        skipped = get_skipped_songs(user_id, *skip_range, min_plays=skip_min)

        # row 1: the two song cards, drawn as one grid so they match in height
        if skipped:
            skipped_body = skipped_html(skipped, cover_urls([s[0] for s in skipped], cover_client))
        else:
            skipped_body = '<div class="aw-sm">Not enough plays in this period to rank skips.</div>'
        card_row(
            card_html("Top songs", songs_html(songs, cover_urls([s[0] for s in songs], cover_client))),
            card_html("Most skipped", skipped_body),
        )

        # row 2: the two artist cards
        card_row(
            card_html(("Top artists" '<div class="aw-sm" style="margin-bottom:6px;white-space:normal">Counts each song for its main artist. Wrapped also gives part credit for features.</div>'), artists_html(artists)),
            card_html(trends_title, f'<div class="aw-sm" style="margin-bottom:6px">{trends_note}</div>' + trends_html(trends, before_label, now_label)),
        )

        # "a year ago" is counted back from your latest play, not from today, because an export is always a bit out of date
        newest = datetime.fromisoformat(last_play).astimezone().date() if last_play else today
        cutoff_day = newest - timedelta(days=365)
        forgotten = get_forgotten_favs(user_id, _local_to_utc(cutoff_day.isoformat()))

        # row 3: forgotten favourites and song obsessions, drawn as one grid so they match in height
        if forgotten:
            forgotten_body = (
                f'<div class="aw-sm" style="margin-bottom:6px">Songs you played a lot and not once since {cutoff_day:%b %Y}</div>'
                + forgotten_html(forgotten, cover_urls([r[0] for r in forgotten], cover_client))
            )
        else:
            forgotten_body = '<div class="aw-sm">Nothing yet. This needs more than a year of history.</div>'
        row3 = [card_html("Forgotten favourites", forgotten_body)]  # a list, so the second card can be added only when it applies

        if period != "Daily":  # on the Daily view this would just repeat that day's top songs, so it's left out
            obsessions = get_song_obsessions(user_id, *skip_range, min_plays=3)  # only binges inside the selected period
            if obsessions:
                obsessions_body = (
                    '<div class="aw-sm" style="margin-bottom:6px">The most you\'ve played one song in a single day</div>'
                    + obsessions_html(obsessions, cover_urls([r[0] for r in obsessions], cover_client))
                )
            else:
                obsessions_body = '<div class="aw-sm">No song played enough times in one day in this period.</div>'
            row3.append(card_html("Song obsessions", obsessions_body))

        card_row(*row3)  # the * unpacks the list into separate cards

        if heat_range:
            label("When you listen")
            st.altair_chart(heatmap_chart(heatmap_grid(get_heatmap_minutes(user_id, *heat_range))))