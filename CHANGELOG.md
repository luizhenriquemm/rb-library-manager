# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Fixed
- A write that both changed an existing track and added a new one failed at commit (mixed integer and text IDs). Nothing was written; it now works.
- A file loaded in the app's player couldn't go to the trash on Windows (the file was locked). The player now unloads it first, and the trash retries briefly while the file is released.
- A file that couldn't go to the trash (for example, a track loaded in a Rekordbox deck) was dropped from the pending changes. It now stays pending, and the message says to eject the track and apply again.

### Added
- Design docs: architecture, decisions, layout, Rekordbox facts, modules, roadmap.
- `master.db` spikes: read, write a playlist, remove and add a track (`spike/`).
- App skeleton (roadmap step 1): Python + PySide6 project managed with `uv`; main window with layout C (home with library card and module cards, module sidebar, pending-changes bar); module registry with capability checks; Loose files and Duplicates as placeholder modules; settings dialog with language choice (English, Português do Brasil), following the OS language on first launch; tests with `pytest-qt`.
- Library connection (roadmap step 2): detect the installed Rekordbox; load `master.db` in the background from a temporary snapshot, never the live file; domain model for tracks, playlists, folders, smart playlists, My Tags, cues and history; library card with load, reload, cancel, open another `master.db`, error messages and a "Rekordbox is running" indicator; the last library reloads on startup.
- Safe write path (roadmap step 3): changes as data (`ChangeSet`), pending-changes bar, review window, checks before writing (library loaded, Rekordbox closed, file unchanged since loaded), verified backup of `master.db` and `masterPlaylists6.xml`, one transaction with rollback, operation log, History window with backup restore (which backs up the current state first). A `--dev` Developer menu queues a test playlist.
- Shared audio player (roadmap step 4): one player for the whole app (Qt Multimedia), a player bar with seek and volume, and a reusable track table (sort, filter, play with double-click, Enter or Space, skip with the arrow keys). The play/pause media key works anywhere. `--dev` adds a track browser to try it.
- Loose files module: scan folders for music files that are not in the Collection, listen to them, relink a file to a Collection track whose file is missing, add files to the Collection (directly, or by exporting a Rekordbox XML file) with an optional new or existing playlist, or move files to the system trash. A second tab lists Collection tracks in no playlist, with the smart playlists they match, to put them in a new or existing playlist.
- Duplicates module: search the whole Collection or chosen playlists for the same file, the same title and artist (normalized, similar length) and tracks repeated in a playlist; listen to each copy and compare their details; remove a copy from the Collection, optionally moving its file to the trash, or keep only the first entry of a repeated track; hide groups that aren't duplicates.
- Duplicates: "Same audio" criterion with Chromaprint audio fingerprints (cached, compared locally), finding copies with other names, tags or formats; optionally lists other versions (radio edit, extended mix). `scripts/fetch_fpcalc.py` downloads the official `fpcalc` and checks its hash.
- License: GPL-3.0-or-later, with third-party notices.
- Spotify playlists module: connect with your own Spotify developer app, then replicate your Spotify playlists as Rekordbox playlists in a "Spotify" folder. Songs are matched with Collection tracks, then with files in search folders (added to the Collection); unsure matches are listed to listen and choose; existing playlists are mirrored (added, removed, reordered). Missing songs can be exported as CSV.
- Core: create playlist folders and mirror a playlist's tracks and order in one write.
- Spotify playlists: create (or refresh) a private Spotify playlist with the songs that have no file in Rekordbox, from all compared playlists. Connecting now also asks for permission to create private playlists; an older sign-in is asked to connect again.
- Spotify playlists: filter the playlist list by name, and show only the songs not found, the ones waiting for a file choice, or both.
- Write path: removing a track from the Collection cleans every table that references it, deletes orphaned artists, albums, genres and labels, and deletes its analysis and artwork folders, which are kept in the backup and restored with it.
- Write path: new changes (add a track, relink a track, move a file to the trash); analysis files changed by a relink are kept in the backup and restored with it; the review window warns about files going to the trash.
- English plural forms ("1 track", "2 tracks") through a plural-only English translation file.
- Tests use a fake encrypted library built from the real Rekordbox 7.3 schema (`tests/fixtures/master_schema.sql`, structure only).
