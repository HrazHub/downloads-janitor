# Changelog

All notable changes to Downloads Janitor are documented here, newest first. This file is bundled into the app: open **Changelog** in the header (or press `F1`) to read it any time. Release pages: [GitHub Releases](https://github.com/HrazHub/downloads-janitor/releases).

## [1.0.3] - 2026-12-28

### Fixed

- **Relaunch error after auto-update** — the update installed and the new exe started, but Windows could show *"Failed to load Python DLL '…\\_MEI…\\python312.dll'. LoadLibrary: The specified module could not be found."* PyInstaller's one-file bootstrap passes its temporary extraction folder to the app through environment variables; the update helper inherited them and handed them to the new exe, which then skipped extraction and looked in a folder that had just been deleted. The helper now strips those variables before relaunching, and builds from v1.0.3 use a private prefix so stale variables from older versions are ignored too. Updating from v1.0.0–v1.0.2 reopens without the error dialog: v1.0.2 installs open straight into *What's new*, while v1.0.0 and v1.0.1 land on the main window (they never stored a last-run version).
- **Build check** — `build.ps1` applies the environment-prefix rename to every new exe and fails the build if it cannot, with unit tests covering the patch.

## [1.0.2] - 2026-12-28

### Added

- **In-app changelog** — click *Changelog* in the header (or press `F1`) to open a scrollable window with the release history of every version. The version you are running is marked as *installed*, and links open in your browser.
- **What's new after an update** — the app remembers which version last ran (`ui_state.json` in its data folder). When a newly installed version starts for the first time, the changelog opens automatically with the heading *What's new*.

### Changed

- Release history now lives in `CHANGELOG.md` at the repo root and is bundled into `DownloadsJanitor.exe`. Unit tests check that the newest entry matches the app version.

## [1.0.1] - 2026-12-28

### Added

- **Group by month** — tick *Group by month* to file every file into a `YYYY-MM` folder based on when it was last modified. Unknown extensions are filed too; exact duplicates still go to `_Duplicates\`.
- **Instant filter** — press `Ctrl+F` or type in the *Filter* box to narrow a plan by file name, category, destination or action. Multiple words must all match; `Esc` clears it.
- **Sortable columns** — click *Action*, *File*, *Category*, *Destination* or *Size* to sort, click again to reverse, a third time to return to the default order. Size sorts biggest-first on the first click.
- **Live progress** — scanning reports how many duplicate candidates have been hashed, and Apply counts moves as they happen.

### Fixed

- **Lag on large folders** — table rows are inserted in chunks of 200 instead of all at once, and filtering runs after a short typing pause rather than on every keystroke.
- **Faster scanning and bulk selection** — each file is stat-ed once (`os.scandir`), SHA-256 uses Python's C-level `file_digest` helper, and *Select all* / *Select none* only redraw the visible rows.

## [1.0.0] - 2026-12-28

### Added

- **Preview before anything moves** — scan a folder and see every planned move: file, action, category, destination and size.
- **Sort by file type** — files are filed into `Images`, `Documents`, `Videos`, `Audio`, `Archives`, `Installers` and `Code` sub-folders; unknown file types are left alone.
- **Exact duplicates set aside** — identical files (SHA-256 match, same size) move to `_Duplicates\`; the earliest-modified copy is kept. Nothing is deleted.
- **You stay in control** — untick rows with a click, double-click or the `Space` key; use *Select all* / *Select none* for bulk changes.
- **Safe by design** — moves only, never overwrites (clashes get ` (1)`, ` (2)`, … suffixes), top-level files only, skips hidden/system junk, refuses drive roots and the Windows folder.
- **One-click undo** — every run is journaled locally; *Undo last run* restores files and removes folders it created if they are empty. Conflicts are skipped safely and kept for retry.
- **Built-in self-update** — checks GitHub Releases on startup and on demand, shows a banner when a newer version is out, verifies the download's SHA-256 digest, swaps itself and restarts.
- **Single portable `.exe`** — no installer, no Python, no telemetry.
