import io
import json
import urllib.error

import pytest

from rb_library_manager.core.changes import (
    ChangeSet,
    CreateFolder,
    CreatePlaylist,
    MirrorPlaylist,
    new_ref,
)
from rb_library_manager.core.domain import Playlist, PlaylistKind
from rb_library_manager.core.writes import Outcome
from rb_library_manager.modules.spotify_sync import spotify_api
from rb_library_manager.modules.spotify_sync.logic import (
    Index,
    PlaylistPlan,
    Status,
    SyncStore,
    build_changes,
    collection_candidates,
    export_missing,
    folder_candidates,
    match_song,
    plan_playlist,
    resolve,
    title_keys,
)
from rb_library_manager.modules.spotify_sync.spotify_api import (
    SpotifyClient,
    SpotifyPlaylist,
    SpotifyTrack,
    parse_item,
)

from .fakelib import query
from .test_duplicates import library_of, track
from .test_loose_files import write_wav
from .test_writes import run, services, wait_loaded  # noqa: F401 (fixture)


def song(name, artists=("Artist",), seconds=300, song_id=None) -> SpotifyTrack:
    return SpotifyTrack(song_id or name, name, tuple(artists), "Album", seconds * 1000)


def sp_playlist(name="Mix", playlist_id="sp1") -> SpotifyPlaylist:
    return SpotifyPlaylist(playlist_id, name, "me", "Me", False, 0, "snap")


# --- normalizing ---------------------------------------------------------------------


def test_title_keys_read_spotify_versions():
    assert title_keys("Song - Extended Mix") == title_keys("Song (Extended Mix)")
    assert title_keys("Song - 2011 Remaster") == title_keys("Song")
    assert title_keys("Song - Remastered") == title_keys("Song")
    base, full = title_keys("Song - Radio Edit")
    assert base == title_keys("Song")[0]
    assert full != title_keys("Song")[1]


# --- matching ------------------------------------------------------------------------


def test_sure_match_needs_title_artist_and_length():
    library = library_of(
        [
            track("a", "Song (Extended Mix)", "Artist", 360),
            track("b", "Song (Radio Edit)", "Artist", 200),
        ]
    )
    index = Index(collection_candidates(library))
    match = match_song(song("Song - Extended Mix", seconds=361), index, None, set(), None)
    assert match.status is Status.COLLECTION
    assert match.chosen.track.id == "a"
    # Only another version: the user decides
    match = match_song(song("Song - Club Mix", seconds=420), index, None, set(), None)
    assert match.status is Status.DOUBT
    assert {c.track.id for c in match.candidates} == {"a", "b"}
    assert match_song(song("Other"), index, None, set(), None).status is Status.MISSING


def test_two_sure_copies_are_a_doubt_unless_one_is_in_the_playlist():
    library = library_of([track("a", "Song", "Artist"), track("b", "Song", "Artist")])
    index = Index(collection_candidates(library))
    assert match_song(song("Song"), index, None, set(), None).status is Status.DOUBT
    match = match_song(song("Song"), index, None, {"b"}, None)
    assert match.status is Status.COLLECTION
    assert match.chosen.track.id == "b"


def test_remembered_answers():
    library = library_of([track("a", "Song", "Artist"), track("b", "Song", "Artist")])
    index = Index(collection_candidates(library))
    chosen = library.tracks["b"].path
    assert match_song(song("Song"), index, None, set(), chosen).chosen.track.id == "b"
    assert match_song(song("Song"), index, None, set(), "").status is Status.SKIPPED


def test_folders_only_searched_when_the_collection_has_no_sure_match(tmp_path):
    library = library_of([track("a", "Song", "Artist", 300)])
    write_wav(tmp_path / "Other Artist - New Song.wav", frames=88200)
    folders = Index(folder_candidates(library, [tmp_path]))
    collection = Index(collection_candidates(library))
    assert match_song(song("Song"), collection, folders, set(), None).chosen.track.id == "a"
    # A tagless file named "Artist - Title", 2 s long
    match = match_song(song("New Song", ("Other Artist",), 2), collection, folders, set(), None)
    assert match.status is Status.FOLDER
    assert match.chosen.artist == "Other Artist"


