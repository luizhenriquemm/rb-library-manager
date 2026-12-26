# Status

_Last updated: 2026-12-26_

## Where we stopped

**v0 development has started** (D20, D21). **The v0 base app is complete**: roadmap steps 1 (skeleton), 2 (library connection), 3 (safe write path) and 4 (shared player) are done. **The Loose files module is done** (D25). **The Duplicates module is built** and awaits the user's review: Claude's choices are listed in [modules.md](modules.md#as-built-session-4-claudes-proposals-awaiting-the-users-review). **The Spotify playlists module is built** (D28) and awaits the user's review and a first test with their own Spotify account: see [modules.md](modules.md#3-spotify-playlists). See [roadmap.md](roadmap.md). Before that, we designed the **core**. The user approved the architecture and the stack and answered the open questions from session 1 (see [decisions.md](decisions.md), D6–D10).

The layout is chosen: option C, hybrid (D11).

The i18n approach is approved (D12).

The **`master.db` spike is done** (session 4, D13). Read and write on a copy of the real library passed, and Rekordbox 7.3.0 opened the changed copy normally. See [rekordbox.md](rekordbox.md#spike-results-on-the-real-library-session-4-2026-12-17). No open items remain in [decisions.md](decisions.md).

The **modules discussion has started**. The user proposed the first two (duplicates, loose files). The user decided how both should work (D15, D16), and that every module must offer quick playback (D14). Details and remaining proposals are in [modules.md](modules.md).

The **track spike** for both modules is done: removing a track from the Collection and adding one with `add_content` both work, and Rekordbox accepted them. Findings that shape the core are in [rekordbox.md](rekordbox.md#track-spike-removing-and-adding-tracks-session-4-2026-12-17).

## Next steps

1. The user tries the Duplicates module and reviews Claude's choices in [modules.md](modules.md#as-built-session-4-claudes-proposals-awaiting-the-users-review).
2. The user creates their Spotify developer app, connects, and tries the Spotify playlists module on real playlists; then reviews Claude's choices in [modules.md](modules.md#as-built-session-4-claudes-proposals-awaiting-the-users-review-1). The matching thresholds were only tested with made-up songs, since Claude has no access to the user's Spotify account.
3. Test the real remove-from-Collection in Rekordbox and look at the affected playlists on screen (not done in the spike). It passed on a copy of the library. Likewise, look at a replicated "Spotify" folder in Rekordbox.
4. More modules, if the user has other ideas. Downloading the missing Spotify songs is a possible later step (D28).

## Session log

### 2026-12-16 — session 1
- The user presented the idea: a toolbox of modules, with a core that abstracts `master.db` and XML.
- Claude proposed the source-capability architecture, the domain model, the ChangeSet, the Python + PySide6 stack and three layouts (recommending the hybrid).
- Claude asked five questions.

### 2026-12-16 — session 2
- Created the project docs in the repository so work can continue from any device.

### 2026-12-16 — session 3
- The user approved the initial proposal (architecture and stack).
- Platforms: every OS Rekordbox runs on, so Windows and macOS. Linux dropped, since Rekordbox doesn't run there.
- Writing to `master.db` is a requirement.
- The user runs Rekordbox 7 with about 3,500 tracks.
- English is the default for the UI and public docs, with a Brazilian Portuguese option.
- The docs were rewritten in English.
- Claude built clickable mockups of layouts A, B and C (link in [layout.md](layout.md)). The user chose option C, hybrid.
- The user approved the i18n approach (D12).
- The user backed up their Rekordbox library. Claude studied pyrekordbox 0.5.0 (findings in [rekordbox.md](rekordbox.md#pyrekordbox-findings-session-3-version-050)) and wrote the `master.db` spike script.

### 2026-12-17 — session 4
- Continued on the user's Rekordbox machine (Windows 11, Python 3.14, pyrekordbox 0.5.0 already installed).
- Ran `spike/db_spike.py` and `--write` on copies of the real library: all checks passed, originals unchanged. Installed Rekordbox is 7.3.0. Results in [rekordbox.md](rekordbox.md#spike-results-on-the-real-library-session-4-2026-12-17).
- Manual check: Claude swapped the changed copy into the Rekordbox folder (originals renamed to `.orig`, plus an extra backup with SHA-256 hashes). The user opened Rekordbox: the test playlist showed its 3 tracks. Claude then restored the originals (hashes match) and moved Rekordbox's automatic backup of the test database out of the Rekordbox folder, into `spike/spike-work/`.
- The spike is closed (D13).
- Modules discussion started: the user proposed Duplicates and Loose files. Claude wrote proposals in [modules.md](modules.md) (criteria, names, actions, open questions).
- The user decided: Duplicates lists and lets the user decide case by case, with playback, deleting the track and optionally its file (D15). Loose files relinks moved files first, else adds via direct insertion or XML, or deletes (D16). Quick listening in every module (D14).
- The user approved the shared player, deleting to trash, and the delete warnings in the preview (D17). Loose files also lists tracks in no playlist, to put them in a new or existing playlist (D18).
- The user approved the playlist step after adding a file, ignoring smart playlists, and the two-tab layout for Loose files (D19). Commit postponed at the user's request.
- Ran the track spike (`spike/db_spike_tracks.py`) and a manual check in Rekordbox, comparing our removal with Rekordbox's own. Our removal matches Rekordbox's rows, but the core must also delete orphaned artists, albums and genres plus the track's analysis and artwork files. `add_content` works, but the app must fill tags itself. Library and `share` folder restored and verified.
- The user approved the v0 plan (D20) and committing straight to `develop` with a changelog (D21). Claude built roadmap step 1: the app skeleton with layout C, module registry, en/pt_BR translation and settings; 18 tests pass.
- Step 2 built: Rekordbox detection, background loading of `master.db` from a temporary snapshot, domain model, library card with all states, running indicator. Loads the user's real library (3,478 tracks) in about 0.3 s. 32 tests pass, using a fake encrypted library built from the real schema.
- Step 3 built: ChangeSet, pending bar, review window, pre-write checks (Rekordbox closed, file unchanged since load), verified backups, single transaction with rollback, operation log, History window with restore. 40 tests pass. Checked end to end on a copy of the real library: apply created the playlist and updated `masterPlaylists6.xml`; restore brought both files back byte for byte.
- Step 4 built: shared player (Qt Multimedia), player bar, reusable track table, media key, `--dev` track browser. All six Rekordbox audio formats checked. 47 tests pass. This completes the v0 base app.
- The user approved the step 4 proposals and chose Loose files as the first module (D24).
- Loose files built: two tabs (D19), scan in the background, relink, add directly or by XML with the playlist step, move to the trash, tracks in no playlist. New core changes (add track, relink, trash), backup of analysis files, trash warning in the review window. 64 tests pass.
- Checked end to end on a copy of the real library: the scan read 3,483 files (13 not in the Collection, no missing tracks); relink updated the track and its 3 analysis files; add created the track and its playlist and updated `masterPlaylists6.xml`. The originals stayed unchanged and the copy was deleted. This check found the mixed-ID bug, now fixed and tested.
- The user approved the Loose files choices (D25) and asked for the next module.
- Duplicates built: same file, same title and artist, repeated in a playlist; tree of groups with playback and details; remove from the Collection with optional trash, keep only the first entry, hide. The core can now remove a track from the Collection (all references, positions, orphans, analysis and artwork folders) and remove repeated playlist entries. The unused placeholder module page was removed. 74 tests pass.
- Checked on a copy of the real library: 68 groups found in 1.5 s; removing a track in 2 playlists left no reference, no gaps and no orphans, and deleted its analysis and artwork folders. Originals unchanged; the copy was deleted.
- The user asked whether `fpcalc` is paid (it is free, LGPL 2.1), decided the project will be open source under the GPL-3.0 (D26), and approved the fingerprint criterion (D27).
- Added `LICENSE`, `THIRD_PARTY_NOTICES.md` and `scripts/fetch_fpcalc.py` (official release, SHA-256 checked, not kept in git). Built "Same audio" and "Include other versions" in Duplicates, with a fingerprint cache. Calibrated on the user's library (read only); two problems found and fixed on the way: an index sampling that skipped some audio, and matches between different songs on a short intro or outro. 78 tests pass.
- The user asked whether a module could list a Spotify playlist's songs. Claude checked Spotify's 2026 API rules (Personal tier, PKCE, `/items` endpoint) and proposed a module. The user decided on a playlist replicator (D28): their own developer app, mirror on sync, Collection then search folders, sure matches automatic and doubts for the user, a "Spotify" folder.
- Spotify playlists built: sign-in with the user's app (refresh token in the system credential store via `keyring`), playlist list, comparison with doubts to listen to and answer, answers remembered, links to Rekordbox playlists, export of missing songs as CSV. New core changes: create a playlist folder, mirror a playlist. Checked on a copy of the real library: folder, playlist and mirror written, `masterPlaylists6.xml` updated, originals unchanged, copy deleted. None of the user's tracks or files has an ISRC, so matching uses title, artist and length. 99 tests pass.

### 2026-12-26 — session 5
- The user started using the Spotify playlists module and asked what happens to songs without a file (they stay out of the Rekordbox playlist, marked "No file found", and can be exported as CSV). They asked for an option to create a Spotify playlist with only the missing songs, across all compared playlists (D29).
- Built it: private playlist, songs once each, doubts optional, local files skipped, the playlist remembered and its songs replaced next time. Connecting now asks for `playlist-modify-private`; an old sign-in is asked to connect again. A screenshot check caught two dialog bugs (a crash on opening, and "replace" never taking effect), both fixed and tested. 104 tests pass.
- The user asked what happens on a later sync (the linked playlist is mirrored: new songs with a file are added). They then asked for two filters: playlists by name, and songs by result (not found, to choose). Built, with "All"/"None" acting on the visible playlists only and a count of ticked playlists. 106 tests pass.
- The user found a bug in Loose files: a file loaded in a Rekordbox deck can't go to the trash (Windows locks it), and they suggested ejecting it first. Rekordbox has no API for another program to control its decks, so the app can't eject. Fix (proposal, waiting for the user's review): a file that fails stays in the pending changes, and the message says to eject the track in Rekordbox and apply again. 106 tests pass.
- The user clarified they meant the app's own player. Fixed: before files go to the trash, the player unloads any of them it holds, and the trash retries a few times (0.3 s apart) while Windows releases the file. A test plays a real file and trashes it; without the fix it fails with WinError 32. 107 tests pass.
