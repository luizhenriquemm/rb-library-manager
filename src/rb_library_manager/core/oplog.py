"""The operation log: one JSON line per write, restore or refused attempt."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path


@dataclass
class LogEntry:
    action: str  # "apply" | "restore"
    result: str  # "ok" | "failed" | "refused"
    title: str
    details: list[str] = field(default_factory=list)
    backup_id: str | None = None
    error: str | None = None
    time: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


class OperationLog:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def append(self, entry: LogEntry) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(entry), ensure_ascii=False) + "\n")

    def entries(self) -> list[LogEntry]:
        """Entries, newest first."""
        if not self.path.is_file():
            return []
        entries = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                entries.append(LogEntry(**json.loads(line)))
            except (ValueError, TypeError):
                continue
        return list(reversed(entries))