def test_resolve_a_doubt():
    library = library_of([track("a", "Song", "Artist"), track("b", "Song", "Artist")])
    match = match_song(song("Song"), Index(collection_candidates(library)), None, set(), None)
    assert resolve(match, match.candidates[1]).status is Status.COLLECTION
    assert resolve(match, None).status is Status.SKIPPED


# --- planning ------------------------------------------------------------------------


def folder_and(playlists=(), tracks=()):
    spotify = Playlist("f", "Spotify", None, PlaylistKind.FOLDER, 1)
    return library_of(tracks, [spotify, *playlists])


def test_new_playlist_goes_in_a_new_spotify_folder():
    library = library_of([track("a", "Song", "Artist")])
    index = Index(collection_candidates(library))
    plan = plan_playlist(library, sp_playlist(), [song("Song"), song("Gone")], index, None, {}, {})
    changes = build_changes(library, [plan])
    assert isinstance(changes[0], CreateFolder)
    assert changes[1] == CreatePlaylist("Mix", ("a",), changes[0].ref)


def test_existing_playlist_is_mirrored_by_link_or_name():
    existing = Playlist("p9", "Mix", "f", PlaylistKind.PLAYLIST, 1, ("b", "x"))
    library = folder_and([existing], [track("a", "Song", "Artist"), track("b", "B", "Artist")])
    index = Index(collection_candidates(library))
    plan = plan_playlist(library, sp_playlist(), [song("Song"), song("B")], index, None, {}, {})
    assert plan.target is existing
    (change,) = build_changes(library, [plan])
    assert change == MirrorPlaylist("p9", "Mix", ("b", "x"), ("a", "b"))
    assert change.counts() == (1, 1)
    # Linked under another name, and nothing to do when it already matches
    renamed = Playlist("p9", "Old name", "f", PlaylistKind.PLAYLIST, 1, ("a",))
    library = folder_and([renamed], [track("a", "Song", "Artist")])
    plan = plan_playlist(
        library, sp_playlist(), [song("Song")], Index(collection_candidates(library)),
        None, {"sp1": "p9"}, {},
    )  # fmt: skip
    assert plan.target is renamed
    assert build_changes(library, [plan]) == []


def test_same_name_gets_a_number():
    taken = Playlist("p9", "Mix", "f", PlaylistKind.PLAYLIST, 1)
    library = folder_and([taken])
    index = Index([])
    plan = plan_playlist(library, sp_playlist(), [], index, None, {"other": "p9"}, {})
    assert plan.target is None
    (change,) = build_changes(library, [plan])
    assert change == CreatePlaylist("Mix (2)", (), "f")


def test_folder_files_are_added_once(tmp_path):
    library = library_of([])
    write_wav(tmp_path / "Artist - Song.wav", frames=88200)
    folders = Index(folder_candidates(library, [tmp_path]))
    plans = [
        plan_playlist(
            library, sp_playlist(name, pid), [song("Song", seconds=2)], Index([]), folders, {}, {}
        )
        for name, pid in (("One", "s1"), ("Two", "s2"))
    ]
    changes = build_changes(library, plans)
    adds = [c for c in changes if type(c).__name__ == "AddTrack"]
    assert len(adds) == 1
    assert [c.track_ids for c in changes if isinstance(c, CreatePlaylist)] == [
        (adds[0].ref,),
        (adds[0].ref,),
    ]


def test_store_round_trip_and_links(tmp_path):
    store = SyncStore.load(tmp_path / "s.json")
    store.choices["x"] = ""
    existing = Playlist("p9", "Mix", "f", PlaylistKind.PLAYLIST, 1)
    assert store.update_links(folder_and([existing]), [sp_playlist()])
    store.save()
    again = SyncStore.load(tmp_path / "s.json")
    assert again.links == {"sp1": "p9"} and again.choices == {"x": ""}


