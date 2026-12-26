# Modules

> **Status:** under discussion since session 4. Everything below is a **proposal** unless it cites a decision in [decisions.md](decisions.md).

The user's first two module ideas (session 4): finding duplicate tracks, and finding music files that are not in the Rekordbox collection.

Terminology: Rekordbox calls its main library the **Collection** ("Coleção" in the Portuguese UI). In `master.db`, each track in the Collection is a row in `djmdContent`.

---

## 1. Duplicates

**User's idea:** search one or more playlists for repeated tracks. The same song often has slightly different names, so name matching is not enough. The user suggested audio fingerprinting, as in MusicBrainz Picard, and a configurable criterion.

**Proposed name:** "Duplicates" (pt_BR: "Duplicadas").

### Decided (D15)

- The module **only lists** duplicate groups. The user decides **case by case**; nothing is resolved automatically.
- The user can **play each track and interact with playback** (seek) to compare them (see also D14).
- The action is **delete the duplicate**, with a checkbox to **also delete its file**.

**Wish, not a decision:** later, show on the track's timeline where two versions differ. The user flagged this as a wish to discuss later.

### Scope (proposal)

The user picks where to search: the whole Collection, or one or more playlists. A second option controls the kind of duplicate:

- the same track appearing twice in one playlist;
- two different Collection entries that are the same song, whether or not they share a playlist.

### Criteria (proposal)

The criteria are configurable, and each can run on its own. Each one assigns a confidence level to a match:

| Criterion | How | Catches | Cost |
|---|---|---|---|
| Same file | Same path, or same size and content hash | The same file imported twice | Fast |
| Metadata | Normalize title and artist (case, accents, punctuation, `feat.`, `(Original Mix)`), fuzzy comparison, duration within ±2 s | Slightly different names | Fast |
| Audio fingerprint | Chromaprint (`fpcalc`), the engine Picard uses through AcoustID. Fingerprints are compared locally, so no web service is needed | Different names and tags, different files of the same audio (MP3 vs. WAV) | Slow on first run, then cached |

Notes on fingerprints:

- The fingerprints go in the app's local cache (architecture principle 4), keyed by path, size and modification date. Only new or changed files are fingerprinted again.
- The first run over about 3,500 tracks is estimated at tens of minutes, as a background task with progress and cancel. This estimate needs measuring.
- `fpcalc` must be bundled for Windows and macOS. Its license (LGPL, with FFmpeg inside) needs checking before distribution.
- Different edits of the same song (radio edit vs. extended mix) can share a large part of their audio. The module must show these matches as "similar", not "identical", because a DJ often wants to keep both.
- Chromaprint fingerprints are time-aligned, so they could also support the "where do they differ" wish later.

### As built (session 4; Claude's proposals awaiting the user's review)

