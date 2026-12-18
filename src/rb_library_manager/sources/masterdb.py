"""Read a Rekordbox 6/7 library from its encrypted master.db.

Reading never touches the live file: the database is copied to a temporary
folder (a snapshot), read from there, and the snapshot is deleted. Rekordbox may
be running meanwhile; the snapshot is then as fresh as Rekordbox's last save.
"""

from __future__ import annotations

import shutil
import tempfile
from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

from ..core.backups import sha256
from ..core.capabilities import Capability
from ..core.domain import Cue, Library, MyTag, Playlist, PlaylistKind, SourceInfo, Track
from .base import CancelledFn, LoadCancelledError, ProgressFn

DB_FILE = "master.db"
# Copied with the database: the playlist order file, and SQLite sidecars if present.
COMPANION_FILES = ("masterPlaylists6.xml", "master.db-wal", "master.db-shm")

FILE_TYPES = {1: "MP3", 3: "MP4", 4: "M4A", 5: "FLAC", 6: "ALAC", 11: "WAV", 12: "AIFF"}

NOT_DELETED = "COALESCE({0}.rb_local_deleted, 0) = 0"

TRACKS_SQL = f"""
SELECT c.ID, c.Title, a.Name, al.Name, g.Name, k.ScaleName, c.BPM, c.Length, c.Rating,
       c.FolderPath, c.FileSize, c.FileType, c.BitRate, c.SampleRate, c.StockDate, c.Analysed
FROM djmdContent c
LEFT JOIN djmdArtist a ON a.ID = c.ArtistID
LEFT JOIN djmdAlbum al ON al.ID = c.AlbumID
LEFT JOIN djmdGenre g ON g.ID = c.GenreID
LEFT JOIN djmdKey k ON k.ID = c.KeyID
WHERE {NOT_DELETED.format("c")}
"""
TRACK_TAGS_SQL = f"""
SELECT ContentID, MyTagID FROM djmdSongMyTag t WHERE {NOT_DELETED.format("t")}
ORDER BY ContentID, TrackNo
"""
PLAYLISTS_SQL = f"""
SELECT ID, Name, ParentID, Attribute, Seq FROM djmdPlaylist p WHERE {NOT_DELETED.format("p")}
"""
PLAYLIST_TRACKS_SQL = f"""
SELECT PlaylistID, ContentID FROM djmdSongPlaylist s WHERE {NOT_DELETED.format("s")}
ORDER BY PlaylistID, TrackNo
"""
MY_TAGS_SQL = f"""
SELECT ID, Name, ParentID, Attribute FROM djmdMyTag t WHERE {NOT_DELETED.format("t")}
ORDER BY Seq
"""
CUES_SQL = f"""
SELECT ContentID, Kind, InMsec, OutMsec, Comment FROM djmdCue q WHERE {NOT_DELETED.format("q")}
ORDER BY ContentID, InMsec
"""
SAMPLER_SQL = f"SELECT DISTINCT ContentID FROM djmdSongSampler s WHERE {NOT_DELETED.format('s')}"
HISTORY_SQL = f"SELECT COUNT(*) FROM djmdHistory h WHERE {NOT_DELETED.format('h')}"

ROOT_PARENT = "root"
LOAD_STEPS = 6


