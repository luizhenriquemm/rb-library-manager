"""How a module describes itself to the core, and whether it can run."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication

from .capabilities import Capability, capability_label

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

    from .context import AppContext


@dataclass(frozen=True)
class ModuleSpec:
    """A module as the home screen and the sidebar see it.

    Title and description are callables so they are translated when shown,
    not when the module is registered.
    """

    id: str
    title: Callable[[], str]
    description: Callable[[], str]
    icon: str
    requires: frozenset[Capability]
    create_widget: Callable[[AppContext], QWidget]


@dataclass(frozen=True)
class Availability:
    enabled: bool
    reason: str | None = None


def availability(spec: ModuleSpec, source: Iterable[Capability] | None) -> Availability:
    """Whether a module can be opened with the loaded source.

    With no library loaded the module still opens and shows how to load one.
    A loaded source that lacks a capability disables the module, with the reason.
    """
    if source is None:
        return Availability(True)
    missing = [c for c in Capability if c in spec.requires and c not in set(source)]
    if not missing:
        return Availability(True)
    names = ", ".join(capability_label(c) for c in missing)
    return Availability(False, QCoreApplication.translate("Modules", "Requires {0}").format(names))
