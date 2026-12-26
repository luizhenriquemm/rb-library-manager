"""A small Spotify Web API client: sign in with the user's own app, read their playlists.

Each user registers their own app in Spotify's Developer Dashboard (D28), so the
project ships no credentials. Signing in uses the Authorization Code flow with
PKCE: no client secret, the browser opens Spotify's page and returns to a local
address on this computer.

Only the standard library is used. Every call blocks: run them off the UI thread.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, HTTPServer

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API_URL = "https://api.spotify.com/v1"
DASHBOARD_URL = "https://developer.spotify.com/dashboard"

# The redirect URI the user registers in their app. Spotify requires the loopback
# IP ("localhost" is refused) and, for PKCE, accepts any port with the same path.
REDIRECT_HOST = "127.0.0.1"
REDIRECT_PORT = 43821
REDIRECT_PATH = "/callback"
REDIRECT_URI = f"http://{REDIRECT_HOST}:{REDIRECT_PORT}{REDIRECT_PATH}"

# Reading playlists, and creating a private one with the songs missing from Rekordbox.
SCOPES = ("playlist-read-private", "playlist-read-collaborative", "playlist-modify-private")
MODIFY_SCOPE = "playlist-modify-private"
MAX_ITEMS_PER_WRITE = 100
SIGN_IN_TIMEOUT_S = 300
MAX_RETRIES = 3

ITEM_FIELDS = "id,name,duration_ms,type,is_local,artists(name),album(name),external_ids(isrc)"
ITEMS_FIELDS = f"next,total,items(is_local,item({ITEM_FIELDS}),track({ITEM_FIELDS}))"


class SpotifyError(Exception):
    """A Spotify request failed."""


class SignInRequiredError(SpotifyError):
    """The saved sign-in is gone or no longer valid: the user must connect again."""


class SignInCancelledError(SpotifyError):
    pass


class PermissionMissingError(SpotifyError):
    """The sign-in predates a permission the app now asks for: connect again."""


@dataclass(frozen=True)
class SpotifyUser:
    id: str
    name: str


@dataclass(frozen=True)
class SpotifyPlaylist:
    id: str
    name: str
    owner_id: str
    owner_name: str
    collaborative: bool
    total: int
    snapshot_id: str


@dataclass(frozen=True)
class SpotifyTrack:
    id: str  # empty for local files
    name: str
    artists: tuple[str, ...]
    album: str
    duration_ms: int
    isrc: str = ""
    is_local: bool = False

    @property
    def artist(self) -> str:
        return ", ".join(self.artists)

    @property
    def key(self) -> str:
        """Identifies the song across syncs, also for local files (which have no ID)."""
        if self.id:
            return self.id
        return "local:" + "|".join([self.name, self.artist, str(self.duration_ms // 1000)])


# --- tokens --------------------------------------------------------------------------


class TokenStore:
    """Keeps the refresh token in the system's credential store (keyring)."""

    SERVICE = "rb-library-manager"

    def _user(self, client_id: str) -> str:
        return f"spotify:{client_id}"

    def get(self, client_id: str) -> str | None:
        import keyring

        try:
            return keyring.get_password(self.SERVICE, self._user(client_id))
        except Exception:
            return None

    def set(self, client_id: str, refresh_token: str) -> None:
        import keyring

        keyring.set_password(self.SERVICE, self._user(client_id), refresh_token)

    def delete(self, client_id: str) -> None:
        import keyring

        with contextlib.suppress(Exception):
            keyring.delete_password(self.SERVICE, self._user(client_id))


# --- signing in ----------------------------------------------------------------------


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _bind_server(handler) -> HTTPServer:
    """The registered port if it is free, else any free port (PKCE allows that)."""
    try:
        return HTTPServer((REDIRECT_HOST, REDIRECT_PORT), handler)
    except OSError:
        return HTTPServer((REDIRECT_HOST, 0), handler)


PAGE = (
    "<!DOCTYPE html><html><head><meta charset='utf-8'><title>rb-library-manager</title>"
    "</head><body style='font-family:sans-serif;margin:3em'><h2>{0}</h2>"
    "<p>You can close this tab and return to the app.</p></body></html>"
)