class MasterDbSource:
    """A master.db file. Writing arrives in roadmap step 3."""

    capabilities = frozenset(
        {Capability.READ, Capability.WRITE, Capability.MY_TAGS, Capability.HISTORY, Capability.CUES}
    )

    def __init__(self, db_path: Path, rekordbox_version: str | None = None) -> None:
        self.db_path = Path(db_path)
        self.rekordbox_version = rekordbox_version

    def describe(self) -> str:
        return str(self.db_path)

    def apply(self, changesets, progress, keep_file=lambda _path: None) -> None:
        from .masterdb_writer import apply_changes

        apply_changes(self.db_path, changesets, progress, keep_file)

    def load(self, progress: ProgressFn, cancelled: CancelledFn) -> Library:
        def step(number: int, message: str) -> None:
            if cancelled():
                raise LoadCancelledError
            progress(number, LOAD_STEPS, message)

        if not self.db_path.is_file():
            raise FileNotFoundError(self.db_path)
        snapshot = Path(tempfile.mkdtemp(prefix="rblm-snapshot-"))
        try:
            step(0, "copy")
            snapshot_db = self._copy_to(snapshot)
            library = self._read(snapshot_db, step)
            return replace(library, source=replace(library.source, fingerprint=sha256(snapshot_db)))
        finally:
            shutil.rmtree(snapshot, ignore_errors=True)

    def _copy_to(self, folder: Path) -> Path:
        shutil.copy2(self.db_path, folder / DB_FILE)
        for name in COMPANION_FILES:
            companion = self.db_path.parent / name
            if companion.is_file():
                shutil.copy2(companion, folder / name)
        return folder / DB_FILE

    def _read(self, snapshot_db: Path, step) -> Library:
        from pyrekordbox import MasterDatabase
        from sqlalchemy import text

        db = MasterDatabase(path=snapshot_db, db_dir=snapshot_db.parent)
        try:

            def rows(sql: str):
                return db.session.execute(text(sql)).fetchall()

            step(1, "tracks")
            sampler = {row[0] for row in rows(SAMPLER_SQL)}
            tags_by_track: dict[str, list[str]] = defaultdict(list)
            for content_id, tag_id in rows(TRACK_TAGS_SQL):
                tags_by_track[content_id].append(tag_id)
            tracks = {
                row[0]: _track(row, tuple(tags_by_track.get(row[0], ())), row[0] in sampler)
                for row in rows(TRACKS_SQL)
            }

            step(2, "playlists")
            entries: dict[str, list[str]] = defaultdict(list)
            for playlist_id, content_id in rows(PLAYLIST_TRACKS_SQL):
                entries[playlist_id].append(content_id)
            playlists = {
                pid: Playlist(
                    id=pid,
                    name=name or "",
                    parent_id=None if parent in (None, "", ROOT_PARENT) else parent,
                    kind=_playlist_kind(attribute),
                    seq=seq or 0,
                    track_ids=tuple(entries.get(pid, ())),
                )
                for pid, name, parent, attribute, seq in rows(PLAYLISTS_SQL)
            }
            for playlist in list(playlists.values()):
                if playlist.kind is PlaylistKind.SMART:
                    playlists[playlist.id] = replace(
                        playlist, track_ids=_smart_playlist_tracks(db, playlist.id)
                    )

            step(3, "my_tags")
            my_tags = {
                tid: MyTag(
                    id=tid,
                    name=name or "",
                    group_id=None if parent in (None, "", ROOT_PARENT) else parent,
                    is_group=attribute == 1,
                )
                for tid, name, parent, attribute in rows(MY_TAGS_SQL)
            }

            step(4, "cues")
            cues: dict[str, list[Cue]] = defaultdict(list)
            for content_id, kind, in_ms, out_ms, comment in rows(CUES_SQL):
                cues[content_id].append(
                    Cue(
                        track_id=content_id,
                        kind=kind or 0,
                        position_ms=in_ms or 0,
                        end_ms=out_ms if out_ms is not None and out_ms >= 0 else None,
                        comment=comment or "",
                    )
                )

            step(5, "history")
            history_sessions = rows(HISTORY_SQL)[0][0]
        finally:
            db.close()
            # Also close the pooled connection, or Windows keeps the snapshot file locked.
            db.engine.dispose()

        step(6, "done")
        return Library(
            source=SourceInfo(
                kind="master_db",
                location=self.db_path,
                rekordbox_version=self.rekordbox_version,
                capabilities=self.capabilities,
                loaded_at=datetime.now(),
            ),
            tracks=tracks,
            playlists=playlists,
            my_tags=my_tags,
            cues={k: tuple(v) for k, v in cues.items()},
            history_sessions=history_sessions,
        )


def _smart_playlist_tracks(db, playlist_id: str) -> tuple[str, ...]:
    """Evaluate a smart playlist's rules with pyrekordbox. Unreadable rules give no tracks."""
    from pyrekordbox.masterdb.models import DjmdContent

    try:
        rows = db.get_playlist_contents(playlist_id, DjmdContent.ID).all()
    except Exception:
        return ()
    return tuple(row[0] for row in rows)


def _track(row, my_tag_ids: tuple[str, ...], in_sampler: bool = False) -> Track:
    (tid, title, artist, album, genre, key, bpm, length, rating,
     path, size, file_type, bitrate, sample_rate, stock_date, analysed) = row  # fmt: skip
    return Track(
        id=tid,
        title=title or "",
        artist=artist or "",
        album=album or "",
        genre=genre or "",
        key=key or "",
        bpm=bpm / 100 if bpm else None,
        length_s=length or 0,
        rating=rating or 0,
        path=path or "",
        file_size=size or 0,
        file_type=FILE_TYPES.get(file_type, ""),
        bitrate=bitrate or 0,
        sample_rate=sample_rate or 0,
        date_added=_parse_date(stock_date),
        analysed=bool(analysed),
        my_tag_ids=my_tag_ids,
        in_sampler=in_sampler,
    )


def _playlist_kind(attribute: int | None) -> PlaylistKind:
    try:
        return PlaylistKind(attribute or 0)
    except ValueError:
        return PlaylistKind.PLAYLIST


def _parse_date(value) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None
