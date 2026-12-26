"""Spotify playlists module UI: connect, pick playlists, compare, answer doubts, replicate."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...core.changes import ChangeSet
from ...core.context import AppContext
from ...core.domain import Library
from ...core.library import LibraryState
from ...core.player import NowPlaying
from ...core.tasks import BackgroundTask
from ...resources import icon
from ...sources.base import LoadCancelledError
from ...ui.playable_table import PlayableTree
from ...ui.player_bar import format_time
from ..duplicates.logic import fold
from ..loose_files.dialogs import FoldersDialog
from ..loose_files.logic import suggested_folders
from .dialogs import ConnectDialog, MissingPlaylistDialog
from .logic import (
    FOLDER_NAME,
    Candidate,
    Index,
    PlaylistPlan,
    SongMatch,
    Status,
    SyncStore,
    build_changes,
    collection_candidates,
    export_missing,
    find_target,
    folder_candidates,
    missing_songs,
    plan_playlist,
    resolve,
)
from .spotify_api import (
    PermissionMissingError,
    SignInCancelledError,
    SignInRequiredError,
    SpotifyClient,
    SpotifyPlaylist,
    TokenStore,
)

MODULE_ID = "spotify_sync"
ROLE = Qt.ItemDataRole.UserRole

(
    COLUMN_SONG,
    COLUMN_ARTIST,
    COLUMN_LENGTH,
    COLUMN_STATUS,
    COLUMN_FILE_TITLE,
    COLUMN_FILE_ARTIST,
    COLUMN_FILE_LENGTH,
    COLUMN_FILE,
) = range(8)

NONE_OF_THESE = "none"


def _empty_state() -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setObjectName("emptyState")
    label.setMinimumWidth(420)
    return label


def _now_playing(candidate: Candidate) -> NowPlaying:
    track_id = candidate.track.id if candidate.track is not None else None
    return NowPlaying(Path(candidate.path), candidate.title, candidate.artist, track_id)


class SongTree(PlayableTree):
    def playable_at(self, index) -> NowPlaying | None:
        item = self.itemFromIndex(index) if index.isValid() else None
        if item is None:
            return None
        data = item.data(COLUMN_SONG, ROLE)
        if isinstance(data, Candidate):
            return _now_playing(data)
        if isinstance(data, tuple) and len(data) == 2:  # (plan index, match index)
            match = self.owner.match_at(*data)
            if match is not None and match.chosen is not None:
                return _now_playing(match.chosen)
        return None


class SpotifySyncWidget(QWidget):
    def __init__(
        self,
        context: AppContext,
        parent: QWidget | None = None,
        tokens: TokenStore | None = None,
    ) -> None:
        super().__init__(parent)
        self.context = context
        self.tokens = tokens or TokenStore()
        self.store = SyncStore.load(context.writes.data_dir / "spotify_sync.json")
        self.library: Library | None = None
        self.client: SpotifyClient | None = None
        self.user_name = ""
        self.playlists: list[SpotifyPlaylist] = []
        self.plans: list[PlaylistPlan] = []
        self._task: BackgroundTask | None = None
        self._song_items: list[QTreeWidgetItem] = []
        self._filling = False

        # Account
        self.account = QLabel()
        self.disconnect_button = QPushButton(self.tr("Disconnect"))
        self.disconnect_button.clicked.connect(self.disconnect_spotify)
        self.folders_label = QLabel()
        self.folders_label.setObjectName("muted")
        self.folders_button = QPushButton(self.tr("Search folders…"))
        self.folders_button.clicked.connect(self.edit_folders)
        top = QHBoxLayout()
        top.addWidget(self.account)
        top.addWidget(self.disconnect_button)
        top.addStretch(1)
        top.addWidget(self.folders_label)
        top.addWidget(self.folders_button)

        # Playlists
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(self.tr("Filter by name"))
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(lambda *_: self._apply_playlist_filter())
        self.list = QListWidget()
        self.list.itemChanged.connect(lambda *_: self._sync_buttons())
        self.ticked = QLabel()
        self.ticked.setObjectName("muted")
        self.reload_button = QPushButton(self.tr("Reload"))
        self.reload_button.setToolTip(self.tr("Read your playlists from Spotify again."))
        self.reload_button.clicked.connect(self.load_playlists)
        self.all_button = QPushButton(self.tr("All"))
        self.all_button.clicked.connect(lambda: self._check_all(True))
        self.none_button = QPushButton(self.tr("None"))
        self.none_button.clicked.connect(lambda: self._check_all(False))
        self.compare_button = QPushButton(self.tr("Compare with the library"))
        self.compare_button.setDefault(True)
        self.compare_button.clicked.connect(self.compare)
        self.cancel_button = QPushButton(self.tr("Cancel"))
        self.cancel_button.clicked.connect(self.cancel_task)
        self.cancel_button.hide()
        list_buttons = QHBoxLayout()
        list_buttons.addWidget(self.reload_button)
        list_buttons.addWidget(self.all_button)
        list_buttons.addWidget(self.none_button)
        list_buttons.addStretch(1)
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(QLabel(self.tr("Your Spotify playlists:")))
        left_layout.addWidget(self.filter)
        left_layout.addWidget(self.list, 1)
        left_layout.addWidget(self.ticked)
        left_layout.addLayout(list_buttons)
        compare_row = QHBoxLayout()
        compare_row.addWidget(self.compare_button, 1)
        compare_row.addWidget(self.cancel_button)
        left_layout.addLayout(compare_row)

        # Result
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.show_filter = QComboBox()
        self.show_filter.addItem(self.tr("All songs"), "all")
        self.show_filter.addItem(self.tr("Not found"), "missing")
        self.show_filter.addItem(self.tr("To choose the file"), "doubt")
        self.show_filter.addItem(self.tr("Not found or to choose"), "both")
        self.show_filter.currentIndexChanged.connect(lambda *_: self._apply_song_filter())
        show_row = QHBoxLayout()
        show_row.addWidget(QLabel(self.tr("Show:")))
        show_row.addWidget(self.show_filter)
        show_row.addStretch(1)
        self.tree = SongTree(context.player)
        self.tree.owner = self
        self.tree.setHeaderLabels(
            [
                self.tr("Spotify song"),
                self.tr("Artist"),
                self.tr("Length"),
                self.tr("Result"),
                self.tr("File title"),
                self.tr("File artist"),
                self.tr("Length"),
                self.tr("File"),
            ]
        )
        header = self.tree.header()
        header.setStretchLastSection(False)
        widths = {
            COLUMN_SONG: 260, COLUMN_ARTIST: 160, COLUMN_LENGTH: 55, COLUMN_STATUS: 150,
            COLUMN_FILE_TITLE: 220, COLUMN_FILE_ARTIST: 150, COLUMN_FILE_LENGTH: 55,
            COLUMN_FILE: 380,
        }  # fmt: skip
        for column, width in widths.items():
            header.resizeSection(column, width)
        header.setSectionResizeMode(COLUMN_SONG, QHeaderView.ResizeMode.Interactive)
        self.tree.itemChanged.connect(self._item_changed)
        self.empty = _empty_state()
        self.body = QStackedWidget()
        self.body.addWidget(self.empty)
        self.body.addWidget(self.tree)

        self.export_button = QPushButton(self.tr("Export missing songs…"))
        self.export_button.setToolTip(
            self.tr("Save the songs without a file as a CSV list, to find or buy them.")
        )
        self.export_button.clicked.connect(self.export)
        self.missing_button = QPushButton(self.tr("Spotify playlist with missing songs…"))
        self.missing_button.setToolTip(
            self.tr(
                "Create a private playlist in your Spotify account with the songs that "
                "have no file in Rekordbox."
            )
        )
        self.missing_button.clicked.connect(self.make_missing_playlist)
        self.replicate_button = QPushButton(self.tr("Replicate in Rekordbox"))
        self.replicate_button.clicked.connect(self.replicate)
        actions = QHBoxLayout()
        actions.addWidget(self.export_button)
        actions.addWidget(self.missing_button)
        actions.addStretch(1)
        actions.addWidget(self.replicate_button)
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self.status)
        right_layout.addLayout(show_row)
        right_layout.addWidget(self.body, 1)
        right_layout.addLayout(actions)

        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 900])

        # Not connected
        self.welcome = _empty_state()
        self.welcome.setText(
            self.tr(
                "Connect your Spotify account to replicate your playlists in Rekordbox. "
                "Each song is looked up in your Collection, then in your search folders; "
                "nothing is downloaded. Spotify asks you to create a free developer app "
                "for this: the Connect window shows how."
            )
        )
        self.welcome_button = QPushButton(self.tr("Connect to Spotify…"))
        self.welcome_button.clicked.connect(self.connect_spotify)
        welcome = QWidget()
        welcome_layout = QVBoxLayout(welcome)
        welcome_layout.addStretch(1)
        welcome_layout.addWidget(self.welcome)
        welcome_layout.addWidget(self.welcome_button, 0, Qt.AlignmentFlag.AlignHCenter)
        welcome_layout.addStretch(2)

        self.main = QStackedWidget()
        self.main.addWidget(welcome)
        self.main.addWidget(splitter)
        self.welcome_page, self.work_page = welcome, splitter

        self.content = QWidget()
        content = QVBoxLayout(self.content)
        content.setContentsMargins(0, 0, 0, 0)
        content.addLayout(top)
        content.addWidget(self.main, 1)

        self.no_library = _empty_state()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.no_library)
        self.stack.addWidget(self.content)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stack)

        context.library.state_changed.connect(self.refresh)
        context.pending.changed.connect(self._sync_buttons)
        context.player.item_changed.connect(self._refresh_play_state)
        context.player.playing_changed.connect(lambda _: self._refresh_play_state())
        self._show_empty(
            self.tr(
                "Tick the playlists to replicate and press Compare with the library. "
                "Nothing is changed until you review and apply."
            )
        )
        self._refresh_folders()
        self.refresh()
        self._restore_sign_in()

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
        had_plans = bool(self.plans)
        self.library = library
        if self.store.update_links(library, self.playlists):
            self.store.save()
        self._fill_playlists()
        if had_plans:  # the library changed (perhaps by our own apply): compare again
            self.plans = []
            self.tree.clear()
            self._song_items = []
            self._show_empty(self.tr("The library changed. Compare again to see where it stands."))
            self.status.clear()
        self._sync_buttons()

    # --- Spotify account -------------------------------------------------------------

    def _restore_sign_in(self) -> None:
        client_id = self.context.settings.spotify_client_id
        token = self.tokens.get(client_id) if client_id else None
        if token:
            self._use_client(client_id, token)
            self.load_playlists()
        else:
            self._show_account()

    def _use_client(self, client_id: str, refresh_token: str) -> None:
        tokens = self.tokens
        self.client = SpotifyClient(
            client_id, refresh_token, lambda new: tokens.set(client_id, new)
        )

    def connect_spotify(self) -> None:
        dialog = ConnectDialog(self.context.settings.spotify_client_id, self)
        accepted = dialog.exec()
        client_id, token = dialog.chosen_client_id(), dialog.refresh_token
        dialog.deleteLater()
        if not accepted or not token:
            return
        self.context.settings.spotify_client_id = client_id
        try:
            self.tokens.set(client_id, token)
        except Exception as error:  # no credential store: works until the app closes
            self.status.setText(self.tr("Couldn't save the sign-in: {0}").format(error))
        self._use_client(client_id, token)
        self.load_playlists()

    def disconnect_spotify(self) -> None:
        client_id = self.context.settings.spotify_client_id
        if client_id:
            self.tokens.delete(client_id)
        self.client = None
        self.user_name = ""
        self.playlists = []
        self.plans = []
        self.list.clear()
        self.tree.clear()
        self._song_items = []
        self._show_account()

    def _show_account(self) -> None:
        connected = self.client is not None
        if connected and self.user_name:
            self.account.setText(self.tr("Spotify: connected as {0}").format(self.user_name))
        elif connected:
            self.account.setText(self.tr("Spotify: connecting…"))
        else:
            self.account.setText(self.tr("Spotify: not connected"))
        self.disconnect_button.setVisible(connected)
        self.main.setCurrentWidget(self.work_page if connected else self.welcome_page)
        self._sync_buttons()

    def _sign_in_lost(self) -> None:
        client_id = self.context.settings.spotify_client_id
        if client_id:
            self.tokens.delete(client_id)
        self.client = None
        self._show_account()
        self.welcome.setText(self.tr("The Spotify sign-in expired or was revoked. Connect again."))

    # --- playlists -------------------------------------------------------------------

    def load_playlists(self) -> None:
        client = self.client
        if client is None:
            return

        def work(_progress, cancelled):
            user = client.me()
            return user, client.my_playlists(cancelled)

        self._show_account()
        self.status.setText(self.tr("Reading your playlists from Spotify…"))
        self._run(work, self._playlists_loaded)

    def _playlists_loaded(self, result) -> None:
        user, playlists = result
        self.user_name = user.name
        self.playlists = playlists
        if self.library is not None and self.store.update_links(self.library, playlists):
            self.store.save()
        self.status.setText(self.tr("%n playlist(s) on Spotify.", "", len(playlists)))
        self._fill_playlists()
        self._show_account()

    def _fill_playlists(self) -> None:
        checked = set(self._checked_ids())
        self.list.blockSignals(True)
        self.list.clear()
        for playlist in self.playlists:
            if playlist.id == self.store.missing_playlist_id:
                continue  # the module's own playlist of missing songs
            target = None
            if self.library is not None:
                target = find_target(self.library, self.store.links, playlist)
            text = self.tr("{0} (%n song(s))", "", playlist.total).format(playlist.name)
            item = QListWidgetItem(text)
            item.setData(ROLE, playlist.id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if playlist.id in checked else Qt.CheckState.Unchecked
            )
            if target is not None:
                item.setToolTip(
                    self.tr("Synced to the Rekordbox playlist “{0}”").format(target.name)
                )
            else:
                item.setToolTip(self.tr("Not in Rekordbox yet"))
            self.list.addItem(item)
        self.list.blockSignals(False)
        self._apply_playlist_filter()
        self._sync_buttons()

    def _apply_playlist_filter(self) -> None:
        """Hide playlists whose name doesn't contain the filter (case and accents ignored)."""
        words = fold(self.filter.text()).split()
        names = {p.id: fold(p.name) for p in self.playlists}
        for row in range(self.list.count()):
            item = self.list.item(row)
            name = names.get(item.data(ROLE), "")
            item.setHidden(not all(word in name for word in words))

    def _checked_ids(self) -> list[str]:
        return [
            self.list.item(row).data(ROLE)
            for row in range(self.list.count())
            if self.list.item(row).checkState() == Qt.CheckState.Checked
        ]

    def _check_all(self, checked: bool) -> None:
        """Tick or untick the playlists the filter shows; hidden ones keep their state."""
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        self.list.blockSignals(True)
        for row in range(self.list.count()):
            if not self.list.item(row).isHidden():
                self.list.item(row).setCheckState(state)
        self.list.blockSignals(False)
        self._sync_buttons()

    # --- search folders --------------------------------------------------------------

    def _folders(self) -> list[Path]:
        return [Path(f) for f in self.context.settings.spotify_folders]

    def _refresh_folders(self) -> None:
        folders = self._folders()
        if folders:
            text = self.tr("Search folders: %n", "", len(folders))
        else:
            text = self.tr("Search folders: none (Collection only)")
        self.folders_label.setText(text)
        self.folders_label.setToolTip("\n".join(str(f) for f in folders))

    def edit_folders(self) -> None:
        suggested = [str(f) for f in suggested_folders(self.library)] if self.library else []
        dialog = FoldersDialog(
            [str(f) for f in self._folders()],
            suggested,
            self,
            intro=self.tr(
                "Songs not found in the Collection are looked up in these folders and "
                "their subfolders. Files found there are added to the Collection."
            ),
        )
        if dialog.exec():
            self.context.settings.spotify_folders = dialog.folders()
            self._refresh_folders()
        dialog.deleteLater()

    # --- comparing -------------------------------------------------------------------

    def compare(self) -> None:
        client, library = self.client, self.library
        ids = set(self._checked_ids())
        chosen = [p for p in self.playlists if p.id in ids]
        if client is None or library is None or not chosen:
            return
        folders = self._folders()
        links, choices = dict(self.store.links), dict(self.store.choices)

        def work(progress, cancelled):
            collection = Index(collection_candidates(library))
            folder_index = None
            if folders:
                folder_index = Index(folder_candidates(library, folders, progress, cancelled))
            plans = []
            for number, playlist in enumerate(chosen):
                progress(number, len(chosen), "spotify:" + playlist.name)
                songs = client.playlist_tracks(playlist.id, cancelled)
                plans.append(
                    plan_playlist(
                        library, playlist, songs, collection, folder_index, links, choices
                    )
                )
            return plans

        self.status.setText(self.tr("Comparing…"))
        self._run(work, self._compared)

    def _compared(self, plans: list[PlaylistPlan]) -> None:
        self.plans = plans
        self._fill_tree()

    # --- background tasks ------------------------------------------------------------

    def _run(self, work, done) -> None:
        if self._task is not None:
            self._task.cancel()
        task = BackgroundTask(work)
        task.signals.progress.connect(lambda s, t, m, task=task: self._progress(task, s, t, m))
        task.signals.succeeded.connect(lambda result, task=task: self._done(task, done, result))
        task.signals.failed.connect(lambda error, task=task: self._failed(task, error))
        self._task = task
        self.cancel_button.show()
        self._sync_buttons()
        task.start()

    def cancel_task(self) -> None:
        if self._task is not None:
            self._task.cancel()

    def _progress(self, task, step: int, total: int, message: str) -> None:
        if task is not self._task:
            return
        if message == "scan":
            self.status.setText(self.tr("Looking in the search folders… {0} files").format(step))
        elif message == "tags":
            self.status.setText(
                self.tr("Reading tags of files outside the Collection… {0} of {1}").format(
                    step, total
                )
            )
        elif message.startswith("spotify:"):
            self.status.setText(
                self.tr("Reading “{0}” from Spotify… ({1} of {2})").format(
                    message.removeprefix("spotify:"), step + 1, total
                )
            )

    def _done(self, task, done, result) -> None:
        if task is not self._task:
            return
        self._task = None
        self.cancel_button.hide()
        done(result)
        self._sync_buttons()

    def _failed(self, task, error: BaseException) -> None:
        if task is not self._task:
            return
        self._task = None
        self.cancel_button.hide()
        if isinstance(error, SignInRequiredError):
            self._sign_in_lost()
        elif isinstance(error, PermissionMissingError):
            self._ask_to_reconnect()
        elif isinstance(error, (LoadCancelledError, SignInCancelledError)):
            self.status.setText(self.tr("Cancelled."))
        else:
            self.status.setText(self.tr("Something went wrong: {0}").format(error))
        self._show_account()

    # --- the result ------------------------------------------------------------------

    def match_at(self, plan_index: int, match_index: int) -> SongMatch | None:
        try:
            return self.plans[plan_index].matches[match_index]
        except IndexError:
            return None

    def _status_text(self, match: SongMatch) -> str:
        return {
            Status.COLLECTION: self.tr("In the Collection"),
            Status.FOLDER: self.tr("Found in a folder: will be added"),
            Status.DOUBT: self.tr("Choose the file"),
            Status.MISSING: self.tr("No file found"),
            Status.SKIPPED: self.tr("None of the files"),
        }[match.status]

    def _plan_text(self, plan: PlaylistPlan) -> str:
        counts = plan.counts()
        found = counts[Status.COLLECTION] + counts[Status.FOLDER]
        if plan.target is not None:
            where = self.tr("syncs to “{0}”").format(plan.target.name)
        else:
            where = self.tr("new playlist in the “{0}” folder").format(FOLDER_NAME)
        parts = [self.tr("{0} of %n found", "", len(plan.matches)).format(found)]
        if counts[Status.FOLDER]:
            parts.append(self.tr("%n from folders", "", counts[Status.FOLDER]))
        if counts[Status.DOUBT]:
            parts.append(self.tr("%n to choose", "", counts[Status.DOUBT]))
        missing = counts[Status.MISSING] + counts[Status.SKIPPED]
        if missing:
            parts.append(self.tr("%n missing", "", missing))
        return f"{plan.playlist.name} · {where} · " + ", ".join(parts)

    def _fill_tree(self) -> None:
        self._filling = True
        self.tree.clear()
        self._song_items = []
        bold = QFont()
        bold.setBold(True)
        for plan_index, plan in enumerate(self.plans):
            top = QTreeWidgetItem([self._plan_text(plan)])
            top.setFont(COLUMN_SONG, bold)
            top.setData(COLUMN_SONG, ROLE, plan_index)
            self.tree.addTopLevelItem(top)
            top.setFirstColumnSpanned(True)
            for match_index, match in enumerate(plan.matches):
                song_item = self._song_item(plan_index, match_index, match)
                top.addChild(song_item)
                song_item.setExpanded(True)  # the files to choose from
            top.setExpanded(True)
        self._filling = False
        if self.plans:
            self.body.setCurrentWidget(self.tree)
        else:
            self._show_empty(self.tr("Nothing to show."))
        self._apply_song_filter()
        self._refresh_summary()
        self._refresh_play_state()

    def _apply_song_filter(self) -> None:
        """Show only the songs of the chosen kind. Playlists with none left are hidden.

        Applied when the choice changes or after comparing, not when a doubt is
        answered, so the row being answered doesn't jump away.
        """
        shown = {
            "all": None,
            "missing": {Status.MISSING, Status.SKIPPED},
            "doubt": {Status.DOUBT},
            "both": {Status.MISSING, Status.SKIPPED, Status.DOUBT},
        }[self.show_filter.currentData() or "all"]
        for top_row in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(top_row)
            visible = 0
            for row in range(top.childCount()):
                item = top.child(row)
                match = self.match_at(*item.data(COLUMN_SONG, ROLE))
                hide = shown is not None and (match is None or match.status not in shown)
                item.setHidden(hide)
                visible += not hide
            top.setHidden(visible == 0)

    def _song_item(self, plan_index: int, match_index: int, match: SongMatch) -> QTreeWidgetItem:
        song = match.song
        texts = [""] * 8
        texts[COLUMN_SONG] = song.name
        texts[COLUMN_ARTIST] = song.artist
        texts[COLUMN_LENGTH] = format_time(song.duration_ms)
        item = QTreeWidgetItem(texts)
        item.setData(COLUMN_SONG, ROLE, (plan_index, match_index))
        item.setTextAlignment(
            COLUMN_LENGTH, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self._show_match(item, match)
        self._song_items.append(item)
        if match.status is Status.DOUBT:
            for candidate in match.candidates:
                item.addChild(self._candidate_item(candidate, match.chosen is candidate))
            none = QTreeWidgetItem([self.tr("None of these")])
            none.setData(COLUMN_SONG, ROLE, NONE_OF_THESE)
            none.setFlags(none.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            none.setCheckState(COLUMN_SONG, Qt.CheckState.Unchecked)
            item.addChild(none)
        return item

    def _candidate_item(self, candidate: Candidate, checked: bool) -> QTreeWidgetItem:
        texts = [""] * 8
        texts[COLUMN_SONG] = (
            self.tr("In the Collection") if candidate.in_collection else self.tr("In a folder")
        )
        texts[COLUMN_FILE_TITLE] = candidate.title
        texts[COLUMN_FILE_ARTIST] = candidate.artist
        texts[COLUMN_FILE_LENGTH] = format_time(candidate.length_s * 1000)
        texts[COLUMN_FILE] = candidate.path
        item = QTreeWidgetItem(texts)
        item.setData(COLUMN_SONG, ROLE, candidate)
        item.setToolTip(COLUMN_FILE, candidate.path)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        item.setCheckState(COLUMN_SONG, state)
        return item

    def _show_match(self, item: QTreeWidgetItem, match: SongMatch) -> None:
        item.setText(COLUMN_STATUS, self._status_text(match))
        chosen = match.chosen
        item.setText(COLUMN_FILE_TITLE, chosen.title if chosen else "")
        item.setText(COLUMN_FILE_ARTIST, chosen.artist if chosen else "")
        item.setText(COLUMN_FILE_LENGTH, format_time(chosen.length_s * 1000) if chosen else "")
        item.setText(COLUMN_FILE, chosen.path if chosen else "")
        item.setToolTip(COLUMN_FILE, chosen.path if chosen else "")
        color = {
            Status.DOUBT: QColor("#b26a00"),
            Status.MISSING: QColor("#b3261e"),
            Status.SKIPPED: QColor("#7a808a"),
        }.get(match.status)
        item.setForeground(COLUMN_STATUS, QBrush(color) if color else QBrush())

    def _item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        """A candidate or "None of these" was ticked: answer the doubt."""
        if self._filling or column != COLUMN_SONG or item.parent() is None:
            return
        song_item = item.parent()
        position = song_item.data(COLUMN_SONG, ROLE)
        if not isinstance(position, tuple):
            return
        match = self.match_at(*position)
        if match is None:
            return
        self._filling = True
        if item.checkState(COLUMN_SONG) == Qt.CheckState.Checked:
            for row in range(song_item.childCount()):
                other = song_item.child(row)
                if other is not item:
                    other.setCheckState(COLUMN_SONG, Qt.CheckState.Unchecked)
            data = item.data(COLUMN_SONG, ROLE)
            answered = resolve(match, data if isinstance(data, Candidate) else None)
        else:  # unticked: back to undecided
            answered = SongMatch(match.song, Status.DOUBT, None, match.candidates)
        self.plans[position[0]].matches[position[1]] = answered
        self._show_match(song_item, answered)
        self._filling = False
        top = song_item.parent()
        top.setText(COLUMN_SONG, self._plan_text(self.plans[position[0]]))
        self._refresh_summary()

    def _refresh_summary(self) -> None:
        if not self.plans:
            return
        doubts = sum(p.counts()[Status.DOUBT] for p in self.plans)
        text = self.tr("Compared %n playlist(s).", "", len(self.plans))
        if doubts:
            text += " " + self.tr(
                "%n song(s) have more than one possible file: listen and tick the right "
                "one, or “None of these”. Songs left unanswered stay out of the playlist.",
                "",
                doubts,
            )
        self.status.setText(text)
        self._sync_buttons()

    def _show_empty(self, text: str) -> None:
        self.empty.setText(text)
        self.body.setCurrentWidget(self.empty)

    def _refresh_play_state(self) -> None:
        current = self.context.player.current
        playing = self.context.player.is_playing
        for item in self._song_items:
            match = self.match_at(*item.data(COLUMN_SONG, ROLE))
            chosen = match.chosen if match else None
            if current is not None and chosen is not None and current.path == Path(chosen.path):
                item.setIcon(COLUMN_SONG, icon("pause" if playing else "play"))
            else:
                item.setIcon(COLUMN_SONG, QIcon())

    # --- actions ---------------------------------------------------------------------

    def _pending_here(self) -> bool:
        return any(c.module_id == MODULE_ID for c in self.context.pending.changesets)

    def _sync_buttons(self) -> None:
        busy = self._task is not None
        connected = self.client is not None
        ticked = len(self._checked_ids())
        self.ticked.setText(self.tr("%n playlist(s) ticked", "", ticked))
        self.compare_button.setEnabled(
            connected and not busy and bool(self._checked_ids()) and self.library is not None
        )
        self.reload_button.setEnabled(connected and not busy)
        has_plans = bool(self.plans) and not busy
        self.export_button.setEnabled(has_plans)
        self.missing_button.setEnabled(has_plans and connected)
        pending = self._pending_here()
        self.replicate_button.setEnabled(has_plans and not pending)
        self.replicate_button.setToolTip(
            self.tr("Already waiting in the pending changes: apply or discard them first.")
            if pending
            else self.tr("Queue the playlists for review. Nothing is written until you apply.")
        )

    def replicate(self) -> None:
        if not self.plans or self.library is None or self._pending_here():
            return
        # Remember the answers, so these songs aren't asked about again.
        for plan in self.plans:
            for match in plan.matches:
                if match.answered:
                    self.store.choices[match.song.key] = match.chosen.path if match.chosen else ""
        self.store.save()
        changes = build_changes(self.library, self.plans)
        if not changes:
            self.status.setText(self.tr("Rekordbox already matches Spotify. Nothing to do."))
            return
        title = self.tr("Replicate %n Spotify playlist(s)", "", len(self.plans))
        self.context.pending.add(ChangeSet(title, tuple(changes), MODULE_ID))

    def export(self) -> None:
        if not self.plans:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, self.tr("Export missing songs"), "missing-songs.csv", self.tr("CSV (*.csv)")
        )
        if not path:
            return
        count = export_missing(self.plans, Path(path))
        self.status.setText(self.tr("Saved %n song(s) to {0}.", "", count).format(path))

    # --- the Spotify playlist of missing songs ---------------------------------------

    def make_missing_playlist(self) -> None:
        client = self.client
        if client is None or not self.plans:
            return
        missing = missing_songs(self.plans)
        existing = next(
            (p for p in self.playlists if p.id and p.id == self.store.missing_playlist_id), None
        )
        dialog = MissingPlaylistDialog(
            len(missing.songs),
            len(missing.doubts),
            missing.local,
            existing.name if existing else None,
            self,
        )
        accepted = dialog.exec()
        name, replaces = dialog.playlist_name(), dialog.replaces()
        songs = list(missing.songs)
        if dialog.include_doubts.isChecked():
            songs += list(missing.doubts)
        dialog.deleteLater()
        if not accepted or not songs:
            return
        track_ids = [song.id for song in songs]
        description = self.tr("Songs without a file in Rekordbox, made by rb-library-manager.")

        def work(_progress, _cancelled):
            if replaces and existing is not None:
                playlist = existing
            else:
                playlist = client.create_playlist(name, description)
            client.set_playlist_tracks(playlist.id, track_ids)
            return playlist, len(track_ids)

        self.status.setText(self.tr("Creating the playlist in Spotify…"))
        self._run(work, self._missing_playlist_made)

    def _missing_playlist_made(self, result) -> None:
        playlist, count = result
        self.store.missing_playlist_id = playlist.id
        self.store.save()
        if all(p.id != playlist.id for p in self.playlists):
            self.playlists.append(playlist)
        self.status.setText(
            self.tr("Spotify playlist “{0}” now has %n song(s).", "", count).format(playlist.name)
        )

    def _ask_to_reconnect(self) -> None:
        self.status.setText(self.tr("Spotify needs a new permission to create playlists."))
        answer = QMessageBox.question(
            self,
            self.tr("Connect again"),
            self.tr(
                "Creating playlists needs a permission your current Spotify sign-in doesn't "
                "have. Connect again now? Spotify will ask you to allow it."
            ),
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.connect_spotify()
