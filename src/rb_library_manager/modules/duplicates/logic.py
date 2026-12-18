"""Duplicates logic, without UI: find groups of tracks that may be the same (D15).

Nothing here decides which copy to keep: the module only lists, the user decides.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from ...core.domain import Library, Playlist, PlaylistKind, Track
from ...core.fingerprint import (
    SAME_SIMILARITY,
    FingerprintCache,
    fingerprints,
    matching_pairs,
)
from ...sources.base import CancelledFn, LoadCancelledError, ProgressFn
from ..loose_files.logic import path_key

LENGTH_TOLERANCE_S = 2


class Criterion(Enum):
    SAME_FILE = "same_file"  # same path, or same size and the same bytes
    SAME_SONG = "same_song"  # same title and artist after normalizing, similar length
    SAME_AUDIO = "same_audio"  # matching audio fingerprints, similar length
    # Only a reason, not an option: matching audio but different lengths, such as
    # a radio edit and an extended mix. A DJ often keeps both.
    SIMILAR_AUDIO = "similar_audio"


@dataclass(frozen=True)
class AudioSettings:
    """What the fingerprint criterion needs: the fpcalc program and the cache file."""

    fpcalc: Path
    cache: Path
    versions: bool = False  # also list other versions (SIMILAR_AUDIO)


@dataclass(frozen=True)
class DuplicateGroup:
    """Collection entries that may be the same song, and why."""

    tracks: tuple[Track, ...]
    reasons: frozenset[Criterion]


@dataclass(frozen=True)
class RepeatedEntry:
    """A track that appears more than once in one playlist."""

    playlist: Playlist
    track: Track
    count: int


@dataclass(frozen=True)
class SearchResult:
    groups: tuple[DuplicateGroup, ...]
    repeats: tuple[RepeatedEntry, ...]
    tracks_searched: int
    playlist_ids: tuple[str, ...] | None = None  # None: the whole Collection
    criteria: frozenset[Criterion] = field(default_factory=frozenset)


# --- normalizing ---------------------------------------------------------------------

_BRACKETS = re.compile(r"[(\[]([^)\]]*)[)\]]")
_FEAT = re.compile(r"\b(?:feat|ft|featuring)\b\.?.*$")
_NOT_WORD = re.compile(r"[^\w]+")
_ARTIST_SPLIT = re.compile(
    r"\s*(?:,|;|/|&|\+|\band\b|\bx\b|\bvs\b\.?|\bfeat\b\.?|\bft\b\.?|\bfeaturing\b)\s*"
)
# Words inside brackets that don't make a different version.
_NEUTRAL = {"original mix", "original", "original version", "album version", "explicit", "clean"}


def _fold(text: str) -> str:
    """Lower case, without accents: "Café" and "CAFE" compare equal."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def normalize_title(title: str) -> str:
    """Drop featured artists and neutral tags like "(Original Mix)"; keep "(Extended Mix)"."""

    def bracket(match: re.Match) -> str:
        inside = match.group(1).strip()
        if inside in _NEUTRAL or _FEAT.match(inside):
            return " "
        return f" {inside} "

    text = _BRACKETS.sub(bracket, _fold(title))
    text = _FEAT.sub("", text)
    return " ".join(_NOT_WORD.sub(" ", text).split())


def normalize_artists(artist: str) -> frozenset[str]:
    """The set of artist names: "A feat. B", "B & A" and "A, B" are the same."""
    names = (" ".join(_NOT_WORD.sub(" ", n).split()) for n in _ARTIST_SPLIT.split(_fold(artist)))
    return frozenset(n for n in names if n)


# --- searching -----------------------------------------------------------------------


def tracks_in_scope(library: Library, playlist_ids: Iterable[str] | None) -> list[Track]:
    if playlist_ids is None:
        tracks = library.tracks.values()
    else:
        ids: dict[str, None] = {}
        for playlist_id in playlist_ids:
            for track in library.tracks_in(playlist_id):
                ids[track.id] = None
        tracks = (library.tracks[i] for i in ids)
    return [t for t in tracks if not t.in_sampler]


def find_repeats(library: Library, playlist_ids: Iterable[str] | None) -> list[RepeatedEntry]:
    if playlist_ids is None:
        playlists = library.playlists_of_kind(PlaylistKind.PLAYLIST)
    else:
        playlists = [library.playlists[i] for i in playlist_ids]
    repeats = []
    for playlist in sorted(playlists, key=lambda p: p.name.casefold()):
        if playlist.kind is not PlaylistKind.PLAYLIST:
            continue
        for track_id, count in Counter(playlist.track_ids).items():
            track = library.tracks.get(track_id)
            if count > 1 and track is not None:
                repeats.append(RepeatedEntry(playlist, track, count))
    return repeats


