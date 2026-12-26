"""Spotify playlists logic, without UI: match songs to files, plan the Rekordbox playlists.

Decided in D28: the Rekordbox playlist mirrors the Spotify one; songs are looked
up in the Collection first, then in search folders; sure matches go in by
themselves, unsure ones wait for the user; replicated playlists live in a
"Spotify" folder.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path

from ...core.changes import (
    AddTrack,
    Change,
    CreateFolder,
    CreatePlaylist,
    MirrorPlaylist,
    new_ref,
)
from ...core.domain import Library, Playlist, PlaylistKind, Track
from ...core.tags import Tags, read_tags
from ...sources.base import CancelledFn, LoadCancelledError, ProgressFn
from ..duplicates.logic import normalize_artists, normalize_title
from ..loose_files.logic import path_key, scan
from .spotify_api import SpotifyPlaylist, SpotifyTrack

FOLDER_NAME = "Spotify"
# A file's length may differ from Spotify's by a second or two (encoder padding).
SURE_LENGTH_S = 3
UNSURE_LENGTH_S = 2


class Status(Enum):
    COLLECTION = "collection"  # found in the Collection
    FOLDER = "folder"  # found in a search folder: added to the Collection
    DOUBT = "doubt"  # possible files: the user picks one, or none
    MISSING = "missing"  # no file found
    SKIPPED = "skipped"  # the user said none of the files is this song


# --- normalizing ---------------------------------------------------------------------

_BRACKETS = re.compile(r"[(\[]([^)\]]*)[)\]]")
# Spotify writes versions after a dash: "Song - Extended Mix", "Song - 2011 Remaster".
_DASH_SUFFIX = re.compile(r"\s+[-–—]\s+([^-–—]+)$")
# Bracket contents that don't make a different recording.
_SAME_RECORDING = re.compile(
    r"^(?:(?:\d{4}\s+)?(?:digital(?:ly)?\s+)?remaster(?:ed)?(?:\s+\d{4})?(?:\s+version)?"
    r"|mono|stereo|(?:\d{4}\s+)?remastered\s+version)$",
    re.IGNORECASE,
)


def _prepare(title: str) -> str:
    title = _DASH_SUFFIX.sub(lambda m: f" ({m.group(1).strip()})", title.strip())
    return _BRACKETS.sub(
        lambda m: " " if _SAME_RECORDING.match(m.group(1).strip()) else m.group(0), title
    )


def title_keys(title: str) -> tuple[str, str]:
    """(base, full): the title without any version, and with it.

    "Song - Extended Mix" and "Song (Extended Mix)" share both; "Song (Radio Edit)"
    shares only the base.
    """
    prepared = _prepare(title)
    return normalize_title(_BRACKETS.sub(" ", prepared)), normalize_title(prepared)


def split_artist_title(stem: str) -> tuple[str, str]:
    """ "Artist - Title" from a file name, when the file has no tags."""
    if " - " in stem:
        artist, title = stem.split(" - ", 1)
        return artist.strip(), title.strip()
    return "", stem


# --- candidates ----------------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    """A file that may be a Spotify song: a Collection track or a file in a search folder."""

    title: str
    artist: str
    length_s: int
    path: str
    track: Track | None = None  # set for Collection tracks
    tags: Tags | None = None  # set for files in search folders
    base: str = ""
    full: str = ""
    artists: frozenset[str] = frozenset()

    @property
    def in_collection(self) -> bool:
        return self.track is not None


def _candidate(title, artist, length_s, path, track=None, tags=None) -> Candidate:
    if not artist and " - " in title:
        artist, title = split_artist_title(title)
    base, full = title_keys(title)
    return Candidate(
        title=title,
        artist=artist,
        length_s=length_s,
        path=str(path),
        track=track,
        tags=tags,
        base=base,
        full=full,
        artists=normalize_artists(artist),
    )


def collection_candidates(library: Library) -> list[Candidate]:
    return [
        _candidate(t.title, t.artist, t.length_s, t.path, track=t)
        for t in library.tracks.values()
        if not t.in_sampler and t.path
    ]


def folder_candidates(
    library: Library,
    folders: list[Path],
    progress: ProgressFn = lambda *_: None,
    cancelled: CancelledFn = lambda: False,
) -> list[Candidate]:
    """Audio files in the folders that are not in the Collection, with their tags."""
    result = scan(library, folders, lambda n, _t, _m: progress(n, 0, "scan"), cancelled)
    candidates = []
    for number, loose in enumerate(result.loose):
        if cancelled():
            raise LoadCancelledError
        progress(number, len(result.loose), "tags")
        tags = read_tags(loose.path)
        title, artist = tags.title, tags.artist
        if not artist and title == loose.path.stem:
            artist, title = split_artist_title(loose.path.stem)
        candidates.append(_candidate(title, artist, tags.length_s, loose.path, tags=tags))
    return candidates


class Index:
    def __init__(self, candidates: Iterable[Candidate]) -> None:
        self.by_base: dict[str, list[Candidate]] = defaultdict(list)
        for candidate in candidates:
            if candidate.base:
                self.by_base[candidate.base].append(candidate)

    def find(self, song: SpotifyTrack) -> tuple[list[Candidate], list[Candidate]]:
        """(sure, unsure) candidates for a song."""
        base, full = title_keys(song.name)
        artists = normalize_artists(song.artist)
        length = round(song.duration_ms / 1000)
        sure, unsure = [], []
        for candidate in self.by_base.get(base, ()):
            same_artist = bool(artists & candidate.artists)
            diff = abs(candidate.length_s - length) if candidate.length_s and length else None
            close = diff is not None and diff <= SURE_LENGTH_S
            if candidate.full == full and same_artist and close:
                sure.append(candidate)
            elif same_artist or (diff is not None and diff <= UNSURE_LENGTH_S):
                unsure.append(candidate)
        return sure, unsure


# --- matching ------------------------------------------------------------------------


@dataclass(frozen=True)
class SongMatch:
    song: SpotifyTrack
    status: Status
    chosen: Candidate | None = None
    candidates: tuple[Candidate, ...] = ()  # what the user picks from, for doubts
    answered: bool = False  # the user answered this doubt now


@dataclass
class PlaylistPlan:
    playlist: SpotifyPlaylist
    matches: list[SongMatch]
    target: Playlist | None  # the Rekordbox playlist it syncs to; None: create one

    def counts(self) -> dict[Status, int]:
        counts = dict.fromkeys(Status, 0)
        for match in self.matches:
            counts[match.status] += 1
        return counts


def match_song(
    song: SpotifyTrack,
    collection: Index,
    folders: Index | None,
    in_target: set[str],
    remembered: str | None,
) -> SongMatch:
    """Decide one song. remembered is the path the user chose before, or "" for none."""
    if remembered == "":
        return SongMatch(song, Status.SKIPPED)
    sure, unsure = collection.find(song)
    folder_sure: list[Candidate] = []
    folder_unsure: list[Candidate] = []
    if folders is not None and not sure:
        folder_sure, folder_unsure = folders.find(song)
    every = sure + unsure + folder_sure + folder_unsure

    if remembered:
        for candidate in every:
            if path_key(candidate.path) == path_key(remembered):
                return _found(song, candidate)
    # A file already in the Rekordbox playlist was put there by the user (or by an
    # earlier sync): keep it.
    for candidate in every:
        if candidate.track is not None and candidate.track.id in in_target:
            return _found(song, candidate)
    if len(sure) == 1:
        return _found(song, sure[0])
    if not sure and not unsure and len(folder_sure) == 1:
        return _found(song, folder_sure[0])
    if every:
        return SongMatch(song, Status.DOUBT, candidates=tuple(every))
    return SongMatch(song, Status.MISSING)


def _found(song: SpotifyTrack, candidate: Candidate) -> SongMatch:
    status = Status.COLLECTION if candidate.in_collection else Status.FOLDER
    return SongMatch(song, status, candidate, (candidate,))


def resolve(match: SongMatch, candidate: Candidate | None) -> SongMatch:
    """The user's answer to a doubt: a file, or None for "none of these"."""
    if candidate is None:
        return replace(match, status=Status.SKIPPED, chosen=None, answered=True)
    status = Status.COLLECTION if candidate.in_collection else Status.FOLDER
    return replace(match, status=status, chosen=candidate, answered=True)


