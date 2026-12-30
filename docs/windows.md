# Windows에서 설치하기 (에이전트용)

PowerShell 5.1과 7에서 쓸 수 있는 명령입니다. [설치 절차](../SETUP.md)의 단계별 판단 기준과 금지 사항은 그대로 따르고 명령만 아래 것으로 바꾸세요. 관리자 권한은 필요 없습니다. WSL 안에서 작업 중이라면 Linux이므로 설치 절차의 `sh` 명령을 쓰세요.

## 1단계 · 내려받기

Git이 없어도 됩니다.

```powershell
$work = Join-Path $env:TEMP ("bmxv-" + [Guid]::NewGuid())
$null = New-Item -ItemType Directory $work
Invoke-WebRequest -UseBasicParsing https://github.com/agdal1125/BookmarXiv/archive/refs/heads/main.zip -OutFile "$work\main.zip"
Expand-Archive "$work\main.zip" $work
Set-Location "$work\BookmarXiv-main"
```

## 2단계 · 설치와 연결 확인

첫 줄은 데모까지, 나머지는 개인 보관함까지 요청받았을 때 씁니다. [설치 도우미](../scripts/bootstrap.ps1)는 x64와 ARM64용 공식 배포본을 SHA-256으로 검사해 `%USERPROFILE%\.local\bin`에 설치합니다. v0.4.0은 Windows를 지원하지 않아, 다음 릴리스 전까지 [설치 스크립트](../scripts/setup.ps1)는 내려받은 소스로 설치합니다.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1

powershell -NoProfile -ExecutionPolicy Bypass -File scripts\bootstrap.ps1 gh
$env:Path += ";$env:USERPROFILE\.local\bin"
gh api user --hostname github.com --jq .login
$login = 'GITHUB_LOGIN'
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1 -GitHub $login
```

이후 명령에서 쓸 함수입니다. 새 셸에서는 다시 정의하세요.

```powershell
$env:Path += ";$env:USERPROFILE\.local\bin"
$env:BMXV_BIN = "$(uv tool dir --bin)\bmxv.exe"
$env:BMXV_REPO = "$login/BookmarXiv-archive"
function bookmarxiv { & $env:BMXV_BIN --lang ko --repo $env:BMXV_REPO @args }
```

## 3단계 · 글 검토

PowerShell의 `|`와 `>`는 한글을 깨뜨릴 수 있습니다. 파일을 주고받을 때는 아래처럼 `cmd /c`를 쓰고, JSON 파일은 UTF-8로 저장하세요.

```powershell
$env:BMXV_DIR = Join-Path $env:TEMP ("bmxv-" + [Guid]::NewGuid())
$null = New-Item -ItemType Directory $env:BMXV_DIR
# %BMXV_DIR%\bmxv-bookmarks.json을 만든 뒤 실행하세요.
cmd /d /c '"%BMXV_BIN%" --lang ko --repo %BMXV_REPO% sync --request --capture "%BMXV_DIR%\bmxv-bookmarks.json" --page-size 5 > "%BMXV_DIR%\request.json"'
# 검토 결과를 %BMXV_DIR%\response.json에 쓴 뒤 실행하세요.
cmd /d /c '"%BMXV_BIN%" --lang ko --repo %BMXV_REPO% sync --apply --capture "%BMXV_DIR%\bmxv-bookmarks.json" --page-size 5 < "%BMXV_DIR%\response.json"'
```

## 4단계 · 다시 읽고 인계

2단계의 `bookmarxiv` 함수로 같은 명령을 실행하세요. npm으로 설치한 Claude Code나 Codex는 `bmxv claude`, `bmxv codex`로 열 수 없으니 `bookmarxiv skill install`로 연결하세요.
