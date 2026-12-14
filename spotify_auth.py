import base64
import hashlib
import os
import re
import secrets
import time
from urllib.parse import urlencode

import requests
import spotipy
from cryptography.fernet import Fernet, InvalidToken

from db import SHARED, get_connection

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
# only what the playlist tools need; reading someone's recent plays is left out on purpose
SCOPE = "playlist-read-private playlist-modify-private playlist-modify-public"
# where Spotify sends people back to; each user registers this exact address in their own Spotify app
REDIRECT_URI = os.environ.get("AW_REDIRECT_URI", "http://127.0.0.1:8501")
PENDING_SECONDS = 600  # a sign-in has to be finished within 10 minutes of being started
TOKEN_KEY = os.environ.get("AW_TOKEN_KEY")

def _seal(text):
    if not TOKEN_KEY or not text:
        return text
    return "enc:" + Fernet(TOKEN_KEY.encode()).encrypt(text.encode()).decode()


def _open(text):
    if not text or not text.startswith("enc:"):
        return text
    if not TOKEN_KEY:
        return None
    try:
        return Fernet(TOKEN_KEY.encode()).decrpyt(text[4:].encode()).decode()
    except InvalidToken:
        return None

class AuthProblem(Exception):
    # raised with a message that is safe to show the person
    pass


def valid_client_id(text):
    # Spotify Client IDs are 32 characters, digits and the letters a to f
    return bool(re.fullmatch(r"[0-9a-fA-F]{32}", text.strip()))


def _get(user_id, key):
    with get_connection(user_id) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def _set(user_id, values):
    # values = {key: value}; saved together, so a token is never stored half-written
    with get_connection(user_id) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.executemany("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", list(values.items()))


def disconnect(user_id):
    # forgets this user's Spotify sign-in; their plays are untouched
    with get_connection(user_id) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.execute("DELETE FROM settings WHERE key LIKE 'spotify_%'")


def start_auth(user_id, client_id):
    # step 1 of the sign-in: returns the Spotify address to send the person to
    verifier = secrets.token_urlsafe(64)  # a one-time secret that only this server knows
    # Spotify gets a fingerprint of the secret now and the secret itself later, which proves both requests came from here
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)  # random label Spotify hands back, so the return trip can be matched to this user
    with get_connection(SHARED) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS pending_auth (state TEXT PRIMARY KEY, user_id TEXT, client_id TEXT, verifier TEXT, created REAL)"
        )
        conn.execute("DELETE FROM pending_auth WHERE created < ?", (time.time() - PENDING_SECONDS,))  # clear out stale ones
        conn.execute("INSERT INTO pending_auth VALUES (?, ?, ?, ?, ?)", (state, user_id, client_id.strip(), verifier, time.time()))
    query = {
        "client_id": client_id.strip(),
        "response_type": "code",
        "redirect_uri": REDIRECT_URI,
        "state": state,
        "scope": SCOPE,
        "code_challenge_method": "S256",
        "code_challenge": challenge,
    }
    return f"{AUTHORIZE_URL}?{urlencode(query)}"


def _token_request(body):
    try:
        response = requests.post(TOKEN_URL, data=body, timeout=15)
    except requests.exceptions.RequestException:
        raise AuthProblem("Could not reach Spotify. Check your connection and try again.")
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.status_code != 200 or "access_token" not in data:
        reason = data.get("error_description") or data.get("error") or f"status {response.status_code}"
        raise AuthProblem(f"Spotify refused the sign-in: {reason}")
    return data


def _save_tokens(user_id, client_id, data, old_refresh=None):
    _set(user_id, {
        "spotify_client_id": client_id,
        "spotify_access_token": _seal(data["access_token"]),
        # Spotify doesn't always send a new refresh token; when it doesn't, the old one stays valid
        "spotify_refresh_token": _seal(data.get("refresh_token") or old_refresh or ""),
        "spotify_expires_at": str(time.time() + int(data.get("expires_in", 3600))),
    })


def finish_auth(state, code, error=None, expected_user=None):
    # step 2: Spotify sent the person back with ?state=...&code=...; returns the user id that is now connected
    with get_connection(SHARED) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS pending_auth (state TEXT PRIMARY KEY, user_id TEXT, client_id TEXT, verifier TEXT, created REAL)"
        )
        row = conn.execute("SELECT user_id, client_id, verifier, created FROM pending_auth WHERE state = ?", (state,)).fetchone()
        conn.execute("DELETE FROM pending_auth WHERE state = ?", (state,))  # each sign-in can be finished only once
    if not row:
        raise AuthProblem("That Spotify sign-in wasn't started here, or was already used. Start again from Setup.")
    user_id, client_id, verifier, created = row
    if expected_user and user_id != expected_user:
        # stops a link started by one person from attaching someone else's Spotify account to them
        raise AuthProblem("That Spotify sign-in belongs to a different account. Start again from Setup.")
    if time.time() - created > PENDING_SECONDS:
        raise AuthProblem("That Spotify sign-in took too long. Start again from Setup.")
    if error or not code:
        raise AuthProblem("Spotify sign-in was cancelled.")
    data = _token_request({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "client_id": client_id,
        "code_verifier": verifier,
    })
    _save_tokens(user_id, client_id, data)
    return user_id


def client_for(user_id):
    # returns a ready Spotify client for this user, or None when they haven't connected
    client_id = _get(user_id, "spotify_client_id")
    access = _open(_get(user_id, "spotify_access_token"))
    refresh = _open(_get(user_id, "spotify_refresh_token"))
    if not (client_id and access):
        return None
    expires_at = float(_get(user_id, "spotify_expires_at") or 0)
    if time.time() > expires_at - 60:  # access tokens last an hour; renew a minute early
        if not refresh:
            return None
        try:
            data = _token_request({"grant_type": "refresh_token", "refresh_token": refresh, "client_id": client_id})
        except AuthProblem:
            return None  # the sign-in was revoked or Spotify is unreachable; they can reconnect from Setup
        _save_tokens(user_id, client_id, data, old_refresh=refresh)
        access = data["access_token"]
    return spotipy.Spotify(auth=access)  # auth= takes a ready-made access token