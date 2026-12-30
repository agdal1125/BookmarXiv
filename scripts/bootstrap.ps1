# Fallback for a fresh Windows user account. Do not change the registry or shell profiles.
param([Parameter(Mandatory = $true)][ValidateSet('uv', 'gh')][string]$Tool)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$bin = Join-Path $env:USERPROFILE '.local\bin'
$target = Join-Path $bin "$Tool.exe"
if ((Get-Command $Tool -CommandType Application -ErrorAction SilentlyContinue) -or (Test-Path -LiteralPath $target)) { exit 0 }

$arch = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
# Update these SHA-256 values from the two official release checksum files.
$uv = 'https://github.com/astral-sh/uv/releases/download/0.14.0/uv-{0}-pc-windows-msvc.zip'
$gh = 'https://github.com/cli/cli/releases/download/v2.108.0/gh_2.108.0_windows_{0}.zip'
switch ("$Tool-$arch") {
    'uv-AMD64' { $url = $uv -f 'x86_64'; $digest = '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f' }
    'uv-ARM64' { $url = $uv -f 'aarch64'; $digest = '8499027486706f43a068b484e8ff22cc2eafe84d9207da46de848832544ff404' }
    'gh-AMD64' { $url = $gh -f 'amd64'; $digest = 'fbf16c540c4c167fd0b55da15e52cd62ee47a36bdb54e3092583699eff301ef7' }
    'gh-ARM64' { $url = $gh -f 'arm64'; $digest = 'b5c83ab9c836e89ebbe779902495565903b9eddf98688c7bf4af8898693c087e' }
    default { exit 1 }
}
$member = if ($Tool -eq 'uv') { 'uv.exe' } else { 'bin/gh.exe' }

$tmp = Join-Path $bin (".bmxv-$Tool." + [Guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Force -Path $tmp
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $download = Join-Path $tmp 'download.zip'
    Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $download -TimeoutSec 120
    # .NET calls work even when Windows PowerShell is started from PowerShell 7.
    $sha = [Security.Cryptography.SHA256]::Create()
    $actual = [BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($download))).Replace('-', '').ToLowerInvariant()
    if ($actual -ne $digest) { throw "SHA-256 mismatch for $Tool" }
    Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($download)
    try {
        $entry = $zip.GetEntry($member)
        if (-not $entry) { throw "$member is missing from the download" }
        [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, (Join-Path $tmp "$Tool.exe"))
    } finally { $zip.Dispose() }
    & (Join-Path $tmp "$Tool.exe") --version
    if ($LASTEXITCODE) { throw "$Tool did not start" }
    # Move never overwrites an existing install.
    [IO.File]::Move((Join-Path $tmp "$Tool.exe"), $target)
} finally {
    Remove-Item -LiteralPath $tmp -Recurse -Force
}
