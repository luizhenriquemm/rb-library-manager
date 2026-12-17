"""Apply ChangeSets to a live master.db, in one transaction.

Only the core's write service calls this, after it has checked that Rekordbox
is closed, that the file is unchanged since it was loaded, and made a backup.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path

from ..core.changes import AddToPlaylist, Change, ChangeSet, CreatePlaylist


class ChangeError(Exception):
    """A change can't be applied to the library as it is now."""


def apply_changes(
    db_path: Path,
    changesets: Sequence[ChangeSet],
    progress: Callable[[int, int, str], None] = lambda *_: None,
) -> None:
    """Apply every change, then commit once. Any error rolls everything back."""
    from pyrekordbox import MasterDatabase

    changes = [change for changeset in changesets for change in changeset.changes]
    db = MasterDatabase(path=db_path, db_dir=db_path.parent)
    try:
        for number, change in enumerate(changes):
            progress(number, len(changes), change.describe())
            _apply(db, change)
        # pyrekordbox's commit refuses if Rekordbox is running, bumps the update
        # counters (USN) and saves masterPlaylists6.xml.
        db.commit()
        progress(len(changes), len(changes), "")
    except BaseException:
        db.session.rollback()
        raise
    finally:
        db.close()
        db.engine.dispose()


def _apply(db, change: Change) -> None:
    if isinstance(change, CreatePlaylist):
        tracks = [_track(db, track_id) for track_id in change.track_ids]
        playlist = db.create_playlist(change.name, parent=change.parent_id)
        for track in tracks:
            db.add_to_playlist(playlist, track)
    elif isinstance(change, AddToPlaylist):
        playlist = db.get_playlist(ID=change.playlist_id)
        if playlist is None:
            raise ChangeError(f"Playlist {change.playlist_id} no longer exists")
        for track_id in change.track_ids:
            db.add_to_playlist(playlist, _track(db, track_id))
    else:
        raise ChangeError(f"Unsupported change: {type(change).__name__}")


def _track(db, track_id: str):
    track = db.get_content(ID=track_id)
    if track is None:
        raise ChangeError(f"Track {track_id} no longer exists")
    return track
