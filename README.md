# rb-library-manager

A desktop app for Windows and macOS that organizes your Rekordbox library. It works like a toolbox: each module is a tool, and all modules share a core that connects to the library (`master.db`, exported XML or USB export).

The UI is in English, with Brazilian Portuguese available.

**Status:** v0 in development. See [docs/roadmap.md](docs/roadmap.md) and [docs/status.md](docs/status.md).

## Development

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer.

```
uv sync                                   # create .venv and install dependencies
uv run rb-library-manager                 # run the app
uv run pytest                             # run the tests
uv run ruff check . && uv run ruff format .
```

Translations: UI strings go through `tr()` or `QCoreApplication.translate()`. After changing them, run `uv run python scripts/update_translations.py`, translate the new entries in `translations/*.ts`, and run it again to compile the `.qm` files.

See [docs/](docs/) for the design: [architecture](docs/architecture.md), [decisions](docs/decisions.md), [modules](docs/modules.md).
