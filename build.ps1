# Builds dist\DownloadsJanitor.exe (single-file Windows app).
# Usage:  .\build.ps1          (skips icon regeneration if assets\janitor.ico exists)
#         .\build.ps1 -Icon    (also re-renders the icon first)

param([switch]$Icon)

# Native tools print progress to stderr, which PowerShell 5.1 would treat as a
# fatal error under "Stop"; success is checked via $LASTEXITCODE instead.
$ErrorActionPreference = "Continue"
$root = $PSScriptRoot
$iconPath = Join-Path $root "assets\janitor.ico"
Set-Location -Path $root

if ($Icon -or -not (Test-Path "assets\janitor.ico")) {
    python assets\make_icon.py
    if ($LASTEXITCODE -ne 0) { throw "Icon generation failed" }
}

python -m PyInstaller `
    --noconfirm --clean --onefile --windowed `
    --name "DownloadsJanitor" `
    --icon $iconPath `
    --add-data "$iconPath;assets" `
    --add-data "$root\CHANGELOG.md;." `
    --version-file (Join-Path $root "version_info.txt") `
    --specpath (Join-Path $root "build") --workpath (Join-Path $root "build\work") --distpath (Join-Path $root "dist") `
    --exclude-module "unittest" `
    --exclude-module "pydoc" `
    --exclude-module "tkinter.test" `
    main.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed" }

Remove-Item -Recurse -Force "build" -ErrorAction SilentlyContinue

$exe = Get-Item "dist\DownloadsJanitor.exe"
"Built {0} ({1:N1} MB)" -f $exe.FullName, ($exe.Length / 1MB)
