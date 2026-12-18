"""Duplicates module UI: search, then decide group by group (D15)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.changes import ChangeSet, RemoveRepeats, RemoveTrack, TrashFile
from ...core.context import AppContext
from ...core.domain import Library, Track
from ...core.fingerprint import find_fpcalc
from ...core.library import LibraryState
from ...core.player import NowPlaying
from ...core.tasks import BackgroundTask
from ...resources import icon
from ...sources.base import LoadCancelledError
from ...ui.playable_table import PlayableTree
from ...ui.player_bar import format_time
from .dialogs import PlaylistPickerDialog, RemoveDialog
from .logic import (
    AudioSettings,
    Criterion,
    DuplicateGroup,
    RepeatedEntry,
    SearchResult,
    playlists_by_track,
    search,
)

MODULE_ID = "duplicates"
ROLE = Qt.ItemDataRole.UserRole

(
    COLUMN_TITLE,
    COLUMN_ARTIST,
    COLUMN_LENGTH,
    COLUMN_BPM,
    COLUMN_KEY,
    COLUMN_BITRATE,
    COLUMN_TYPE,
    COLUMN_SIZE,
    COLUMN_ADDED,
    COLUMN_PLAYLISTS,
    COLUMN_CUES,
    COLUMN_PENDING,
    COLUMN_FILE,
) = range(13)


def _empty_state() -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setObjectName("emptyState")
    label.setMinimumWidth(420)
    return label


class DuplicatesTree(PlayableTree):
    def playable_at(self, index) -> NowPlaying | None:
        item = self.itemFromIndex(index) if index.isValid() else None
        track = item.data(COLUMN_TITLE, ROLE) if item is not None else None
        if not isinstance(track, Track):
            return None
        return NowPlaying(Path(track.path), track.title, track.artist, track.id)


class DuplicatesWidget(QWidget):
    def __init__(self, context: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.context = context
        self.library: Library | None = None
        self.result: SearchResult | None = None
        self.chosen_playlists: list[str] = []
        self.hidden: set[str] = set()  # groups hidden for this session
        self._task: BackgroundTask | None = None
        self._track_items: list[QTreeWidgetItem] = []
        self._playlists: dict[str, list[str]] = {}

        # Where to search
        self.whole = QRadioButton(self.tr("The whole Collection"))
        self.some = QRadioButton(self.tr("Chosen playlists"))
        self.whole.setChecked(True)
        self.scope = QButtonGroup(self)
        self.scope.addButton(self.whole)
        self.scope.addButton(self.some)
        self.choose_button = QPushButton(self.tr("Choose…"))
        self.choose_button.clicked.connect(self.choose_playlists)
        self.chosen_label = QLabel()
        self.chosen_label.setObjectName("muted")
        self.scope.buttonToggled.connect(lambda *_: self._sync_options())
        scope_row = QHBoxLayout()
        scope_row.addWidget(QLabel(self.tr("Search in:")))
        scope_row.addWidget(self.whole)
        scope_row.addWidget(self.some)
        scope_row.addWidget(self.choose_button)
        scope_row.addWidget(self.chosen_label, 1)

        # What counts as a duplicate
        self.same_file = QCheckBox(self.tr("Same file"))
        self.same_file.setToolTip(self.tr("The same path, or files with exactly the same content."))
        self.same_song = QCheckBox(self.tr("Same title and artist"))
        self.same_song.setToolTip(
            self.tr(
                "Ignores case, accents, punctuation, featured artists and “(Original Mix)”. "
                "Lengths must be within 2 seconds, so edits and extended mixes stay apart."
            )
        )
        self.repeats = QCheckBox(self.tr("Repeated in a playlist"))
        for box in (self.same_file, self.same_song, self.repeats):
            box.setChecked(True)
            box.toggled.connect(lambda *_: self._sync_options())

        # Audio fingerprints (D27): off by default, the first run takes minutes.
        self.fpcalc = find_fpcalc()
        self.same_audio = QCheckBox(self.tr("Same audio (fingerprint)"))
        self.versions = QCheckBox(self.tr("Include other versions (edits, extended mixes)"))
        if self.fpcalc is None:
            self.same_audio.setEnabled(False)
            self.same_audio.setToolTip(self.tr("Needs Chromaprint's fpcalc, which wasn't found."))
        else:
            self.same_audio.setToolTip(
                self.tr(
                    "Compares what the tracks sound like, so it finds copies with other "
                    "names, tags or formats. The first search reads every file and takes "
                    "a few minutes; later searches only read new or changed files."
                )
            )
        self.versions.setToolTip(
            self.tr(
                "Also list tracks whose audio largely matches but whose length differs, "
                "such as a radio edit and an extended mix. DJs often keep both."
            )
        )
        self.same_audio.toggled.connect(lambda *_: self._sync_options())
        self.versions.toggled.connect(lambda *_: self._sync_options())
        self.search_button = QPushButton(self.tr("Find duplicates"))
        self.search_button.setDefault(True)
        self.search_button.clicked.connect(self.search)
        self.cancel_button = QPushButton(self.tr("Cancel"))
        self.cancel_button.clicked.connect(self.cancel_search)
        self.cancel_button.hide()
        criteria_row = QHBoxLayout()
        criteria_row.addWidget(QLabel(self.tr("Look for:")))
        for box in (self.same_file, self.same_song, self.same_audio, self.versions, self.repeats):
            criteria_row.addWidget(box)
        criteria_row.addStretch(1)
        scope_row.addWidget(self.search_button)
        scope_row.addWidget(self.cancel_button)

        self.status = QLabel()
        self.status.setWordWrap(True)

        self.tree = DuplicatesTree(context.player)
        self.tree.setHeaderLabels(
            [
                self.tr("Title"),
                self.tr("Artist"),
                self.tr("Length"),
                self.tr("BPM"),
                self.tr("Key"),
                self.tr("Bitrate"),
                self.tr("Type"),
                self.tr("Size"),
                self.tr("Added"),
                self.tr("Playlists"),
                self.tr("Cues"),
                self.tr("Pending"),
                self.tr("File"),
            ]
        )
        header = self.tree.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(COLUMN_TITLE, QHeaderView.ResizeMode.Interactive)
        widths = {
            COLUMN_TITLE: 280, COLUMN_ARTIST: 170, COLUMN_LENGTH: 60, COLUMN_BPM: 60,
            COLUMN_KEY: 50, COLUMN_BITRATE: 80, COLUMN_TYPE: 50, COLUMN_SIZE: 80,
            COLUMN_ADDED: 90, COLUMN_PLAYLISTS: 180, COLUMN_CUES: 45, COLUMN_PENDING: 110,
            COLUMN_FILE: 400,
        }  # fmt: skip
        for column, width in widths.items():
            header.resizeSection(column, width)
        self.tree.itemSelectionChanged.connect(self._sync_buttons)
        self.empty = _empty_state()
        self.body = QStackedWidget()
        self.body.addWidget(self.empty)
        self.body.addWidget(self.tree)

        self.remove_button = QPushButton(self.tr("Remove from the Collection…"))
        self.remove_button.clicked.connect(self.remove_selected)
        self.keep_first_button = QPushButton(self.tr("Keep only the first entry"))
        self.keep_first_button.setToolTip(
            self.tr("Remove the repeated entries of the track from the playlist.")
        )
        self.keep_first_button.clicked.connect(self.keep_first_selected)
        self.hide_button = QPushButton(self.tr("Not duplicates: hide"))
        self.hide_button.setToolTip(self.tr("Hide the selected groups until the next search."))
        self.hide_button.clicked.connect(self.hide_selected)
        actions = QHBoxLayout()
        actions.addWidget(self.remove_button)
        actions.addWidget(self.keep_first_button)
        actions.addWidget(self.hide_button)
        actions.addStretch(1)

        self.content = QWidget()
        content = QVBoxLayout(self.content)
        content.setContentsMargins(0, 0, 0, 0)
        content.addLayout(scope_row)
        content.addLayout(criteria_row)
        content.addWidget(self.status)
        content.addWidget(self.body, 1)
        content.addLayout(actions)

        self.no_library = _empty_state()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.no_library)
        self.stack.addWidget(self.content)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)

        context.library.state_changed.connect(self.refresh)
        context.pending.changed.connect(self._refresh_pending)
        context.player.item_changed.connect(self._refresh_play_state)
        context.player.playing_changed.connect(lambda _: self._refresh_play_state())
        self._show_empty(
            self.tr(
                "Choose where to search and what counts as a duplicate, then press "
                "Find duplicates. Nothing is changed until you decide, track by track."
            )
        )
        self._sync_options()
        self._sync_buttons()
        self.refresh()

    # --- library ---------------------------------------------------------------------

    def refresh(self) -> None:
        controller = self.context.library
        if controller.capabilities is None or controller.library is None:
            if controller.state is LibraryState.LOADING:
                self.no_library.setText(self.tr("Loading the library…"))
            else:
                self.no_library.setText(
                    self.tr("No library loaded. Load your Rekordbox library from the home screen.")
                )
            self.stack.setCurrentWidget(self.no_library)
            return
        self.stack.setCurrentWidget(self.content)
        library = controller.library
        if library is self.library:
            return
        self.library = library
        self._playlists = playlists_by_track(library)
        self.chosen_playlists = [p for p in self.chosen_playlists if p in library.playlists]
        self._sync_options()
        if self.result is not None:
            self.search()  # removed tracks and entries leave the list

    # --- options ---------------------------------------------------------------------

    def choose_playlists(self) -> None:
        if self.library is None:
            return
        dialog = PlaylistPickerDialog(self.library, self.chosen_playlists, self)
        if dialog.exec():
            self.chosen_playlists = dialog.chosen()
            self.some.setChecked(True)
        dialog.deleteLater()
        self._sync_options()

    def _sync_options(self) -> None:
        names = []
        if self.library is not None:
            names = [self.library.playlists[i].name for i in self.chosen_playlists]
        self.chosen_label.setText(", ".join(names) if names else self.tr("none chosen"))
        self.chosen_label.setEnabled(self.some.isChecked())
        self.versions.setEnabled(self.same_audio.isChecked())
        boxes = (self.same_file, self.same_song, self.same_audio, self.repeats)
        criteria = any(b.isChecked() and b.isEnabled() for b in boxes)
        scope = self.whole.isChecked() or bool(self.chosen_playlists)
        self.search_button.setEnabled(criteria and scope and self._task is None)

    # --- searching -------------------------------------------------------------------

    def search(self) -> None:
        if self.library is None:
            return
        if self._task is not None:
            self._task.cancel()
        library = self.library
        playlist_ids = None if self.whole.isChecked() else list(self.chosen_playlists)
        criteria = set()
        if self.same_file.isChecked():
            criteria.add(Criterion.SAME_FILE)
        if self.same_song.isChecked():
            criteria.add(Criterion.SAME_SONG)
        repeats = self.repeats.isChecked()
        audio = None
        if self.same_audio.isChecked() and self.fpcalc is not None:
            criteria.add(Criterion.SAME_AUDIO)
            cache = self.context.writes.data_dir / "fingerprints.sqlite"
            audio = AudioSettings(self.fpcalc, cache, self.versions.isChecked())

        def work(progress, cancelled):
            return search(library, playlist_ids, criteria, repeats, progress, cancelled, audio)

        task = BackgroundTask(work)
        task.signals.progress.connect(
            lambda step, total, phase, t=task: self._progress(t, step, total, phase)
        )
        task.signals.succeeded.connect(lambda result, t=task: self._found(t, result))
        task.signals.failed.connect(lambda error, t=task: self._failed(t, error))
        self._task = task
        self.cancel_button.show()
        self.status.setText(self.tr("Searching…"))
        self._sync_options()
        task.start()

    def cancel_search(self) -> None:
        if self._task is not None:
            self._task.cancel()

    def _progress(self, task: BackgroundTask, step: int, total: int, phase: str) -> None:
        if task is not self._task or not total:
            return
        if phase == "audio":
            text = self.tr("Reading audio fingerprints… {0} of {1} new or changed files")
        else:
            text = self.tr("Comparing files of the same size… {0} of {1}")
        self.status.setText(text.format(step, total))

    def _finish_task(self) -> None:
        self._task = None
        self.cancel_button.hide()
        self._sync_options()

    def _failed(self, task: BackgroundTask, error: BaseException) -> None:
        if task is not self._task:
            return
        self._finish_task()
        if isinstance(error, LoadCancelledError):
            self.status.setText(self.tr("Search cancelled."))
        else:
            self.status.setText(self.tr("The search failed: {0}").format(error))

    def _found(self, task: BackgroundTask, result: SearchResult) -> None:
        if task is not self._task:
            return
        self._finish_task()
        if self.result is None or result.criteria != self.result.criteria:
            self.hidden.clear()
        self.result = result
        self._fill()

    # --- the list --------------------------------------------------------------------

    def _fill(self) -> None:
        result = self.result
        self.tree.clear()
        self._track_items = []
        bold = QFont()
        bold.setBold(True)
        shown = 0
        for group in result.groups:
            key = _group_key(group)
            if key in self.hidden:
                continue
            shown += 1
            parent = QTreeWidgetItem([self._group_text(group)])
            parent.setData(COLUMN_TITLE, ROLE, group)
            parent.setFont(COLUMN_TITLE, bold)
            self.tree.addTopLevelItem(parent)
            parent.setFirstColumnSpanned(True)
            for track in group.tracks:
                parent.addChild(self._track_item(track))
            parent.setExpanded(True)
        for repeat in result.repeats:
            if _repeat_key(repeat) in self.hidden:
                continue
            shown += 1
            text = self.tr("Appears %n time(s) in playlist “{0}”", "", repeat.count).format(
                repeat.playlist.name
            )
            parent = QTreeWidgetItem([text])
            parent.setData(COLUMN_TITLE, ROLE, repeat)
            parent.setFont(COLUMN_TITLE, bold)
            self.tree.addTopLevelItem(parent)
            parent.setFirstColumnSpanned(True)
            parent.addChild(self._track_item(repeat.track))
            parent.setExpanded(True)

        summary = self.tr("Searched %n track(s).", "", result.tracks_searched)
        if result.groups or result.repeats:
            if result.criteria - {Criterion.SIMILAR_AUDIO}:
                summary += " " + self.tr(
                    "%n group(s) of possible duplicates.", "", len(result.groups)
                )
            if result.repeats:
                summary += " " + self.tr(
                    "%n track(s) repeated in a playlist.", "", len(result.repeats)
                )
            summary += " " + self.tr("Listen, compare and decide track by track.")
        self.status.setText(summary)
        if shown:
            self.body.setCurrentWidget(self.tree)
        else:
            self._show_empty(self.tr("No duplicates found."))
        self._refresh_pending()
        self._refresh_play_state()

    def _group_text(self, group: DuplicateGroup) -> str:
        reasons = []
        if Criterion.SAME_FILE in group.reasons:
            reasons.append(self.tr("same file"))
        if Criterion.SAME_SONG in group.reasons:
            reasons.append(self.tr("same title and artist"))
        if Criterion.SAME_AUDIO in group.reasons:
            reasons.append(self.tr("same audio"))
        if Criterion.SIMILAR_AUDIO in group.reasons:
            reasons.append(self.tr("other versions of the same audio"))
        return self.tr("%n track(s)", "", len(group.tracks)) + " · " + ", ".join(reasons)

    def _track_item(self, track: Track) -> QTreeWidgetItem:
        library = self.library
        locale = QLocale()
        playlists = self._playlists.get(track.id, [])
        texts = [""] * 13
        texts[COLUMN_TITLE] = track.title
        texts[COLUMN_ARTIST] = track.artist
        texts[COLUMN_LENGTH] = format_time(track.length_s * 1000)
        texts[COLUMN_BPM] = locale.toString(track.bpm, "f", 2) if track.bpm else ""
        texts[COLUMN_KEY] = track.key
        texts[COLUMN_BITRATE] = self.tr("{0} kbps").format(track.bitrate) if track.bitrate else ""
        texts[COLUMN_TYPE] = track.file_type
        texts[COLUMN_SIZE] = locale.formattedDataSize(track.file_size) if track.file_size else ""
        added = track.date_added
        texts[COLUMN_ADDED] = added.isoformat() if added else ""
        texts[COLUMN_PLAYLISTS] = ", ".join(playlists)
        texts[COLUMN_CUES] = str(len(library.cues.get(track.id, ()))) if library else ""
        texts[COLUMN_FILE] = track.path
        item = QTreeWidgetItem(texts)
        item.setData(COLUMN_TITLE, ROLE, track)
        item.setToolTip(COLUMN_TITLE, track.path)
        item.setToolTip(COLUMN_PLAYLISTS, "\n".join(playlists))
        item.setToolTip(COLUMN_FILE, track.path)
        for column in (COLUMN_LENGTH, COLUMN_BPM, COLUMN_BITRATE, COLUMN_SIZE, COLUMN_CUES):
            item.setTextAlignment(
                column, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
        self._track_items.append(item)
        return item

    def _show_empty(self, text: str) -> None:
        self.empty.setText(text)
        self.body.setCurrentWidget(self.empty)

    def _refresh_play_state(self) -> None:
        current = self.context.player.current
        playing = self.context.player.is_playing
        for item in self._track_items:
            track = item.data(COLUMN_TITLE, ROLE)
            if current is not None and current.track_id == track.id:
                item.setIcon(COLUMN_TITLE, icon("pause" if playing else "play"))
            else:
                item.setIcon(COLUMN_TITLE, QIcon())

    # --- pending ---------------------------------------------------------------------

    def _pending(self) -> tuple[dict[str, str], set[tuple[str, str]]]:
        removed: dict[str, str] = {}
        trashed: set[str] = set()
        repeats: set[tuple[str, str]] = set()
        for changeset in self.context.pending.changesets:
            for change in changeset.changes:
                if isinstance(change, RemoveTrack):
                    removed[change.track_id] = change.path
                elif isinstance(change, TrashFile):
                    trashed.add(change.path)
                elif isinstance(change, RemoveRepeats):
                    repeats.add((change.playlist_id, change.track_id))
        labels = {
            track_id: self.tr("Remove + trash") if path in trashed else self.tr("Remove")
            for track_id, path in removed.items()
        }
        return labels, repeats

    def _refresh_pending(self) -> None:
        removed, repeats = self._pending()
        for item in self._track_items:
            track = item.data(COLUMN_TITLE, ROLE)
            parent = item.parent().data(COLUMN_TITLE, ROLE) if item.parent() else None
            text = removed.get(track.id, "")
            if isinstance(parent, RepeatedEntry) and (parent.playlist.id, track.id) in repeats:
                text = self.tr("Keep first")
            item.setText(COLUMN_PENDING, text)
        self._sync_buttons()

    # --- actions ---------------------------------------------------------------------

    def _selected(self) -> tuple[list[Track], list[RepeatedEntry], list[QTreeWidgetItem]]:
        """Selected tracks of duplicate groups, selected repeated entries, selected groups."""
        tracks: dict[str, Track] = {}
        repeats: dict[tuple[str, str], RepeatedEntry] = {}
        groups: dict[int, QTreeWidgetItem] = {}
        for item in self.tree.selectedItems():
            top = item if item.parent() is None else item.parent()
            groups[id(top)] = top
            data = top.data(COLUMN_TITLE, ROLE)
            if isinstance(data, RepeatedEntry):
                repeats[(data.playlist.id, data.track.id)] = data
            elif item.parent() is not None:
                track = item.data(COLUMN_TITLE, ROLE)
                tracks[track.id] = track
        return list(tracks.values()), list(repeats.values()), list(groups.values())

    def _sync_buttons(self) -> None:
        removed, pending_repeats = self._pending()
        tracks, repeats, groups = self._selected()
        self.remove_button.setEnabled(any(t.id not in removed for t in tracks))
        self.keep_first_button.setEnabled(
            any((r.playlist.id, r.track.id) not in pending_repeats for r in repeats)
        )
        self.hide_button.setEnabled(bool(groups))

    def remove_selected(self) -> None:
        removed, _ = self._pending()
        tracks = [t for t in self._selected()[0] if t.id not in removed]
        if not tracks:
            return
        # Groups where every copy would be gone: worth a warning.
        leaving = set(removed) | {t.id for t in tracks}
        whole = sum(
            1
            for group in (self.result.groups if self.result else ())
            if {t.id for t in group.tracks} & {t.id for t in tracks}
            and all(t.id in leaving for t in group.tracks)
        )
        dialog = RemoveDialog(tracks, self._playlists, whole, self)
        accepted = dialog.exec()
        trash = dialog.trash_files()
        dialog.deleteLater()
        if not accepted:
            return
        changes: list = [
            RemoveTrack(
                t.id,
                f"{t.artist} – {t.title}" if t.artist else t.title,
                t.path,
                tuple(self._playlists.get(t.id, [])),
            )
            for t in tracks
        ]
        if trash:
            changes += [TrashFile(t.path) for t in tracks]
        title = self.tr("Remove %n duplicate(s) from the Collection", "", len(tracks))
        self.context.pending.add(ChangeSet(title, tuple(changes), MODULE_ID))

    def keep_first_selected(self) -> None:
        _, pending_repeats = self._pending()
        repeats = [
            r for r in self._selected()[1] if (r.playlist.id, r.track.id) not in pending_repeats
        ]
        if not repeats:
            return
        changes = tuple(
            RemoveRepeats(r.playlist.id, r.playlist.name, r.track.id, r.track.title, r.count - 1)
            for r in repeats
        )
        title = self.tr(
            "Remove repeated entries from %n playlist(s)", "", len({r.playlist.id for r in repeats})
        )
        self.context.pending.add(ChangeSet(title, changes, MODULE_ID))

    def hide_selected(self) -> None:
        for top in self._selected()[2]:
            data = top.data(COLUMN_TITLE, ROLE)
            key = _group_key(data) if isinstance(data, DuplicateGroup) else _repeat_key(data)
            self.hidden.add(key)
        if self.result is not None:
            self._fill()


def _group_key(group: DuplicateGroup) -> str:
    return "g:" + ",".join(sorted(t.id for t in group.tracks))


def _repeat_key(repeat: RepeatedEntry) -> str:
    return f"r:{repeat.playlist.id}:{repeat.track.id}"
