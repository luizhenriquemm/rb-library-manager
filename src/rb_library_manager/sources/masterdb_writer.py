"""Apply ChangeSets to a live master.db, in one transaction.

Only the core's write service calls this, after it has checked that Rekordbox
is closed, that the file is unchanged since it was loaded, and made a backup.
File-only changes (such as moving a file to the trash) are not handled here.
"""

from __future__ import annotations

import contextlib
from collections import Counter
from collections.abc import Callable, Sequence
from pathlib import Path

from ..core.changes import (
    NEW_TRACK_PREFIX,
    AddToPlaylist,
    AddTrack,
    Change,
    ChangeSet,
    CreateFolder,
    CreatePlaylist,
    MirrorPlaylist,
    RelinkTrack,
    RemoveRepeats,
    RemoveTrack,
    touches_library,
)

# Every table/column that holds a track ID (session 4 track spike). The database
# has no foreign keys, so removing a track means cleaning all of them.
TRACK_REFERENCES: tuple[tuple[str, str], ...] = (
    ("djmdSongPlaylist", "ContentID"),
    ("djmdSongHistory", "ContentID"),
    ("djmdSongMyTag", "ContentID"),
    ("djmdSongTagList", "ContentID"),
    ("djmdSongSampler", "ContentID"),
    ("djmdSongHotCueBanklist", "ContentID"),
    ("djmdSongRelatedTracks", "ContentID"),
    ("djmdSongRequestList", "ContentID"),
    ("djmdCloudExportSongPlaylist", "ContentID"),
    ("djmdCue", "ContentID"),
    ("djmdMixerParam", "ContentID"),
    ("djmdActiveCensor", "ContentID"),
    ("djmdRecommendLike", "ContentID1"),
    ("djmdRecommendLike", "ContentID2"),
    ("contentCue", "ContentID"),
    ("contentActiveCensor", "ContentID"),
    ("contentFile", "ContentID"),
)

# Ordered lists: table -> the column that groups a list (None: the whole table is
# one list). When a row leaves, the rows after it in the same list move up.
ORDERED: dict[str, str | None] = {
    "djmdSongPlaylist": "PlaylistID",
    "djmdSongHistory": "HistoryID",
    "djmdSongMyTag": "MyTagID",
    "djmdSongSampler": "SamplerID",
    "djmdSongHotCueBanklist": "HotCueBanklistID",
    "djmdSongRelatedTracks": "RelatedTracksID",
    "djmdCloudExportSongPlaylist": "CloudExportPlaylistID",
    "djmdSongTagList": None,
    "djmdSongRequestList": None,
}


class ChangeError(Exception):
    """A change can't be applied to the library as it is now."""


class _Context:
    """State shared by the changes of one apply."""

    def __init__(self, db, keep_file: Callable[[Path], None]) -> None:
        self.db = db
        self.keep_file = keep_file
        self.new_tracks: dict[str, str] = {}  # "new:<ref>" -> content ID
        self.new_folders: dict[str, object] = {}  # "new:<ref>" -> playlist folder row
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
    if isinstance(change, CreateFolder):
        parent = _parent(context, change.parent_id)
        context.new_folders[change.ref] = db.create_playlist_folder(change.name, parent=parent)
    elif isinstance(change, CreatePlaylist):
        tracks = [_track(context, track_id) for track_id in change.track_ids]
        playlist = db.create_playlist(change.name, parent=_parent(context, change.parent_id))
        for track in tracks:
            db.add_to_playlist(playlist, track)
    elif isinstance(change, MirrorPlaylist):
        _mirror_playlist(context, change)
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
    elif isinstance(change, RemoveTrack):
        _remove_track(context, change)
    elif isinstance(change, RemoveRepeats):
        _remove_repeats(context, change)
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


def _parent(context: _Context, parent_id: str | None):
    if parent_id is None or not parent_id.startswith(NEW_TRACK_PREFIX):
        return parent_id
    if parent_id not in context.new_folders:
        raise ChangeError(f"Folder {parent_id} must be created before it is used")
    return context.new_folders[parent_id]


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


# --- removing ----------------------------------------------------------------------


