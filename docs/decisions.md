# Decisions

## Decided

- **D1. Platforms.** A desktop GUI app for every OS Rekordbox runs on: **Windows and macOS**. Linux was in the original idea, but Rekordbox doesn't run there, so it is not a target. _(sessions 1 and 3)_
- **D2. Purpose.** Organize the Rekordbox library. _(session 1)_
- **D3. Toolbox.** The home screen shows the modules, and each module has its own goal. _(session 1)_
- **D4. Abstracted connection.** The core manages the connection to the library. It can work with the Rekordbox database file directly or with exported XML, because each module needs different things. _(session 1)_
- **D5. Core first.** We design the core before discussing modules. _(session 1)_
- **D6. Core architecture.** The user approved the initial proposal in [architecture.md](architecture.md): sources with capabilities, an internal domain model, ChangeSet with preview before any write, an app-owned local cache, path mapping. _(session 3)_
- **D7. Stack: Python + PySide6 (Qt).** This was part of the initial proposal the user approved. The user stated no other language preference. _(session 3)_
- **D8. Writing to `master.db` is a requirement**, not a later add-on. _(session 3)_
- **D9. Target Rekordbox version: 7.** The user's library has about 3,500 tracks, the reference size for testing and performance. _(session 3)_
- **D10. Language.** English is the default for the UI and the public docs. The UI has a language option that includes Brazilian Portuguese. _(session 3)_

- **D11. Layout: option C (hybrid).** Home is a grid of module cards with a library card at the top. Inside a module, a thin icon sidebar switches modules, and a pending-changes bar sits at the bottom. See [layout.md](layout.md). _(session 3)_

- **D12. i18n approach.** Qt's translation system (`tr()`, `.ts`/`.qm`), languages `en` (default) and `pt_BR`, a picker in the settings, first launch follows the OS language when supported, Rekordbox data is never translated. See [architecture.md](architecture.md#internationalization-i18n). _(session 3)_

## Open

- **`master.db` write spike:** before building the core, confirm on a copy of the user's real database that pyrekordbox can open, read and write a Rekordbox 7 `master.db`. See [rekordbox.md](rekordbox.md#risks-to-verify).
