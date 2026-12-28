# Downloads Janitor

[![CI](https://github.com/HrazHub/downloads-janitor/actions/workflows/ci.yml/badge.svg)](https://github.com/HrazHub/downloads-janitor/actions/workflows/ci.yml)
[![Latest release](https://img.shields.io/github/v/release/HrazHub/downloads-janitor)](https://github.com/HrazHub/downloads-janitor/releases/latest)

A tiny offline Windows desktop app (single `.exe`, no installer, no Python needed) that tidies a folder — usually **Downloads** — without ever deleting or overwriting anything. Version 2.0 adds the **Aurora** workspace: a sidebar with **Organize**, **Duplicates**, **History** and **Settings**, plus Daylight and Midnight themes. It updates itself from GitHub Releases.

> **Download:** grab `DownloadsJanitor.exe` from the [latest release](https://github.com/HrazHub/downloads-janitor/releases/latest) and double-click it.

## What it does

1. **Preview first.** Pick a folder on the **Organize** page and hit *Scan folder* (or press `F5`). You get stat tiles, a *Plan breakdown* panel and a table of every planned move — nothing on disk changes yet.
2. **Sort by type — or by month.** Choose *File type* or *Month (YYYY-MM)* on the folder card. Files sitting directly in the chosen folder are filed into category sub-folders:

   | Folder | Extensions (examples) |
   | --- | --- |
   | `Images` | jpg, jpeg, png, gif, bmp, webp, svg, heic, avif, psd, raw, … |
   | `Documents` | pdf, doc(x), xls(x), ppt(x), txt, md, csv, epub, … |
   | `Videos` | mp4, mkv, avi, mov, wmv, webm, m4v, … |
   | `Audio` | mp3, wav, flac, aac, ogg, m4a, opus, … |
   | `Archives` | zip, rar, 7z, tar, gz, xz, iso, … |
   | `Installers` | exe, msi, msix, appx |
   | `Code` | py, js, ts, json, html, css, c, cpp, java, cs, go, rs, sh, ps1, yml, … |

   Files with unknown extensions stay exactly where they are. Prefer date folders? Pick **Month (YYYY-MM)** before scanning and every file is filed into a `YYYY-MM` folder based on when it was last modified (unknown extensions are filed too; exact duplicates still go to `_Duplicates\`). The grouping mode is remembered next time.
3. **Set aside exact duplicates — and inspect them.** Files with identical content (SHA-256 match, same size) are moved to `_Duplicates\`. The earliest-modified copy is kept and filed normally. The **Duplicates** page groups exact copies by their keeper, shows how much space they take, and has a *Set aside duplicates* button that applies only the duplicate rows currently ticked in Organize. Copies are never deleted.
4. **Pick and choose.** Click a checkbox (or double-click a row, or press Space) to exclude anything you want left alone. *Select all* / *Select none*, the **All / Moves / Duplicates** filter chips (with live counts) and the **Search** box (`Ctrl+F`) narrow a big plan; multiple words must all match, e.g. `photo duplicate`, and `Esc` clears it. Click a column heading to sort by action, file, category, destination or size (click again to reverse, a third time to restore the default order). Stat tiles and the breakdown update as you tick rows.
5. **Apply — and undo in one click.** Every applied run is journaled. *Undo last run* moves the files back and removes folders it created if they are empty. The **History** page lists your last 20 runs newest first; select one to see each source → destination move, and undo the latest run from there or from Organize.
6. **Make it yours.** The **Settings** page has *Daylight* and *Midnight* theme previews (applied instantly and remembered), *Compact table rows*, *Check for updates on startup*, *Remember my last folder*, *Auto-scan that folder on launch*, shortcuts to the app data and update cache folders, About details and a shortcut cheat sheet.
7. **Read the changelog in the app.** Click **Changelog** in the sidebar (or press `F1`) to open a scrollable, theme-aware window with release notes for every version, offline — the version you're running is marked *installed*. After a self-update installs and restarts, this window opens automatically as *What's new*.

## Automatic updates

The app keeps itself current using public GitHub Releases — no accounts, tokens, or servers involved.

- **On startup** it quietly asks `https://api.github.com/repos/HrazHub/downloads-janitor/releases/latest` whether a newer version exists. Offline? It just carries on, silently. You can turn the startup check off in **Settings → Behavior** and still check manually any time.
- When a newer release is published, an **update banner** appears above the page ("Update available — Downloads Janitor vX.Y.Z is ready to install"), and the sidebar link changes from `vX.Y.Z · Check for updates` to `vX.Y.Z → vA.B.C available`.
- Clicking **Install update** (or the sidebar link, or *Check for updates* on the Settings page) shows the release notes and asks for confirmation.
- The app downloads the `DownloadsJanitor.exe` asset from the release, verifies its size and **SHA-256 digest** (the digest recorded by GitHub for the asset), then hands off to a small hidden PowerShell helper.
- The app exits, the helper waits for the running exe to be released, copies the new exe over it (with retries), and relaunches it. Your files and undo history are untouched.
- On the first launch of a newly installed version, the app notices the version changed (it stores the last-run version in `%APPDATA%\DownloadsJanitor\ui_state.json`) and opens the in-app changelog as **What's new**, showing which version you updated from.
- Before starting that relaunch, the helper removes PyInstaller's one-file bootstrap variables (`_PYI_*`, `_MEIPASS*`), and builds from v1.0.3 use a private `_DJN_*` prefix instead — so the new exe always unpacks its own files rather than inheriting a stale `_MEI…` temp path from the old process.
- Downloads are cached in `%TEMP%\DownloadsJanitor\updates\` (override with `JANITOR_UPDATE_DIR`), so a retry reuses an already verified download. A bad checksum is rejected and discarded.
- Updates are only installed by the packaged `.exe`; a source checkout shows the banner and notes but won't try to replace itself.
- Update checks run only when you open the app (if enabled in Settings) or when you click the link — never in the background while it's closed.

## Maintenance screen (v2.0.1+)

While a big release is being built, the app can show a full-window **Under maintenance** notice instead of the workspace. The switch is the tiny [`maintenance.json`](maintenance.json) file at the root of the repository:

```json
{
  "active": true,
  "headline": "Something big is on the way.",
  "message": "We're preparing the biggest Downloads Janitor update yet — bigger than v2.0.0. ...",
  "eta": "Back soon",
  "updated": "2026-12-28"
}
```

- **How it works** — packaged builds fetch `maintenance.json` from `main` at startup and periodically while open (every 30 seconds while maintenance is on, every 5 minutes otherwise). When `"active"` is the JSON boolean `true`, the workspace is replaced by the maintenance screen.
- **Updating the notice** — edit `headline`, `message`, `eta` and `updated` on `main`; open apps pick up the change on the next check. Set `"active": false` to end maintenance: screens close on their own within about 30 seconds and the workspace returns — no new release needed.
- **Still usable for updates** — the screen shows *Check status now*, *Check for updates* and *Changelog* (`F1`), and if a newer release exists it offers *Install update* and *What's new* right on the screen. You can update directly from maintenance to the next big version.
- **Restart-safe** — the last active notice is cached in `maintenance_cache.json` in the app data folder (`%APPDATA%\DownloadsJanitor\`), so restarting during maintenance shows the screen immediately while refreshing live status.
- **Offline-first / fail-open** — if the status file can't be reached, is malformed, or there is no cached notice, the app works normally. Cached notices expire after 24 hours, so an offline install can never be stuck in maintenance. Notice text is clamped (headline 100 chars, message 900 chars, ETA 60) and the download is capped at 16 KB.
- **Testing** — set `JANITOR_MAINTENANCE_URL` to another URL (or a `file://` path) to point the check elsewhere. Source checkouts skip the remote check unless that override is set, so running from source never locks you out. Packaged builds check the repository file (or the override) always.

## Safety rules

- **Moves only** — there is no delete function anywhere in the app.
- **Never overwrites** — if the destination name already exists (or appeared after scanning), the file gets a ` (1)`, ` (2)`, … suffix instead.
- **Top level only** — sub-folders in the chosen folder (including ones from earlier runs) are never scanned or touched.
- **Skips hidden/system junk** — dot-files, `desktop.ini`, `Thumbs.db` are ignored.
- **Refuses dangerous targets** — drive roots and the Windows directory can't be scanned.
- **Undo is careful** — if you created a new file with the same name as something being restored, that restore is skipped (not overwritten), reported, and kept so you can retry after fixing the conflict.

The undo journal lives at `%APPDATA%\DownloadsJanitor\journal.json` (last 20 runs); your theme, toggles, last folder and last-run version are kept next to it in `ui_state.json`. Invalid settings fall back to defaults and unknown keys are preserved. Both folders can be moved with the `JANITOR_DATA_DIR` environment variable, and deleting `ui_state.json` is harmless (the next launch simply records the version and starts with Daylight defaults).

## Keyboard shortcuts

| Key | Action |
| --- | --- |
| `F5` / `Enter` in the folder box | Scan |
| `Space` | Toggle the selected row(s) in the plan table |
| `Ctrl+A` | Select all rows (when the plan table is focused) |
| `Ctrl+F` | Jump to the search box |
| `Esc` in the search box | Clear the search |
| `Ctrl+Enter` | Apply the selected moves |
| `Alt+1` … `Alt+4` | Switch to Organize, Duplicates, History, Settings |
| `F1` | Open the changelog |
| `Esc` in the changelog | Close the changelog window |
| Double-click a row / click its checkbox | Toggle that row |
| Click a column heading | Sort ascending → descending → default order |
| Tab / `Enter` or `Space` on a button | Move focus / activate |

On the Settings page the mouse wheel scrolls the panel when the window is short.

## Build from source

Requires Python 3.10+ with Tkinter and PyInstaller (`pip install pyinstaller==6.14.0`).

```powershell
.\build.ps1            # builds dist\DownloadsJanitor.exe using the existing icon
.\build.ps1 -Icon      # also re-renders assets\janitor.ico first
```

Output: a single ~10 MB `dist\DownloadsJanitor.exe` (one-file, windowed, with embedded icon and version info). Run `python main.py` to launch straight from source.

## Tests

```powershell
python -m unittest discover -s tests -v
```

113 unit tests cover categorization (including month grouping), duplicate grouping (including keeper metadata), name collisions, apply, partial failures, scan/apply progress, undo, undo conflicts, multi-run undo, saved-run history, corrupt-journal recovery, filter/kind-filter/sort view helpers, plan breakdown and formatting helpers, theme palettes and button colour coverage, changelog parsing and rendering spans, bundled-changelog/version consistency, persisted settings (defaults, sanitising, unknown-key preservation), last-run version tracking, version comparison, release parsing, download verification (checksum/size/interruption/caching), helper environment sanitization, the Windows install helper, and the build-time bootloader env-prefix patch.

## Releasing a new version

Releases are automated by GitHub Actions ([`.github/workflows/release.yml`](.github/workflows/release.yml)):

1. Bump `__version__` in `janitor/__init__.py` and the two version numbers in `version_info.txt` (e.g. `1.1.0`).
2. Add a section for the new version at the top of `CHANGELOG.md` (the in-app changelog is built from this file, and a unit test fails if its newest entry doesn't match `__version__`).
3. Add `release-notes/v1.1.0.md` with the highlights (also required by a unit test; this text becomes the GitHub release body and the update prompt's notes).
4. Commit, then tag and push:
   ```powershell
   git tag v1.1.0
   git push origin v1.1.0
   ```
5. The workflow runs the tests on Windows, builds `DownloadsJanitor.exe` (with `CHANGELOG.md` bundled in), writes `SHA256SUMS.txt`, and publishes the GitHub Release with both files attached.
6. Running copies of the app discover the new release on their next launch (or via *Check for updates*) and offer to install it; after the restart, they open *What's new* automatically.

Every push to `main` and every pull request runs tests and a build via [`.github/workflows/ci.yml`](.github/workflows/ci.yml) and uploads the exe as a build artifact.

## Project layout

```
main.py                         entry point for the exe
CHANGELOG.md                    release history bundled into the app's changelog window
janitor/__init__.py             version, app name, GitHub repo slug
janitor/core.py                 scanning, planning, apply/undo, journal, duplicate groups, history (UI-independent)
janitor/changelog.py            changelog loading, parsing and inline-markup helpers
janitor/prefs.py                settings and UI state in ui_state.json (theme, toggles, folder, last-run version)
janitor/updater.py              GitHub release check, verified download, Windows swap helper
janitor/gui.py                  Aurora shell: window, sidebar, update banner, changelog, event queue
janitor/ui_theme.py             Daylight/Midnight palettes, themed button, toggle, gradient bar, ttk styles
janitor/ui_view.py              pure view helpers: filtering, sorting, breakdown, formatting
janitor/ui_organize.py          Organize page: folder card, stats, plan table, filters, apply/undo flows
janitor/ui_duplicates.py        Duplicates page: keeper-grouped duplicate studio and set-aside action
janitor/ui_history.py           History page: saved runs, move details, undo latest run
janitor/ui_settings.py          Settings page: theme tiles, toggles, data folder, About, shortcuts, live rebuild
assets/make_icon.py             zero-dependency icon renderer (SDF + supersampling)
assets/janitor.ico              app icon (16–256 px)
assets/icon_preview.png         preview of the icon
tests/test_core.py              core unit tests (incl. duplicate groups and history)
tests/test_updater.py           updater unit tests (incl. live install-helper test on Windows)
tests/test_gui_view.py          filter/kind-filter/sort, breakdown, formatting and theme tests
tests/test_changelog.py         changelog parsing, markup spans, version consistency
tests/test_prefs.py             settings sanitising and last-run version tracking tests
tests/test_bootloader_patch.py  build-time bootloader env-prefix patch tests
tools/patch_bootloader.py       build step: renames PyInstaller's bootstrap env prefix in the exe
build.ps1                       one-command PyInstaller build
version_info.txt                Windows file properties for the exe
release-notes/                  release notes embedded into each GitHub release
.github/workflows/ci.yml        tests + build on pushes and PRs
.github/workflows/release.yml   tests + build + publish on v* tags
dist/DownloadsJanitor.exe       locally built app (not committed)
```

## How it works (short version)

- **Planning** reads the folder in one `os.scandir` pass (one stat per file, reused for size, duplicate keeper and month grouping), groups files by size, hashes only same-size candidates with SHA-256 via the C-level `file_digest` helper, and picks the keeper per duplicate group by earliest modified time. Destination paths are reserved while planning so two items can never claim the same name.
- **Rendering** inserts table rows in chunks of 200 and filters after a short typing pause, so even a plan with thousands of files keeps the window responsive. Scanning reports duplicate-hash progress, and applying reports moves as they complete. The Aurora shell is split into small mixins (Organize, Duplicates, History, Settings) over shared palette and view helpers, so a theme switch rebuilds the window from the new palette without restarting or losing the scan state.
- **Applying** re-validates every move at the moment it happens (source still exists, destination still inside the folder, destination free) and records successful moves as paths relative to the folder. One bad file doesn't stop the rest; failures are listed per file.
- **Undoing** pops the last run and walks the moves in reverse, cleaning up now-empty folders as it goes.
- **Updating** reads `/releases/latest`, ignores drafts/prereleases and releases without a `DownloadsJanitor.exe` asset, compares dotted versions, downloads to a temp folder, verifies size + SHA-256, then spawns a hidden PowerShell helper with PyInstaller's bootstrap environment variables stripped. The helper waits for the app's PID to exit, copies the new exe over the old one with retries, and restarts it. `build.ps1` also renames the PyInstaller bootloader's `_PYI_*` variables to `_DJN_*` in the built exe via `tools/patch_bootloader.py`, so a build launched with stale variables from an older version ignores them and extracts fresh. (Without both fixes the relaunched app can fail with "Failed to load Python DLL … python312.dll".)
- **Changelog** is plain `CHANGELOG.md` (Keep a Changelog style) bundled into the exe by PyInstaller. The app parses it into releases with `janitor/changelog.py` and renders it into a Tk `Text` widget with simple inline styling (bold, italic, code, links). `janitor/prefs.py` compares the running version with the last one stored in `ui_state.json`; if they differ, the changelog opens as *What's new* on launch.

## Notes

- Windows 10/11 (64-bit). The exe is unsigned, so SmartScreen may show a "Windows protected your PC" prompt on first run — choose **More info → Run anyway**.
- Because one-file PyInstaller apps unpack themselves at launch, the first window may take a second or two to appear.
- License: none declared yet — open an issue if you need one.