def _model_for(table: str):
    from pyrekordbox.masterdb import models

    for mapper in models.Base.registry.mappers:
        if getattr(mapper.class_, "__tablename__", None) == table:
            return mapper.class_
    return None


def _delete_ordered(db, model, row, parent: str | None) -> None:
    """Delete a row of an ordered list and move the rows after it up one place."""
    from datetime import datetime

    track_no = row.TrackNo
    db.delete(row)
    if track_no is None:
        return
    query = db.query(model).filter(model.TrackNo > track_no)
    if parent is not None:
        query = query.filter(getattr(model, parent) == getattr(row, parent))
    moved = []
    now = datetime.now()
    with db.registry.disabled():
        for other in query.order_by(model.TrackNo):
            other.TrackNo -= 1
            other.updated_at = now
            moved.append(other)
    if moved:
        db.registry.on_move(moved)


def _delete_rows_sql(db, table: str, column: str, track_id: str) -> None:
    """For the few tables pyrekordbox has no model for: plain SQL."""
    from sqlalchemy import text

    params = {"id": track_id}
    parent = ORDERED.get(table)
    if table in ORDERED:
        columns = "TrackNo" + (f', "{parent}"' if parent else "")
        sql = f'SELECT {columns} FROM "{table}" WHERE "{column}" = :id'
        rows = db.session.execute(text(sql), params).fetchall()
    else:
        rows = []
    db.session.execute(text(f'DELETE FROM "{table}" WHERE "{column}" = :id'), params)
    # Highest positions first, so each shift sees the positions as they were.
    for row in sorted((r for r in rows if r[0] is not None), key=lambda r: r[0], reverse=True):
        where = "TrackNo > :no" + (f' AND "{parent}" = :parent' if parent else "")
        db.session.execute(
            text(f'UPDATE "{table}" SET TrackNo = TrackNo - 1 WHERE {where}'),
            {"no": row[0], "parent": row[1] if parent else None},
        )


def _remove_track(context: _Context, change: RemoveTrack) -> None:
    db = context.db
    content = db.get_content(ID=change.track_id)
    if content is None:
        raise ChangeError(f"Track {change.track_id} no longer exists")
    if _posix(content.FolderPath) != _posix(change.path):
        raise ChangeError(f"Track {change.track_id} was changed since the library was loaded")

    for table, column in TRACK_REFERENCES:
        model = _model_for(table)
        if model is None:
            _delete_rows_sql(db, table, column, change.track_id)
            continue
        for row in db.query(model).filter(getattr(model, column) == change.track_id).all():
            if table in ORDERED:
                _delete_ordered(db, model, row, ORDERED[table])
            else:
                db.delete(row)

    artists = {content.ArtistID, content.RemixerID, content.OrgArtistID, content.ComposerID}
    album, genre, label = content.AlbumID, content.GenreID, content.LabelID
    folders = _track_folders(context, content)
    db.delete(content)
    db.flush()
    _delete_orphans(db, artists - {None, ""}, album, genre, label)

    # Rekordbox also deletes the track's analysis and artwork folders. They go in
    # the backup first and are deleted only after the commit.
    for folder in folders:
        for path in sorted(folder.iterdir()):
            if path.is_file():
                context.keep_file(path)
                context.after_commit.append(lambda p=path: p.unlink(missing_ok=True))
        context.after_commit.append(lambda f=folder: _remove_empty_folder(f))


def _track_folders(context: _Context, content) -> list[Path]:
    """The track's own analysis and artwork folders, if no other row uses them."""
    from pyrekordbox.masterdb import models

    db = context.db
    share = Path(db._share_dir).resolve()
    folders = []
    for column, kind in (("AnalysisDataPath", "USBANLZ"), ("ImagePath", "Artwork")):
        value = getattr(content, column) or ""
        relative = Path(value.replace("\\", "/").strip("/"))
        if len(relative.parts) < 4 or relative.parts[:2] != ("PIONEER", kind):
            continue  # not the usual PIONEER/<kind>/<xxx>/<uuid>/<file>: leave it alone
        folder = (share / relative).parent.resolve()
        if share not in folder.parents or not folder.is_dir():
            continue
        others = db.query(models.DjmdContent).filter(
            getattr(models.DjmdContent, column) == value, models.DjmdContent.ID != content.ID
        )
        if others.count() == 0:
            folders.append(folder)
    return folders


