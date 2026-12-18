"""Audio fingerprints with Chromaprint's fpcalc, compared locally (D27).

fpcalc runs as a separate program (LGPL 2.1, see THIRD_PARTY_NOTICES.md). Its
raw fingerprint is a list of 32-bit numbers, one per about 0.124 s of audio.
Two recordings of the same audio give mostly equal numbers, even from different
encodings (MP3 and WAV). Fingerprints are cached by path, size and modification
time, so only new or changed files run fpcalc again.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from array import array
from collections import Counter, defaultdict
from collections.abc import Callable, Hashable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from ..sources.base import LoadCancelledError

FPCALC_VERSION = "1.6.2"
BIN_DIR = Path(__file__).resolve().parent.parent / "bin"
ITEM_SECONDS = 0.1238  # length of audio behind one fingerprint item

# Matching thresholds, checked on the user's library (see docs/modules.md): from
# 0.85 up, pairs were the same recording or the same song in another length; from
# 0.75 to 0.85, other versions (radio edit, extended mix); below 0.75, different
# songs sharing a beat or a sample start to show up.
SAME_SIMILARITY = 0.85  # share of equal bits where two fingerprints overlap
MIN_SIMILARITY = 0.75
MIN_OVERLAP_S = 30  # shortest stretch of shared audio that counts
# Share of the shorter track the compared stretch must cover. Different songs
# can line up on a short stretch (an intro or outro beat); versions of one song
# overlap over most of the shorter one.
MIN_COVERAGE = 0.4
SAMPLE_SHIFT = 30  # index one item in four, picked by a hash of its value (both sides agree)
COMMON_LIMIT = 40  # an item seen in more tracks than this says nothing (silence)


class FingerprintError(Exception):
    pass


def find_fpcalc() -> Path | None:
    """The fpcalc shipped with the app, else one installed on the system."""
    name = "fpcalc.exe" if sys.platform == "win32" else "fpcalc"
    shipped = BIN_DIR / name
    if shipped.is_file():
        return shipped
    found = shutil.which("fpcalc")
    return Path(found) if found else None


def fingerprint_file(fpcalc: Path, path: Path) -> list[int]:
    """The raw fingerprint of the whole file."""
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        done = subprocess.run(
            [str(fpcalc), "-raw", "-json", "-length", "0", str(path)],
            capture_output=True,
            text=True,
            timeout=300,
            creationflags=flags,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FingerprintError(str(exc)) from exc
    if done.returncode != 0:
        raise FingerprintError(done.stderr.strip() or f"fpcalc exit code {done.returncode}")
    try:
        return [int(v) & 0xFFFFFFFF for v in json.loads(done.stdout)["fingerprint"]]
    except (ValueError, KeyError, TypeError) as exc:
        raise FingerprintError(f"Unexpected fpcalc output: {exc}") from exc


class FingerprintCache:
    """Fingerprints already computed, in a small SQLite file in the app's data folder."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(path))
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS fingerprint (path TEXT PRIMARY KEY, size INTEGER, "
            "mtime REAL, version TEXT, data BLOB)"
        )

    def get(self, path: Path, size: int, mtime: float) -> list[int] | None:
        row = self._db.execute(
            "SELECT data FROM fingerprint WHERE path = ? AND size = ? AND mtime = ? "
            "AND version = ?",
            (str(path), size, mtime, FPCALC_VERSION),
        ).fetchone()
        if row is None:
            return None
        items = array("I")
        items.frombytes(row[0])
        return items.tolist()

    def put(self, path: Path, size: int, mtime: float, items: list[int]) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO fingerprint VALUES (?, ?, ?, ?, ?)",
            (str(path), size, mtime, FPCALC_VERSION, array("I", items).tobytes()),
        )

    def commit(self) -> None:
        self._db.commit()

    def close(self) -> None:
        self._db.commit()
        self._db.close()


