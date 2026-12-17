import hashlib
import tempfile
from pathlib import Path

import pytest

from rb_library_manager.core.capabilities import Capability
from rb_library_manager.core.domain import PlaylistKind
from rb_library_manager.sources.base import LoadCancelledError
from rb_library_manager.sources.masterdb import MasterDbSource


def load(path, cancelled=lambda: False, progress=None):
    steps = []
    library = MasterDbSource(path, "7.3.0").load(
        progress or (lambda i, n, key: steps.append(key)), cancelled
    )
    return library, steps


def snapshots():
    return set(Path(tempfile.gettempdir()).glob("rblm-snapshot-*"))


def test_reads_tracks_and_skips_deleted(fake_library):
    library, _ = load(fake_library)
    assert set(library.tracks) == {"t1", "t2", "t3"}
    first = library.tracks["t1"]
    assert (first.title, first.artist, first.album, first.genre, first.key) == (
        "First Song", "Artist One", "Album One", "House", "Am",
    )  # fmt: skip
    assert first.bpm == 128.0
    assert first.length_s == 300
    assert first.file_type == "MP3"
    assert first.analysed
    assert first.date_added.isoformat() == "2025-05-01"
    assert library.tracks["t3"].bpm is None
    assert library.tracks["t2"].album == ""


def test_reads_playlists_folders_and_smart_playlists(fake_library):
    library, _ = load(fake_library)
    assert library.playlists["p1"].kind is PlaylistKind.FOLDER
    assert library.playlists["p4"].kind is PlaylistKind.SMART
    assert library.playlists["p2"].parent_id == "p1"
    assert library.playlists["p3"].parent_id is None
    # Order follows TrackNo, not insertion
    assert library.playlists["p2"].track_ids == ("t2", "t1")
    assert [p.id for p in library.children(None)] == ["p1", "p3", "p4"]
    # A deleted track's playlist entry is kept as an ID but not returned as a track
    assert [t.id for t in library.tracks_in("p3")] == ["t3"]


def test_reads_my_tags_cues_and_history(fake_library):
    library, _ = load(fake_library)
    assert library.my_tags["1"].is_group
    assert library.my_tags["m1"].group_id == "1"
    assert library.tracks["t1"].my_tag_ids == ("m1", "m2")
    cues = library.cues["t1"]
    assert [(c.kind, c.position_ms, c.end_ms) for c in cues] == [(0, 1000, None), (1, 32000, 64000)]
    assert library.history_sessions == 1


def test_source_info(fake_library):
    library, steps = load(fake_library)
    assert library.source.kind == "master_db"
    assert library.source.location == fake_library
    assert library.source.rekordbox_version == "7.3.0"
    assert Capability.WRITE in library.source.capabilities
    assert steps[0] == "copy" and steps[-1] == "done"


def test_original_file_untouched_and_snapshot_removed(fake_library):
    before_hash = hashlib.sha256(fake_library.read_bytes()).hexdigest()
    before_snapshots = snapshots()
    load(fake_library)
    assert hashlib.sha256(fake_library.read_bytes()).hexdigest() == before_hash
    assert snapshots() == before_snapshots


def test_cancel_stops_loading(fake_library):
    before_snapshots = snapshots()
    with pytest.raises(LoadCancelledError):
        load(fake_library, cancelled=lambda: True)
    assert snapshots() == before_snapshots


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load(tmp_path / "master.db")


def test_file_that_is_not_a_library(tmp_path):
    path = tmp_path / "master.db"
    path.write_bytes(b"this is not a database" * 100)
    with pytest.raises(Exception, match="not a database"):
        load(path)
