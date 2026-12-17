# UI layout

> **Status: the user chose option C (hybrid)** in session 3 ([decisions.md](decisions.md), D11). Options A and B stay here for reference.

**Clickable mockups** of all three options (home screen and inside a module): https://claude.ai/artifact/59nt6Kh8tsuTRAeUj49PJR (private to the owner).

## A) Pure toolbox

A grid of modules. Opening a module makes it fill the window, with a "← Home" button.

```
┌─────────────────────────────────────────────────────────┐
│ ● master.db (Rekordbox 7) · 3,500 tracks · RB closed    │
├─────────────────────────────────────────────────────────┤
│   ┌────────┐  ┌────────┐  ┌────────┐  ┌────────┐        │
│   │  ⧉     │  │  ☰     │  │  #     │  │  ⇄     │        │
│   │Duplic. │  │Playlist│  │ Tags   │  │ Paths  │        │
│   └────────┘  └────────┘  └────────┘  └────────┘        │
│   ┌────────┐  ┌────────┐                                │
│   │  ✎     │  │ (off)  │  ← disabled: requires write    │
│   └────────┘  └────────┘                                │
└─────────────────────────────────────────────────────────┘
```

## B) Sidebar

In the style of VS Code or Rekordbox itself: fixed icons on the left, and home is a panel with library statistics. Switching modules is faster, but it loses the toolbox feel.

## C) Hybrid (chosen)

Home is the grid from option A, with a library card at the top. Inside a module, a thin sidebar lets you switch modules without going back home.

```
┌────┬────────────────────────────────────────────────────┐
│ ⌂  │ Duplicates                       [source: DB ▾]   │
│ ⧉  │                                                    │
│ ☰  │        (module content)                            │
│ #  │                                                    │
│ ⇄  │                                                    │
├────┴────────────────────────────────────────────────────┤
│ ⚠ 3 pending changes        [Review]  [Apply]      ▣ Log │
└─────────────────────────────────────────────────────────┘
```

## Common to all options

- **Pending-changes bar at the bottom:** the visible side of the ChangeSet ([architecture.md](architecture.md)). The user always knows nothing has been written yet.
- **Loaded-source indicator:** source type, version, track count, and whether Rekordbox is running.
- **Disabled modules** show the reason.
- **Language** setting (English / Português do Brasil).
