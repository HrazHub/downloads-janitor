"""Self-update support: check GitHub Releases, download, verify, swap, restart.

Only public, unauthenticated GitHub endpoints are used: the app asks
`/repos/<owner>/<repo>/releases/latest` for the newest published release and
looks for an asset named `DownloadsJanitor.exe`.

Installing an update while the app is running is done by a tiny PowerShell
helper: it waits for this process to exit, copies the downloaded exe over the
running one (retrying until Windows releases the file lock), and starts it
again. The helper script and its log live in the temp updates folder.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

from . import APP_NAME, GITHUB_REPO, UPDATE_ASSET_NAME, __version__

API_LATEST = "https://api.github.com/repos/{repo}/releases/latest"
RELEASES_PAGE = "https://github.com/{repo}/releases"
DOWNLOAD_CHUNK = 64 * 1024
DEFAULT_TIMEOUT = 15
# Keeps references to launched helper processes so they aren't garbage-collected mid-spawn.
_HELPER_PROCESSES: list[subprocess.Popen] = []

# PyInstaller one-file bootstrap variables (plus our renamed prefix, see
# tools/patch_bootloader.py). They must never reach an update helper or the
# relaunched app: a new exe that inherits a stale application-home directory
# skips extraction and fails with "Failed to load Python DLL ...".
BOOTSTRAP_ENV_PREFIXES = ("_PYI_", "_DJN_", "_MEIPASS")


def clean_bootstrap_env(env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Return a copy of ``env`` (default: ``os.environ``) without bootstrap variables."""
    source = os.environ if env is None else env
    return {name: value for name, value in source.items() if not name.upper().startswith(BOOTSTRAP_ENV_PREFIXES)}


class UpdateError(Exception):
    """A user-presentable failure while checking, downloading, or installing."""


@dataclass
class ReleaseAssetInfo:
    name: str
    size: int
    download_url: str
    digest: str | None = None


@dataclass
class UpdateInfo:
    version: str            # normalised, e.g. "1.1.0"
    tag: str                # e.g. "v1.1.0"
    notes: str
    page_url: str
    asset: ReleaseAssetInfo
    published_at: str = ""

    @property
    def download_url(self) -> str:
        return self.asset.download_url

    @property
    def size(self) -> int:
        return self.asset.size


# --------------------------------------------------------------------------
# Versions
# --------------------------------------------------------------------------