def test_export_missing(tmp_path):
    gone = match_song(song("Gone"), Index([]), None, set(), None)
    plan = PlaylistPlan(sp_playlist(), [gone], None)
    assert export_missing([plan], tmp_path / "m.csv") == 1
    assert "Gone" in (tmp_path / "m.csv").read_text(encoding="utf-8-sig")


# --- writing -------------------------------------------------------------------------


def test_folder_and_playlist_inside_it(qtbot, services):  # noqa: F811
    library, pending, writes = services
    ref = new_ref()
    changes = (CreateFolder(ref, "Spotify"), CreatePlaylist("Mix", ("t1", "t2"), ref))
    pending.add(ChangeSet("Spotify", changes))
    assert run(qtbot, writes, writes.apply).outcome is Outcome.OK
    wait_loaded(qtbot, library)
    lib = library.library
    folder = next(p for p in lib.playlists.values() if p.name == "Spotify")
    assert folder.kind is PlaylistKind.FOLDER
    (mix,) = [p for p in lib.children(folder.id)]
    assert mix.name == "Mix" and mix.track_ids == ("t1", "t2")


def test_mirror_keeps_rows_and_fixes_order(qtbot, services, fake_library):  # noqa: F811
    library, pending, writes = services
    # Friday holds t2, t1. Target: t3, t1, t3 (t2 leaves, t3 twice, new order)
    before = dict(query(fake_library, "SELECT ContentID, ID FROM djmdSongPlaylist"))
    mirror = MirrorPlaylist("p2", "Friday", ("t2", "t1"), ("t3", "t1", "t3"))
    assert mirror.counts() == (2, 1)
    pending.add(ChangeSet("Sync", (mirror,)))
    assert run(qtbot, writes, writes.apply).outcome is Outcome.OK
    wait_loaded(qtbot, library)
    assert library.library.playlists["p2"].track_ids == ("t3", "t1", "t3")
    rows = query(
        fake_library,
        "SELECT ID, TrackNo FROM djmdSongPlaylist WHERE PlaylistID='p2' AND ContentID='t1'",
    )
    assert rows == [(before["t1"], 2)]  # the entry that stayed kept its row


def test_mirror_refuses_a_changed_playlist(qtbot, services):  # noqa: F811
    library, pending, writes = services
    pending.add(ChangeSet("Sync", (MirrorPlaylist("p2", "Friday", ("t1",), ("t3",)),)))
    result = run(qtbot, writes, writes.apply)
    assert result.outcome is Outcome.FAILED
    wait_loaded(qtbot, library)
    assert library.library.playlists["p2"].track_ids == ("t2", "t1")


# --- the API client ------------------------------------------------------------------


def test_parse_item_reads_new_and_old_shapes():
    data = {
        "id": "1", "name": "Song", "duration_ms": 1000, "type": "track",
        "artists": [{"name": "A"}, {"name": "B"}], "album": {"name": "Al"},
        "external_ids": {"isrc": "usabc"},
    }  # fmt: skip
    assert parse_item({"item": data}) == SpotifyTrack("1", "Song", ("A", "B"), "Al", 1000, "USABC")
    assert parse_item({"track": data}).artist == "A, B"
    assert parse_item({"item": {**data, "type": "episode"}}) is None
    assert parse_item({"item": None}) is None


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_client_pages_filters_and_retries(monkeypatch):
    monkeypatch.setattr(
        spotify_api,
        "_token_request",
        lambda form: {"access_token": "tok", "expires_in": 3600, "refresh_token": "new"},
    )
    pages = {
        "/me": {"id": "me", "display_name": "Me"},
        "/me/playlists?limit=50": {
            "items": [
                {"id": "a", "name": "Mine", "owner": {"id": "me"}, "items": {"total": 2}},
                {"id": "b", "name": "Followed", "owner": {"id": "x"}},
                {"id": "c", "name": "Shared", "owner": {"id": "x"}, "collaborative": True},
            ],
            "next": None,
        },
    }
    calls = []

    def opener(request, timeout):
        url = request.full_url.removeprefix(spotify_api.API_URL)
        calls.append(url)
        if len(calls) == 1:  # one rate limit first
            raise urllib.error.HTTPError(
                request.full_url, 429, "", {"Retry-After": "0"}, io.BytesIO(b"{}")
            )
        return FakeResponse(json.dumps(pages[url]).encode())

    tokens = []
    client = SpotifyClient("cid", "old", tokens.append, opener=opener, sleep=lambda _s: None)
    playlists = client.my_playlists()
    assert [p.name for p in playlists] == ["Mine", "Shared"]
    assert playlists[0].total == 2
    assert tokens == ["new"]  # a rotated refresh token is saved