def sign_in(
    client_id: str,
    open_url: Callable[[str], object],
    cancelled: Callable[[], bool] = lambda: False,
    timeout_s: float = SIGN_IN_TIMEOUT_S,
) -> str:
    """Open Spotify's sign-in page and wait for the user. Returns the refresh token."""
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(24)
    result: dict[str, str] = {}
    received = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 (http.server's name)
            url = urllib.parse.urlparse(self.path)
            if url.path != REDIRECT_PATH:
                self.send_error(404)
                return
            query = dict(urllib.parse.parse_qsl(url.query))
            if query.get("state") != state:
                self.send_error(400)
                return
            result.update(query)
            ok = "code" in query
            body = PAGE.format("Connected to Spotify." if ok else "Spotify sign-in was refused.")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))
            received.set()

        def log_message(self, *args) -> None:  # keep the console quiet
            pass

    server = _bind_server(Handler)
    server.timeout = 0.25
    redirect_uri = f"http://{REDIRECT_HOST}:{server.server_address[1]}{REDIRECT_PATH}"
    params = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": " ".join(SCOPES),
        "code_challenge_method": "S256",
        "code_challenge": challenge,
    }
    try:
        open_url(AUTHORIZE_URL + "?" + urllib.parse.urlencode(params))
        deadline = time.monotonic() + timeout_s
        while not received.is_set():
            if cancelled() or time.monotonic() > deadline:
                raise SignInCancelledError("Sign-in cancelled")
            server.handle_request()
    finally:
        server.server_close()

    if "code" not in result:
        raise SpotifyError(result.get("error", "access_denied"))
    tokens = _token_request(
        {
            "grant_type": "authorization_code",
            "code": result["code"],
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": verifier,
        }
    )
    if not tokens.get("refresh_token"):
        raise SpotifyError("Spotify returned no refresh token")
    return tokens["refresh_token"]


