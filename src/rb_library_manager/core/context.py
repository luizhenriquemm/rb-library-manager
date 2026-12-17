"""Shared state handed to every module."""

from __future__ import annotations

from dataclasses import dataclass

from .settings import Settings


@dataclass
class AppContext:
    settings: Settings
    # The loaded library source. None until step 2 of the roadmap adds sources.
    source: object | None = None
