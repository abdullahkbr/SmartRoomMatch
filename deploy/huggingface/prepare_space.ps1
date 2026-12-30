# Builds the folder that is pushed to a Hugging Face Docker Space.
# Run from anywhere:  powershell -ExecutionPolicy Bypass -File deploy\huggingface\prepare_space.ps1
# Output: a folder called roomfit-space next to the repository. Nothing in the repository is changed.
$ErrorActionPreference = "Stop"

$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$out  = Join-Path (Split-Path $repo -Parent) "roomfit-space"

if (Test-Path $out) {
    Write-Host "Removing the old build folder: $out"
    Remove-Item $out -Recurse -Force
}
New-Item -ItemType Directory -Path $out | Out-Null

Copy-Item (Join-Path $PSScriptRoot "Dockerfile") $out
Copy-Item (Join-Path $PSScriptRoot "SPACE_README.md") (Join-Path $out "README.md")

function Copy-Tree($from, $to, $excludeDirs, $excludeFiles) {
    robocopy $from $to /E /NFL /NDL /NJH /NJS /NP /XD $excludeDirs /XF $excludeFiles | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE) for $from" }
}

# Backend: code, manifests, CLIP cache and YOLO weights. Not included: venv, .env, tests,
# user uploads, backups, dataset caches and logs.
Copy-Tree (Join-Path $repo "backend") (Join-Path $out "backend") `
    @("venv", "__pycache__", ".pytest_cache", "logs", "uploads", "processed", "backups", "originals", "metadata", "tests", "tools", "scripts", "debug") `
    @(".env", "*.log", "*.pyc", "*.pth")

# Website assets the backend reads (thumbnails, data, plain images). The 3D models (.glb)
# are left out; the Space cannot hold them and the backend runs without them.
Copy-Tree (Join-Path $repo "frontend\assets") (Join-Path $out "frontend\assets") `
    @("models", "models-abo", "v2") `
    @("*.glb", "*.gltf", "*.bin")

$bytes = (Get-ChildItem $out -Recurse -File | Measure-Object Length -Sum).Sum
"{0:N0} files, {1:N0} MB in {2}" -f (Get-ChildItem $out -Recurse -File).Count, ($bytes / 1MB), $out

$envFile = Join-Path $out "backend\.env"
if (Test-Path $envFile) { throw ".env ended up in the Space folder, stop." }
$big = Get-ChildItem $out -Recurse -File | Where-Object { $_.Length -gt 10MB }
if ($big) { Write-Warning "Files over 10 MB (Hugging Face needs git-xet or LFS for them):"; $big | ForEach-Object { "  $($_.FullName)  $([math]::Round($_.Length/1MB,1)) MB" } }
Write-Host "Done. Next: follow deploy\huggingface\README.md"
