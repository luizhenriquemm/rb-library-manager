"""Backups of the library files, taken before every write and every restore."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

LIBRARY_FILES = ("master.db", "masterPlaylists6.xml")
MANIFEST = "manifest.json"
EXTRAS_DIR = "extra"
DEFAULT_KEEP = 10


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True)
class Backup:
    id: str
    folder: Path
    created_at: datetime
    reason: str
    source: Path
    files: dict[str, str]  # name -> sha256
    # Other files a write changes (such as analysis files): stored name -> original path.
    extras: dict[str, str] = field(default_factory=dict)

    @property
    def size(self) -> int:
        stored = [self.folder / name for name in self.files]
        stored += [self.folder / EXTRAS_DIR / name for name in self.extras]
        return sum(path.stat().st_size for path in stored if path.is_file())

    def manifest(self) -> dict:
        return {
            "created_at": self.created_at.isoformat(),
            "reason": self.reason,
            "source": str(self.source),
            "files": self.files,
            "extras": self.extras,
        }


class BackupStore:
    def __init__(self, folder: Path, keep: int = DEFAULT_KEEP) -> None:
        self.folder = Path(folder)
        self.keep = keep

    def create(self, db_path: Path, reason: str) -> Backup:
        """Copy the library files and check the copies byte for byte."""
        created = datetime.now()
        backup_id = created.strftime("%Y%m%d-%H%M%S-%f")
        target = self.folder / backup_id
        target.mkdir(parents=True)
        files = {}
        for name in LIBRARY_FILES:
            source = db_path.parent / name
            if not source.is_file():
                continue
            shutil.copy2(source, target / name)
            digest = sha256(target / name)
            if digest != sha256(source):
                shutil.rmtree(target, ignore_errors=True)
                raise OSError(f"Backup copy of {name} does not match the original")
            files[name] = digest
        backup = Backup(backup_id, target, created, reason, db_path, files)
        self._save_manifest(backup)
        self.prune(protect=backup_id)
        return backup

    def keep_extra(self, backup: Backup, path: Path) -> None:
        """Copy another file into the backup before a write changes it."""
        path = Path(path)
        if not path.is_file() or str(path) in backup.extras.values():
            return
        folder = backup.folder / EXTRAS_DIR
        folder.mkdir(exist_ok=True)
        stored = f"{len(backup.extras):04d}_{path.name}"
        shutil.copy2(path, folder / stored)
        backup.extras[stored] = str(path)
        self._save_manifest(backup)

    def _save_manifest(self, backup: Backup) -> None:
        text = json.dumps(backup.manifest(), indent=2)
        (backup.folder / MANIFEST).write_text(text, encoding="utf-8")

    def list(self) -> list[Backup]:
        """Backups, newest first."""
        backups = []
        if not self.folder.is_dir():
            return backups
        for folder in self.folder.iterdir():
            manifest = folder / MANIFEST
            if not manifest.is_file():
                continue
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                backups.append(
                    Backup(
                        folder.name,
                        folder,
                        datetime.fromisoformat(data["created_at"]),
                        data.get("reason", ""),
                        Path(data["source"]),
                        dict(data["files"]),
                        dict(data.get("extras", {})),
                    )
                )
            except (ValueError, KeyError, OSError):
                continue
        return sorted(backups, key=lambda b: b.created_at, reverse=True)

    def restore(self, backup: Backup, db_path: Path) -> None:
        """Put the backup's files back in the library folder and check them."""
        for name, digest in backup.files.items():
            if sha256(backup.folder / name) != digest:
                raise OSError(f"Backup file {name} is damaged")
        for name, digest in backup.files.items():
            target = db_path.parent / name
            temporary = target.with_name(target.name + ".rblm-restore")
            shutil.copy2(backup.folder / name, temporary)
            temporary.replace(target)
            if sha256(target) != digest:
                raise OSError(f"Restored {name} does not match the backup")
        for stored, original in backup.extras.items():
            # The folder may be gone: removing a track deletes its analysis folder.
            Path(original).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(backup.folder / EXTRAS_DIR / stored, original)

    def prune(self, protect: str | None = None) -> None:
        for old in self.list()[self.keep :]:
            if old.id != protect:
                shutil.rmtree(old.folder, ignore_errors=True)