def parse_version(text: object) -> tuple[int, ...] | None:
    """'v1.2.3' / '1.2' / '2.0.0-beta.1' -> tuple of ints; None if not a version."""
    match = re.match(r"^\s*v?(\d+(?:\.\d+)*)", str(text or ""), re.IGNORECASE)
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _padded(a: tuple[int, ...], b: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    length = max(len(a), len(b))
    return a + (0,) * (length - len(a)), b + (0,) * (length - len(b))


def is_newer(candidate: object, current: object) -> bool:
    """True when `candidate` is a strictly newer version than `current`."""
    left, right = parse_version(candidate), parse_version(current)
    if left is None or right is None:
        return False
    left, right = _padded(left, right)
    return left > right


def normalized_version(text: object) -> str | None:
    parsed = parse_version(text)
    return ".".join(str(part) for part in parsed) if parsed else None


# --------------------------------------------------------------------------
# Environment helpers
# --------------------------------------------------------------------------


def is_frozen() -> bool:
    """True inside the packaged PyInstaller executable."""
    return bool(getattr(sys, "frozen", False))


def current_executable() -> Path | None:
    return Path(sys.executable) if is_frozen() else None


def updates_dir() -> Path:
    """Where downloaded installers and helper scripts are kept."""
    override = os.environ.get("JANITOR_UPDATE_DIR")
    base = Path(override) if override else Path(tempfile.gettempdir()) / APP_NAME / "updates"
    return base


def _user_agent() -> str:
    return f"DownloadsJanitor-Updater/{__version__}"


# --------------------------------------------------------------------------
# Checking
# --------------------------------------------------------------------------


def fetch_latest_release(
    repo: str = GITHUB_REPO,
    timeout: float = DEFAULT_TIMEOUT,
    opener: Callable = urllib.request.urlopen,
) -> dict:
    """Return the JSON of the latest published GitHub release."""
    if "/" not in repo or repo.count("/") != 1:
        raise UpdateError("No update repository is configured for this build.")
    request = urllib.request.Request(
        API_LATEST.format(repo=repo),
        headers={
            "User-Agent": _user_agent(),
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with opener(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("No published release was found on GitHub yet.") from exc
        if exc.code in (403, 429):
            raise UpdateError("GitHub's request limit was reached. Please try again a little later.") from exc
        raise UpdateError(f"GitHub returned an error (HTTP {exc.code}).") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError("Couldn't reach GitHub. Check your internet connection and try again.") from exc
    try:
        payload = json.loads(raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise UpdateError("GitHub sent a response the updater couldn't read.") from exc
    if not isinstance(payload, dict):
        raise UpdateError("GitHub sent a response the updater couldn't read.")
    return payload


def build_update_info(
    release: dict,
    *,
    current: str = __version__,
    repo: str = GITHUB_REPO,
    asset_name: str = UPDATE_ASSET_NAME,
) -> UpdateInfo | None:
    """Turn a release payload into UpdateInfo, or None when there's nothing to install."""
    if not isinstance(release, dict):
        return None
    if release.get("draft") or release.get("prerelease"):
        return None
    tag = str(release.get("tag_name") or "")
    version = normalized_version(tag)
    if version is None or not is_newer(version, current):
        return None

    assets = release.get("assets") or []
    chosen = None
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        if str(asset.get("name") or "").lower() == asset_name.lower():
            chosen = asset
            break
    if chosen is None:
        return None

    download_url = str(chosen.get("browser_download_url") or "")
    if not download_url.startswith("https://"):
        return None
    digest = chosen.get("digest")
    return UpdateInfo(
        version=version,
        tag=tag,
        notes=str(release.get("body") or "").strip(),
        page_url=str(release.get("html_url") or RELEASES_PAGE.format(repo=repo)),
        asset=ReleaseAssetInfo(
            name=str(chosen.get("name") or asset_name),
            size=int(chosen.get("size") or 0),
            download_url=download_url,
            digest=str(digest) if digest else None,
        ),
        published_at=str(release.get("published_at") or ""),
    )


def check_for_update(
    current: str = __version__,
    repo: str = GITHUB_REPO,
    *,
    opener: Callable = urllib.request.urlopen,
    asset_name: str = UPDATE_ASSET_NAME,
) -> UpdateInfo | None:
    """Return UpdateInfo when a newer installable release exists, else None.

    Raises UpdateError when the check itself fails (network, rate limit, ...).
    """
    release = fetch_latest_release(repo=repo, opener=opener)
    return build_update_info(release, current=current, repo=repo, asset_name=asset_name)


# --------------------------------------------------------------------------
# Downloading
# --------------------------------------------------------------------------


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(DOWNLOAD_CHUNK)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _expected_sha256(digest: str | None) -> str | None:
    if not digest:
        return None
    algo, _, value = digest.partition(":")
    if algo.lower() != "sha256" or not re.fullmatch(r"[0-9a-fA-F]{64}", value or ""):
        return None
    return value.lower()


def _verify_file(path: Path, info: UpdateInfo) -> str | None:
    """Return a problem description, or None when the file is intact."""
    if not path.is_file():
        return "the file is missing"
    actual_size = path.stat().st_size
    if info.size and actual_size != info.size:
        return f"size mismatch (expected {info.size} bytes, got {actual_size})"
    expected = _expected_sha256(info.asset.digest)
    if expected and _sha256_of(path) != expected:
        return "checksum mismatch"
    return None


def download_update(
    info: UpdateInfo,
    *,
    dest_dir: Path | None = None,
    progress: Callable[[int, int], None] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
    opener: Callable = urllib.request.urlopen,
) -> Path:
    """Download the release asset into the updates folder and verify it.

    A previously downloaded copy that still passes verification is reused.
    `progress(done_bytes, total_bytes)` is called as data arrives.
    """
    folder = Path(dest_dir) if dest_dir else updates_dir()
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise UpdateError(f"Couldn't create the update folder: {exc}") from exc

    safe_name = Path(info.asset.name).name or UPDATE_ASSET_NAME
    target = folder / safe_name

    if target.exists() and _verify_file(target, info) is None:
        if progress:
            progress(target.stat().st_size, info.size or target.stat().st_size)
        return target

    part = folder / f"{safe_name}.{uuid.uuid4().hex[:6]}.part"
    request = urllib.request.Request(info.download_url, headers={"User-Agent": _user_agent()})
    total = info.size or 0
    done = 0
    try:
        with opener(request, timeout=timeout) as response, open(part, "wb") as handle:
            while True:
                chunk = response.read(DOWNLOAD_CHUNK)
                if not chunk:
                    break
                handle.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total or done)
    except urllib.error.HTTPError as exc:
        part.unlink(missing_ok=True)
        raise UpdateError(f"The update download failed (HTTP {exc.code}).") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        part.unlink(missing_ok=True)
        raise UpdateError("The update download was interrupted. Check your connection and try again.") from exc

    problem = _verify_file(part, info)
    if problem:
        part.unlink(missing_ok=True)
        if "checksum" in problem:
            raise UpdateError("The downloaded update failed its integrity check and was discarded.")
        raise UpdateError("The update download was incomplete. Please try again.")
    try:
        os.replace(part, target)
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise UpdateError(f"Couldn't save the downloaded update: {exc}") from exc
    return target


# --------------------------------------------------------------------------
# Installing (Windows)
# --------------------------------------------------------------------------

_APPLY_SCRIPT = r"""param(
    [int]$WaitPid,
    [string]$Target,
    [string]$Source,
    [string]$Log,
    [switch]$NoLaunch
)
$ErrorActionPreference = 'SilentlyContinue'
# Do not pass the old app's PyInstaller bootstrap environment to the relaunched exe.
foreach ($item in @(Get-ChildItem Env:)) {
    if ($item.Name -match '^(_PYI_|_DJN_|_MEIPASS)') {
        Remove-Item -LiteralPath ("Env:" + $item.Name) -ErrorAction SilentlyContinue
    }
}
function Write-Log([string]$Message) {
    try { Add-Content -LiteralPath $Log -Value ("{0} {1}" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message) -Encoding UTF8 } catch { }
}
Write-Log "helper started; waiting for pid $WaitPid to exit"
for ($i = 0; $i -lt 150; $i++) {
    if (-not (Get-Process -Id $WaitPid -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 200
}
$replaced = $false
for ($i = 0; $i -lt 120; $i++) {
    try {
        Copy-Item -LiteralPath $Source -Destination $Target -Force -ErrorAction Stop
        $replaced = $true
        break
    } catch {
        Start-Sleep -Milliseconds 250
    }
}
if (-not $replaced) {
    Write-Log "FAILED: could not replace $Target"
    exit 1
}
$srcLen = (Get-Item -LiteralPath $Source).Length
$dstLen = (Get-Item -LiteralPath $Target).Length
if ($srcLen -ne $dstLen) {
    Write-Log "FAILED: size mismatch after copy ($srcLen vs $dstLen)"
    exit 1
}
Write-Log "replaced $Target ($dstLen bytes)"
Remove-Item -LiteralPath $Source -Force
Remove-Item -LiteralPath ($Target + '.old') -Force
if (-not $NoLaunch) {
    Start-Process -FilePath $Target
    Write-Log "relaunched $Target"
} else {
    Write-Log "NoLaunch set; not starting the app"
}
Remove-Item -LiteralPath $PSCommandPath -Force -ErrorAction SilentlyContinue
"""


def install_update(
    new_exe: Path,
    target_exe: Path,
    *,
    pid: int | None = None,
    launch: bool = True,
    workdir: Path | None = None,
) -> Path:
    """Start a detached helper that swaps `new_exe` over `target_exe` and relaunches it.

    The caller should exit right after this returns so the helper can take over.
    Returns the path of the helper script.
    """
    if os.name != "nt":
        raise UpdateError("Self-update is only supported on Windows.")

    new_exe = Path(new_exe)
    target_exe = Path(target_exe)
    if not new_exe.is_file():
        raise UpdateError("The downloaded update file is missing.")
    if not target_exe.parent.is_dir():
        raise UpdateError("The folder of the running app no longer exists.")

    folder = Path(workdir) if workdir else new_exe.parent
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / f"apply-update-{uuid.uuid4().hex[:8]}.ps1"
    log = folder / "update.log"
    try:
        script.write_text(_APPLY_SCRIPT, encoding="ascii")
    except OSError as exc:
        raise UpdateError(f"Couldn't prepare the update helper: {exc}") from exc

    args = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-WindowStyle",
        "Hidden",
        "-File",
        str(script),
        "-WaitPid",
        str(pid if pid is not None else os.getpid()),
        "-Target",
        str(target_exe),
        "-Source",
        str(new_exe),
        "-Log",
        str(log),
    ]
    if not launch:
        args.append("-NoLaunch")

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    try:
        helper = subprocess.Popen(
            args,
            creationflags=flags,
            env=clean_bootstrap_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
        _HELPER_PROCESSES.append(helper)
    except OSError as exc:
        script.unlink(missing_ok=True)
        raise UpdateError(f"Couldn't start the update helper: {exc}") from exc
    return script


def cleanup_stale_files(target_exe: Path | None = None) -> None:
    """Best-effort cleanup of old updater leftovers next to the running exe."""
    candidates: list[Path] = []
    if target_exe is not None:
        candidates.append(Path(target_exe).with_name(Path(target_exe).name + ".old"))
    for candidate in candidates:
        try:
            if candidate.is_file():
                candidate.unlink()
        except OSError:
            pass
