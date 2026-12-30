# End-to-end check for Windows. Run only on a disposable machine: it installs bmxv for the current user.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$work = Join-Path ([IO.Path]::GetTempPath()) ('bmxv 테스트 ' + [Guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory $work
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false

function Assert($Condition, [string]$Message) {
    if (-not $Condition) { throw "FAILED: $Message" }
    "ok: $Message"
}

# A new user has neither uv nor gh, so hide any copy that the machine came with.
$env:Path = ($env:Path -split ';' | Where-Object {
    $_ -and -not (Test-Path (Join-Path $_ 'uv.exe')) -and -not (Test-Path (Join-Path $_ 'gh.exe'))
}) -join ';'
$shell = (Get-Process -Id $PID).Path

# Tool paths with a space and Korean letters are the hard case for quoting.
$env:UV_TOOL_DIR = Join-Path $work 'tools'
$env:UV_TOOL_BIN_DIR = Join-Path $work 'bin'
foreach ($attempt in 'first install', 'reuse') {
    $out = & $shell -NoProfile -ExecutionPolicy Bypass -File "$root/scripts/setup.ps1" | Out-String
    $out
    Assert ($LASTEXITCODE -eq 0 -and $out.Contains('가상 북마크 2번') -and $out.Contains('(MCP)')) "setup: $attempt"
}
& $shell -NoProfile -ExecutionPolicy Bypass -File "$root/scripts/bootstrap.ps1" gh
Assert ($LASTEXITCODE -eq 0 -and (Test-Path "$env:USERPROFILE/.local/bin/gh.exe")) 'GitHub CLI download'

$bmxv = Join-Path $env:UV_TOOL_BIN_DIR 'bmxv.exe'
$archive = Join-Path $work '보관함/archive.json'
& $bmxv --archive $archive init
& $bmxv --archive $archive import "$root/bmxv/example.json"
Assert ($LASTEXITCODE -eq 0) 'local archive'

# The byte-exact redirection that docs/windows.md gives for both PowerShell versions.
$env:BMXV_BIN = $bmxv
$env:BMXV_TEXT = Join-Path $work '글.txt'
$env:BMXV_CAPTURE = Join-Path $work '수집.json'
$env:BMXV_OUT = Join-Path $work '출력.json'
[IO.File]::WriteAllText($env:BMXV_TEXT, '한글 본문 🐶 “따옴표”')
cmd /d /c '"%BMXV_BIN%" clip https://x.com/writer/status/101 --account @reader --file "%BMXV_CAPTURE%" < "%BMXV_TEXT%"'
Assert ($LASTEXITCODE -eq 0) 'clip from a file'
cmd /d /c '"%BMXV_BIN%" capture "%BMXV_CAPTURE%" > "%BMXV_OUT%"'
Assert ([IO.File]::ReadAllText($env:BMXV_OUT).Contains('한글 본문 🐶 “따옴표”')) 'Korean and emoji survive redirection'

# Commands inside the generated skill, run by both shells that an assistant may use.
$env:CLAUDE_CONFIG_DIR = Join-Path $work 'claude'
& $bmxv --archive $archive skill install --app claude
$skill = [IO.File]::ReadAllText((Join-Path $env:CLAUDE_CONFIG_DIR 'skills/bookmarxiv/SKILL.md'))
$topics = [regex]::Match($skill, '(?m)^.* topics$').Value
Assert ($skill.Contains("PowerShell(& ") -and $skill.Contains('PowerShell에서는')) 'skill explains PowerShell'
Assert ((Invoke-Expression "& $topics") -contains 'rendering-stills') 'skill command in PowerShell'
$script = Join-Path $work 'topics.sh'
[IO.File]::WriteAllText($script, $topics + "`n")
Assert ((& "$env:ProgramFiles\Git\bin\bash.exe" $script) -contains 'rendering-stills') 'skill command in Git Bash'
