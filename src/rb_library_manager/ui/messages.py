"""User-facing texts for write outcomes, shared by the dialogs."""

from __future__ import annotations

from PySide6.QtCore import QCoreApplication

from ..core.writes import Outcome, WriteResult


def blocker_text(outcome: Outcome | None) -> str:
    translate = QCoreApplication.translate
    texts = {
        Outcome.NOTHING_TO_APPLY: translate("WriteMessages", "There are no pending changes."),
        Outcome.NO_LIBRARY: translate("WriteMessages", "Load a library first."),
        Outcome.NOT_WRITABLE: translate("WriteMessages", "This library can't be written to."),
        Outcome.REKORDBOX_RUNNING: translate("WriteMessages", "Close Rekordbox to apply changes."),
    }
    return texts.get(outcome, "")


def result_text(result: WriteResult) -> str:
    translate = QCoreApplication.translate
    if result.outcome is Outcome.OK:
        if result.backup is not None:
            text = translate(
                "WriteMessages",
                "Done. A backup was saved first, and you can restore it from History.",
            )
        else:
            text = translate("WriteMessages", "Done.")
        if result.warnings:
            text += "\n\n" + translate(
                "WriteMessages",
                "Some files could not be moved to the trash. A program may have them open: "
                "if a track is loaded in a Rekordbox deck, eject it or load another one. "
                "These files are still in the pending changes, so you can apply again:",
            )
            text += "\n" + "\n".join(result.warnings)
        return text
    if result.outcome is Outcome.LIBRARY_CHANGED:
        return translate(
            "WriteMessages",
            "The library changed since it was loaded, probably saved by Rekordbox. "
            "Nothing was written. Reload the library and apply again: "
            "your pending changes are kept.",
        )
    if result.outcome is Outcome.FAILED:
        if result.library_intact:
            text = translate(
                "WriteMessages", "Something went wrong and nothing was written.\n\n{0}"
            )
        else:
            text = translate(
                "WriteMessages",
                "Something went wrong and the library may have changed. "
                "Restore the backup from History before opening Rekordbox.\n\n{0}",
            )
        return text.format(result.error or "")
    return blocker_text(result.outcome) or translate("WriteMessages", "Nothing was written.")
