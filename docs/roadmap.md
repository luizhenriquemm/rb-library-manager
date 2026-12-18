# Roadmap

> **Status:** approved in session 4 (D20). Steps are checked off as they land on `develop`.

## v0: the base app

Each step ends with something that runs.

| Step | Delivers | What the user can see | Status |
|---|---|---|---|
| 1. Skeleton | Project layout, app window with layout C (home with module cards and library card, icon sidebar, pending-changes bar), module system, en/pt_BR translation, settings | The app opens; navigate home ↔ the two (empty) modules; switch language | Done (session 4) |
| 2. Library connection | Detect Rekordbox, open `master.db` read-only, domain model (track, playlist, folder, cue, My Tag), background loading | The library card shows the tracks and playlists | Done (session 4) |
| 3. Safe write path | ChangeSet, preview, Rekordbox-closed check, automatic backup, single transaction, operation log, restore a backup | A test action previews, backs up and writes; the backup can be restored | Done (session 4) |
| 4. Shared player | Audio player in the core (D14, D17) | Play any track from a list | Done (session 4) |

Then the modules ([modules.md](modules.md)):

| Module | Status |
|---|---|
| Loose files (D16–D19) | Done (session 4, D25) |
| Duplicates (D15) | Built (session 4), awaiting the user's review |
| Spotify playlists (D28) | Built (session 4), awaiting the user's review and a test with their Spotify account |

## Tooling

- `uv` for the environment and dependencies; `pyproject.toml` with a `src/` layout.
- `ruff` for lint and formatting.
- `pytest` with `pytest-qt`. Tests never touch the user's library: they use a fake encrypted database built from pyrekordbox's models, as the session 3 spike did.
- Later: CI on GitHub for Windows and macOS, and packaging as an executable.
