# Rekordbox technical facts

These are the Rekordbox constraints that shape the architecture.

## Supported platforms

Rekordbox runs on **Windows and macOS** only. This app targets the same two systems (see [decisions.md](decisions.md), D1).

## `master.db` (Rekordbox 6 and 7)

- It is a **SQLite database encrypted with SQLCipher**.
- The Python library [pyrekordbox](https://github.com/dylanljones/pyrekordbox) can open it. Reading is solid; writing is more experimental.
- The format is **undocumented**, so any Rekordbox update can break something.
- **Writing while Rekordbox is running is risky.** Rekordbox keeps the database open and can overwrite or corrupt what we write. The core must detect the running process and block writes.
- Default location:
  - Windows: `%APPDATA%\Pioneer\rekordbox\master.db`
  - macOS: `~/Library/Pioneer/rekordbox/master.db`

## XML

- XML is the **official**, stable way to **export**.
- Importing it back is **manual and limited**. The XML shows up as a separate tree inside Rekordbox, and the user drags playlists or data into the collection.

## USB export

- A USB export uses `export.pdb` (DeviceSQL format), which can be read.

## File paths

Paths to music files can differ between machines and drives, for example `C:\Music\...` on Windows and `/Volumes/Music/...` on macOS. The core keeps a root-path mapping so that every module resolves files the same way.

## pyrekordbox findings (session 3, version 0.5.0)

Read from the 0.5.0 source code and docs:

- **Version:** 0.5.0, October 2026. It is tested with Rekordbox 5.8.6, 6.7.7 and **7.0.9**, and needs Python 3.11 or newer. New features are moving to `rbox`, a Rust library by the same author; pyrekordbox is still maintained.
- **Database key:** embedded in the library (obfuscated). There is nothing to extract from Rekordbox. A `key=` argument exists as a fallback.
- **SQLCipher:** installed automatically through `sqlcipher3-wheels`. On Windows with Python 3.11 it installed with no compiling.
- **Opening a specific file:** `MasterDatabase(path=..., db_dir=...)`. `db_dir` is where `masterPlaylists6.xml` is read and **written**, so a copy needs its own `db_dir`.
- **Writes touch two files:** `master.db`, and `masterPlaylists6.xml` (playlist IDs in hexadecimal, plus timestamps). Every write must back up and restore both.
- **`commit()` refuses to run while Rekordbox is running** (`RuntimeError`), even on a copy. It also bumps the local update counter (USN) and stamps the changed rows.
- **The model declares most columns as NOT NULL**, but the real Rekordbox schema allows NULL (for example `djmdPlaylist.ImagePath`). This only matters when building test databases with `create_all`.

## Risks to verify

Writing to `master.db` is a requirement (D8), so this must be checked early, on a **copy** of the user's real Rekordbox 7 database. The script in [spike/](../spike/README.md) does it:

1. ~~**Opening the database:** how pyrekordbox gets the key for Rekordbox 7.~~ Answered: the key is embedded.
2. **Reading** tracks, playlists, folders, cues and My Tags from the real database.
3. **Writing** a harmless change (creating a playlist) on the copy, then optionally opening the changed copy in Rekordbox to confirm it was accepted.
4. **pyrekordbox's support level** for the user's exact Rekordbox 7 version (tested up to 7.0.9).

The script passed every check against a fake encrypted database built from pyrekordbox's own models. It still has to run against the user's real library.
