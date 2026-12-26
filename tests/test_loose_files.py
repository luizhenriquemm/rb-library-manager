import os
import wave
from datetime import datetime
from pathlib import Path

import pytest
from pyrekordbox.rbxml import RekordboxXml

from rb_library_manager.core.changes import (
    AddTrack,
    ChangeSet,
    CreatePlaylist,
    RelinkTrack,
    TrashFile,
    new_track_ref,
)
from rb_library_manager.core.context import AppContext
from rb_library_manager.core.domain import (
    Library,
    Playlist,
    PlaylistKind,
    SourceInfo,
    Track,
)
from rb_library_manager.core.library import LibraryController, LibraryState
from rb_library_manager.core.pending import PendingChanges
from rb_library_manager.core.player import Player
from rb_library_manager.core.tags import Tags, read_tags
from rb_library_manager.core.writes import Outcome, WriteService
from rb_library_manager.modules.loose_files.dialogs import playlist_choices
from rb_library_manager.modules.loose_files.logic import (
    MatchKind,
    path_key,
    scan,
    smart_playlists_by_track,
    suggested_folders,
    tracks_in_no_playlist,
)
from rb_library_manager.modules.loose_files.xml_export import export_xml

from .fakelib import execute


def write_wav(path: Path, frames: int = 4410) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(44100)
        audio.writeframes(b"\0\0" * frames)
    return path