def search(
    library: Library,
    playlist_ids: list[str] | None,
    criteria: set[Criterion],
    repeats: bool,
    progress: ProgressFn = lambda *_: None,
    cancelled: CancelledFn = lambda: False,
    audio: AudioSettings | None = None,
) -> SearchResult:
    """Progress messages name the phase: "files" (comparing files), "audio" (fingerprints)."""
    tracks = tracks_in_scope(library, playlist_ids)
    links: dict[tuple[str, str], set[Criterion]] = defaultdict(set)
    if Criterion.SAME_FILE in criteria:
        for a, b in _same_file_pairs(tracks, progress, cancelled):
            links[(a, b)].add(Criterion.SAME_FILE)
    if Criterion.SAME_AUDIO in criteria and audio is not None:
        for a, b, reason in _same_audio_pairs(tracks, audio, progress, cancelled):
            links[(a, b)].add(reason)
    if Criterion.SAME_SONG in criteria:
        for a, b in _same_song_pairs(tracks):
            links[(a, b)].add(Criterion.SAME_SONG)
    groups = _groups(library, links)
    found = find_repeats(library, playlist_ids) if repeats else []
    return SearchResult(
        tuple(groups),
        tuple(found),
        len(tracks),
        tuple(playlist_ids) if playlist_ids is not None else None,
        frozenset(criteria),
    )


def _same_file_pairs(tracks, progress, cancelled) -> list[tuple[str, str]]:
    pairs = []
    by_path: dict[str, list[Track]] = defaultdict(list)
    by_size: dict[int, list[Track]] = defaultdict(list)
    for track in tracks:
        by_path[path_key(track.path)].append(track)
        if track.file_size:
            by_size[track.file_size].append(track)
    for same in by_path.values():
        pairs += _chain(same)
    candidates = [same for same in by_size.values() if len(same) > 1]
    total = sum(len(same) for same in candidates)
    done = 0
    for same in candidates:
        by_hash: dict[str, list[Track]] = defaultdict(list)
        for track in same:
            if cancelled():
                raise LoadCancelledError
            progress(done, total, "files")
            done += 1
            digest = _file_hash(Path(track.path))
            if digest is not None:
                by_hash[digest].append(track)
        for matching in by_hash.values():
            pairs += _chain(matching)
    return pairs


def _same_audio_pairs(tracks, audio: AudioSettings, progress, cancelled):
    by_id = {t.id: t for t in tracks}
    cache = FingerprintCache(audio.cache)
    try:
        found = fingerprints(
            {t.id: Path(t.path) for t in tracks},
            audio.fpcalc,
            cache,
            lambda step, total, _name: progress(step, total, "audio"),
            cancelled,
        )
    finally:
        cache.close()
    pairs = []
    threshold = None if audio.versions else SAME_SIMILARITY
    for a, b, match in matching_pairs(found, cancelled, threshold):
        first, second = sorted((a, b))
        one, other = by_id[first].length_s, by_id[second].length_s
        same_length = not one or not other or abs(one - other) <= LENGTH_TOLERANCE_S
        if same_length and match.similarity >= SAME_SIMILARITY:
            pairs.append((first, second, Criterion.SAME_AUDIO))
        elif audio.versions:
            pairs.append((first, second, Criterion.SIMILAR_AUDIO))
    return pairs


def _file_hash(path: Path) -> str | None:
    try:
        digest = hashlib.sha256()
        with path.open("rb") as file:
            while chunk := file.read(1 << 20):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None  # missing or unreadable: can't tell


def _same_song_pairs(tracks: list[Track]) -> list[tuple[str, str]]:
    buckets: dict[tuple[str, frozenset[str]], list[Track]] = defaultdict(list)
    for track in tracks:
        title = normalize_title(track.title)
        if title:
            buckets[(title, normalize_artists(track.artist))].append(track)
    pairs = []
    for same in buckets.values():
        if len(same) < 2:
            continue
        same.sort(key=lambda t: t.length_s)
        run = [same[0]]
        for track in same[1:]:
            previous = run[-1]
            unknown = not track.length_s or not previous.length_s
            if unknown or track.length_s - previous.length_s <= LENGTH_TOLERANCE_S:
                run.append(track)
            else:
                pairs += _chain(run)
                run = [track]
        pairs += _chain(run)
    return pairs


def _chain(tracks: list[Track]) -> list[tuple[str, str]]:
    ids = sorted({t.id for t in tracks})
    return [(ids[i], ids[i + 1]) for i in range(len(ids) - 1)]


def _groups(library: Library, links: dict[tuple[str, str], set[Criterion]]) -> list[DuplicateGroup]:
    parent: dict[str, str] = {}

    def root(item: str) -> str:
        parent.setdefault(item, item)
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    for a, b in links:
        parent[root(a)] = root(b)
    members: dict[str, list[str]] = defaultdict(list)
    for item in parent:
        members[root(item)].append(item)
    reasons: dict[str, set[Criterion]] = defaultdict(set)
    for (a, _b), criteria in links.items():
        reasons[root(a)] |= criteria
    groups = [
        DuplicateGroup(
            tuple(sorted((library.tracks[i] for i in ids), key=lambda t: (t.title, t.id))),
            frozenset(reasons[key]),
        )
        for key, ids in members.items()
        if len(ids) > 1
    ]
    return sorted(groups, key=lambda g: (g.tracks[0].title.casefold(), g.tracks[0].id))


def playlists_by_track(library: Library) -> dict[str, list[str]]:
    """Names of the regular playlists each track is in, for the list and the preview."""
    names: dict[str, list[str]] = defaultdict(list)
    for playlist in sorted(library.playlists_of_kind(PlaylistKind.PLAYLIST), key=lambda p: p.name):
        for track_id in dict.fromkeys(playlist.track_ids):
            names[track_id].append(playlist.name)
    return names
