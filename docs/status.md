# Status

_Last updated: 2026-12-16_

## Where we stopped

We are still designing the **core**. The user approved the architecture and the stack and answered the open questions from session 1 (see [decisions.md](decisions.md), D6–D10).

The layout is chosen: option C, hybrid (D11).

The i18n approach is approved (D12).

Still open: the **`master.db` write spike**. The user made a manual backup of their Rekordbox data. Claude wrote [spike/db_spike.py](../spike/README.md) and tested it against a fake encrypted database (all checks passed). Rekordbox is not installed on the machine used in session 3, so the spike must run on the user's Rekordbox machine.

## Next steps

1. The user runs `spike/db_spike.py`, then `--write`, on the Rekordbox machine and sends back the `report.txt` files. Optionally, they confirm by hand that Rekordbox accepts the changed copy (steps in [spike/README.md](../spike/README.md)). Writing is a requirement, so this is the biggest technical risk.
2. Start discussing the modules.

## Session log

### 2026-12-16 — session 1
- The user presented the idea: a toolbox of modules, with a core that abstracts `master.db` and XML.
- Claude proposed the source-capability architecture, the domain model, the ChangeSet, the Python + PySide6 stack and three layouts (recommending the hybrid).
- Claude asked five questions.

### 2026-12-16 — session 2
- Created the project docs in the repository so work can continue from any device.

### 2026-12-16 — session 3
- The user approved the initial proposal (architecture and stack).
- Platforms: every OS Rekordbox runs on, so Windows and macOS. Linux dropped, since Rekordbox doesn't run there.
- Writing to `master.db` is a requirement.
- The user runs Rekordbox 7 with about 3,500 tracks.
- English is the default for the UI and public docs, with a Brazilian Portuguese option.
- The docs were rewritten in English.
- Claude built clickable mockups of layouts A, B and C (link in [layout.md](layout.md)). The user chose option C, hybrid.
- The user approved the i18n approach (D12).
- The user backed up their Rekordbox library. Claude studied pyrekordbox 0.5.0 (findings in [rekordbox.md](rekordbox.md#pyrekordbox-findings-session-3-version-050)) and wrote the `master.db` spike script.
