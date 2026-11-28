param(
    [string]$Python = "python",
    [string]$Compiler = "gcc",
    [switch]$UseExistingCodec
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$source = Join-Path $root "source"
$pythonExe = (Get-Command $Python -ErrorAction Stop).Source
$platform = & $pythonExe -c "import sysconfig; print(sysconfig.get_platform())"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$architecture = switch ($platform) {
    "win32" { "x86" }
    "win-amd64" { "x64" }
    "win-arm64" { "arm64" }
    default { throw "Unsupported Python build platform: $platform" }
}

$build = Join-Path $root ".build-cache/$architecture"
$stage = Join-Path $root ".build-output/$architecture"
New-Item -ItemType Directory -Force -Path $build,$stage | Out-Null
$codec = Join-Path $build "mdec_native.dll"
if ($UseExistingCodec) {
    $codec = Join-Path $source "mdec_native.dll"
} else {
    & $Compiler -std=c11 -O3 -shared -static-libgcc -Wall -Wextra (Join-Path $source "mdec_native.c") -o $codec
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

$name = if ($architecture -eq "x64") { "PSX_STR_XA" } else { "PSX_STR_XA_$architecture" }
$previousCodec = $env:STR_STUDIO_MDEC_DLL
$previousName = $env:STR_STUDIO_BUILD_NAME
$previousPath = $env:Path
try {
    $env:STR_STUDIO_MDEC_DLL = $codec
    $env:STR_STUDIO_BUILD_NAME = $name
    $env:Path = "$(Split-Path $pythonExe);$($env:SystemRoot)\System32;$($env:SystemRoot)"
    & $pythonExe -m PyInstaller --noconfirm --log-level WARN --distpath $stage --workpath $build (Join-Path $source "PSX_STR_XA.spec")
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    $env:STR_STUDIO_MDEC_DLL = $previousCodec
    $env:STR_STUDIO_BUILD_NAME = $previousName
    $env:Path = $previousPath
}

$destination = Join-Path $root "$name.exe"
$candidate = Join-Path $stage "$name.exe"
if ($PSVersionTable.PSEdition -eq 'Core') {
    [System.IO.File]::Move($candidate, $destination, $true)
} elseif (Test-Path -LiteralPath $destination) {
    $backup = Join-Path $stage ([guid]::NewGuid().ToString() + ".bak")
    [System.IO.File]::Replace($candidate, $destination, $backup)
    Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue
} else {
    [System.IO.File]::Move($candidate, $destination)
}
Write-Output $destination
