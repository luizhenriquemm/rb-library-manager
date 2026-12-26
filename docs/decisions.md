# Decisions

## Decided

- **D1. Platforms.** A desktop GUI app for every OS Rekordbox runs on: **Windows and macOS**. Linux was in the original idea, but Rekordbox doesn't run there, so it is not a target. _(sessions 1 and 3)_
- **D2. Purpose.** Organize the Rekordbox library. _(session 1)_
- **D3. Toolbox.** The home screen shows the modules, and each module has its own goal. _(session 1)_
- **D4. Abstracted connection.** The core manages the connection to the library. It can work with the Rekordbox database file directly or with exported XML, because each module needs different things. _(session 1)_
- **D5. Core first.** We design the core before discussing modules. _(session 1)_
- **D6. Core architecture.** The user approved the initial proposal in [architecture.md](architecture.md): sources with capabilities, an internal domain model, ChangeSet with preview before any write, an app-owned local cache, path mapping. _(session 3)_
- **D7. Stack: Python + PySide6 (Qt).** This was part of the initial proposal the user approved. The user stated no other language preference. _(session 3)_
- **D8. Writing to `master.db` is a requirement**, not a later add-on. _(session 3)_
- **D9. Target Rekordbox version: 7.** The user's library has about 3,500 tracks, the reference size for testing and performance. _(session 3)_
- **D10. Language.** English is the default for the UI and the public docs. The UI has a language option that includes Brazilian Portuguese. _(session 3)_

- **D11. Layout: option C (hybrid).** Home is a grid of module cards with a library card at the top. Inside a module, a thin icon sidebar switches modules, and a pending-changes bar sits at the bottom. See [layout.md](layout.md). _(session 3)_

- **D12. i18n approach.** Qt's translation system (`tr()`, `.ts`/`.qm`), languages `en` (default) and `pt_BR`, a picker in the settings, first launch follows the OS language when supported, Rekordbox data is never translated. See [architecture.md](architecture.md#internationalization-i18n). _(session 3)_

- **D13. `master.db` writing through pyrekordbox is viable.** The spike passed on the user's real library (Rekordbox 7.3.0, pyrekordbox 0.5.0): read, write on a copy, and Rekordbox accepted the changed copy. The open spike item is closed. See [rekordbox.md](rekordbox.md#spike-results-on-the-real-library-session-4-2026-12-17). _(session 4)_

- **D14. Listening is always at hand.** Whenever a module deals with files, or with Collection tracks that have files, the user must have a quick, practical and convenient way to listen to the music, in every module. _(session 4)_

