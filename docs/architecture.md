# Core architecture

> **Status:** approved in session 3 (see [decisions.md](decisions.md), D6, D7 and D12).

## Overview: sources with "capabilities"

```
┌──────────────────────────── Modules ─────────────────────────────┐
│  Duplicates │ Playlists │ Tags │ Paths │ ...                     │
└──────────────┬───────────────────────────────────────────────────┘
               │ use only the domain model + ChangeSet
┌──────────────▼───────────────────────────────────────────────────┐
│ Core                                                             │
│  • Domain model: Track, Playlist, Folder, Cue, MyTag, ...        │
│  • ChangeSet: proposed changes → preview → apply                 │
│  • Safety: automatic backup, Rekordbox-running check, log        │
│  • Background tasks (progress / cancel)                          │
│  • i18n: English (default), Brazilian Portuguese                 │
└──────────────┬───────────────────────────────────────────────────┘
               │ LibrarySource interface
   ┌───────────┼──────────────┬──────────────────┐
   ▼           ▼              ▼                  ▼
 MasterDb    XmlSource     DeviceExport       (future)
 (read/write)(read/generate)(export.pdb, read)
```

The modules in the diagram are only examples. Modules have not been discussed yet.

## Principles

1. **Own domain model.** Modules never talk to SQL or XML directly. They get `Track`, `Playlist` and other domain objects. A duplicates module works the same way on the database or on an XML file.

2. **Each source declares what it supports.** Example capabilities: `read`, `write`, `my_tags`, `history`, `cues`, `beatgrid`. Each module declares what it needs. On the home screen, a module that the loaded source can't support is disabled and shows why (for example, "requires database write access").

3. **No module writes directly.** A module produces a **ChangeSet** (a list of changes). The core shows a preview ("remove 34 tracks from playlist X…") and only then applies it:
   - `master.db` source: requires Rekordbox to be closed, backs up the database, then writes;
   - XML source: generates a new XML file to import.

   This gives one place to handle risk, and "undo" through backups.

4. **Local app cache.** The app's own unencrypted SQLite database stores what belongs to the modules: audio fingerprints, saved rules, operation history. None of it goes into the Rekordbox library.

5. **Path mapping.** The core keeps a root-path mapping (for example, `C:\Music` ↔ `/Volumes/Music`) that all modules use.

## Reading `master.db` (built in roadmap step 2)

Approved by the user (D22):

- **Read from a snapshot.** Loading copies `master.db` (with `masterPlaylists6.xml` and any SQLite sidecar files) to a temporary folder, reads the copy, and deletes it. The live file is never opened for reading, so reading can't change it or block Rekordbox, and it works while Rekordbox is running (the data is then as fresh as Rekordbox's last save). The copy takes a fraction of a second: the user's 3,478-track library loads in about 0.3 s.
- **Startup.** On first launch the app detects Rekordbox and shows "Load library"; nothing loads until the user clicks. After a successful load, the app remembers that library and reloads it on every startup.
- **Rekordbox running indicator.** The library card shows whether Rekordbox is running, checked every 5 seconds. Step 3 uses the same check to block writes.
- Queries skip rows marked `rb_local_deleted`. The domain model holds tracks, playlists (with kind: playlist, folder, smart), My Tags (with groups), cues and the number of history sessions.

## The write path (built in roadmap step 3)

What was built, following the `master.db` writes section above:

- **Changes are data.** `core/changes.py` defines each kind of change: create a playlist, add tracks to a playlist, add a track, relink a track, remove a track from the Collection, remove repeated entries from a playlist, create a playlist folder, mirror a playlist, move a file to the trash. A module groups changes into a `ChangeSet`, which waits in `PendingChanges` until the user applies it. A track or folder created in the same apply is referred to as `new:<ref>` by later changes, for example to put a new track in a new playlist inside a new folder.
- **File changes** (moving a file to the trash) don't touch the library: they run after the library write succeeded, need no backup, and are allowed while Rekordbox runs. A file that can't be trashed becomes a warning, not a failure.
- **Other files a write changes** (a track's analysis files, when relinking) are copied into the backup before they change and written only after the database commit. Restoring the backup copies them back.
- **Removing a track** follows the session 4 track spike: delete its rows in the 17 table/column pairs that reference it (plain SQL for the two tables pyrekordbox has no model for), close up positions in ordered lists, delete artists, albums, genres and labels no track uses anymore, and delete the track's analysis and artwork folders after the commit (their files go in the backup first). Checked on a copy of the real library: no reference left, no gaps, no orphans.
- **Mirroring a playlist** (D28) makes a playlist hold a given list of tracks: entries that stay keep their row and date added, the others are deleted (positions closed up), missing ones are added at the end, then positions are set in one pass. It refuses if the playlist changed since the module read it. pyrekordbox's `remove_from_playlist` isn't used because it commits on its own, which would break the single transaction. Checked on a copy of the real library, including `masterPlaylists6.xml`.
- **IDs as text:** pyrekordbox generates integer IDs for new tracks, artists, albums and genres but reads every ID as text; a write that changed an existing track and added a new one failed at commit (SQLAlchemy can't sort mixed keys). The writer makes it generate text IDs; SQLite stores the same value either way. Found on a copy of the real library, covered by a test.
- **Checks before writing**, in order: a library is loaded; its source can write; Rekordbox is closed (checked again right before writing); the file's SHA-256 still matches the snapshot that was loaded. If Rekordbox saved the library meanwhile, the app refuses and asks for a reload, keeping the pending changes.
- **Backup**: `master.db` and `masterPlaylists6.xml` are copied into the app's data folder (`%LOCALAPPDATA%\rb-library-manager\rb-library-manager\backups` on Windows, `~/Library/Application Support/rb-library-manager/rb-library-manager/backups` on macOS), each copy checked by hash, with a `manifest.json`.
- **One transaction**: every change is applied, then pyrekordbox commits once (bumping the USN and saving `masterPlaylists6.xml`). Any error rolls everything back; the app then checks the file still matches the backup.
- **Log**: every apply, restore and refused attempt goes to `operations.jsonl` in the same folder.
- **Restore**: from the History window. It refuses while Rekordbox runs, backs up the current state first (so a restore can be undone), copies the files back and checks their hashes, then reloads.

Approved by the user (D23):

- Keep the **last 10 backups** (about 45 MB each for the user's library); older ones are deleted. A setting can come later.
- The pending-changes bar has **Discard**, **Review and apply…** and **History** instead of the mockup's Review / Apply / Log. "Apply" lives only inside the review window, so nothing can be written without seeing the preview first.
- The app **won't close while a write is running**, and on quit it cancels loading and waits for background work.
- A **Developer menu**, shown only with `--dev`, queues a test playlist with the first 3 tracks. It exists to try the write path before any module can write.

## Audio preview (approved, D14 and D17; built in roadmap step 4)

As built:

- `core/player.py` wraps Qt Multimedia (`QMediaPlayer`, FFmpeg backend). Checked on Windows with generated files: MP3, WAV, AIFF, FLAC, AAC (M4A) and ALAC (M4A) all play. A missing file shows "File not found" instead of failing silently.
- `ui/track_table.py` is the reusable track list for modules: sortable (numbers sort as numbers), filterable by title, artist or path, and the row that is playing shows a play/pause icon.
- The volume is saved in the settings.

Approved by the user (D24):

- The **player bar appears the first time something plays**, above the pending-changes bar, and hides again with its close button. It shows title, artist, position (click anywhere on the bar to jump), duration and volume.
- **Keys in a track list**: double-click or Enter plays the row from the start; Space plays or pauses it; Left and Right skip 5 seconds back or forward. The keyboard's play/pause media key works anywhere in the app.
- The **Developer menu** (`--dev`) gets "Browse and play tracks…", a list of the whole library to try the player before the modules exist.

Original notes:


Every module that shows tracks or files must let the user listen to them quickly. So playback belongs in the **core**, as a shared component, not in each module:

- One shared player in the main window (for example in the bottom bar), with play/pause, a seek bar and the current track's name.
- Any list of tracks or files can start playback with one action: a play button on the row, the space bar, or a double click.
- Implementation: Qt Multimedia (`QMediaPlayer`), which uses FFmpeg on both Windows and macOS since Qt 6.5. Supported formats need checking against what Rekordbox plays (MP3, WAV, AIFF, FLAC, M4A/AAC).
- Later, to compare duplicates, the player could show the Rekordbox waveform from the analysis files (pyrekordbox's `anlz`).

## `master.db` writes

Writing is a requirement (D8), so the write path gets extra protection:

- Check that Rekordbox is not running before any write, on both Windows and macOS.
- Back up `master.db` before every apply, keep the last N backups, and offer to restore one.
- Write each ChangeSet in a single transaction, so it either applies fully or not at all.
- Record each applied ChangeSet in the operation log.
- Check the Rekordbox and database version on load, and warn when it is a version we haven't tested.

## Stack

**Python + PySide6 (Qt).** Approved (D7).

- It runs natively on Windows and macOS.
- pyrekordbox is by far the most mature way to work with `master.db`. Rewriting it in another language would be the largest cost of the project.

Alternatives considered (all of them lose pyrekordbox): Tauri or Electron with a web UI; C# with Avalonia.

**Audio fingerprints (D27):** Chromaprint's `fpcalc` 1.6.2, run as a separate program from `core/fingerprint.py`. It is not kept in git: `scripts/fetch_fpcalc.py` downloads the official release for the current system, checks its SHA-256 and copies it into the package (`src/rb_library_manager/bin/`), from where the wheel and future installers ship it. An `fpcalc` on the system `PATH` also works. Fingerprints are cached in `fingerprints.sqlite` in the app's data folder.

**Spotify (D28):** `modules/spotify_sync/spotify_api.py` talks to the Spotify Web API with the standard library only (`urllib`, `http.server` for the sign-in redirect). The refresh token is kept in the system's credential store through `keyring` (MIT). The only write to Spotify is the private playlist of songs missing from Rekordbox (D29).

**License (D26):** GPL-3.0-or-later; third-party licenses in `THIRD_PARTY_NOTICES.md`.

## Connection flow

On first launch, the app looks for an installed Rekordbox and offers three options:

1. Use the detected library;
2. Open an XML file;
3. Open a copy of `master.db` or a USB export.

## Internationalization (i18n)

> **Approved** in session 3 (D10, D12).

- Use Qt's translation system: every UI string goes through `tr()`; translations live in `.ts` files, compiled to `.qm`.
- Languages: `en` (default and source language) and `pt_BR`.
- A language picker in the settings. The first launch follows the OS language if it is supported, otherwise English.
- Module names, capability messages and ChangeSet descriptions must be translatable as well, so modules never build user-facing text by joining strings together.
- Rekordbox data (track titles, playlist names) is never translated.