# --- Rekordbox side ------------------------------------------------------------------


def spotify_folder(library: Library) -> Playlist | None:
    for playlist in library.children(None):
        if playlist.kind is PlaylistKind.FOLDER and playlist.name == FOLDER_NAME:
            return playlist
    return None


def find_target(library: Library, links: dict[str, str], playlist: SpotifyPlaylist):
    """The Rekordbox playlist a Spotify playlist syncs to, if there is one.

    First the saved link; else a playlist of the same name in the Spotify folder
    that no other Spotify playlist is linked to.
    """
    linked = library.playlists.get(links.get(playlist.id, ""))
    if linked is not None and linked.kind is PlaylistKind.PLAYLIST:
        return linked
    folder = spotify_folder(library)
    if folder is None:
        return None
    taken = {rb_id for sp_id, rb_id in links.items() if sp_id != playlist.id}
    for child in library.children(folder.id):
        if (
            child.kind is PlaylistKind.PLAYLIST
            and child.name == playlist_name(playlist)
            and child.id not in taken
        ):
            return child
    return None


def playlist_name(playlist: SpotifyPlaylist) -> str:
    return playlist.name.strip() or playlist.id


def plan_playlist(
    library: Library,
    playlist: SpotifyPlaylist,
    songs: list[SpotifyTrack],
    collection: Index,
    folders: Index | None,
    links: dict[str, str],
    choices: dict[str, str],
) -> PlaylistPlan:
    target = find_target(library, links, playlist)
    in_target = set(target.track_ids) if target is not None else set()
    matches = [
        match_song(song, collection, folders, in_target, choices.get(song.key)) for song in songs
    ]
    return PlaylistPlan(playlist, matches, target)


