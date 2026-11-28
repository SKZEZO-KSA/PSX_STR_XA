param([string]$Python = '', [string]$Zig = '')
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$tools = Join-Path $root '.build-tools'
New-Item -ItemType Directory -Force -Path $tools | Out-Null
if (!$Python) {
    $pythonHome = Join-Path $tools 'Python311-x86'
    $Python = Join-Path $pythonHome 'python.exe'
    if (!(Test-Path -LiteralPath $Python)) {
        $installer = Join-Path $tools 'python-3.11.9-x86.exe'
        Invoke-WebRequest 'https://www.python.org/ftp/python/3.11.9/python-3.11.9.exe' -OutFile $installer
        $signature = Get-AuthenticodeSignature -LiteralPath $installer
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Python Software Foundation') {
            throw 'Python installer signature verification failed.'
        }
        $installArgs = @('/quiet', 'InstallAllUsers=0', "TargetDir=`"$pythonHome`"", 'Include_launcher=0', 'Include_test=0', 'Include_doc=0', 'Include_pip=1', 'Include_tcltk=1', 'PrependPath=0', 'AssociateFiles=0', 'Shortcuts=0')
        $process = Start-Process -FilePath $installer -ArgumentList $installArgs -WindowStyle Hidden -Wait -PassThru
        if ($process.ExitCode -notin @(0,3010)) { throw "Python installation failed: $($process.ExitCode)" }
    }
}
$platform = & $Python -c 'import sysconfig; print(sysconfig.get_platform())'
if ($LASTEXITCODE -ne 0 -or $platform -ne 'win32') { throw 'A 32-bit Windows Python interpreter is required.' }
if (!$Zig) {
    $Zig = Join-Path $tools 'zig-windows-x86_64-0.13.0/zig.exe'
    if (!(Test-Path -LiteralPath $Zig)) {
        if (![Environment]::Is64BitOperatingSystem) { throw 'Pass -Zig with a compatible Zig compiler on a 32-bit build host.' }
        $archive = Join-Path $tools 'zig.zip'
        $index = Invoke-RestMethod 'https://ziglang.org/download/index.json'
        $package = $index.'0.13.0'.'x86_64-windows'
        if (!$package -or $package.tarball -notlike 'https://ziglang.org/*') { throw 'Invalid Zig download metadata.' }
        Invoke-WebRequest $package.tarball -OutFile $archive
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $package.shasum) { throw 'Zig checksum verification failed.' }
        Expand-Archive -LiteralPath $archive -DestinationPath $tools -Force
    }
}
& $Python -m pip install -r (Join-Path $root 'source/requirements.txt') 'PyInstaller==6.21.0'
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
$build = Join-Path $root '.build-cache/x86'
$stage = Join-Path $root '.build-output/x86'
New-Item -ItemType Directory -Force -Path $build,$stage | Out-Null
$codec = Join-Path $build 'mdec_native.dll'
$oldCache = $env:ZIG_GLOBAL_CACHE_DIR
$oldCodec = $env:STR_STUDIO_MDEC_DLL
$oldName = $env:STR_STUDIO_BUILD_NAME
try {
    $env:ZIG_GLOBAL_CACHE_DIR = Join-Path $tools 'zig-cache'
    & $Zig cc -target x86-windows-gnu -std=c11 -O3 -shared (Join-Path $root 'source/mdec_native.c') -o $codec
    if ($LASTEXITCODE -ne 0) { throw '32-bit codec compilation failed.' }
    $env:STR_STUDIO_MDEC_DLL = $codec
    $env:STR_STUDIO_BUILD_NAME = 'PSX_STR_XA_x86'
    & $Python -m PyInstaller --noconfirm --log-level WARN --distpath $stage --workpath $build (Join-Path $root 'source/PSX_STR_XA.spec')
    if ($LASTEXITCODE -ne 0) { throw '32-bit EXE packaging failed.' }
    $target = Join-Path $root 'PSX_STR_XA_x86.exe'
    Copy-Item -LiteralPath (Join-Path $stage 'PSX_STR_XA_x86.exe') -Destination $target -Force
    Write-Output $target
} finally {
    $env:ZIG_GLOBAL_CACHE_DIR = $oldCache
    $env:STR_STUDIO_MDEC_DLL = $oldCodec
    $env:STR_STUDIO_BUILD_NAME = $oldName
}