- **Criteria:** "Same file" (the same path, or files of the same size with identical content, by SHA-256) and "Same title and artist". The second ignores case, accents, punctuation, featured artists, artist order and neutral tags like "(Original Mix)", but keeps "(Extended Mix)" and the like apart; lengths must be within 2 seconds. After normalizing, titles must match exactly (no fuzzy comparison yet).
- **"Same audio (fingerprint)"** (D27): Chromaprint's `fpcalc` fingerprints each whole file; fingerprints are cached by path, size and modification time in the app's data folder, so only new or changed files are read again. Off by default, because the first run takes minutes (5.5 min for the user's 3,470 tracks; later runs about 4 s). Pairs are found through an index of sampled fingerprint items and then compared in full on their best alignment.
- **"Include other versions"** (only with the fingerprint): also lists matching audio with a different length, such as a radio edit and an extended mix, labeled "other versions of the same audio". Off by default, since DJs often keep both.
- **Thresholds, calibrated on the user's library:** "same audio" needs at least 85% equal bits and lengths within 2 s; "other versions" from 75%. Below 75%, different songs sharing a beat or a sample start to appear. The compared stretch must also last 30 s and cover 40% of the shorter track, which removed matches between different songs lined up only on an intro or outro. Result: every pair the other criteria found (82) also matched by audio, and no matched pair had unrelated titles. Groups: 68 without the fingerprint, 105 with it (37 found only by audio), 161 with other versions.
- **Repeated in a playlist** is a third option: a track that appears more than once in one playlist. Its action is "Keep only the first entry", which removes the later entries.
- **Where to search:** the whole Collection, or playlists the user ticks. The search runs on demand, in the background; after a write it runs again by itself.
- **The list** is a tree: one row per group (how many tracks and why), then its tracks with length, BPM, key, bitrate, type, size, date added, playlists, cue count, what is pending and the file path. Every track plays like in the other lists.
- **"Remove from the Collection…"** opens a confirmation listing the tracks and the playlists each one leaves, warns when every copy of a group was chosen, and has the "Also move their files to the trash" checkbox (D15, D17), off by default. The review window also says how many tracks leave the Collection.
- **"Not duplicates: hide"** hides groups until the next search with other criteria. It is not saved.
- On the user's library: 3,470 tracks searched in 1.5 s without the fingerprint, 68 groups (18 of them identical files), no repeats inside a playlist.

### Deleting a duplicate (proposal and risks)

- "Delete" removes the track from the Collection, which also removes it from every playlist and drops its cues, My Tags and play history. Decided (D17): the preview says so, and shows which playlists will lose the track.
- pyrekordbox has no helper for removing a track from the Collection. The session 4 spike worked it out: remove the rows in 17 tables, close up positions, then delete orphaned artists, albums and genres and the track's analysis and artwork files, as Rekordbox does. See [rekordbox.md](rekordbox.md#track-spike-removing-and-adding-tracks-session-4-2026-12-17).
- Decided (D17): the "also delete the file" checkbox sends the file to the system trash, not a permanent delete.

---

## 2. Loose files

**User's idea:** find music files in a configurable folder that are not in the Collection. The user can then delete them, for example songs that were removed from the library before, or add them back to the Collection.

**Proposed name:** "Loose files" (pt_BR: "Arquivos soltos"). Alternatives: "Untracked files", "Files outside the collection".

### Decided (D16)

1. When the module finds a loose file, it searches the Collection for tracks whose file is **missing** from storage, to detect a file that was moved or renamed. If it matches, the user can **relink** the track to the file, which keeps cues, My Tags and playlists.
2. Otherwise, the user can:
   - **add the file to the Collection by direct insertion** into `master.db` (pyrekordbox's `add_content`). The track enters without analysis; the user then has Rekordbox analyze it on next launch, for the waveform and auto cue points;
   - **add it through XML**: generate a Rekordbox XML for the user to import;
   - **delete the file**.
3. The user can listen to each file before deciding (D14).
4. **Tracks in no playlist (D18):** the module also lists Collection tracks that are in no playlist. The user selects some or all of them and either **creates a new playlist** with them or **adds them to an existing playlist**.

With D18, the module covers both kinds of loose music: files outside the Collection, and tracks in the Collection but in no playlist. Layout (D19): two tabs, "Not in the Collection" and "In no playlist".

### How it works (proposal)

1. The user picks one or more folders and the file types (default: the formats Rekordbox plays, such as MP3, WAV, AIFF, FLAC, M4A/AAC).
2. The module compares the files on disk with the paths in `djmdContent`. The comparison ignores case on Windows and normalizes Unicode on macOS, where file names are stored decomposed (NFD). It also applies the core's path mapping.
3. Results: files on disk that are not in the Collection.
4. Matching a loose file with a missing track: by file name, size and duration first, and by audio fingerprint when that is ambiguous. The fingerprint cache is shared with the Duplicates module.

### Risks and proposals

- **Direct insertion works** (session 4 spike): Rekordbox shows the track as unanalyzed, and its analysis fills in length, BPM, key, waveform and cues. Rekordbox does not read the file's tags, so the module reads them and fills title, artist, album and genre itself.
- Decided (D17): deleting sends files to the system trash (Recycle Bin / Trash), never a permanent delete. Deleting goes through the ChangeSet preview like any other change.
- Decided (D19): when a file is added to the Collection, offer the same "new playlist / existing playlist" step, so it doesn't become a track in no playlist right away.
- Decided (D19): smart playlists don't count as "being in a playlist", because their content changes with their rules. Only regular playlists count. The list shows, as a column, which smart playlists a track matches.
- Creating playlists and adding tracks uses `create_playlist` and `add_to_playlist`, the same operations the session 4 spike tested and Rekordbox accepted. No new spike needed.

### As built (session 4, approved: D25)

The module follows D16–D19. Choices Claude made while building it:

- **Folders:** by default the module scans the folder that holds the Collection's files (their common folder per drive; for the user's library, the Music folder). "Folders…" edits the list, which is saved. Files starting with `._` (macOS metadata) and hidden folders are skipped.
- **Scanning runs when the user presses Scan**, in the background with Cancel, not on opening the module. After a write reloads the library, the module scans again by itself, so added, relinked and trashed files disappear from the list.
- **Matching a loose file with a missing track** uses only the file name and size: same name and size, then same name, then same size when exactly one missing track has it. Duration and fingerprint (from the proposal above) are left for later, with the Duplicates module's fingerprint cache. The match is shown as a column ("Missing track it may be") with the reason; "Relink to missing track" works on every selected file that has a match, one file per track.
- **Add to the Collection…** opens one dialog: how (directly, or export an XML file) and the playlist step (none, a new playlist, an existing playlist). Direct insertion becomes pending changes; the tags are read from the files when the dialog closes. **The XML export is immediate**, not a pending change, since it doesn't touch the library; it offers only "new playlist", because Rekordbox imports an XML playlist as a new one.
- **Move to the trash** becomes a pending change. The review window warns how many files go to the trash (D17). Files are trashed only after the library write succeeded. Trash-only changes need no backup and can be applied with Rekordbox open.
- Files and tracks already queued show what is pending for them and can't be queued twice.
- **"In no playlist" tab:** the track table with two more columns, the smart playlists each track matches (D19) and what is pending for it; "New playlist with selected…" and "Add selected to playlist…".
- **Relinking** also updates the path inside the track's analysis files (ANLZ). They are copied into the backup first and written only after the database commit; restoring the backup puts them back.

### Notes

- `master.db` doesn't keep removed tracks, so the module can't tell a file that "used to be" in the library from one that was never imported. The user decides.

---

## 3. Spotify playlists

The user's idea (session 4): they find music on Spotify and keep adding it to their playlists there. The module reads those playlists and builds the same playlists in Rekordbox from the files the user already has. Downloading songs is a possible later step, not part of this module now.

### Decided (D28)

- The user connects with **their own Spotify developer app** (free, created once in Spotify's Developer Dashboard). The project ships no credentials.
- **Mirror:** a replicated playlist becomes equal to the Spotify one on every sync: missing songs are added, songs removed on Spotify leave, and the order follows Spotify. The review window shows it.
- **Where files are looked up:** the Collection first; songs not found there are looked up in search folders, and files found there are added to the Collection.
- **Doubts:** sure matches go in by themselves; unsure ones are listed for the user to listen to and pick a file, or "none of these". Songs without a file are listed as missing.
- Replicated playlists live in a **"Spotify" folder** in Rekordbox.
- Only the user's own and collaborative playlists; not Liked Songs, not followed playlists.

### Spotify facts (checked 2026-12-18)

- The free developer tier is called **Personal** (renamed from Development Mode in December 2026), for personal, non-commercial use. Since February 2026 Spotify's rules changed several times, so the module may need updates.
- Endpoints used: `GET /me`, `GET /me/playlists` (50 per page), `GET /playlists/{id}/items` (100 per page; the entry's object is now `item`, formerly `track`). Scopes: `playlist-read-private`, `playlist-read-collaborative`.
- Sign-in: Authorization Code with PKCE (no client secret). The redirect URI must use `127.0.0.1` (not `localhost`); with PKCE any port works as long as the path matches. The refresh token lasts 180 days from sign-in and may be rotated on refresh.
- Tracks come with title, artists, album, duration and ISRC (`external_ids`, restored in March 2026).
- **ISRC can't help with the user's library:** none of the 3,478 tracks has an ISRC in `master.db`, and none of 300 sampled files has one in its tags. Matching relies on title, artist and length.

### As built (session 4; Claude's proposals awaiting the user's review)

- **Connecting:** "Connect to Spotify…" explains the five steps (create the app, add the redirect URI `http://127.0.0.1:43821/callback`, tick Web API, copy the Client ID) and opens the browser. The Client ID is saved in the settings; the refresh token goes to the system's credential store (Windows Credential Manager, macOS Keychain) through the `keyring` package. "Disconnect" forgets it. If Spotify refuses the saved sign-in, the module asks to connect again.
- **Screen:** the user's playlists with checkboxes on the left (tooltip: which Rekordbox playlist each syncs to); "Compare with the library" reads the ticked playlists and shows, per playlist, every song with its result: in the Collection, found in a folder (will be added), choose the file, no file found. Doubts show their candidate files below them, each playable, with "None of these".
- **Matching** (`modules/spotify_sync/logic.py`): titles are normalized as in Duplicates, plus Spotify's "Title - Extended Mix" style becomes "Title (Extended Mix)" and remaster notes are ignored. A **sure** match has the same title including the version, a shared artist and a length within 3 seconds. A **doubt** has the same title without the version and either a shared artist or a length within 2 seconds. Two sure copies in the Collection are a doubt too, unless one is already in the Rekordbox playlist. A file already in the synced Rekordbox playlist is kept (the user or an earlier sync put it there).
- **Search folders:** by default the Loose files folders; "Search folders…" sets the module's own list. Only files not in the Collection are read, with their tags; a file without tags named "Artist - Title" is read from its name. Folders are searched only for songs without a sure match in the Collection.
- **Answers are remembered** per Spotify song (in `spotify_sync.json` in the app's data folder), so a doubt is asked once, in any playlist. Songs left unanswered stay out of the playlist and are asked again next time.
- **Which Rekordbox playlist a Spotify playlist syncs to:** the saved link; else a playlist with the same name in the "Spotify" folder, which is then linked. Renaming the Rekordbox playlist keeps the link. A new playlist whose name is taken gets "(2)".
- **Replicate in Rekordbox** queues one ChangeSet: create the "Spotify" folder if needed, add the files found in folders, create new playlists, mirror existing ones. Only one Spotify ChangeSet can wait at a time. After the write, the library reloads and the module asks to compare again.
- **Export missing songs…** saves a CSV (playlist, artist, title, album) of songs without a file, to find or buy them.

### Filters (asked by the user, 2026-12-26; details are Claude's proposals)

- **Playlist filter:** a "Filter by name" field above the playlist list. Case and accents are ignored, and every word typed must appear in the name. "All" and "None" tick only the playlists the filter shows; hidden ones keep their state, and a line under the list says how many are ticked in total.
- **Song filter:** "Show:" above the comparison, with All songs, Not found ("no file found" and "none of these"), To choose the file, and Not found or to choose. Playlists with no song left to show are hidden. The filter is applied when it changes or after comparing, not when a doubt is answered, so the row being answered doesn't disappear under the mouse.

### Spotify playlist of missing songs (D29; details are Claude's proposals awaiting review)

- **"Spotify playlist with missing songs…"** puts, in a **private** playlist in the user's Spotify account, the songs of every compared playlist that have no file: "no file found" and "none of these". Each song appears once, in the order of the compared playlists.
- Songs **still waiting for a choice** (doubts) are left out unless the user ticks "Also add the N songs still waiting…": they probably have a file, just not a confirmed one.
- **Spotify local files** can't be added (they have no Spotify ID); the dialog says how many.
- The default name is "Missing in Rekordbox" ("Faltantes no Rekordbox" in Portuguese). The module remembers the playlist it made: next time the dialog offers to **replace its songs** (default) or create a new one. That playlist is hidden from the module's own playlist list.
- Creating needs the `playlist-modify-private` permission, so the module now asks for it when connecting. A sign-in made before this change lacks it: the module says so and offers to connect again.
- API: `POST /me/playlists` with `public: false`, then `PUT /playlists/{id}/items` with the first 100 songs (replacing what was there) and `POST` for the rest, 100 at a time.
