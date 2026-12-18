from datetime import datetime
from pathlib import Path

import pytest

from rb_library_manager.core.changes import ChangeSet, RemoveRepeats, RemoveTrack, TrashFile
from rb_library_manager.core.context import AppContext
from rb_library_manager.core.domain import Library, Playlist, PlaylistKind, SourceInfo, Track
from rb_library_manager.core.library import LibraryController, LibraryState
from rb_library_manager.core.pending import PendingChanges
from rb_library_manager.core.player import Player
from rb_library_manager.core.writes import Outcome, WriteService
from rb_library_manager.modules.duplicates.logic import (
    Criterion,
    normalize_artists,
    normalize_title,
    search,
)

from .fakelib import execute, query


def track(track_id, title, artist="", length=300, path=None, size=0) -> Track:
    return Track(
        id=track_id, title=title, artist=artist, album="", genre="", key="", bpm=None,
        length_s=length, rating=0, path=str(path or f"C:/Music/{track_id}.mp3"),
        file_size=size, file_type="MP3", bitrate=320, sample_rate=44100, date_added=None,
        analysed=True,
    )  # fmt: skip


def library_of(tracks, playlists=()) -> Library:
    source = SourceInfo("fake", Path("master.db"), None, frozenset(), datetime.now())
    return Library(
        source=source,
        tracks={t.id: t for t in tracks},
        playlists={p.id: p for p in playlists},
        my_tags={},
    )


# --- logic ---------------------------------------------------------------------------


def test_normalize_title_keeps_versions_apart():
    assert normalize_title("Café del Mar (Original Mix)") == normalize_title("CAFE DEL MAR")
    assert normalize_title("Song (feat. Someone)") == normalize_title("Song ft. Someone")
    assert normalize_title("Song (Extended Mix)") != normalize_title("Song")


def test_normalize_artists_ignores_order_and_featuring():
    assert normalize_artists("A feat. B") == normalize_artists("B & A")
    assert normalize_artists("Beyoncé") == normalize_artists("BEYONCE")


def test_same_song_needs_similar_length():
    library = library_of(
        [
            track("a", "Song (Original Mix)", "Artist", 300),
            track("b", "song", "ARTIST", 301),
            track("c", "Song", "Artist", 420),  # an extended version
            track("d", "Other", "Artist", 300),
        ]
    )
    result = search(library, None, {Criterion.SAME_SONG}, repeats=False)
    assert [[t.id for t in g.tracks] for g in result.groups] == [["a", "b"]]
    assert result.groups[0].reasons == {Criterion.SAME_SONG}


def test_same_file_compares_content_of_same_size_files(tmp_path):
    for name, data in (("a.mp3", b"x" * 10), ("b.mp3", b"x" * 10), ("c.mp3", b"y" * 10)):
        (tmp_path / name).write_bytes(data)
    library = library_of(
        [track(i, f"Title {i}", path=tmp_path / f"{i}.mp3", size=10) for i in ("a", "b", "c")]
    )
    result = search(library, None, {Criterion.SAME_FILE}, repeats=False)
    assert [[t.id for t in g.tracks] for g in result.groups] == [["a", "b"]]


def test_repeats_and_playlist_scope():
    tracks = [track("a", "A"), track("b", "B"), track("c", "C")]
    playlists = [
        Playlist("p1", "One", None, PlaylistKind.PLAYLIST, 1, ("a", "b", "a", "a")),
        Playlist("p2", "Two", None, PlaylistKind.PLAYLIST, 2, ("c", "c")),
    ]
    library = library_of(tracks, playlists)
    result = search(library, ["p1"], set(), repeats=True)
    assert result.tracks_searched == 2
    assert [(r.playlist.id, r.track.id, r.count) for r in result.repeats] == [("p1", "a", 3)]


# --- writing -------------------------------------------------------------------------


@pytest.fixture
def services(qtbot, settings, fake_library, tmp_path):
    library = LibraryController(settings)
    library.load_file(fake_library)
    qtbot.waitUntil(lambda: library.state is LibraryState.LOADED, timeout=10000)
    pending = PendingChanges()
    writes = WriteService(library, pending, tmp_path / "data")
    return library, pending, writes


def apply(qtbot, library, writes, action=None):
    with qtbot.waitSignal(writes.finished, timeout=10000) as blocker:
        (action or writes.apply)()
    result = blocker.args[0]
    if result.outcome is Outcome.OK:
        qtbot.waitUntil(lambda: library.state is LibraryState.LOADED, timeout=10000)
    return result


def make_track_folders(fake_library: Path, track_id: str, name: str) -> list[Path]:
    share = fake_library.parent / "share" / "PIONEER"
    analysis = share / "USBANLZ" / "abc" / name
    artwork = share / "Artwork" / "abc" / name
    for folder in (analysis, artwork):
        folder.mkdir(parents=True)
    (analysis / "ANLZ0000.DAT").write_bytes(b"analysis")
    (artwork / "artwork.jpg").write_bytes(b"image")
    execute(
        fake_library,
        f"UPDATE djmdContent SET AnalysisDataPath = '/PIONEER/USBANLZ/abc/{name}/ANLZ0000.DAT', "
        f"ImagePath = '/PIONEER/Artwork/abc/{name}/artwork.jpg' WHERE ID = '{track_id}'",
    )
    return [analysis, artwork]


