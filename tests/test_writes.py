import pytest

from rb_library_manager.core.backups import BackupStore, sha256
from rb_library_manager.core.changes import AddToPlaylist, ChangeSet, CreatePlaylist
from rb_library_manager.core.library import LibraryController, LibraryState
from rb_library_manager.core.pending import PendingChanges
from rb_library_manager.core.writes import Outcome, WriteService
from rb_library_manager.ui.preview_dialog import PreviewDialog

from .fakelib import execute


@pytest.fixture
def services(qtbot, settings, fake_library, tmp_path):
    library = LibraryController(settings)
    library.load_file(fake_library)
    qtbot.waitUntil(lambda: library.state is LibraryState.LOADED, timeout=10000)
    pending = PendingChanges()
    writes = WriteService(library, pending, tmp_path / "data")
    return library, pending, writes


def run(qtbot, writes, action):
    with qtbot.waitSignal(writes.finished, timeout=10000) as blocker:
        action()
    return blocker.args[0]


def wait_loaded(qtbot, library):
    qtbot.waitUntil(lambda: library.state is LibraryState.LOADED, timeout=10000)


def new_playlist(name="New set", tracks=("t3", "t1")):
    return ChangeSet("Test", (CreatePlaylist(name, tracks),))


def test_apply_writes_backs_up_and_logs(qtbot, services, fake_library):
    library, pending, writes = services
    original = sha256(fake_library)
    pending.add(new_playlist())

    result = run(qtbot, writes, writes.apply)
    assert result.outcome is Outcome.OK

    # Backup holds the library as it was before the write
    assert result.backup.files["master.db"] == original
    assert sha256(fake_library) != original
    # Pending changes are cleared and the library reloads with the new playlist
    assert pending.count == 0
    wait_loaded(qtbot, library)
    created = [p for p in library.library.playlists.values() if p.name == "New set"]
    assert len(created) == 1 and created[0].track_ids == ("t3", "t1")
    # The log records it
    entry = writes.log.entries()[0]
    assert (entry.action, entry.result, entry.backup_id) == ("apply", "ok", result.backup.id)
    assert entry.details == ["Create playlist “New set” with 2 tracks"]


def test_refuses_while_rekordbox_runs(qtbot, services, fake_library, monkeypatch):
    _, pending, writes = services
    original = sha256(fake_library)
    pending.add(new_playlist())
    monkeypatch.setattr("rb_library_manager.core.library.is_rekordbox_running", lambda: True)

    result = run(qtbot, writes, writes.apply)
    assert result.outcome is Outcome.REKORDBOX_RUNNING
    assert sha256(fake_library) == original
    assert writes.backups.list() == []
    assert pending.count == 1
    assert writes.log.entries()[0].result == "refused"


def test_refuses_when_library_changed_since_load(qtbot, services, fake_library):
    _, pending, writes = services
    execute(fake_library, "UPDATE djmdContent SET Title = 'Edited in Rekordbox' WHERE ID = 't1'")
    changed = sha256(fake_library)
    pending.add(new_playlist())

    result = run(qtbot, writes, writes.apply)
    assert result.outcome is Outcome.LIBRARY_CHANGED
    assert sha256(fake_library) == changed
    assert writes.backups.list() == []
    assert pending.count == 1


def test_failure_rolls_back_everything(qtbot, services, fake_library):
    library, pending, writes = services
    original = sha256(fake_library)
    pending.add(
        ChangeSet(
            "Half valid",
            (
                CreatePlaylist("Should not exist", ("t1",)),
                AddToPlaylist("missing-playlist", "Missing", ("t2",)),
            ),
        )
    )

    result = run(qtbot, writes, writes.apply)
    assert result.outcome is Outcome.FAILED
    assert result.library_intact
    assert "missing-playlist" in result.error
    assert sha256(fake_library) == original
    assert pending.count == 2
    assert writes.log.entries()[0].result == "failed"


def test_restore_puts_the_backup_back(qtbot, services, fake_library):
    library, pending, writes = services
    original = sha256(fake_library)
    pending.add(new_playlist())
    applied = run(qtbot, writes, writes.apply)
    wait_loaded(qtbot, library)
    after_write = sha256(fake_library)

    result = run(qtbot, writes, lambda: writes.restore(applied.backup))
    assert result.outcome is Outcome.OK
    assert sha256(fake_library) == original
    # The state before the restore was backed up too
    assert result.backup.files["master.db"] == after_write
    wait_loaded(qtbot, library)
    assert not any(p.name == "New set" for p in library.library.playlists.values())
    assert writes.log.entries()[0].action == "restore"


def test_restore_refused_while_rekordbox_runs(qtbot, services, monkeypatch):
    _, pending, writes = services
    pending.add(new_playlist())
    applied = run(qtbot, writes, writes.apply)
    monkeypatch.setattr("rb_library_manager.core.library.is_rekordbox_running", lambda: True)
    result = run(qtbot, writes, lambda: writes.restore(applied.backup))
    assert result.outcome is Outcome.REKORDBOX_RUNNING


def test_backup_store_keeps_the_newest(fake_library, tmp_path):
    store = BackupStore(tmp_path / "backups", keep=2)
    made = [store.create(fake_library, f"backup {i}") for i in range(3)]
    kept = store.list()
    assert [b.id for b in kept] == [made[2].id, made[1].id]


def test_preview_blocks_apply_while_rekordbox_runs(qtbot, services, monkeypatch):
    _, pending, writes = services
    pending.add(new_playlist())
    dialog = PreviewDialog(writes)
    qtbot.addWidget(dialog)
    assert dialog.tree.topLevelItemCount() == 1
    assert dialog.apply_button.isEnabled()

    monkeypatch.setattr("rb_library_manager.core.library.is_rekordbox_running", lambda: True)
    dialog._update_buttons()
    assert not dialog.apply_button.isEnabled()
    assert dialog.status.text() == "Close Rekordbox to apply changes."


def test_backup_keeps_and_restores_extra_files(tmp_path, fake_library):
    store = BackupStore(tmp_path / "backups")
    analysis = tmp_path / "share" / "ANLZ0000.DAT"
    analysis.parent.mkdir()
    analysis.write_bytes(b"before")

    backup = store.create(fake_library, "Relink")
    store.keep_extra(backup, analysis)
    store.keep_extra(backup, analysis)  # kept once
    analysis.write_bytes(b"after")

    listed = store.list()[0]
    assert list(listed.extras.values()) == [str(analysis)]
    store.restore(listed, fake_library)
    assert analysis.read_bytes() == b"before"