def build_changes(library: Library, plans: list[PlaylistPlan]) -> list[Change]:
    """Changes for the plans, with doubts already answered (unanswered ones are left out)."""
    changes: list[Change] = []
    folder = spotify_folder(library)
    folder_id = folder.id if folder is not None else None
    added: dict[str, str] = {}  # path key -> new track ref
    used_names = {p.name for p in library.children(folder_id)} if folder_id else set()
    for plan in plans:
        track_ids: list[str] = []
        for match in plan.matches:
            candidate = match.chosen
            if match.status is Status.COLLECTION and candidate is not None:
                track_ids.append(candidate.track.id)
            elif match.status is Status.FOLDER and candidate is not None:
                key = path_key(candidate.path)
                if key not in added:
                    added[key] = new_ref()
                    tags = candidate.tags or Tags(title=candidate.title)
                    changes.append(
                        AddTrack(
                            added[key],
                            candidate.path,
                            candidate.title,
                            candidate.artist,
                            tags.album,
                            tags.genre,
                            tags.year,
                        )
                    )
                track_ids.append(added[key])
        if plan.target is not None:
            mirror = MirrorPlaylist(
                plan.target.id, plan.target.name, plan.target.track_ids, tuple(track_ids)
            )
            if mirror.old_track_ids != mirror.track_ids:
                changes.append(mirror)
            continue
        if folder_id is None:
            folder_id = new_ref()
            changes.insert(0, CreateFolder(folder_id, FOLDER_NAME))
        name = _unique(playlist_name(plan.playlist), used_names)
        used_names.add(name)
        changes.append(CreatePlaylist(name, tuple(track_ids), folder_id))
    return changes


def _unique(name: str, used: set[str]) -> str:
    if name not in used:
        return name
    number = 2
    while f"{name} ({number})" in used:
        number += 1
    return f"{name} ({number})"


# --- what the module remembers -------------------------------------------------------


@dataclass
class SyncStore:
    """Links Spotify playlist -> Rekordbox playlist, and the user's answers to doubts.

    Kept in the app's data folder, as JSON. Answers are keyed by Spotify song, so
    a song asked about once isn't asked again in any playlist.
    """

    path: Path
    links: dict[str, str] = field(default_factory=dict)
    choices: dict[str, str] = field(default_factory=dict)  # song key -> path, "" = none
    missing_playlist_id: str = ""  # the Spotify playlist of missing songs the module made

    @classmethod
    def load(cls, path: Path) -> SyncStore:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        return cls(
            Path(path),
            dict(data.get("links") or {}),
            dict(data.get("choices") or {}),
            str(data.get("missing_playlist_id") or ""),
        )

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "links": self.links,
            "choices": self.choices,
            "missing_playlist_id": self.missing_playlist_id,
        }
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.path)

    def update_links(self, library: Library, playlists: Iterable[SpotifyPlaylist]) -> bool:
        """Link playlists to the Rekordbox playlists found for them. True if anything changed."""
        changed = False
        for playlist in playlists:
            target = find_target(library, self.links, playlist)
            if target is not None and self.links.get(playlist.id) != target.id:
                self.links[playlist.id] = target.id
                changed = True
        return changed


def export_missing(plans: list[PlaylistPlan], path: Path) -> int:
    """Write the songs without a file as CSV (playlist, artist, title, album). Returns the count."""
    import csv

    rows = [
        (plan.playlist.name, m.song.artist, m.song.name, m.song.album)
        for plan in plans
        for m in plan.matches
        if m.status in (Status.MISSING, Status.SKIPPED, Status.DOUBT) and m.chosen is None
    ]
    with open(path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(("Playlist", "Artist", "Title", "Album"))
        writer.writerows(rows)
    return len(rows)


@dataclass(frozen=True)
class MissingSongs:
    """Songs without a file in Rekordbox, across the compared playlists, each once."""

    songs: tuple[SpotifyTrack, ...]
    doubts: tuple[SpotifyTrack, ...]  # unanswered doubts, offered separately
    local: int  # Spotify local files: they have no Spotify ID, so they can't be added


def missing_songs(plans: list[PlaylistPlan]) -> MissingSongs:
    """Missing and "none of these" songs, and unanswered doubts, in playlist order."""
    songs: dict[str, SpotifyTrack] = {}
    doubts: dict[str, SpotifyTrack] = {}
    local = set()
    for plan in plans:
        for match in plan.matches:
            song = match.song
            if match.status in (Status.MISSING, Status.SKIPPED):
                bucket = songs
            elif match.status is Status.DOUBT and match.chosen is None:
                bucket = doubts
            else:
                continue
            if song.is_local or not song.id:
                local.add(song.key)
            else:
                bucket.setdefault(song.id, song)
    for song_id in songs:
        doubts.pop(song_id, None)
    return MissingSongs(tuple(songs.values()), tuple(doubts.values()), len(local))