def track(track_id, path, size=0, in_sampler=False) -> Track:
    return Track(
        id=track_id, title=f"Title {track_id}", artist="", album="", genre="", key="",
        bpm=None, length_s=0, rating=0, path=str(path), file_size=size, file_type="",
        bitrate=0, sample_rate=0, date_added=None, analysed=False, in_sampler=in_sampler,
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


def test_path_key_ignores_separators_case_and_unicode_form():
    assert path_key("C:\\Music\\Café.mp3") == path_key("c:/music/CAFE\u0301.MP3")


def test_scan_finds_loose_files_and_matches_missing_tracks(tmp_path):
    music = tmp_path / "music"
    known = write_wav(music / "known.wav")
    moved = write_wav(music / "new place" / "moved.wav", frames=1000)
    renamed = write_wav(music / "renamed.wav", frames=2000)
    write_wav(music / "other.wav", frames=3000)
    (music / "notes.txt").write_text("not music")
    write_wav(music / "._hidden.wav")
    library = library_of(
        [
            track("k", known),
            track("m1", tmp_path / "old" / "moved.wav", size=moved.stat().st_size),
            track("m2", tmp_path / "old" / "gone.wav", size=renamed.stat().st_size),
            track("s", tmp_path / "sampler.wav", in_sampler=True),
        ]
    )

    result = scan(library, [music])

    assert result.files_seen == 4
    assert {t.id for t in result.missing} == {"m1", "m2"}
    loose = {f.path.name: f for f in result.loose}
    assert set(loose) == {"moved.wav", "renamed.wav", "other.wav"}
    assert (loose["moved.wav"].match.id, loose["moved.wav"].match_kind) == (
        "m1",
        MatchKind.NAME_AND_SIZE,
    )
    assert (loose["renamed.wav"].match.id, loose["renamed.wav"].match_kind) == (
        "m2",
        MatchKind.SIZE,
    )
    assert loose["other.wav"].match is None


def test_suggested_folders_is_the_common_folder_per_drive(tmp_path):
    library = library_of(
        [
            track("a", tmp_path / "Music" / "House" / "a.mp3"),
            track("b", tmp_path / "Music" / "Techno" / "b.mp3"),
            track("s", tmp_path / "Sampler" / "s.wav", in_sampler=True),
        ]
    )
    assert suggested_folders(library) == [tmp_path / "Music"]


def test_tracks_in_no_playlist_ignore_smart_playlists_and_sampler():
    tracks = [track("a", "a.mp3"), track("b", "b.mp3"), track("s", "s.wav", in_sampler=True)]
    playlists = [
        Playlist("p", "Set", None, PlaylistKind.PLAYLIST, 1, ("a",)),
        Playlist("x", "Auto", None, PlaylistKind.SMART, 2, ("a", "b")),
    ]
    library = library_of(tracks, playlists)
    assert [t.id for t in tracks_in_no_playlist(library)] == ["b"]
    assert smart_playlists_by_track(library)["b"] == ["Auto"]


def test_playlist_choices_follow_the_tree():
    playlists = [
        Playlist("f", "Sets", None, PlaylistKind.FOLDER, 1),
        Playlist("p1", "Friday", "f", PlaylistKind.PLAYLIST, 1),
        Playlist("p2", "Warmup", None, PlaylistKind.PLAYLIST, 2),
        Playlist("s", "Auto", None, PlaylistKind.SMART, 3),
    ]
    choices = playlist_choices(library_of([], playlists))
    assert [label for label, _ in choices] == ["Sets / Friday", "Warmup"]


def test_read_tags_falls_back_to_file_name(tmp_path):
    tags = read_tags(write_wav(tmp_path / "Some Track.wav", frames=44100 * 2))
    assert tags.title == "Some Track"
    assert tags.length_s == 2


def test_export_xml(tmp_path):
    files = [
        (write_wav(tmp_path / "a.wav"), Tags("A", "Artist A", year=2024)),
        (write_wav(tmp_path / "b é.wav"), Tags("B")),
    ]
    destination = tmp_path / "out.xml"
    export_xml(destination, files, "Imported")

    xml = RekordboxXml(str(destination))
    assert xml.num_tracks == 2
    first = xml.get_track(0)
    assert (first.Name, first.Artist, first.Location) == ("A", "Artist A", str(files[0][0]))
    playlist = xml.get_playlist("Imported")
    assert playlist.get_tracks() == [1, 2]


# --- writing -------------------------------------------------------------------------


@pytest.fixture
def services(qtbot, settings, fake_library, tmp_path):
    library = LibraryController(settings)
    library.load_file(fake_library)
    qtbot.waitUntil(lambda: library.state is LibraryState.LOADED, timeout=10000)
    pending = PendingChanges()
    writes = WriteService(library, pending, tmp_path / "data")
    return library, pending, writes


def apply(qtbot, library, writes):
    with qtbot.waitSignal(writes.finished, timeout=10000) as blocker:
        writes.apply()
    result = blocker.args[0]
    if result.outcome is Outcome.OK:
        qtbot.waitUntil(lambda: library.state is LibraryState.LOADED, timeout=10000)
    return result


def test_add_tracks_and_put_them_in_a_new_playlist(qtbot, services, tmp_path):
    library, pending, writes = services
    first = write_wav(tmp_path / "files" / "new one.wav")
    second = write_wav(tmp_path / "files" / "new two.wav")
    refs = [new_track_ref(), new_track_ref()]
    changes = (
        AddTrack(refs[0], str(first), "New One", "Someone", "An Album", "House", 2024),
        AddTrack(refs[1], str(second), "New Two", "Someone"),
        CreatePlaylist("Fresh", tuple(refs)),
    )
    pending.add(ChangeSet("Add", changes))

    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.OK, result.error

    loaded = library.library
    added = {t.title: t for t in loaded.tracks.values() if t.title.startswith("New")}
    assert set(added) == {"New One", "New Two"}
    one = added["New One"]
    assert (one.artist, one.album, one.genre) == ("Someone", "An Album", "House")
    assert path_key(one.path) == path_key(first)
    # Existing artists are reused: one "Someone" for both tracks
    assert added["New Two"].artist == "Someone"
    fresh = [p for p in loaded.playlists.values() if p.name == "Fresh"]
    assert fresh[0].track_ids == (one.id, added["New Two"].id)


def test_adding_a_file_already_in_the_collection_fails_safely(qtbot, services, fake_library):
    library, pending, writes = services
    existing = library.library.tracks["t1"].path
    pending.add(ChangeSet("Add", (AddTrack(new_track_ref(), existing, "Again"),)))
    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.FAILED
    assert result.library_intact


def test_relink_points_a_track_to_its_new_file(qtbot, services, tmp_path):
    library, pending, writes = services
    old = library.library.tracks["t1"]
    new_file = write_wav(tmp_path / "moved" / "first.wav")
    pending.add(ChangeSet("Relink", (RelinkTrack("t1", old.title, old.path, str(new_file)),)))

    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.OK, result.error
    relinked = library.library.tracks["t1"]
    assert path_key(relinked.path) == path_key(new_file)
    # The track keeps its identity: playlists and title
    assert relinked.title == old.title
    assert "t1" in library.library.playlists["p2"].track_ids


def test_relink_and_add_in_one_apply(qtbot, services, tmp_path):
    # Found on a copy of a real library: an existing and a new track in one commit
    library, pending, writes = services
    old = library.library.tracks["t1"]
    moved = write_wav(tmp_path / "moved" / "first.wav")
    added = write_wav(tmp_path / "files" / "added.wav")
    ref = new_track_ref()
    changes = (
        RelinkTrack("t1", old.title, old.path, str(moved)),
        AddTrack(ref, str(added), "Added", "New Artist", "New Album", "New Genre"),
        CreatePlaylist("Both", ("t1", ref)),
    )
    pending.add(ChangeSet("Both", changes))
    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.OK, result.error
    tracks = library.library.tracks
    new = next(t for t in tracks.values() if t.title == "Added")
    assert (new.artist, new.album, new.genre) == ("New Artist", "New Album", "New Genre")
    both = next(p for p in library.library.playlists.values() if p.name == "Both")
    assert both.track_ids == ("t1", new.id)


def test_relink_refuses_when_the_track_moved_meanwhile(qtbot, services, tmp_path):
    library, pending, writes = services
    new_file = write_wav(tmp_path / "moved" / "first.wav")
    change = RelinkTrack("t1", "First Song", "C:/Elsewhere/first.mp3", str(new_file))
    pending.add(ChangeSet("Relink", (change,)))
    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.FAILED and result.library_intact


def test_trash_only_needs_no_backup_and_ignores_rekordbox(qtbot, services, tmp_path, monkeypatch):
    library, pending, writes = services
    trashed = []
    monkeypatch.setattr("rb_library_manager.core.writes.send2trash", trashed.append)
    monkeypatch.setattr("rb_library_manager.core.library.is_rekordbox_running", lambda: True)
    loose = write_wav(tmp_path / "loose.wav")
    pending.add(ChangeSet("Trash", (TrashFile(str(loose)),)))

    assert writes.blocker() is None
    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.OK
    assert result.backup is None
    assert trashed == [str(loose)]
    assert writes.backups.list() == []


def test_trash_failure_becomes_a_warning_and_stays_pending(qtbot, services, tmp_path, monkeypatch):
    library, pending, writes = services
    locked = str(tmp_path / "x.wav")
    trashed = []

    def send(path):
        if path == locked:
            raise OSError("locked")
        trashed.append(path)

    monkeypatch.setattr("rb_library_manager.core.writes.send2trash", send)
    monkeypatch.setattr("rb_library_manager.core.writes.TRASH_RETRY_SECONDS", 0)
    free = str(tmp_path / "y.wav")
    pending.add(ChangeSet("Trash", (TrashFile(locked), TrashFile(free)), "loose_files"))
    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.OK
    assert trashed == [free]
    assert "locked" in result.warnings[0]
    assert result.kept_files == (locked,)
    assert "locked" in writes.log.entries()[0].error
    # Only the file that stayed is pending, ready for another try.
    (kept,) = pending.changesets
    assert kept.changes == (TrashFile(locked),)
    assert kept.module_id == "loose_files"


def test_trash_unloads_the_file_from_the_player(qtbot, services, settings, tmp_path, monkeypatch):
    """A file playing in the app's player is unloaded, then trashed.

    A plain delete stands in for the trash: on Windows it fails the same way on a locked file.
    """
    library, pending, writes = services
    monkeypatch.setattr("rb_library_manager.core.writes.send2trash", os.remove)
    settings.volume = 0.0
    player = Player(settings)
    AppContext(settings, library, pending, writes, player)
    other = write_wav(tmp_path / "other.wav", frames=88200)
    playing = write_wav(tmp_path / "playing.wav", frames=88200)

    player.play_file(other)
    pending.add(ChangeSet("Trash", (TrashFile(str(playing)),)))
    assert apply(qtbot, library, writes).outcome is Outcome.OK
    assert player.current is not None  # another file keeps playing

    playing = write_wav(tmp_path / "playing.wav", frames=88200)
    player.play_file(playing)
    qtbot.waitUntil(lambda: player.is_playing, timeout=5000)
    pending.add(ChangeSet("Trash", (TrashFile(str(playing).upper()),)))
    result = apply(qtbot, library, writes)
    assert result.outcome is Outcome.OK and not result.warnings
    assert player.current is None
    assert not playing.exists()
    player.clear()


# --- UI ------------------------------------------------------------------------------


@pytest.fixture
def module(qtbot, settings, fake_library, tmp_path):
    from rb_library_manager.modules.loose_files.widget import LooseFilesWidget

    # Leave t3 in no playlist
    execute(fake_library, "DELETE FROM djmdSongPlaylist WHERE PlaylistID = 'p3'")
    library = LibraryController(settings)
    pending = PendingChanges()
    writes = WriteService(library, pending, tmp_path / "data")
    context = AppContext(settings, library, pending, writes, Player(settings))
    widget = LooseFilesWidget(context)
    qtbot.addWidget(widget)
    library.load_file(fake_library)
    qtbot.waitUntil(lambda: widget.stack.currentWidget() is widget.tabs, timeout=10000)
    return widget, context


def test_scan_and_queue_a_trash(qtbot, module, tmp_path):
    widget, context = module
    music = tmp_path / "music"
    write_wav(music / "a.wav")
    write_wav(music / "b.wav")
    context.settings.loose_folders = [str(music)]
    tab = widget.files_tab

    tab.scan()
    qtbot.waitUntil(lambda: tab.result is not None, timeout=10000)
    assert tab.table.model().rowCount() == 2
    assert "2 music files are not in the Collection." in tab.status.text()

    tab.table.selectRow(0)
    assert tab.trash_button.isEnabled() and not tab.relink_button.isEnabled()
    tab.trash_selected()
    assert context.pending.count == 1
    assert context.pending.changesets[0].module_id == "loose_files"
    assert not tab.trash_button.isEnabled()  # already queued
    pending_texts = [tab.table.model().index(row, 6).data() for row in range(2)]
    assert sorted(pending_texts) == ["", "Trash"]


def test_no_playlist_tab_creates_a_playlist(qtbot, module, monkeypatch):
    widget, context = module
    tab = widget.playlist_tab
    assert [t.id for t in tab.table.source_model.tracks] == ["t3"]
    monkeypatch.setattr(
        "rb_library_manager.modules.loose_files.widget.QInputDialog.getText",
        lambda *args, **kwargs: ("Later", True),
    )
    tab.table.selectRow(0)
    tab.create_playlist()
    change = context.pending.changesets[0].changes[0]
    assert change == CreatePlaylist("Later", ("t3",))
    assert tab.table.model().index(0, 8).data() == "Later"
