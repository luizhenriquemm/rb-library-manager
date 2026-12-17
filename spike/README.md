# master.db spike

Checks whether [pyrekordbox](https://github.com/dylanljones/pyrekordbox) can open, read and write a Rekordbox 7 `master.db`. See [docs/rekordbox.md](../docs/rekordbox.md#risks-to-verify) for why this matters.

There are two scripts:

- `db_spike.py`: open, read, and write a playlist.
- `db_spike_tracks.py`: remove a track from the Collection and add one (`--remove-id <track ID> --add-file <audio file>`). Results in [docs/rekordbox.md](../docs/rekordbox.md#track-spike-removing-and-adding-tracks-session-4-2026-12-17).

**The scripts never open your library.** Each one copies `master.db` and `masterPlaylists6.xml` into a work folder, runs every test on the copy, and checks at the end that the originals are unchanged.

## Requirements

- Python 3.11 or newer
- Rekordbox installed on the same machine, and **closed** while the script runs
- A backup of your Rekordbox folder, just in case

## Run

From this folder:

```
python -m venv .venv
.venv\Scripts\activate          (Windows)
source .venv/bin/activate       (macOS)
pip install -r requirements.txt

python db_spike.py              # read test
python db_spike.py --write      # read test + write test, on the copy
```

The script finds the Rekordbox folder on its own. If it doesn't, pass it: `--source "C:\Users\<you>\AppData\Roaming\Pioneer\rekordbox"` on Windows or `--source ~/Library/Pioneer/rekordbox` on macOS.

Each run creates `spike-work/run-<date>-<time>/` with the copies and a `report.txt`. The report lists counts, three sample track titles and timings. It holds no file paths from your library.

## What it checks

1. **Environment:** Python, pyrekordbox and the SQLCipher driver.
2. **Rekordbox closed:** the script stops if Rekordbox is running.
3. **Read:** it opens the encrypted copy, counts tracks, playlists, My Tags, cues and history, loads all tracks with their artists, and times it.
4. **Write** (with `--write`): it creates a playlist named `rb-library-manager test <date>` with three tracks, commits, reopens the copy, and checks the playlist, the update counter (USN) and `masterPlaylists6.xml`.
5. **Originals:** it compares the SHA-256 hashes of the original files from before and after the run.

## Optional: confirm that Rekordbox accepts the change

The script proves that pyrekordbox writes the copy correctly. It can't prove that Rekordbox accepts what was written. To confirm that, do the following by hand, only with a fresh backup:

1. Close Rekordbox.
2. In the Rekordbox folder, rename `master.db` to `master.db.orig` and `masterPlaylists6.xml` to `masterPlaylists6.xml.orig`.
3. Copy `master.db` and `masterPlaylists6.xml` from the run folder into the Rekordbox folder.
4. Open Rekordbox. Check that the test playlist is there with its three tracks, and that the rest of the library looks normal.
5. Close Rekordbox, delete the two copied files, and rename the `.orig` files back.
6. If you removed a track in Rekordbox during the check, it also deleted that track's analysis and artwork files in `share/PIONEER`, which are shared with your real library. Back up the `share` folder before step 4 and restore it after.
7. Rekordbox writes its own backup of the database it opened, named `master.backup.<date>.db`, in the same folder. That backup holds the test playlist, so move it out of the Rekordbox folder too.

If your Rekordbox account uses **Cloud Library Sync**, turn it off before step 4, or skip this check. Otherwise the test playlist may sync to your other devices.
