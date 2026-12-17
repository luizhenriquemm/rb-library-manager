# CLAUDE.md

Context for Claude when working in this repository.

## The project

**rb-library-manager**: a desktop GUI app for organizing a Rekordbox library. It works like a toolbox: the home screen shows the **modules** (independent tools), and a shared **core** manages the connection to the library (`master.db`, exported XML, USB export).

Target platforms: every OS Rekordbox runs on, which means **Windows and macOS**.

## How to work here

- **Language:**
  - Talk to the user in **Brazilian Portuguese**.
  - Write code, comments, commit messages and repository docs in **English**.
  - The UI defaults to English and must be translatable. Brazilian Portuguese (`pt_BR`) ships as a second language.
- **Current phase: building v0** following [docs/roadmap.md](docs/roadmap.md) (D20). Commit straight to `develop` with short, objective messages, and update `CHANGELOG.md` with each change (D21).
- **At the start of a session,** read [docs/status.md](docs/status.md) to see where things stopped.
- **When a topic or session ends,** update `docs/status.md` (where we stopped, next steps, session log) and record what the user decided in `docs/decisions.md`. The user continues the work from other devices, so anything not in the docs is lost.
- Always tell apart a **proposal** (something Claude suggested) from a **decision** (something the user approved).
- Writing to `master.db` is a requirement. Treat every write path as high-risk: backup first, refuse while Rekordbox is running, preview through a ChangeSet.

## Documents

| File | Contents |
|---|---|
| [docs/status.md](docs/status.md) | Where we stopped, next steps, session log |
| [docs/decisions.md](docs/decisions.md) | Decisions made and open questions |
| [docs/architecture.md](docs/architecture.md) | Core design: sources, domain model, ChangeSet, stack, i18n |
| [docs/layout.md](docs/layout.md) | UI layout options |
| [docs/modules.md](docs/modules.md) | Module proposals and discussion |
| [docs/roadmap.md](docs/roadmap.md) | v0 development plan and progress |
| [CHANGELOG.md](CHANGELOG.md) | What changed, per version |
| [docs/rekordbox.md](docs/rekordbox.md) | Rekordbox technical facts that constrain the project |