def test_expired_sign_in(monkeypatch):
    def refused(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url, 400, "", {}, io.BytesIO(b'{"error": "invalid_grant"}')
        )

    monkeypatch.setattr(spotify_api.urllib.request, "urlopen", refused)
    with pytest.raises(spotify_api.SignInRequiredError):
        SpotifyClient("cid", "old").me()


def test_sign_in_with_a_fake_browser(monkeypatch):
    import threading
    import urllib.parse
    import urllib.request

    monkeypatch.setattr(spotify_api, "REDIRECT_PORT", 0)
    forms = []
    monkeypatch.setattr(
        spotify_api, "_token_request", lambda form: forms.append(form) or {"refresh_token": "r"}
    )

    def browser(url):
        params = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        back = f"{params['redirect_uri']}?code=abc&state={params['state']}"
        threading.Thread(target=lambda: urllib.request.urlopen(back, timeout=5).read()).start()

    assert spotify_api.sign_in("cid", browser, timeout_s=10) == "r"
    assert forms[0]["code"] == "abc" and forms[0]["code_verifier"]


# --- the module ----------------------------------------------------------------------


class MemoryTokens:
    def __init__(self, tokens=None):
        self.tokens = dict(tokens or {})

    def get(self, client_id):
        return self.tokens.get(client_id)

    def set(self, client_id, token):
        self.tokens[client_id] = token

    def delete(self, client_id):
        self.tokens.pop(client_id, None)


class FakeClient:
    def __init__(self, songs):
        self.songs = songs

    def me(self):
        return spotify_api.SpotifyUser("me", "Me")

    def my_playlists(self, cancelled=lambda: False):
        return [sp_playlist("Weekend", "w"), sp_playlist("Friday", "f")]

    def playlist_tracks(self, playlist_id, cancelled=lambda: False):
        return self.songs[playlist_id]


@pytest.fixture
def module(qtbot, settings, fake_library, tmp_path, monkeypatch):
    from rb_library_manager.core.context import AppContext
    from rb_library_manager.core.library import LibraryController
    from rb_library_manager.core.pending import PendingChanges
    from rb_library_manager.core.player import Player
    from rb_library_manager.core.writes import WriteService
    from rb_library_manager.modules.spotify_sync import widget as widget_module

    songs = {
        # Fake library: t1 "First Song" (Artist One, 300 s), t2 "Second Song" (Artist Two, 245 s)
        "w": [song("First Song", ("Artist One",), 300), song("Unknown", ("Nobody",))],
        "f": [song("Second Song", ("Somebody",), 245), song("First Song", ("Artist One",), 300)],
    }
    monkeypatch.setattr(widget_module, "SpotifyClient", lambda *a, **k: FakeClient(songs))
    settings.spotify_client_id = "cid"
    settings.spotify_folders = []
    library = LibraryController(settings)
    pending = PendingChanges()
    writes = WriteService(library, pending, tmp_path / "data")
    context = AppContext(settings, library, pending, writes, Player(settings))
    widget = widget_module.SpotifySyncWidget(context, tokens=MemoryTokens({"cid": "refresh"}))
    qtbot.addWidget(widget)
    library.load_file(fake_library)
    qtbot.waitUntil(lambda: widget.library is not None and widget.list.count() == 2, timeout=10000)
    return widget, context