def _remove_empty_folder(folder: Path) -> None:
    with contextlib.suppress(OSError):  # not empty: something else is there, keep it
        folder.rmdir()


def _delete_orphans(db, artists: set[str], album, genre, label) -> None:
    """Delete artists, albums, genres and labels no track uses anymore, as Rekordbox does."""
    from pyrekordbox.masterdb import models

    content = models.DjmdContent
    for artist_id in artists:
        used = (
            db.query(content)
            .filter(
                (content.ArtistID == artist_id)
                | (content.RemixerID == artist_id)
                | (content.OrgArtistID == artist_id)
                | (content.ComposerID == artist_id)
            )
            .count()
            or db.query(models.DjmdAlbum).filter_by(AlbumArtistID=artist_id).count()
        )
        if not used:
            _delete_by_id(db, models.DjmdArtist, artist_id)
    for value, column, model in (
        (album, content.AlbumID, models.DjmdAlbum),
        (genre, content.GenreID, models.DjmdGenre),
        (label, content.LabelID, models.DjmdLabel),
    ):
        if value and not db.query(content).filter(column == value).count():
            _delete_by_id(db, model, value)


def _delete_by_id(db, model, row_id) -> None:
    row = db.query(model).filter_by(ID=row_id).first()
    if row is not None:
        db.delete(row)


def _remove_repeats(context: _Context, change: RemoveRepeats) -> None:
    from pyrekordbox.masterdb import models

    db = context.db
    model = models.DjmdSongPlaylist
    rows = (
        db.query(model)
        .filter_by(PlaylistID=change.playlist_id, ContentID=change.track_id)
        .order_by(model.TrackNo)
        .all()
    )
    if len(rows) - 1 != change.count:
        raise ChangeError(f"Playlist {change.playlist_name} changed since the library was loaded")
    # From the last one up, so the positions of the ones still to delete don't move.
    for row in reversed(rows[1:]):
        _delete_ordered(db, model, row, "PlaylistID")


def _mirror_playlist(context: _Context, change: MirrorPlaylist) -> None:
    """Make the playlist hold change.track_ids, in order, keeping the rows that stay."""
    from datetime import datetime

    from pyrekordbox.masterdb import models

    db = context.db
    playlist = db.get_playlist(ID=change.playlist_id)
    if playlist is None or playlist.Attribute != 0:
        raise ChangeError(f"Playlist {change.playlist_name} no longer exists")
    model = models.DjmdSongPlaylist
    rows = db.query(model).filter_by(PlaylistID=playlist.ID).order_by(model.TrackNo).all()
    if tuple(row.ContentID for row in rows) != change.old_track_ids:
        raise ChangeError(f"Playlist {change.playlist_name} changed since the library was loaded")
    target = [_track(context, track_id) for track_id in change.track_ids]

    # Keep the first entries of each track the target still needs; drop the rest.
    needed = Counter(track.ID for track in target)
    kept, dropped = [], []
    for row in rows:
        if needed[row.ContentID] > 0:
            needed[row.ContentID] -= 1
            kept.append(row)
        else:
            dropped.append(row)
    for row in reversed(dropped):  # from the last up, so earlier positions don't move
        _delete_ordered(db, model, row, "PlaylistID")

    # Add the missing entries at the end, in the target's order.
    missing = Counter(track.ID for track in target) - Counter(row.ContentID for row in kept)
    for track in target:
        if missing[track.ID] > 0:
            missing[track.ID] -= 1
            kept.append(db.add_to_playlist(playlist, track))

    # Then give every entry its place in the target.
    pool: dict[str, list] = {}
    for row in kept:
        pool.setdefault(row.ContentID, []).append(row)
    now = datetime.now()
    moved = []
    with db.registry.disabled():
        for number, track in enumerate(target, start=1):
            row = pool[track.ID].pop(0)
            if row.TrackNo != number:
                row.TrackNo = number
                row.updated_at = now
                moved.append(row)
    if moved:
        db.registry.on_move(moved)
