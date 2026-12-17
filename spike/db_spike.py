"""Spike: can pyrekordbox open, read and write a COPY of a Rekordbox 7 master.db?

The original library is never opened by this script. It copies master.db and
masterPlaylists6.xml into a fresh work folder, runs every test on that copy,
and checks at the end that the original files are byte-for-byte unchanged.

Usage:
    python db_spike.py                 # copy + read test
    python db_spike.py --write         # copy + read test + write test (on the copy)
    python db_spike.py --source DIR    # Rekordbox folder (or master.db) to copy from
    python db_spike.py --work DIR      # where the copies go (default: ./spike-work)

Rekordbox must be closed: a copy taken while it runs may be inconsistent, and
pyrekordbox refuses to commit while Rekordbox is running.
"""

from __future__ import annotations

import argparse
import hashlib
import platform
import shutil
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

# Files that make up the library database. Sidecar files exist only if
# Rekordbox left the database in WAL mode.
DB_FILE = "master.db"
PLAYLIST_XML = "masterPlaylists6.xml"
SIDECARS = ("master.db-wal", "master.db-shm")

SAMPLE_TRACKS = 3


class Report:
    """Collects results, prints them as they come, and saves them to a file."""

    def __init__(self) -> None:
        self.lines: list[str] = []
        self.failed = False

    def section(self, title: str) -> None:
        self._add(f"\n== {title} ==")

    def info(self, text: str) -> None:
        self._add(f"   {text}")

    def ok(self, text: str) -> None:
        self._add(f"OK {text}")

    def fail(self, text: str) -> None:
        self.failed = True
        self._add(f"!! {text}")

    def _add(self, line: str) -> None:
        print(line, flush=True)
        self.lines.append(line)

    def save(self, path: Path) -> None:
        path.write_text("\n".join(self.lines) + "\n", encoding="utf-8")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def default_rekordbox_dir() -> Path:
    """Rekordbox 6/7 data folder: first from pyrekordbox's config, then the OS default."""
    try:
        from pyrekordbox.config import get_config

        for version in ("rekordbox7", "rekordbox6"):
            db_path = (get_config(version) or {}).get("db_path")
            if db_path:
                return Path(db_path).parent
    except Exception:
        pass
    if sys.platform == "win32":
        return Path.home() / "AppData" / "Roaming" / "Pioneer" / "rekordbox"
    return Path.home() / "Library" / "Pioneer" / "rekordbox"


def resolve_source(arg: str | None) -> Path:
    if not arg:
        return default_rekordbox_dir()
    path = Path(arg).expanduser()
    return path.parent if path.is_file() else path


def check_environment(report: Report) -> bool:
    report.section("Environment")
    report.info(f"OS: {platform.platform()}")
    report.info(f"Python: {sys.version.split()[0]}")
    if sys.version_info < (3, 11):
        report.fail("Python 3.11 or newer is required by pyrekordbox 0.5.")
        return False
    try:
        import pyrekordbox

        report.info(f"pyrekordbox: {pyrekordbox.__version__}")
    except ImportError:
        report.fail("pyrekordbox is not installed. Run: pip install -r requirements.txt")
        return False
    try:
        import sqlcipher3  # noqa: F401

        report.ok("sqlcipher3 is available")
    except ImportError as exc:
        report.fail(f"sqlcipher3 is not available ({exc}). The encrypted database can't be opened.")
        return False
    return True


def check_rekordbox_closed(report: Report) -> bool:
    from pyrekordbox.utils import get_rekordbox_pid

    pid = get_rekordbox_pid()
    if pid:
        report.fail(f"Rekordbox is running (process {pid}). Close it and run again.")
        return False
    report.ok("Rekordbox is not running")
    return True