def test_remove_track_cleans_everything_and_restores(
    qtbot, settings, fake_library, tmp_path, monkeypatch
):
    folders = make_track_folders(fake_library, "t2", "uuid-two")
    library = LibraryController(settings)
    library.load_file(fake_library)
    qtbot.waitUntil(lambda: library.state is LibraryState.LOADED, timeout=10000)
    pending = PendingChanges()
    writes = WriteService(library, pending, tmp_path / "data")
    trashed = []
    monkeypatch.setattr("rb_library_manager.core.writes.send2trash", trashed.append)
    t2 = library.library.tracks["t2"]
    pending.add(
        ChangeSet(
            "Remove",
            (RemoveTrack("t2", t2.title, t2.path, ("Friday",)), TrashFile(t2.path)),
        )
    )

    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.OK, result.error
    assert "t2" not in library.library.tracks
    # Friday had t2 then t1: t1 moved up to position 1
    assert query(fake_library, "SELECT ContentID, TrackNo FROM djmdSongPlaylist "
                 "WHERE PlaylistID = 'p2'") == [("t1", 1)]  # fmt: skip
    # Its artist had no other track, so it went too; t1's artist stays
    artists = {row[0] for row in query(fake_library, "SELECT ID FROM djmdArtist")}
    assert "a2" not in artists and "a1" in artists
    # Analysis and artwork folders are gone, but kept in the backup
    assert not any(folder.exists() for folder in folders)
    assert len(result.backup.extras) == 2
    assert trashed == [t2.path]

    restored = apply(qtbot, library, writes, lambda: writes.restore(result.backup))
    assert restored.outcome is Outcome.OK
    assert "t2" in library.library.tracks
    assert (folders[0] / "ANLZ0000.DAT").read_bytes() == b"analysis"
    assert (folders[1] / "artwork.jpg").read_bytes() == b"image"


def test_remove_track_cleans_my_tags_and_cues(qtbot, services, fake_library):
    library, pending, writes = services
    t1 = library.library.tracks["t1"]
    pending.add(ChangeSet("Remove", (RemoveTrack("t1", t1.title, t1.path),)))
    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.OK, result.error
    for table in ("djmdSongMyTag", "djmdCue", "djmdSongPlaylist"):
        assert query(fake_library, f"SELECT COUNT(*) FROM {table} WHERE ContentID = 't1'") == [(0,)]


def test_remove_repeats_keeps_the_first_entry(qtbot, settings, fake_library, tmp_path):
    execute(
        fake_library,
        "INSERT INTO djmdSongPlaylist (ID, PlaylistID, ContentID, TrackNo, created_at, "
        "updated_at) VALUES ('x1', 'p2', 't2', 3, '2026-01-01', '2026-01-01'), "
        "('x2', 'p2', 't1', 4, '2026-01-01', '2026-01-01'), "
        "('x3', 'p2', 't2', 5, '2026-01-01', '2026-01-01')",
    )
    library = LibraryController(settings)
    library.load_file(fake_library)
    qtbot.waitUntil(lambda: library.state is LibraryState.LOADED, timeout=10000)
    pending = PendingChanges()
    writes = WriteService(library, pending, tmp_path / "data")
    assert library.library.playlists["p2"].track_ids == ("t2", "t1", "t2", "t1", "t2")
    pending.add(ChangeSet("Repeats", (RemoveRepeats("p2", "Friday", "t2", "Second Song", 2),)))

    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.OK, result.error
    rows = query(
        fake_library,
        "SELECT ContentID, TrackNo FROM djmdSongPlaylist WHERE PlaylistID = 'p2' ORDER BY TrackNo",
    )
    assert rows == [("t2", 1), ("t1", 2), ("t1", 3)]


def test_remove_repeats_refuses_when_the_playlist_changed(qtbot, services):
    library, pending, writes = services
    pending.add(ChangeSet("Repeats", (RemoveRepeats("p2", "Friday", "t2", "Second Song", 1),)))
    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.FAILED and result.library_intact


# --- UI ------------------------------------------------------------------------------


@pytest.fixture
def module(qtbot, settings, fake_library, tmp_path):
    from rb_library_manager.modules.duplicates.widget import DuplicatesWidget

    # t3 becomes another copy of t1
    execute(
        fake_library,
        "UPDATE djmdContent SET Title = 'First Song (Original Mix)', ArtistID = 'a1', "
        "Length = 301 WHERE ID = 't3'",
    )
    library = LibraryController(settings)
    pending = PendingChanges()
    writes = WriteService(library, pending, tmp_path / "data")
    context = AppContext(settings, library, pending, writes, Player(settings))
    widget = DuplicatesWidget(context)
    qtbot.addWidget(widget)
    library.load_file(fake_library)
    qtbot.waitUntil(lambda: widget.library is not None, timeout=10000)
    return widget, context


def test_find_and_queue_a_removal(qtbot, module, monkeypatch):
    widget, context = module
    widget.search()
    qtbot.waitUntil(lambda: widget.result is not None, timeout=10000)
    assert widget.tree.topLevelItemCount() == 1
    group = widget.tree.topLevelItem(0)
    assert group.text(0) == "2 tracks · same title and artist"

    class Accept:
        def __init__(self, tracks, playlists, whole_groups, parent):
            self.whole_groups = whole_groups

        def exec(self):
            return True

        def trash_files(self):
            return True

        def deleteLater(self):
            pass

    monkeypatch.setattr("rb_library_manager.modules.duplicates.widget.RemoveDialog", Accept)
    third = next(
        group.child(i) for i in range(2) if group.child(i).text(0).startswith("First Song (")
    )
    third.setSelected(True)
    widget.remove_selected()
    changes = context.pending.changesets[0].changes
    assert isinstance(changes[0], RemoveTrack) and changes[0].track_id == "t3"
    assert changes[0].playlists == ("Warmup",)
    assert changes[1] == TrashFile("C:/Music/third.wav")
    assert third.text(11) == "Remove + trash"
    assert not widget.remove_button.isEnabled()

    widget.hide_selected()
    assert widget.tree.topLevelItemCount() == 0
