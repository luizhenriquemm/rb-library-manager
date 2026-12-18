"""Loose files module UI: two tabs, "Not in the Collection" and "In no playlist" (D19)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.changes import (
    AddToPlaylist,
    AddTrack,
    ChangeSet,
    CreatePlaylist,
    RelinkTrack,
    TrashFile,
    new_track_ref,
)
from ...core.context import AppContext
from ...core.domain import Library, Track
from ...core.library import LibraryState
from ...core.tags import read_tags
from ...core.tasks import BackgroundTask
from ...sources.base import LoadCancelledError
from ...ui.track_table import TrackTable
from .dialogs import (
    AddDialog,
    AddMethod,
    ChoosePlaylistDialog,
    FoldersDialog,
    PlaylistStep,
)
from .file_table import FileTable
from .logic import (
    LooseFile,
    ScanResult,
    path_key,
    scan,
    smart_playlists_by_track,
    suggested_folders,
    tracks_in_no_playlist,
)
from .xml_export import export_xml

MODULE_ID = "loose_files"


def _empty_state() -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setObjectName("emptyState")
    label.setMinimumWidth(420)
    return label


class LooseFilesWidget(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.context = context
        self.empty = _empty_state()
        self.files_tab = NotInCollectionTab(context)
        self.playlist_tab = NoPlaylistTab(context)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.files_tab, self.tr("Not in the Collection"))
        self.tabs.addTab(self.playlist_tab, self.tr("In no playlist"))
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.tabs)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)
        context.library.state_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        controller = self.context.library
        if controller.capabilities is None or controller.library is None:
            if controller.state is LibraryState.LOADING:
                self.empty.setText(self.tr("Loading the library…"))
            else:
                self.empty.setText(
                    self.tr("No library loaded. Load your Rekordbox library from the home screen.")
                )
            self.stack.setCurrentWidget(self.empty)
            return
        self.files_tab.set_library(controller.library)
        self.playlist_tab.set_library(controller.library)
        self.stack.setCurrentWidget(self.tabs)


# --- Not in the Collection ----------------------------------------------------------


class NotInCollectionTab(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.context = context
        self.library: Library | None = None
        self.result: ScanResult | None = None
        self._task: BackgroundTask | None = None

        self.folders_label = QLabel()
        self.folders_label.setObjectName("muted")
        self.folders_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.folders_button = QPushButton(self.tr("Folders…"))
        self.folders_button.clicked.connect(self.edit_folders)
        self.scan_button = QPushButton(self.tr("Scan"))
        self.scan_button.setDefault(True)
        self.scan_button.clicked.connect(self.scan)
        self.cancel_button = QPushButton(self.tr("Cancel"))
        self.cancel_button.clicked.connect(self.cancel_scan)
        self.cancel_button.hide()
        top = QHBoxLayout()
        top.addWidget(self.folders_label, 1)
        top.addWidget(self.folders_button)
        top.addWidget(self.scan_button)
        top.addWidget(self.cancel_button)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(self.tr("Filter by name, folder or matched track"))
        self.filter.setClearButtonEnabled(True)
        self.table = FileTable(context.player)
        self.filter.textChanged.connect(self.table.set_filter)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._sync_buttons())
        self.empty = _empty_state()
        self.body = QStackedWidget()
        self.body.addWidget(self.empty)
        self.body.addWidget(self.table)

        self.relink_button = QPushButton(self.tr("Relink to missing track"))
        self.relink_button.setToolTip(
            self.tr(
                "Point the missing Collection track to this file. "
                "Keeps its cues, playlists and analysis."
            )
        )
        self.relink_button.clicked.connect(self.relink_selected)
        self.add_button = QPushButton(self.tr("Add to the Collection…"))
        self.add_button.clicked.connect(self.add_selected)
        self.trash_button = QPushButton(self.tr("Move to the trash"))
        self.trash_button.clicked.connect(self.trash_selected)
        actions = QHBoxLayout()
        actions.addWidget(QLabel(self.tr("Selected files:")))
        actions.addWidget(self.relink_button)
        actions.addWidget(self.add_button)
        actions.addWidget(self.trash_button)
        actions.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.status)
        layout.addWidget(self.filter)
        layout.addWidget(self.body, 1)
        layout.addLayout(actions)

        context.pending.changed.connect(self._refresh_pending)
        self._show_empty(
            self.tr("Press Scan to look for music files that are not in the Collection.")
        )
        self._sync_buttons()

    # --- library and folders ---------------------------------------------------

    def set_library(self, library: Library) -> None:
        if library is self.library:
            return
        self.library = library
        self._update_folders_label()
        if self.result is not None:
            self.scan()  # files may have been added, relinked or trashed

    def folders(self) -> list[str]:
        saved = self.context.settings.loose_folders
        if saved:
            return saved
        return [str(f) for f in suggested_folders(self.library)] if self.library else []

    def _update_folders_label(self) -> None:
        folders = self.folders()
        if folders:
            text = self.tr("Scanning: {0}").format("; ".join(folders))
        else:
            text = self.tr("No folders to scan. Choose them in Folders…")
        self.folders_label.setText(text)
        self.folders_label.setToolTip("\n".join(folders))

    def edit_folders(self) -> None:
        suggested = [str(f) for f in suggested_folders(self.library)] if self.library else []
        dialog = FoldersDialog(self.folders(), suggested, self)
        if dialog.exec():
            self.context.settings.loose_folders = dialog.folders()
            self._update_folders_label()
        dialog.deleteLater()

    # --- scanning ----------------------------------------------------------------

    def scan(self) -> None:
        if self.library is None:
            return
        folders = [Path(f) for f in self.folders()]
        if not folders:
            self.edit_folders()
            folders = [Path(f) for f in self.folders()]
            if not folders:
                return
        if self._task is not None:
            self._task.cancel()
        library = self.library
        task = BackgroundTask(
            lambda progress, cancelled: scan(library, folders, progress, cancelled)
        )
        task.signals.progress.connect(
            lambda step, _total, folder, t=task: self._progress(t, step, folder)
        )
        task.signals.succeeded.connect(lambda result, t=task: self._scanned(t, result))
        task.signals.failed.connect(lambda error, t=task: self._scan_failed(t, error))
        self._task = task
        self.scan_button.setEnabled(False)
        self.folders_button.setEnabled(False)
        self.cancel_button.show()
        self.status.setText(self.tr("Scanning…"))
        task.start()

    def cancel_scan(self) -> None:
        if self._task is not None:
            self._task.cancel()

    def _progress(self, task: BackgroundTask, step: int, folder: str) -> None:
        if task is self._task:
            self.status.setText(self.tr("Scanning… %n file(s) so far", "", step) + f"\n{folder}")

    def _finish_task(self) -> None:
        self._task = None
        self.scan_button.setEnabled(True)
        self.folders_button.setEnabled(True)
        self.cancel_button.hide()

    def _scanned(self, task: BackgroundTask, result: ScanResult) -> None:
        if task is not self._task:
            return
        self._finish_task()
        self.result = result
        self.table.set_files(result.loose)
        self._refresh_pending()
        self.status.setText(self._summary(result))
        if result.loose:
            self.body.setCurrentWidget(self.table)
        else:
            self._show_empty(self.tr("Every music file in these folders is in the Collection."))
        self._sync_buttons()

    def _scan_failed(self, task: BackgroundTask, error: BaseException) -> None:
        if task is not self._task:
            return
        self._finish_task()
        if isinstance(error, LoadCancelledError):
            self.status.setText(self.tr("Scan cancelled."))
        else:
            self.status.setText(self.tr("The scan failed: {0}").format(error))

    def _summary(self, result: ScanResult) -> str:
        text = self.tr("%n music file(s) are not in the Collection.", "", len(result.loose))
        text += " " + self.tr("%n file(s) scanned.", "", result.files_seen)
        if result.missing:
            matched = sum(1 for f in result.loose if f.match is not None)
            text += " " + self.tr(
                "%n Collection track(s) can't find their file.", "", len(result.missing)
            )
            if matched:
                text += " " + self.tr(
                    "%n loose file(s) may be one of them: relink them first.", "", matched
                )
        return text

    def _show_empty(self, text: str) -> None:
        self.empty.setText(text)
        self.body.setCurrentWidget(self.empty)

    # --- actions -----------------------------------------------------------------

    def _queued_paths(self) -> dict[str, str]:
        labels = {
            AddTrack: self.tr("Add"),
            RelinkTrack: self.tr("Relink"),
            TrashFile: self.tr("Trash"),
        }
        queued: dict[str, str] = {}
        for changeset in self.context.pending.changesets:
            for change in changeset.changes:
                if isinstance(change, RelinkTrack):
                    queued[path_key(change.new_path)] = labels[RelinkTrack]
                elif isinstance(change, AddTrack | TrashFile):
                    queued[path_key(change.path)] = labels[type(change)]
        return queued

    def _queued_relinks(self) -> set[str]:
        return {
            change.track_id
            for changeset in self.context.pending.changesets
            for change in changeset.changes
            if isinstance(change, RelinkTrack)
        }

    def _refresh_pending(self) -> None:
        self.table.set_pending(self._queued_paths())
        self._sync_buttons()

    def _selected_unqueued(self) -> list[LooseFile]:
        queued = self._queued_paths()
        return [f for f in self.table.selected_files() if path_key(f.path) not in queued]

    def _sync_buttons(self) -> None:
        files = self._selected_unqueued()
        self.relink_button.setEnabled(any(f.match is not None for f in files))
        self.add_button.setEnabled(bool(files))
        self.trash_button.setEnabled(bool(files))

    def relink_selected(self) -> None:
        taken = self._queued_relinks()
        changes = []
        for file in self._selected_unqueued():
            track = file.match
            if track is None or track.id in taken:
                continue
            taken.add(track.id)
            changes.append(RelinkTrack(track.id, track.title, track.path, str(file.path)))
        if changes:
            title = self.tr("Relink %n track(s) to their files", "", len(changes))
            self.context.pending.add(ChangeSet(title, tuple(changes), MODULE_ID))

    def trash_selected(self) -> None:
        files = self._selected_unqueued()
        if files:
            title = self.tr("Move %n file(s) to the trash", "", len(files))
            changes = tuple(TrashFile(str(f.path)) for f in files)
            self.context.pending.add(ChangeSet(title, changes, MODULE_ID))

    def add_selected(self) -> None:
        files = self._selected_unqueued()
        if not files or self.library is None:
            return
        matched = sum(1 for f in files if f.match is not None)
        dialog = AddDialog(self.library, len(files), matched, self)
        accepted = dialog.exec()
        method, choice = dialog.method(), dialog.playlist.choice()
        dialog.deleteLater()
        if not accepted:
            return
        QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            tags = [(f.path, read_tags(f.path)) for f in files]
        finally:
            QGuiApplication.restoreOverrideCursor()
        if method is AddMethod.XML:
            self._export_xml(tags, choice.name if choice.step is PlaylistStep.NEW else None)
            return

        changes: list = []
        refs = []
        for path, tag in tags:
            ref = new_track_ref()
            refs.append(ref)
            changes.append(
                AddTrack(ref, str(path), tag.title, tag.artist, tag.album, tag.genre, tag.year)
            )
        if choice.step is PlaylistStep.NEW:
            changes.append(CreatePlaylist(choice.name, tuple(refs)))
        elif choice.step is PlaylistStep.EXISTING and choice.playlist is not None:
            changes.append(AddToPlaylist(choice.playlist.id, choice.playlist.name, tuple(refs)))
        title = self.tr("Add %n file(s) to the Collection", "", len(files))
        self.context.pending.add(ChangeSet(title, tuple(changes), MODULE_ID))

    def _export_xml(self, tags, playlist_name: str | None) -> None:
        default = str(Path.home() / "rb-library-manager.xml")
        path, _ = QFileDialog.getSaveFileName(
            self, self.tr("Export XML for Rekordbox"), default, self.tr("XML files (*.xml)")
        )
        if not path:
            return
        try:
            export_xml(Path(path), tags, playlist_name)
        except Exception as exc:
            QMessageBox.warning(
                self, self.tr("Export XML"), self.tr("Couldn't save: {0}").format(exc)
            )
            return
        QMessageBox.information(
            self,
            self.tr("Export XML"),
            self.tr(
                "Saved {0}.\n\nIn Rekordbox, open Preferences > Advanced > Database and choose "
                "this file under “rekordbox xml”. To see it in the tree view, turn on "
                "“rekordbox xml” in Preferences > View > Layout. Then import the tracks "
                "or the playlist into the Collection."
            ).format(path),
        )


# --- In no playlist -----------------------------------------------------------------


class NoPlaylistTab(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.context = context
        self.library: Library | None = None
        self._smart: dict[str, list[str]] = {}
        self._queued: dict[str, list[str]] = {}

        self.status = QLabel()
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(self.tr("Filter by title, artist or file"))
        self.filter.setClearButtonEnabled(True)
        self.table = TrackTable(
            context.player,
            extra_columns=[
                (self.tr("Smart playlists"), lambda t: ", ".join(self._smart.get(t.id, []))),
                (self.tr("Pending"), lambda t: ", ".join(self._queued.get(t.id, []))),
            ],
        )
        self.filter.textChanged.connect(self.table.set_filter)
        self.table.selectionModel().selectionChanged.connect(lambda *_: self._sync_buttons())

        self.create_button = QPushButton(self.tr("New playlist with selected…"))
        self.create_button.clicked.connect(self.create_playlist)
        self.add_button = QPushButton(self.tr("Add selected to playlist…"))
        self.add_button.clicked.connect(self.add_to_playlist)
        actions = QHBoxLayout()
        actions.addWidget(self.create_button)
        actions.addWidget(self.add_button)
        actions.addStretch(1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 0)
        layout.addWidget(self.status)
        layout.addWidget(self.filter)
        layout.addWidget(self.table, 1)
        layout.addLayout(actions)
        context.pending.changed.connect(self._refresh_pending)
        self._sync_buttons()

    def set_library(self, library: Library) -> None:
        if library is self.library:
            return
        self.library = library
        tracks = tracks_in_no_playlist(library)
        self._smart = smart_playlists_by_track(library)
        self._queued = self._queued_playlists()
        self.table.set_tracks(tracks)
        self.status.setText(
            self.tr(
                "%n Collection track(s) are in no playlist. Smart playlists don't count.",
                "",
                len(tracks),
            )
        )
        self._sync_buttons()

    def _queued_playlists(self) -> dict[str, list[str]]:
        queued: dict[str, list[str]] = {}
        for changeset in self.context.pending.changesets:
            for change in changeset.changes:
                if isinstance(change, CreatePlaylist | AddToPlaylist):
                    name = (
                        change.name if isinstance(change, CreatePlaylist) else change.playlist_name
                    )
                    for track_id in change.track_ids:
                        queued.setdefault(track_id, []).append(name)
        return queued

    def _refresh_pending(self) -> None:
        self._queued = self._queued_playlists()
        self.table.source_model.refresh_extra_columns()
        self._sync_buttons()

    def _sync_buttons(self) -> None:
        selected = bool(self.table.selectionModel().selectedRows())
        self.create_button.setEnabled(selected)
        self.add_button.setEnabled(selected)

    def _selected_ids(self) -> tuple[str, ...]:
        tracks: list[Track] = self.table.selected_tracks()
        return tuple(t.id for t in tracks)

    def create_playlist(self) -> None:
        ids = self._selected_ids()
        if not ids:
            return
        name, ok = QInputDialog.getText(
            self,
            self.tr("New playlist"),
            self.tr("Name of the new playlist with %n track(s):", "", len(ids)),
        )
        name = name.strip()
        if ok and name:
            title = self.tr("New playlist “{0}”").format(name)
            self.context.pending.add(ChangeSet(title, (CreatePlaylist(name, ids),), MODULE_ID))

    def add_to_playlist(self) -> None:
        ids = self._selected_ids()
        if not ids or self.library is None:
            return
        dialog = ChoosePlaylistDialog(self.library, len(ids), self)
        accepted = dialog.exec()
        playlist = dialog.playlist()
        dialog.deleteLater()
        if accepted and playlist is not None:
            title = self.tr("Add to playlist “{0}”").format(playlist.name)
            change = AddToPlaylist(playlist.id, playlist.name, ids)
            self.context.pending.add(ChangeSet(title, (change,), MODULE_ID))
