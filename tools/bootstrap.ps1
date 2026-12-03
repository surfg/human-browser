# Windows PowerShell 5.1+. Installation is confined to this checkout.
param([switch]$DryRun, [switch]$PrepareOnly)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$hbRoot = Split-Path -Parent $PSScriptRoot
$hbUvVersion = '0.13.10'
$hbPythonVersion = '3.12.13'
$hbArchitecture = $env:PROCESSOR_ARCHITECTURE
if ($env:PROCESSOR_ARCHITEW6432) { $hbArchitecture = $env:PROCESSOR_ARCHITEW6432 }
switch ($hbArchitecture.ToUpperInvariant()) {
    'AMD64' { $hbTarget = 'x86_64' }
    'ARM64' { $hbTarget = 'aarch64' }
    default { throw 'Human Browser supports 64-bit Windows on x64 or ARM64.' }
}
$hbAsset = "uv-$hbTarget-pc-windows-msvc.zip"
$hbChecksumLines = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'uv-checksums.txt')
$hbChecksumLine = @($hbChecksumLines | Where-Object { ($_ -split '\s+')[1] -eq $hbAsset })
if ($hbChecksumLine.Count -ne 1) { throw 'Missing installer checksum.' }
$hbExpected = ($hbChecksumLine[0] -split '\s+')[0]
if ($hbExpected -notmatch '^[a-f0-9]{64}$') { throw 'Invalid installer checksum.' }
$hbPythonRequest = "cpython-$hbPythonVersion-windows-$hbTarget-none"
if ($DryRun) {
    Write-Host "Platform: Windows $hbTarget"
    Write-Host "Verified installer: $hbAsset"
    Write-Host "Python: $hbPythonRequest"
    Write-Host 'Environment: .venv; runtime/cache: .tools; next: local graphical setup'
    exit 0
}
Set-Location -LiteralPath $hbRoot
$hbTools = Join-Path $hbRoot '.tools'
New-Item -ItemType Directory -Force -Path $hbTools | Out-Null
$hbLock = $null
try {
    $hbLock = [IO.File]::Open((Join-Path $hbTools 'bootstrap.lock'), [IO.FileMode]::OpenOrCreate, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
} catch { throw 'Setup is already running. Please wait for that window.' }
try {
    $hbUvDir = Join-Path $hbTools "uv-$hbUvVersion"
    $hbUv = Join-Path $hbUvDir 'uv.exe'
    if (-not (Test-Path -LiteralPath $hbUv)) {
        Write-Host 'Human Browser: downloading a verified local setup tool...'
        $hbTemporary = Join-Path $hbTools ('download.' + [Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $hbTemporary | Out-Null
        try {
            $hbArchive = Join-Path $hbTemporary $hbAsset
            Invoke-WebRequest -UseBasicParsing -Uri "https://github.com/astral-sh/uv/releases/download/$hbUvVersion/$hbAsset" -OutFile $hbArchive
            $hbActual = (Get-FileHash -LiteralPath $hbArchive -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($hbActual -ne $hbExpected) { throw 'Checksum mismatch. Download was not executed.' }
            $hbUnpacked = Join-Path $hbTemporary 'unpacked'
            Expand-Archive -LiteralPath $hbArchive -DestinationPath $hbUnpacked
            $hbBinary = Get-ChildItem -LiteralPath $hbUnpacked -Recurse -File -Filter 'uv.exe' | Select-Object -First 1
            if ($null -eq $hbBinary) { throw 'Setup tool missing from archive.' }
            New-Item -ItemType Directory -Force -Path $hbUvDir | Out-Null
            Copy-Item -LiteralPath $hbBinary.FullName -Destination "$hbUv.pending"
            Move-Item -LiteralPath "$hbUv.pending" -Destination $hbUv -Force
        } finally { Remove-Item -LiteralPath $hbTemporary -Recurse -Force }
    }
    $env:UV_CACHE_DIR = Join-Path $hbTools 'cache'
    $env:UV_PYTHON_INSTALL_DIR = Join-Path $hbTools 'python'
    $env:UV_PROJECT_ENVIRONMENT = Join-Path $hbRoot '.venv'
    $env:UV_NO_MODIFY_PATH = '1'
    Write-Host 'Human Browser: preparing a private Python and project environment...'
    & $hbUv sync --locked --python $hbPythonRequest --managed-python --no-dev --no-default-groups
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the project environment.' }
    $hbPython = Join-Path $hbRoot '.venv\Scripts\python.exe'
    if ($PrepareOnly) { Write-Host 'Environment ready.'; exit 0 }
    Write-Host 'Human Browser: opening the setup window...'
    $hbLog = Join-Path $hbTools 'onboarding.log'
    $hbLogError = Join-Path $hbTools 'onboarding-error.log'
    $hbProcess = Start-Process -FilePath $hbPython -ArgumentList @('-m', 'human_browser', 'gui') -WorkingDirectory $hbRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput $hbLog -RedirectStandardError $hbLogError
    Start-Sleep -Seconds 1
    if ($hbProcess.HasExited -and $hbProcess.ExitCode -ne 0) { throw 'Could not open setup. See .tools/onboarding-error.log.' }
    Write-Host 'The setup window is open. You can close this installer window.'
} finally { if ($null -ne $hbLock) { $hbLock.Dispose() } }
