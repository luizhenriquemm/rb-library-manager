# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Design docs: architecture, decisions, layout, Rekordbox facts, modules, roadmap.
- `master.db` spikes: read, write a playlist, remove and add a track (`spike/`).
- App skeleton (roadmap step 1): Python + PySide6 project managed with `uv`; main window with layout C (home with library card and module cards, module sidebar, pending-changes bar); module registry with capability checks; Loose files and Duplicates as placeholder modules; settings dialog with language choice (English, Português do Brasil), following the OS language on first launch; tests with `pytest-qt`.
- Library connection (roadmap step 2): detect the installed Rekordbox; load `master.db` in the background from a temporary snapshot, never the live file; domain model for tracks, playlists, folders, smart playlists, My Tags, cues and history; library card with load, reload, cancel, open another `master.db`, error messages and a "Rekordbox is running" indicator; the last library reloads on startup.
- Safe write path (roadmap step 3): changes as data (`ChangeSet`), pending-changes bar, review window, checks before writing (library loaded, Rekordbox closed, file unchanged since loaded), verified backup of `master.db` and `masterPlaylists6.xml`, one transaction with rollback, operation log, History window with backup restore (which backs up the current state first). A `--dev` Developer menu queues a test playlist.
- Shared audio player (roadmap step 4): one player for the whole app (Qt Multimedia), a player bar with seek and volume, and a reusable track table (sort, filter, play with double-click, Enter or Space, skip with the arrow keys). The play/pause media key works anywhere. `--dev` adds a track browser to try it.
- English plural forms ("1 track", "2 tracks") through a plural-only English translation file.
- Tests use a fake encrypted library built from the real Rekordbox 7.3 schema (`tests/fixtures/master_schema.sql`, structure only).