def make_copy(report: Report, source: Path, work_root: Path) -> Path | None:
    report.section("Copy")
    report.info(f"Source folder: {source}")
    if not (source / DB_FILE).is_file():
        report.fail(f"{DB_FILE} not found in {source}. Use --source to point at the Rekordbox folder.")
        return None

    run_dir = work_root / datetime.now().strftime("run-%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=False)
    for name in (DB_FILE, PLAYLIST_XML, *SIDECARS):
        src = source / name
        if src.is_file():
            shutil.copy2(src, run_dir / name)
            report.info(f"copied {name} ({src.stat().st_size / 1_048_576:.1f} MB)")
        elif name == PLAYLIST_XML:
            report.info(f"{PLAYLIST_XML} not found: playlist XML sync won't be tested")
    report.ok(f"Work copy: {run_dir}")
    return run_dir


def open_copy(run_dir: Path):
    from pyrekordbox import MasterDatabase

    # db_dir points at the work folder so that masterPlaylists6.xml is read
    # and written there, never in the original Rekordbox folder.
    return MasterDatabase(path=run_dir / DB_FILE, db_dir=run_dir)


def count(report: Report, label: str, query_fn) -> None:
    try:
        report.info(f"{label}: {query_fn().count()}")
    except Exception as exc:
        report.fail(f"{label}: could not read ({type(exc).__name__}: {exc})")


def read_test(report: Report, run_dir: Path) -> bool:
    report.section("Read test (on the copy)")
    started = time.perf_counter()
    try:
        db = open_copy(run_dir)
    except Exception as exc:
        report.fail(f"Could not open the database: {type(exc).__name__}: {exc}")
        report.info(traceback.format_exc().strip().splitlines()[-1])
        return False
    report.ok(f"Opened and unlocked in {time.perf_counter() - started:.2f} s")

    try:
        started = time.perf_counter()
        count(report, "Tracks", db.get_content)
        count(report, "Playlists and folders", db.get_playlist)
        count(report, "Playlist entries", db.get_playlist_songs)
        count(report, "My Tags", db.get_my_tag)
        count(report, "Cue points", db.get_cue)
        count(report, "History sessions", db.get_history)
        report.info(f"Local USN: {db.get_local_usn()}")

        for content in db.get_content().limit(SAMPLE_TRACKS):
            artist = content.Artist.Name if content.Artist else "(no artist)"
            report.info(f"Sample track: {content.Title} - {artist}")

        # Loading every track with its artist is what most modules will do.
        loaded = [(c.Title, c.Artist.Name if c.Artist else None) for c in db.get_content()]
        report.ok(f"Loaded {len(loaded)} tracks with artists in {time.perf_counter() - started:.2f} s")
    except Exception as exc:
        report.fail(f"Read failed: {type(exc).__name__}: {exc}")
        return False
    finally:
        db.close()
    return True


def write_test(report: Report, run_dir: Path) -> bool:
    report.section("Write test (on the copy)")
    name = f"rb-library-manager test {datetime.now():%Y-%m-%d %H:%M:%S}"
    try:
        db = open_copy(run_dir)
        usn_before = db.get_local_usn()
        tracks = list(db.get_content().limit(SAMPLE_TRACKS))
        if not tracks:
            report.fail("The library has no tracks to add to a test playlist.")
            db.close()
            return False

        playlist = db.create_playlist(name)
        for track in tracks:
            db.add_to_playlist(playlist, track)
        db.commit()
        playlist_id = playlist.ID
        db.close()
        report.ok(f"Created playlist '{name}' with {len(tracks)} tracks and committed")
    except Exception as exc:
        report.fail(f"Write failed: {type(exc).__name__}: {exc}")
        return False

    # Reopen from disk to prove the change was really saved.
    try:
        db = open_copy(run_dir)
        saved = db.get_playlist(ID=playlist_id)
        songs = db.get_playlist_songs(PlaylistID=playlist_id).count()
        usn_after = db.get_local_usn()
        db.close()
    except Exception as exc:
        report.fail(f"Reopening after the write failed: {type(exc).__name__}: {exc}")
        return False

    if saved is None or saved.Name != name:
        report.fail("The new playlist is not in the database after reopening.")
        return False
    report.ok(f"After reopening: playlist found with {songs} tracks")
    if songs != len(tracks):
        report.fail(f"Expected {len(tracks)} tracks in the playlist, found {songs}.")
    report.info(f"Local USN: {usn_before} -> {usn_after}")
    if usn_after <= usn_before:
        report.fail("The local USN did not increase. Rekordbox may not notice the change.")

    if (run_dir / PLAYLIST_XML).is_file():
        from pyrekordbox.masterdb.aux_files import MasterPlaylistXml

        if MasterPlaylistXml(db_dir=run_dir).get(playlist_id) is not None:
            report.ok(f"{PLAYLIST_XML} in the copy lists the new playlist")
        else:
            report.fail(f"{PLAYLIST_XML} in the copy does not list the new playlist.")
    return not report.failed


def check_originals(report: Report, source: Path, hashes: dict[str, str]) -> None:
    report.section("Original files")
    for name, before in hashes.items():
        if sha256(source / name) == before:
            report.ok(f"{name} unchanged")
        else:
            report.fail(f"{name} CHANGED while the script ran. Did Rekordbox run meanwhile?")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", help="Rekordbox data folder, or the master.db inside it")
    parser.add_argument("--work", default="spike-work", help="folder for the copies (default: ./spike-work)")
    parser.add_argument("--write", action="store_true", help="also run the write test on the copy")
    args = parser.parse_args()

    report = Report()
    report.info(f"rb-library-manager db spike, {datetime.now():%Y-%m-%d %H:%M}")
    if not check_environment(report) or not check_rekordbox_closed(report):
        return 1

    source = resolve_source(args.source)
    hashes = {name: sha256(source / name) for name in (DB_FILE, PLAYLIST_XML) if (source / name).is_file()}
    run_dir = make_copy(report, source, Path(args.work).resolve())
    if run_dir is None:
        return 1

    if read_test(report, run_dir) and args.write:
        write_test(report, run_dir)
    elif not args.write:
        report.info("Write test skipped. Run again with --write to test writing.")

    check_originals(report, source, hashes)

    report.section("Result")
    if report.failed:
        report.fail("Some checks failed. Send this report to Claude.")
    else:
        report.ok("All checks passed.")
    report_path = run_dir / "report.txt"
    report.save(report_path)
    print(f"\nReport saved to {report_path}")
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