def test_module_compares_answers_and_queues(qtbot, module):
    from PySide6.QtCore import Qt

    widget, context = module
    assert widget.account.text() == "Spotify: connected as Me"
    widget._check_all(True)
    widget.compare()
    qtbot.waitUntil(lambda: len(widget.plans) == 2, timeout=10000)
    weekend, friday = widget.plans
    assert [m.status for m in weekend.matches] == [Status.COLLECTION, Status.MISSING]
    # "Second Song" by another artist, same length: a doubt
    assert friday.matches[0].status is Status.DOUBT
    song_item = widget.tree.topLevelItem(1).child(0)
    candidate_item = song_item.child(0)
    candidate_item.setCheckState(0, Qt.CheckState.Checked)
    assert widget.plans[1].matches[0].status is Status.COLLECTION
    assert song_item.text(3) == "In the Collection"

    widget.replicate()
    (changeset,) = context.pending.changesets
    kinds = [type(c).__name__ for c in changeset.changes]
    assert kinds == ["CreateFolder", "CreatePlaylist", "CreatePlaylist"]
    assert changeset.changes[2].track_ids == ("t2", "t1")
    assert not widget.replicate_button.isEnabled()  # once is enough
    assert widget.store.choices == {"Second Song": context.library.library.tracks["t2"].path}


def test_disconnect_forgets_the_sign_in(qtbot, module):
    widget, _ = module
    widget.disconnect_spotify()
    assert widget.tokens.get("cid") is None
    assert widget.main.currentWidget() is widget.welcome_page


# --- the Spotify playlist of missing songs -------------------------------------------


def test_missing_songs_once_each_without_local_files():
    library = library_of([track("a", "Song", "Artist"), track("b", "Song", "Artist")])
    index = Index(collection_candidates(library))
    local = SpotifyTrack("", "Local", ("X",), "", 1000, is_local=True)
    plans = [
        plan_playlist(library, sp_playlist("One", "1"), [song("Gone"), song("Song"), local],
                      index, None, {}, {}),
        plan_playlist(library, sp_playlist("Two", "2"), [song("Gone"), song("Lost")],
                      index, None, {}, {}),
    ]  # fmt: skip
    from rb_library_manager.modules.spotify_sync.logic import missing_songs

    missing = missing_songs(plans)
    assert [s.name for s in missing.songs] == ["Gone", "Lost"]
    assert [s.name for s in missing.doubts] == ["Song"]  # two copies: still to choose
    assert missing.local == 1


def test_client_creates_and_fills_in_chunks(monkeypatch):
    monkeypatch.setattr(
        spotify_api,
        "_token_request",
        lambda form: {
            "access_token": "tok",
            "expires_in": 3600,
            "scope": " ".join(spotify_api.SCOPES),
        },
    )
    sent = []

    def opener(request, timeout):
        body = json.loads(request.data) if request.data else None
        sent.append(
            (request.get_method(), request.full_url.removeprefix(spotify_api.API_URL), body)
        )
        if request.full_url.endswith("/me/playlists"):
            return FakeResponse(json.dumps({"id": "new", "name": body["name"]}).encode())
        return FakeResponse(b'{"snapshot_id": "s"}')

    client = SpotifyClient("cid", "r", opener=opener)
    playlist = client.create_playlist("Missing", "desc")
    client.set_playlist_tracks(playlist.id, [str(n) for n in range(150)])
    assert sent[0] == (
        "POST",
        "/me/playlists",
        {"name": "Missing", "public": False, "description": "desc"},
    )
    method, path, body = sent[1]
    assert (method, path, len(body["uris"])) == ("PUT", "/playlists/new/items", 100)
    assert body["uris"][0] == "spotify:track:0"
    assert sent[2][0] == "POST" and len(sent[2][2]["uris"]) == 50


def test_old_sign_in_lacks_the_permission(monkeypatch):
    monkeypatch.setattr(
        spotify_api, "_token_request",
        lambda form: {"access_token": "t", "scope": "playlist-read-private"},
    )  # fmt: skip
    with pytest.raises(spotify_api.PermissionMissingError):
        SpotifyClient("cid", "r").create_playlist("x")


