"""Spike 2: can we remove a track from the Collection, and add one, on a COPY of master.db?

Like db_spike.py, this never opens the original library. It copies master.db and
masterPlaylists6.xml into a fresh work folder, changes only the copy, and checks
at the end that the originals are unchanged.

Tests:
  remove  Delete one track from the Collection: the djmdContent row and every row
          that references it (playlists, cues, history, My Tags, ...). Positions
          (TrackNo) in the playlists and lists it leaves are closed up.
  add     Add an audio file to the Collection with pyrekordbox's add_content, then
          put it in a new playlist so it is easy to find in Rekordbox.

Usage:
    python db_spike_tracks.py --remove-id 115397842 --add-file C:\\path\\to\\song.mp3

The run folder and its copies can then be checked in Rekordbox by hand
(see README.md).
"""

from __future__ import annotations

import argparse
import sys
import traceback
from datetime import datetime
from pathlib import Path

from sqlalchemy import text

from db_spike import (
    DB_FILE,
    PLAYLIST_XML,
    Report,
    check_environment,
    check_originals,
    check_rekordbox_closed,
    make_copy,
    open_copy,
    resolve_source,
    sha256,
)

# Every table that references a track, with the column that holds the track ID.
# Found by listing the schema of a Rekordbox 7.3 master.db: there are no foreign
# keys or triggers, so nothing is removed for us.
TRACK_REFERENCES: list[tuple[str, str]] = [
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
]

# Ordered lists: (table, parent column). When a row leaves, the rows after it
# in the same parent move up one position. None means the whole table is one list.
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


def reference_counts(db, track_id: str) -> dict[str, int]:
    counts = {}
    for table, column in TRACK_REFERENCES:
        n = db.session.execute(
            text(f'SELECT COUNT(*) FROM "{table}" WHERE "{column}" = :id'), {"id": track_id}
        ).scalar()
        counts[f"{table}.{column}"] = n
    counts["djmdContent.ID"] = db.session.execute(
        text('SELECT COUNT(*) FROM "djmdContent" WHERE ID = :id'), {"id": track_id}
    ).scalar()
    return counts


def model_for(table: str):
    from pyrekordbox.masterdb import models

    for mapper in models.Base.registry.mappers:
        cls = mapper.class_
        if getattr(cls, "__tablename__", None) == table:
            return cls
    return None


def remove_rows_sql(report: Report, db, table: str, column: str, track_id: str) -> None:
    """Fallback for tables pyrekordbox has no model for: plain SQL, no USN tracking."""
    params = {"id": track_id}
    parent = ORDERED.get(table) or ""
    if table in ORDERED:
        select = f'SELECT TrackNo{", " + parent if parent else ""} FROM "{table}" WHERE "{column}" = :id'
        rows = db.session.execute(text(select), params).fetchall()
    else:
        rows = db.session.execute(text(f'SELECT 1 FROM "{table}" WHERE "{column}" = :id'), params).fetchall()
    if not rows:
        return
    db.session.execute(text(f'DELETE FROM "{table}" WHERE "{column}" = :id'), params)
    if table in ORDERED:
        # Highest positions first, so each shift sees the positions as they were.
        for row in sorted(rows, key=lambda r: r[0], reverse=True):
            where = "TrackNo > :no" + (f' AND "{parent}" = :parent' if parent else "")
            db.session.execute(
                text(f'UPDATE "{table}" SET TrackNo = TrackNo - 1 WHERE {where}'),
                {"no": row[0], "parent": row[1] if parent else None},
            )
    report.info(f"removed {len(rows)} row(s) from {table} ({column}) with plain SQL")


def remove_track(report: Report, db, track_id: str) -> None:
    """Remove one track and everything that references it, without committing."""
    now = datetime.now()
    for table, column in TRACK_REFERENCES:
        model = model_for(table)
        if model is None:
            remove_rows_sql(report, db, table, column, track_id)
            continue
        rows = db.session.query(model).filter(getattr(model, column) == track_id).all()
        for row in rows:
            if table in ORDERED:
                parent = ORDERED[table]
                track_no = row.TrackNo
                db.delete(row)
                query = db.session.query(model).filter(model.TrackNo > track_no)
                if parent is not None:
                    query = query.filter(getattr(model, parent) == getattr(row, parent))
                moved = []
                with db.registry.disabled():
                    for other in query.order_by(model.TrackNo):
                        other.TrackNo -= 1
                        other.updated_at = now
                        moved.append(other)
                if moved:
                    db.registry.on_move(moved)
            else:
                db.delete(row)
        if rows:
            report.info(f"removed {len(rows)} row(s) from {table} ({column})")
    content = db.get_content(ID=track_id)
    db.delete(content)
    db.session.flush()