- **D15. Duplicates module: list, listen, decide case by case.** The module lists duplicates and the user decides each case. The user can play each track and interact with playback (seek through it) to compare. The action is to delete the duplicate, with a checkbox to also delete its file. See [modules.md](modules.md#1-duplicates). _(session 4)_

- **D16. Loose files module: relink first, then add or delete.** When a loose file is found, the module searches the Collection for tracks whose files are missing, to detect a moved or renamed file and relink it. Otherwise the user can add the file to the Collection, by direct insertion into `master.db` (the user then has Rekordbox analyze it on next launch, for the waveform and auto cue points) or through an XML import, or delete the file. See [modules.md](modules.md#2-loose-files). _(session 4)_

- **D17. Shared audio player, trash, and delete warnings.** The user approved three proposals: (1) playback is a shared player in the core, used by every module ([architecture.md](architecture.md#audio-preview-approved-d14-d17)); (2) deleting a file sends it to the system trash, never a permanent delete; (3) when a track is removed from the Collection, the ChangeSet preview warns that it also leaves every playlist and loses its cues, My Tags and history, and lists the playlists affected. _(session 4)_

- **D18. Loose files also covers tracks in no playlist.** Besides files outside the Collection, the module lists Collection tracks that are in no playlist. The user can select them and create a new playlist with them or add them to an existing one. See [modules.md](modules.md#2-loose-files). _(session 4)_

- **D19. Loose files details.** (1) Right after a file is added to the Collection, the module offers to put it in a new or existing playlist. (2) Smart playlists don't count as "being in a playlist"; only regular playlists do. The list shows, as a column, which smart playlists a track matches. (3) The module has two tabs: "Not in the Collection" and "In no playlist". _(session 4)_

- **D20. Development plan for the base app (v0).** Four steps, each ending in something that runs: (1) skeleton, (2) library connection, (3) safe write path, (4) shared player; then the modules. Tools: `uv`, `ruff`, `pytest` with `pytest-qt`; tests never touch the user's library. See [roadmap.md](roadmap.md). _(session 4)_

- **D21. Git workflow for v0.** Commit straight to `develop`, no feature branches for now, since everything is v0. Commit messages are short and objective, and `CHANGELOG.md` records what changed. _(session 4)_

- **D22. Reading and startup behavior.** The user approved Claude's step 2 proposals: the app reads `master.db` from a temporary snapshot, never the live file; on first launch it waits for the user to click "Load library"; afterwards it reloads the last library on startup. See [architecture.md](architecture.md#reading-masterdb-built-in-roadmap-step-2). _(session 4)_

- **D23. Write path details.** The user approved Claude's step 3 proposals: keep the last 10 backups; the pending bar has Discard, Review and apply…, and History, with Apply only inside the review window; the app won't close while writing; a `--dev` Developer menu queues a test playlist. See [architecture.md](architecture.md#the-write-path-built-in-roadmap-step-3). _(session 4)_

- **D24. Player details, and the first module.** The user approved Claude's step 4 proposals: the player bar appears on first play and can be closed; in track lists double-click or Enter plays from the start, Space plays or pauses, Left and Right skip 5 seconds, and the media key works anywhere; `--dev` has a track browser. The first module is **Loose files**. _(session 4)_

- **D25. Loose files as built.** The user approved Claude's choices for the Loose files module: scan on demand and again after a write, default folder from the Collection, matching by name and size, immediate XML export with only "new playlist", trash-only changes without backup or Rekordbox check, analysis files kept in the backup when relinking. See [modules.md](modules.md#as-built-session-4-approved-d25). The next module is Duplicates. _(session 4)_

- **D26. Open source, GPL-3.0.** The project will be open source under the GNU GPL version 3 (declared as GPL-3.0-or-later, Claude's proposal). Every dependency is compatible; `mutagen` (GPL-2.0-or-later) would require a GPL-compatible license anyway. Third-party licenses are listed in `THIRD_PARTY_NOTICES.md`. _(session 4)_

- **D27. Audio fingerprints in Duplicates.** The user approved adding the fingerprint criterion with Chromaprint's `fpcalc` shipped with the app. `fpcalc` is free (LGPL 2.1, with MIT parts); it runs as a separate program, and its license notice and source link go with the app. _(session 4)_

- **D28. Spotify playlists module.** The user proposed a module that replicates their Spotify playlists in Rekordbox, without downloading music (downloading may come later). They decided: each user connects with **their own Spotify developer app** (the project ships no credentials); a replicated playlist **mirrors** the Spotify one on every sync (adds, removes and reorders, shown in the review window); songs are looked up **in the Collection first, then in search folders**, and files found in a folder are added to the Collection; **sure matches go in by themselves, unsure ones wait for the user**, who listens and picks a file or "none of these", and songs without a file go to a missing list; replicated playlists live in a **"Spotify" folder** in Rekordbox. Liked Songs and followed playlists were not chosen. _(session 4)_

- **D29. Spotify playlist of missing songs.** The user asked for an option, after comparing one or more playlists, to create a playlist in their Spotify account with only the songs that have no file in Rekordbox, so they can get those songs on their own. The module creates it as a private playlist; this is the only thing the module writes to Spotify. _(2026-12-26)_

## Open

_None right now._