def fingerprints(
    files: dict[Hashable, Path],
    fpcalc: Path,
    cache: FingerprintCache,
    progress: Callable[[int, int, str], None] = lambda *_: None,
    cancelled: Callable[[], bool] = lambda: False,
    workers: int | None = None,
) -> dict[Hashable, list[int]]:
    """Fingerprints of the files that can be read, from the cache or fpcalc."""
    result: dict[Hashable, list[int]] = {}
    todo: list[tuple[Hashable, Path, int, float]] = []
    for key, path in files.items():
        try:
            stat = path.stat()
        except OSError:
            continue  # missing file: nothing to compare
        cached = cache.get(path, stat.st_size, stat.st_mtime)
        if cached is not None:
            result[key] = cached
        else:
            todo.append((key, path, stat.st_size, stat.st_mtime))
    if not todo:
        return result

    workers = workers or max(1, min(8, (os.cpu_count() or 2) - 1))
    done = 0
    progress(0, len(todo), "")
    with ThreadPoolExecutor(workers) as pool:
        futures = [(item, pool.submit(_safe_fingerprint, fpcalc, item[1])) for item in todo]
        try:
            for (key, path, size, mtime), future in futures:
                while True:
                    if cancelled():
                        raise LoadCancelledError
                    try:
                        items = future.result(timeout=0.2)
                        break
                    except TimeoutError:
                        continue
                done += 1
                progress(done, len(todo), path.name)
                if items:
                    result[key] = items
                    cache.put(path, size, mtime, items)
                if done % 50 == 0:
                    cache.commit()
        except LoadCancelledError:
            for _item, future in futures:
                future.cancel()
            cache.commit()
            raise
    cache.commit()
    return result


def _safe_fingerprint(fpcalc: Path, path: Path) -> list[int] | None:
    try:
        return fingerprint_file(fpcalc, path)
    except FingerprintError:
        return None  # unreadable file: left out of the comparison


@dataclass(frozen=True)
class Match:
    similarity: float  # share of equal bits where they overlap, 0..1
    overlap_s: float  # seconds of audio compared
    coverage: float  # share of the shorter fingerprint that was compared, 0..1


def compare(a: list[int], b: list[int]) -> Match | None:
    """Line the two fingerprints up on their most common offset and count equal bits."""
    positions: dict[int, list[int]] = defaultdict(list)
    for i, item in enumerate(a):
        positions[item].append(i)
    votes: Counter[int] = Counter()
    for j, item in enumerate(b):
        found = positions.get(item, ())
        if len(found) <= 20:  # an item repeated all over (silence) says nothing
            for i in found:
                votes[i - j] += 1
    if not votes:
        return None
    offset = votes.most_common(1)[0][0]
    start_a, start_b = max(offset, 0), max(-offset, 0)
    length = min(len(a) - start_a, len(b) - start_b)
    if length <= 0:
        return None
    errors = sum((a[start_a + k] ^ b[start_b + k]).bit_count() for k in range(length))
    coverage = length / min(len(a), len(b))
    return Match(1 - errors / (32 * length), length * ITEM_SECONDS, coverage)


def _sampled(item: int) -> bool:
    # A multiplicative hash mixes all the bits: some audio leaves the low bits
    # always set, which would leave those tracks out of the index.
    return ((item * 0x9E3779B1) & 0xFFFFFFFF) >> SAMPLE_SHIFT == 0


def matching_pairs(
    fingerprints: dict[Hashable, list[int]],
    cancelled: Callable[[], bool] = lambda: False,
    min_similarity: float | None = None,
) -> list[tuple[Hashable, Hashable, Match]]:
    """Pairs whose audio matches, without comparing every pair.

    Candidates share sampled fingerprint items; only those are compared in full.
    """
    keys = list(fingerprints)
    index: dict[int, list[int]] = defaultdict(list)
    for n, key in enumerate(keys):
        for item in set(fingerprints[key]):
            if _sampled(item):
                index[item].append(n)
    shared: Counter[tuple[int, int]] = Counter()
    for owners in index.values():
        if len(owners) < 2 or len(owners) > COMMON_LIMIT:
            continue
        for x in range(len(owners)):
            for y in range(x + 1, len(owners)):
                shared[(owners[x], owners[y])] += 1
    min_items = MIN_OVERLAP_S / ITEM_SECONDS
    threshold = MIN_SIMILARITY if min_similarity is None else min_similarity
    pairs = []
    for (x, y), count in shared.items():
        if cancelled():
            raise LoadCancelledError
        if count < 0.05 * min_items:  # too few shared items to be the same audio
            continue
        match = compare(fingerprints[keys[x]], fingerprints[keys[y]])
        if (
            match
            and match.similarity >= threshold
            and match.overlap_s >= MIN_OVERLAP_S
            and match.coverage >= MIN_COVERAGE
        ):
            pairs.append((keys[x], keys[y], match))
    return pairs
