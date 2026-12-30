# Builds the folder that is pushed to a Hugging Face Space.
#   Free CPU Space (Gradio SDK, default):  powershell -ExecutionPolicy Bypass -File deploy\huggingface\prepare_space.ps1
#   Docker Space (paid on some accounts):  ... prepare_space.ps1 -Mode docker
# Output: a folder called roomfit-space next to the repository. Nothing in the repository is changed.
param(
    [ValidateSet("gradio", "docker")]
    [string]$Mode = "gradio"
)
$ErrorActionPreference = "Stop"

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$out  = Join-Path (Split-Path $repo -Parent) "roomfit-space"

if (Test-Path $out) {
    Write-Host "Clearing the old build folder: $out"
    Get-ChildItem $out -Force | Remove-Item -Recurse -Force
} else {
    New-Item -ItemType Directory -Path $out | Out-Null
}

function Copy-Tree($from, $to, $excludeDirs, $excludeFiles) {
    robocopy $from $to /E /NFL /NDL /NJH /NJS /NP /XD $excludeDirs /XF $excludeFiles | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE) for $from" }
}

if ($Mode -eq "docker") {
    Copy-Item (Join-Path $PSScriptRoot "Dockerfile") $out
    Copy-Item (Join-Path $PSScriptRoot "SPACE_README.md") (Join-Path $out "README.md")
} else {
    Copy-Item (Join-Path $PSScriptRoot "space_app.py") $out
    Copy-Item (Join-Path $PSScriptRoot "packages.txt") $out
    Copy-Item (Join-Path $PSScriptRoot "SPACE_README_GRADIO.md") (Join-Path $out "README.md")
    # requirements.txt for the Space: the torch version ZeroGPU supports, then the backend's
    # packages minus the ones only used for tests, thumbnails and background removal.
    $lines = @("torch==2.8.0", "torchvision==0.23.0")
    $lines += Get-Content (Join-Path $repo "backend\requirements.txt") |
        Where-Object { $_.Trim() -and $_ -notmatch '^\s*#' -and $_ -notmatch '^(playwright|pytest|rembg)' }
    Set-Content -Path (Join-Path $out "requirements.txt") -Value $lines -Encoding ascii
}

# Backend: code, manifests, CLIP cache and YOLO weights. Not included: venv, .env, tests,
# user uploads, backups, dataset caches and logs.
Copy-Tree (Join-Path $repo "backend") (Join-Path $out "backend") `
    @("venv", "__pycache__", ".pytest_cache", "logs", "uploads", "processed", "backups", "originals", "metadata", "tests", "tools", "scripts", "debug") `
    @(".env", "*.log", "*.pyc", "*.pth")

# Website assets the backend reads (data, plain images). Thumbnails are only used by the seed step, which runs on the laptop. The 3D models (.glb)
# are left out; the Space cannot hold them and the backend runs without them.
Copy-Tree (Join-Path $repo "frontend\assets") (Join-Path $out "frontend\assets") `
    @("models", "models-abo", "v2", "thumbnails") `
    @("*.glb", "*.gltf", "*.bin")

# Hugging Face only accepts binary files (images, weights, caches) through Git LFS.
Copy-Item (Join-Path $PSScriptRoot "gitattributes.txt") (Join-Path $out ".gitattributes")

$bytes = (Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum).Sum
"{0} mode: {1:N0} files, {2:N0} MB in {3}" -f $Mode, (Get-ChildItem $out -Recurse -File).Count, ($bytes / 1MB), $out

$envFile = Join-Path $out "backend\.env"
if (Test-Path $envFile) { throw ".env ended up in the Space folder, stop." }
$big = Get-ChildItem $out -Recurse -File | Where-Object { $_.Length -gt 10MB }
if ($big) { Write-Warning "Files over 10 MB (Hugging Face needs git-xet or LFS for them):"; $big | ForEach-Object { "  $($_.FullName)  $([math]::Round($_.Length/1MB,1)) MB" } }
Write-Host "Done. Next: follow deploy\huggingface\README.md"
