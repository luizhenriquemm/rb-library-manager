"""Build a small, fake, encrypted Rekordbox library for tests.

It uses the real Rekordbox 7.3 schema (fixtures/master_schema.sql, structure
only) and pyrekordbox's key, so the app reads it exactly like a real master.db.
"""

from __future__ import annotations

from pathlib import Path

SCHEMA = Path(__file__).parent / "fixtures" / "master_schema.sql"
NOW = "2026-01-01 00:00:00.000 +00:00"

ARTISTS = [("a1", "Artist One"), ("a2", "Artist Two")]
ALBUMS = [("al1", "Album One")]
GENRES = [("g1", "House")]
KEYS = [("k1", "Am")]
# ID, Title, ArtistID, AlbumID, GenreID, KeyID, BPM*100, Length, FolderPath, FileType, deleted
TRACKS = [
    ("t1", "First Song", "a1", "al1", "g1", "k1", 12800, 300, "C:/Music/first.mp3", 1, 0),
    ("t2", "Second Song", "a2", None, None, None, 12450, 245, "C:/Music/second.flac", 5, 0),
    ("t3", "Third Song", None, None, None, None, None, 180, "C:/Music/third.wav", 11, 0),
    ("t4", "Deleted Song", "a1", None, None, None, 12000, 200, "C:/Music/deleted.mp3", 1, 1),
]
# ID, Name, ParentID, Attribute (0 playlist, 1 folder, 4 smart), Seq
PLAYLISTS = [
    ("p1", "Sets", "root", 1, 1),
    ("p2", "Friday", "p1", 0, 1),
    ("p3", "Warmup", "root", 0, 2),
    ("p4", "All House", "root", 4, 3),
]
# PlaylistID, ContentID, TrackNo
PLAYLIST_TRACKS = [("p2", "t2", 1), ("p2", "t1", 2), ("p3", "t3", 1), ("p3", "t4", 2)]
# ID, Name, ParentID, Attribute (1 group, 0 tag)
MY_TAGS = [("1", "Mood", "root", 1), ("m1", "Happy", "1", 0), ("m2", "Dark", "1", 0)]
TRACK_TAGS = [("t1", "m1"), ("t1", "m2")]
# ContentID, Kind, InMsec, OutMsec
CUES = [("t1", 0, 1000, -1), ("t1", 1, 32000, 64000)]


def make_fake_library(folder: Path, encrypted: bool = True) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "master.db"
    if encrypted:
        import sqlcipher3
        from pyrekordbox.masterdb.database import BLOB, deobfuscate

        connection = sqlcipher3.connect(str(path))
        connection.execute(f"PRAGMA key='{deobfuscate(BLOB)}'")
    else:
        import sqlite3

        connection = sqlite3.connect(str(path))
    connection.executescript(SCHEMA.read_text(encoding="utf-8"))

    def insert(table: str, columns: list[str], rows) -> None:
        columns = [*columns, "created_at", "updated_at"]
        marks = ", ".join("?" for _ in columns)
        names = ", ".join(columns)
        connection.executemany(
            f"INSERT INTO {table} ({names}) VALUES ({marks})", [(*row, NOW, NOW) for row in rows]
        )

    insert("djmdArtist", ["ID", "Name"], ARTISTS)
    insert("djmdAlbum", ["ID", "Name"], ALBUMS)
    insert("djmdGenre", ["ID", "Name"], GENRES)
    insert("djmdKey", ["ID", "ScaleName"], KEYS)
    insert(
        "djmdContent",
        ["ID", "Title", "ArtistID", "AlbumID", "GenreID", "KeyID", "BPM", "Length",
         "FolderPath", "FileType", "rb_local_deleted", "StockDate", "Analysed"],
        [(*row, "2025-05-01", 105) for row in TRACKS],
    )  # fmt: skip
    insert("djmdPlaylist", ["ID", "Name", "ParentID", "Attribute", "Seq"], PLAYLISTS)
    insert(
        "djmdSongPlaylist",
        ["ID", "PlaylistID", "ContentID", "TrackNo"],
        [(f"sp{i}", *row) for i, row in enumerate(PLAYLIST_TRACKS)],
    )
    insert("djmdMyTag", ["ID", "Name", "ParentID", "Attribute"], MY_TAGS)
    insert(
        "djmdSongMyTag",
        ["ID", "ContentID", "MyTagID", "TrackNo"],
        [(f"st{i}", *row, i + 1) for i, row in enumerate(TRACK_TAGS)],
    )
    insert(
        "djmdCue",
        ["ID", "ContentID", "Kind", "InMsec", "OutMsec"],
        [(f"c{i}", *row) for i, row in enumerate(CUES)],
    )
    insert("djmdHistory", ["ID", "Name", "Attribute"], [("h1", "2026-01-01", 0)])
    # Rows every real library has; pyrekordbox's add_content needs them
    insert("djmdMenuItems", ["ID", "Class", "Name", "rb_local_usn"], [("mi1", 1, "TRACK", 7)])
    insert("djmdDevice", ["ID", "MasterDBID", "Name"], [("d1", "db1", "PC")])
    insert("agentRegistry", ["registry_id", "int_1"], [("localUpdateCount", 100)])
    connection.commit()
    connection.close()
    return path


def execute(path: Path, sql: str) -> None:
    """Change a fake library behind the app's back (as Rekordbox would)."""
    import sqlcipher3
    from pyrekordbox.masterdb.database import BLOB, deobfuscate

    connection = sqlcipher3.connect(str(path))
    connection.execute(f"PRAGMA key='{deobfuscate(BLOB)}'")
    connection.execute(sql)
    connection.commit()
    connection.close()


def query(path: Path, sql: str) -> list[tuple]:
    """Read a fake library directly, to check what a write did."""
    import sqlcipher3
    from pyrekordbox.masterdb.database import BLOB, deobfuscate

    connection = sqlcipher3.connect(str(path))
    connection.execute(f"PRAGMA key='{deobfuscate(BLOB)}'")
    rows = connection.execute(sql).fetchall()
    connection.close()
    return rows
