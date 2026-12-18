"""Apply ChangeSets to a live master.db, in one transaction.

Only the core's write service calls this, after it has checked that Rekordbox
is closed, that the file is unchanged since it was loaded, and made a backup.
File-only changes (such as moving a file to the trash) are not handled here.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from ..core.changes import (
    NEW_TRACK_PREFIX,
    AddToPlaylist,
    AddTrack,
    Change,
    ChangeSet,
    CreatePlaylist,
    RelinkTrack,
    touches_library,
)


class ChangeError(Exception):
    """A change can't be applied to the library as it is now."""


class _Context:
    """State shared by the changes of one apply."""

    def __init__(self, db, keep_file: Callable[[Path], None]) -> None:
        self.db = db
        self.keep_file = keep_file
        self.new_tracks: dict[str, str] = {}  # "new:<ref>" -> content ID
        self.after_commit: list[Callable[[], None]] = []


def apply_changes(
    db_path: Path,
    changesets: Sequence[ChangeSet],
    progress: Callable[[int, int, str], None] = lambda *_: None,
    keep_file: Callable[[Path], None] = lambda _path: None,
) -> None:
    """Apply every change, then commit once. Any error rolls everything back.

    keep_file(path) is called before a file outside the database (an analysis
    file) is changed, so the caller can back it up. Those files are only written
    after the database commit succeeded.
    """
    from pyrekordbox import MasterDatabase

    changes = [c for changeset in changesets for c in changeset.changes if touches_library(c)]
    if not changes:
        return
    db = MasterDatabase(path=db_path, db_dir=db_path.parent)
    _text_ids(db)
    context = _Context(db, keep_file)
    try:
        for number, change in enumerate(changes):
            progress(number, len(changes), change.describe())
            _apply(context, change)
        # pyrekordbox's commit refuses if Rekordbox is running, bumps the update
        # counters (USN) and saves masterPlaylists6.xml.
        db.commit()
    except BaseException:
        db.session.rollback()
        raise
    finally:
        db.close()
        db.engine.dispose()
    for action in context.after_commit:
        action()
    progress(len(changes), len(changes), "")


def _apply(context: _Context, change: Change) -> None:
    db = context.db
    if isinstance(change, CreatePlaylist):
        tracks = [_track(context, track_id) for track_id in change.track_ids]
        playlist = db.create_playlist(change.name, parent=change.parent_id)
        for track in tracks:
            db.add_to_playlist(playlist, track)
    elif isinstance(change, AddToPlaylist):
        playlist = db.get_playlist(ID=change.playlist_id)
        if playlist is None:
            raise ChangeError(f"Playlist {change.playlist_id} no longer exists")
        for track_id in change.track_ids:
            db.add_to_playlist(playlist, _track(context, track_id))
    elif isinstance(change, AddTrack):
        _add_track(context, change)
    elif isinstance(change, RelinkTrack):
        _relink_track(context, change)
    else:
        raise ChangeError(f"Unsupported change: {type(change).__name__}")


def _track(context: _Context, track_id: str):
    if track_id.startswith(NEW_TRACK_PREFIX):
        if track_id not in context.new_tracks:
            raise ChangeError(f"Track {track_id} must be added before it is used")
        track_id = context.new_tracks[track_id]
    track = context.db.get_content(ID=track_id)
    if track is None:
        raise ChangeError(f"Track {track_id} no longer exists")
    return track


def _text_ids(db) -> None:
    """Make pyrekordbox generate IDs as text, like the IDs it reads.

    It generates integer IDs for tracks, artists, albums and genres (but text for
    playlists). The columns are VARCHAR, so SQLite stores the same text either way,
    but SQLAlchemy can't sort a mix of int and str keys: a write that both changes
    an existing track and adds a new one fails at commit.
    """
    generate = db.generate_unused_id
    db.generate_unused_id = lambda *args, **kwargs: str(generate(*args, **kwargs))


def _posix(path: str | Path) -> str:
    return str(path).replace("\\", "/")


def _add_track(context: _Context, change: AddTrack) -> None:
    from pyrekordbox.masterdb import models

    db = context.db
    path = Path(change.path)
    if not path.is_file():
        raise ChangeError(f"File not found: {path}")
    if db.get_content(FolderPath=_posix(path)).count():
        raise ChangeError(f"Already in the Collection: {path}")

    def find_or_add(model, name: str, add):
        if not name:
            return None
        found = db.query(model).filter_by(Name=name).first()
        return (found or add(name)).ID

    fields = {
        "Title": change.title,
        "ArtistID": find_or_add(models.DjmdArtist, change.artist, db.add_artist),
        "AlbumID": find_or_add(models.DjmdAlbum, change.album, db.add_album),
        "GenreID": find_or_add(models.DjmdGenre, change.genre, db.add_genre),
        "ReleaseYear": change.year,
    }
    content = db.add_content(path, **{k: v for k, v in fields.items() if v is not None})
    context.new_tracks[change.ref] = content.ID


def _relink_track(context: _Context, change: RelinkTrack) -> None:
    db = context.db
    content = db.get_content(ID=change.track_id)
    if content is None:
        raise ChangeError(f"Track {change.track_id} no longer exists")
    if _posix(content.FolderPath) != _posix(change.old_path):
        raise ChangeError(f"Track {change.track_id} was moved since the library was loaded")
    new_path = Path(change.new_path)
    if not new_path.is_file():
        raise ChangeError(f"File not found: {new_path}")

    # The analysis files also record the file's path. Back them up now; write
    # them only after the database commit succeeded.
    new_posix = _posix(new_path)
    analysis = {}
    if content.AnalysisDataPath:  # an empty path would point at the whole share folder
        anlz_dir = db.get_anlz_dir(content)
        if anlz_dir.is_dir():
            analysis = db.read_anlz_files(content)
    for anlz_path, anlz in analysis.items():
        context.keep_file(Path(anlz_path))
        if anlz.get("path").startswith("?/"):
            anlz.set_path("?/" + new_posix.rsplit("/", 1)[-1])
        else:
            anlz.set_path(new_posix)
        context.after_commit.append(lambda a=anlz, p=anlz_path: a.save(p))

    # The database part of pyrekordbox's update_content_path, which we can't call:
    # it always reads the analysis files, from the share root for unanalyzed tracks.
    old_posix = content.FolderPath
    content.FolderPath = new_posix
    if content.OrgFolderPath is not None and _posix(content.OrgFolderPath) == _posix(old_posix):
        content.OrgFolderPath = new_posix
    content.FileNameL = new_posix.rsplit("/", 1)[-1]