def test_module_makes_the_missing_playlist(qtbot, module, monkeypatch):
    from rb_library_manager.modules.spotify_sync import widget as widget_module

    widget, _ = module
    made = []
    client = widget.client
    client.create_playlist = lambda name, description="": (
        made.append(name) or sp_playlist(name, "m")
    )
    client.set_playlist_tracks = lambda playlist_id, ids: made.append((playlist_id, ids))

    class Dialog:
        def __init__(self, missing, doubts, local, existing, parent):
            self.include_doubts = type("Box", (), {"isChecked": lambda self: False})()
            self.existing = existing

        def exec(self):
            return True

        def playlist_name(self):
            return "Missing in Rekordbox"

        def replaces(self):
            return self.existing is not None

        def deleteLater(self):
            pass

    monkeypatch.setattr(widget_module, "MissingPlaylistDialog", Dialog)
    widget._check_all(True)
    widget.compare()
    qtbot.waitUntil(lambda: len(widget.plans) == 2, timeout=10000)
    widget.make_missing_playlist()
    qtbot.waitUntil(lambda: widget.store.missing_playlist_id == "m", timeout=10000)
    assert made == ["Missing in Rekordbox", ("m", ["Unknown"])]
    # The second time it replaces the same playlist's songs, and the list hides it
    widget.make_missing_playlist()
    qtbot.waitUntil(lambda: len(made) == 3, timeout=10000)
    assert made[2] == ("m", ["Unknown"])
    widget._fill_playlists()
    assert widget.list.count() == 2


def test_missing_playlist_dialog(qtbot):
    from rb_library_manager.modules.spotify_sync.dialogs import MissingPlaylistDialog

    dialog = MissingPlaylistDialog(3, 2, 0, "Missing in Rekordbox")
    qtbot.addWidget(dialog)
    assert dialog.replaces() and dialog.count() == 3  # read after it closes, too
    dialog.include_doubts.setChecked(True)
    assert dialog.count() == 5
    dialog.new.setChecked(True)
    assert not dialog.replaces() and dialog.playlist_name() == "Missing in Rekordbox"
    fresh = MissingPlaylistDialog(0, 0, 1, None)
    qtbot.addWidget(fresh)
    assert not fresh.replaces()
    assert not fresh.buttons.button(fresh.buttons.StandardButton.Ok).isEnabled()


def test_playlist_filter_and_tick_all_visible(qtbot, module):
    from PySide6.QtCore import Qt

    widget, _ = module
    widget.filter.setText("WEEK")  # case ignored
    hidden = [widget.list.item(r).isHidden() for r in range(widget.list.count())]
    assert hidden == [False, True]
    widget._check_all(True)  # only the visible one
    assert widget._checked_ids() == ["w"]
    assert widget.ticked.text() == "1 playlist ticked"
    widget.filter.clear()
    assert not any(widget.list.item(r).isHidden() for r in range(widget.list.count()))
    assert widget.list.item(1).checkState() == Qt.CheckState.Unchecked


def test_song_filter(qtbot, module):
    widget, _ = module
    widget._check_all(True)
    widget.compare()
    qtbot.waitUntil(lambda: len(widget.plans) == 2, timeout=10000)

    def visible():
        return {
            widget.tree.topLevelItem(t).child(r).text(0)
            for t in range(widget.tree.topLevelItemCount())
            if not widget.tree.topLevelItem(t).isHidden()
            for r in range(widget.tree.topLevelItem(t).childCount())
            if not widget.tree.topLevelItem(t).child(r).isHidden()
        }

    assert visible() == {"First Song", "Unknown", "Second Song"}
    widget.show_filter.setCurrentIndex(widget.show_filter.findData("missing"))
    assert visible() == {"Unknown"}
    assert widget.tree.topLevelItem(1).isHidden()  # Friday has nothing missing
    widget.show_filter.setCurrentIndex(widget.show_filter.findData("doubt"))
    assert visible() == {"Second Song"}
    widget.show_filter.setCurrentIndex(widget.show_filter.findData("both"))
    assert visible() == {"Unknown", "Second Song"}
