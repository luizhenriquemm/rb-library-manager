"""Backups of the library files, taken before every write and every restore."""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

LIBRARY_FILES = ("master.db", "masterPlaylists6.xml")
MANIFEST = "manifest.json"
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

    @property
    def size(self) -> int:
        return sum((self.folder / name).stat().st_size for name in self.files)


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
        manifest = {
            "created_at": created.isoformat(),
            "reason": reason,
            "source": str(db_path),
            "files": files,
        }
        (target / MANIFEST).write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        backup = Backup(backup_id, target, created, reason, db_path, files)
        self.prune(protect=backup_id)
        return backup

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

    def prune(self, protect: str | None = None) -> None:
        for old in self.list()[self.keep :]:
            if old.id != protect:
                shutil.rmtree(old.folder, ignore_errors=True)
