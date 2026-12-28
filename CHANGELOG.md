# Changelog

All notable changes to Downloads Janitor are documented here, newest first. This file is bundled into the app: open **Changelog** in the sidebar (or press `F1`) to read it any time. Release pages: [GitHub Releases](https://github.com/HrazHub/downloads-janitor/releases).

## [2.0.1] - 2026-12-28

A small "maintenance gate" release: while the next big version is being prepared, every copy of v2.0.1 shows a friendly full-window **Under maintenance** notice instead of the workspace. No files, settings or undo history are touched.

### Added

- **Under-maintenance screen** — when the repository's `maintenance.json` has `"active": true`, the Aurora workspace is replaced by a full-window notice with the headline, message, expected return (*Back soon*) and the last-updated date. Updates to the notice appear live without releasing a new build.
- **Remote switch with automatic refresh** — the app checks the notice at startup and every 30 seconds while maintenance is on (every 5 minutes otherwise). Setting `"active": false` in `maintenance.json` returns open apps to the normal workspace on their own, with no new download needed. The notice can also be edited remotely at any time (headline, message, ETA, updated date).
- **Still able to update** — the maintenance screen has *Check status now*, *Check for updates* and *Changelog* controls, and when a newer release exists it offers *Install update* / *What's new* right on the screen. This means users can update straight from maintenance to the next big version when it ships.
- **Restart-safe and offline-friendly** — the last active notice is cached in the app data folder, so restarting during maintenance keeps showing the screen immediately while refreshing in the background. If the status can't be reached, the app fails open and keeps working normally; a cache older than 24 hours is ignored so an offline install can never be stuck in maintenance forever.
- **`JANITOR_MAINTENANCE_URL` override** — point the check at another URL (or a `file://` path) for testing. Source checkouts skip the remote check unless this override is set, so local development stays friction-free.

### Changed

- **Upgrade pop-up during maintenance** — after updating to this release, the last-run version is still recorded, but the *What's new* window waits until maintenance is over instead of popping up over the maintenance screen. The changelog is still available from the screen and with `F1`.
- **Auto-scan waits for the status check** — if *Auto-scan that folder on launch* is enabled, the startup scan waits for the quick maintenance check and is skipped while maintenance is active.

## [2.0.0] - 2026-12-28

The big one: a brand-new **Aurora** workspace with four pages, two themes and a dedicated home for duplicates and history. Every move is still a move — nothing is deleted, nothing is overwritten, and undo is one click away.

### Added

- **New Aurora interface** — a dark navigation sidebar with four pages: *Organize*, *Duplicates*, *History* and *Settings*. The Organize page now has a folder card, live stat tiles (files scanned, planned moves, duplicates, space to move), a searchable and sortable plan table, a *Plan breakdown* panel with destination bars, and a bottom action bar for Apply, Open folder and Undo.
- **Daylight and Midnight themes** — pick a light palette (*Daylight*) or a low-glare dark palette (*Midnight*) on the Settings page. Changes apply immediately across every page, the plan table and the changelog window, and the choice is remembered in `ui_state.json`.
- **Duplicate studio page** — exact copies are grouped by the file that is kept. Each group shows its keeper, the copies to set aside, combined size and destination. *Set aside duplicates* applies just the duplicate rows from the current plan, leaving your ticked or unticked choices in Organize untouched.
- **Activity history page** — every applied run is listed newest first with when it ran, its folder, move count, size and status. Selecting a run shows each move (source → destination and whether it was organized or set aside), and *Undo latest run* restores it from the same page.
- **Settings page** — theme previews, *Compact table rows*, *Check for updates on startup*, *Remember my last folder*, *Auto-scan that folder on launch*, shortcuts for opening the app data and update cache folders, version/About details and a keyboard shortcut cheat sheet.
- **Plan filters and group modes** — *File type* and *Month (YYYY-MM)* are now pill controls on the folder card; *All*, *Moves* and *Duplicates* filter chips show live counts next to the search box.
- **More shortcuts** — `F5` scans, `Ctrl+F` jumps to search, `Ctrl+Enter` applies the selected moves, `Alt+1`…`Alt+4` switch pages, and `F1` opens the changelog. Buttons are reachable with Tab and activate with Enter or Space.
- **Duplicate keeper metadata** — `PlanItem` and scan results now record which file is kept for each duplicate group (`keeper`), so the interface can group copies without re-hashing. `core.duplicate_groups()` and `core.history()` expose this safely to the UI.

### Changed

- **Sidebar navigation and status** — the old top header is replaced by the sidebar brand, page list, update link, Changelog link and an offline/moves-only badge. The update banner still appears above the content when a release is ready, and *What's new* still opens automatically on the first launch after an update, now styled with the active theme.
- **Plan summary and tables** — stat tiles, the selection counter, the breakdown panel and the Duplicates button label all update as rows are ticked. The plan table keeps chunked rendering for large folders, fits more columns on screen, and scrolls horizontally when needed; compact rows switch between 36 px and 30 px.
- **Settings persistence** — `janitor/prefs.py` gains `get_setting`, `set_setting` and `load_settings` over the existing `ui_state.json`. Invalid themes or group modes fall back to defaults, flags are normalised to booleans, unknown keys and the last-run version are preserved, and writes stay best-effort and offline.
- **History and undo are journal-safe** — the journal format is unchanged apart from adding a run `id` and keeper data; older journals and plan files without those fields still load, and corrupt or missing journals simply yield no history.
- **Theme-aware changelog** — the *Changelog* / *What's new* window uses the active palette and the same inline styling as before, with its header now pointing at the sidebar link.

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
