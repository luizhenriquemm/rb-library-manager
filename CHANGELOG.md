# Changelog

All notable changes to this project. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Added
- Design docs: architecture, decisions, layout, Rekordbox facts, modules, roadmap.
- `master.db` spikes: read, write a playlist, remove and add a track (`spike/`).
- App skeleton (roadmap step 1): Python + PySide6 project managed with `uv`; main window with layout C (home with library card and module cards, module sidebar, pending-changes bar); module registry with capability checks; Loose files and Duplicates as placeholder modules; settings dialog with language choice (English, Português do Brasil), following the OS language on first launch; tests with `pytest-qt`.
