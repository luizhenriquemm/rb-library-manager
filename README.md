# rb-library-manager

A desktop app for Windows and macOS that organizes your Rekordbox library. It works like a toolbox: each module is a tool, and all modules share a core that connects to the library (`master.db`, exported XML or USB export).

The UI is in English, with Brazilian Portuguese available.

**Status:** v0 in development. See [docs/roadmap.md](docs/roadmap.md) and [docs/status.md](docs/status.md).

## Development

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer.

```
uv sync                                   # create .venv and install dependencies
uv run python scripts/fetch_fpcalc.py     # download Chromaprint's fpcalc (audio fingerprints)
uv run rb-library-manager                 # run the app
uv run pytest                             # run the tests
uv run ruff check . && uv run ruff format .
```

Translations: UI strings go through `tr()` or `QCoreApplication.translate()`. After changing them, run `uv run python scripts/update_translations.py`, translate the new entries in `translations/*.ts`, and run it again to compile the `.qm` files.

`fpcalc` is not kept in git: the script downloads the official release for your system and checks its SHA-256. Without it, the app still runs; the Duplicates module's "Same audio" option is disabled.

## License

GNU General Public License, version 3 or later: see [LICENSE](LICENSE). Third-party software and its licenses: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

See [docs/](docs/) for the design: [architecture](docs/architecture.md), [decisions](docs/decisions.md), [modules](docs/modules.md).