def _token_request(form: dict[str, str]) -> dict:
    data = urllib.parse.urlencode(form).encode("ascii")
    request = urllib.request.Request(
        TOKEN_URL, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        body = _error_body(error)
        if body.get("error") in ("invalid_grant", "invalid_client"):
            raise SignInRequiredError(body.get("error_description") or body["error"]) from error
        raise SpotifyError(f"HTTP {error.code}: {body.get('error', '')}") from error
    except (TimeoutError, urllib.error.URLError, OSError) as error:
        raise SpotifyError(str(error)) from error


def _error_body(error: urllib.error.HTTPError) -> dict:
    try:
        return json.loads(error.read() or b"{}")
    except (ValueError, OSError):
        return {}


# --- the API -------------------------------------------------------------------------


class SpotifyClient:
    """Reads the signed-in user's playlists. Not thread-safe: one task at a time."""

    def __init__(
        self,
        client_id: str,
        refresh_token: str,
        on_new_refresh_token: Callable[[str], None] = lambda _token: None,
        opener: Callable = urllib.request.urlopen,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.client_id = client_id
        self.refresh_token = refresh_token
        self._on_new_refresh_token = on_new_refresh_token
        self._open = opener
        self._sleep = sleep
        self._access_token: str | None = None
        self._expires_at = 0.0
        self.scopes: set[str] | None = None  # granted scopes, once known

    def _token(self) -> str:
        if self._access_token is None or time.monotonic() > self._expires_at - 60:
            tokens = _token_request(
                {
                    "grant_type": "refresh_token",
                    "refresh_token": self.refresh_token,
                    "client_id": self.client_id,
                }
            )
            self._access_token = tokens["access_token"]
            self._expires_at = time.monotonic() + float(tokens.get("expires_in", 3600))
            if tokens.get("scope") is not None:
                self.scopes = set(str(tokens["scope"]).split())
            # Spotify may rotate the refresh token: the old one then stops working.
            new = tokens.get("refresh_token")
            if new and new != self.refresh_token:
                self.refresh_token = new
                self._on_new_refresh_token(new)
        return self._access_token

    def get(self, path_or_url: str, params: dict | None = None) -> dict:
        return self.request("GET", path_or_url, params)

    def request(
        self, method: str, path_or_url: str, params: dict | None = None, body: dict | None = None
    ) -> dict:
        url = path_or_url if path_or_url.startswith("http") else API_URL + path_or_url
        if params:
            url += "?" + urllib.parse.urlencode(params)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        for attempt in range(MAX_RETRIES + 1):
            headers = {"Authorization": f"Bearer {self._token()}"}
            if data is not None:
                headers["Content-Type"] = "application/json"
            request = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with self._open(request, timeout=30) as response:
                    return json.loads(response.read() or b"{}")
            except urllib.error.HTTPError as error:
                body = _error_body(error)
                message = (body.get("error") or {}).get("message", "")
                if error.code == 401 and attempt == 0:
                    self._access_token = None  # expired early: refresh once and retry
                    continue
                if error.code == 429 and attempt < MAX_RETRIES:
                    if (body.get("error") or {}).get("reason") == "QUOTA_EXCEEDED":
                        raise SpotifyError("Spotify quota exceeded; try again later") from error
                    self._sleep(min(float(error.headers.get("Retry-After") or 2), 30))
                    continue
                if error.code == 403 and method != "GET":
                    raise PermissionMissingError(message or "Forbidden") from error
                if error.code >= 500 and attempt < MAX_RETRIES:
                    self._sleep(1 + attempt)
                    continue
                raise SpotifyError(f"HTTP {error.code}: {message}".rstrip(": ")) from error
            except (TimeoutError, urllib.error.URLError, OSError) as error:
                raise SpotifyError(str(error)) from error
        raise SpotifyError("Spotify kept refusing the request")

    def me(self) -> SpotifyUser:
        data = self.get("/me")
        return SpotifyUser(data["id"], data.get("display_name") or data["id"])

    def my_playlists(self, cancelled: Callable[[], bool] = lambda: False) -> list[SpotifyPlaylist]:
        """Playlists the user owns or collaborates on (not the ones they only follow)."""
        user = self.me()
        playlists = []
        url: str | None = API_URL + "/me/playlists?limit=50"
        while url:
            if cancelled():
                raise SignInCancelledError("Cancelled")
            data = self.get(url)
            for item in data.get("items") or []:
                if not item:
                    continue
                owner = item.get("owner") or {}
                collaborative = bool(item.get("collaborative"))
                if owner.get("id") != user.id and not collaborative:
                    continue
                count = item.get("items") or item.get("tracks") or {}
                playlists.append(
                    SpotifyPlaylist(
                        id=item["id"],
                        name=item.get("name") or "",
                        owner_id=owner.get("id", ""),
                        owner_name=owner.get("display_name") or owner.get("id", ""),
                        collaborative=collaborative,
                        total=int(count.get("total") or 0),
                        snapshot_id=item.get("snapshot_id") or "",
                    )
                )
            url = data.get("next")
        return playlists

    def playlist_tracks(
        self, playlist_id: str, cancelled: Callable[[], bool] = lambda: False
    ) -> list[SpotifyTrack]:
        """The playlist's songs in order. Podcast episodes and unavailable items are skipped."""
        tracks = []
        url: str | None = f"{API_URL}/playlists/{playlist_id}/items?" + urllib.parse.urlencode(
            {"limit": 100, "additional_types": "track", "fields": ITEMS_FIELDS}
        )
        while url:
            if cancelled():
                raise SignInCancelledError("Cancelled")
            data = self.get(url)
            for entry in data.get("items") or []:
                track = parse_item(entry)
                if track is not None:
                    tracks.append(track)
            url = data.get("next")
        return tracks

    # --- writing (only the playlist of missing songs) ------------------------------

    def can_modify(self) -> bool:
        """False when the sign-in is known to lack the permission to create playlists."""
        self._token()
        return self.scopes is None or MODIFY_SCOPE in self.scopes

    def create_playlist(self, name: str, description: str = "") -> SpotifyPlaylist:
        """A new private playlist of the user's."""
        if not self.can_modify():
            raise PermissionMissingError(MODIFY_SCOPE)
        data = self.request(
            "POST",
            "/me/playlists",
            body={"name": name, "public": False, "description": description},
        )
        owner = data.get("owner") or {}
        return SpotifyPlaylist(
            id=data["id"],
            name=data.get("name") or name,
            owner_id=owner.get("id", ""),
            owner_name=owner.get("display_name") or owner.get("id", ""),
            collaborative=False,
            total=0,
            snapshot_id=data.get("snapshot_id") or "",
        )

    def set_playlist_tracks(self, playlist_id: str, track_ids: list[str]) -> None:
        """Make the playlist hold exactly these songs, in order (replaces what it had)."""
        if not self.can_modify():
            raise PermissionMissingError(MODIFY_SCOPE)
        uris = [f"spotify:track:{track_id}" for track_id in track_ids]
        path = f"/playlists/{playlist_id}/items"
        first, rest = uris[:MAX_ITEMS_PER_WRITE], uris[MAX_ITEMS_PER_WRITE:]
        self.request("PUT", path, body={"uris": first})
        for start in range(0, len(rest), MAX_ITEMS_PER_WRITE):
            self.request("POST", path, body={"uris": rest[start : start + MAX_ITEMS_PER_WRITE]})


def parse_item(entry: dict) -> SpotifyTrack | None:
    """One entry of a playlist's items. The object moved from "track" to "item" in 2026."""
    item = entry.get("item") or entry.get("track")
    if not item or item.get("type", "track") != "track":
        return None
    return SpotifyTrack(
        id=item.get("id") or "",
        name=item.get("name") or "",
        artists=tuple(a.get("name", "") for a in item.get("artists") or [] if a.get("name")),
        album=(item.get("album") or {}).get("name") or "",
        duration_ms=int(item.get("duration_ms") or 0),
        isrc=((item.get("external_ids") or {}).get("isrc") or "").upper(),
        is_local=bool(entry.get("is_local") or item.get("is_local")),
    )