def remove_test(report: Report, run_dir: Path, track_id: str) -> bool:
    report.section("Remove test (on the copy)")
    db = open_copy(run_dir)
    try:
        content = db.get_content(ID=track_id)
        if content is None:
            report.fail(f"Track {track_id} not found")
            return False
        report.info(f"Track: {content.Title} (ID {track_id})")
        playlists = [s.Playlist.Name for s in db.get_playlist_songs(ContentID=track_id)]
        report.info(f"In playlists: {', '.join(playlists) or '(none)'}")
        before = reference_counts(db, track_id)
        report.info("References before: " + ", ".join(f"{k}={v}" for k, v in before.items() if v))
        usn_before = db.get_local_usn()

        remove_track(report, db, track_id)
        db.commit()
        report.ok("Removed and committed")
    except Exception as exc:
        report.fail(f"Remove failed: {type(exc).__name__}: {exc}")
        report.info(traceback.format_exc().strip().splitlines()[-1])
        db.session.rollback()
        return False
    finally:
        db.close()

    db = open_copy(run_dir)
    try:
        after = reference_counts(db, track_id)
        left = {k: v for k, v in after.items() if v}
        if left:
            report.fail(f"References left after reopening: {left}")
            return False
        report.ok("After reopening: no row references the track")
        report.info(f"Local USN: {usn_before} -> {db.get_local_usn()}")
        # Each playlist must still number its tracks 1..n with no gaps.
        gaps = db.session.execute(text(
            'SELECT PlaylistID, COUNT(*), MAX(TrackNo) FROM djmdSongPlaylist '
            'GROUP BY PlaylistID HAVING COUNT(*) <> MAX(TrackNo)'
        )).fetchall()
        if gaps:
            report.fail(f"Playlists with gaps in TrackNo: {gaps}")
            return False
        report.ok("Playlist positions have no gaps")
    finally:
        db.close()
    return True


def add_test(report: Report, run_dir: Path, audio: Path) -> bool:
    report.section("Add test (on the copy)")
    if not audio.is_file():
        report.fail(f"Audio file not found: {audio}")
        return False
    db = open_copy(run_dir)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    playlist_name = f"rb-library-manager spike add {stamp}"
    try:
        tracks_before = db.get_content().count()
        content = db.add_content(audio, Title=audio.stem)
        new_id = content.ID
        playlist = db.create_playlist(playlist_name)
        db.add_to_playlist(playlist, content)
        db.commit()
        report.ok(f"Added '{audio.name}' as track {new_id} and put it in '{playlist_name}'")
    except Exception as exc:
        report.fail(f"Add failed: {type(exc).__name__}: {exc}")
        report.info(traceback.format_exc().strip().splitlines()[-1])
        db.session.rollback()
        return False
    finally:
        db.close()

    db = open_copy(run_dir)
    try:
        content = db.get_content(ID=new_id)
        if content is None:
            report.fail("After reopening: the new track is missing")
            return False
        report.ok(f"After reopening: track found, tracks {tracks_before} -> {db.get_content().count()}")
        report.info(
            f"New track fields: FileType={content.FileType} FileSize={content.FileSize} "
            f"Length={content.Length} BPM={content.BPM} Key={content.KeyID} "
            f"AnalysisDataPath={content.AnalysisDataPath!r} Analysed={getattr(content, "Analysed", "?")}"
        )
        songs = db.get_playlist(Name=playlist_name).one().Songs
        if len(songs) != 1:
            report.fail(f"Playlist has {len(songs)} tracks, expected 1")
            return False
        report.ok("Playlist found with the new track")
    finally:
        db.close()
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", help="Rekordbox folder (or master.db) to copy from")
    parser.add_argument("--work", default=str(Path(__file__).parent / "spike-work"), help="where copies go")
    parser.add_argument("--remove-id", help="ID of the track to remove from the Collection")
    parser.add_argument("--add-file", help="audio file to add to the Collection")
    args = parser.parse_args()
    if not args.remove_id and not args.add_file:
        parser.error("give --remove-id, --add-file or both")

    report = Report()
    report.info(f"rb-library-manager track spike, {datetime.now():%Y-%m-%d %H:%M}")
    source = resolve_source(args.source)
    if not check_environment(report) or not check_rekordbox_closed(report):
        return 1
    hashes = {name: sha256(source / name) for name in (DB_FILE, PLAYLIST_XML) if (source / name).is_file()}
    run_dir = make_copy(report, source, Path(args.work))
    if run_dir is None:
        return 1

    ok = True
    if args.remove_id:
        ok = remove_test(report, run_dir, args.remove_id) and ok
    if args.add_file:
        ok = add_test(report, run_dir, Path(args.add_file).resolve()) and ok
    check_originals(report, source, hashes)

    report.section("Result")
    if ok and not report.failed:
        report.ok("All checks passed.")
    else:
        report.fail("Some checks failed. See above.")
    report.save(run_dir / "report.txt")
    print(f"\nReport saved to {run_dir / 'report.txt'}")
    return 0 if ok and not report.failed else 1


if __name__ == "__main__":
    sys.exit(main())
