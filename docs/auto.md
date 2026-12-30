# 자동 수집: X에서 북마크만 누르면 끝

> v0.4.0 설치본에는 없는 기능입니다. 다음 릴리스 전에는 [개발 버전을 설치](../README.md#x-api)하세요. 그록봇을 쓴다면 이 연결 없이 [그록봇으로 모을](../README.md#grokbot) 수 있습니다.

처음 한 번 연결하면 6시간마다 새 북마크를 가져와 AI가 검토하고, 내 비공개 보관함에 저장합니다. 컴퓨터를 꺼도 GitHub에서 돌아갑니다.

```text
X에서 북마크 → GitHub Actions가 6시간마다 X 공식 API로 읽기 → Claude가 검토 → 비공개 보관함에 저장
```

## 준비할 것

| 연결 | 필요한 것 | 비용 |
| --- | --- | --- |
| GitHub | `gh auth login`을 마친 계정 | 비공개 저장소의 [Actions 사용량](https://docs.github.com/en/billing/concepts/product-billing/github-actions)에 포함 |
| X | [개발자 콘솔](https://console.x.com)의 내 앱과 API 크레딧 | 내 북마크 읽기 1건당 $0.001 ([X 요금표](https://docs.x.com/x-api/getting-started/pricing)) |
| 검토 AI | Claude Pro 이상 구독 또는 Anthropic API 키 | 내 Claude 사용 한도 또는 API 요금 |

X 아이디만으로는 연결할 수 없습니다. 북마크는 본인만 볼 수 있어 X 로그인 승인이 필요합니다. 글의 내용을 판단하는 AI 연결도 한 번 필요합니다.

X 앱은 이렇게 설정하세요. 이미 쓰는 앱이 있어도 됩니다.

- 종류는 **Native App**, 권한은 **Read**
- Callback URL은 `http://127.0.0.1:8765/callback`
- 콘솔에서 월 지출 한도를 정해 두면 안전합니다.

## 연결하기

본인 컴퓨터의 터미널에서 실행하세요. 브라우저가 있어야 합니다.

```sh
gh auth refresh -h github.com -s workflow
bmxv auto connect
```

1. X 앱의 **OAuth 2.0 Client ID**를 입력하고 브라우저에서 승인합니다.
2. 다른 터미널에서 `claude setup-token`을 실행하고, 나온 토큰을 붙여 넣습니다.

보관함이 없으면 만들고, 연결이 끝나면 첫 수집을 바로 시작합니다. 결과는 보관함의 **Actions** 탭과 `bmxv sync --status`에서 볼 수 있습니다.

## 동작 방식

- **시각**은 한국 시간 03:17, 09:17, 15:17, 21:17입니다. GitHub 사정에 따라 늦어질 수 있습니다.
- **한 번에 새 글 약 20개**를 검토합니다. 예전 북마크가 많으면 다음 실행에서 이어서 처리합니다. 새 글이 없으면 AI를 부르지 않습니다.
- **실패한 회차의 글은 다음에 다시 확인**합니다. 실행이 실패하면 GitHub 알림 설정에 따라 메일이 올 수 있습니다.
- **보류한 글**은 최대 세 번까지 검토합니다. 인용한 글은 본문을 함께 읽지만, 타래의 나머지 글은 읽지 못합니다.
- **필터링 규칙(`bmxv rules --set`)을 바꾸면** 기존 북마크도 새 규칙으로 다시 검토하므로 사용량이 늘어납니다.
- X에는 읽기 권한만 요청합니다. 글이나 북마크를 바꾸지 않습니다.

보관함의 Settings → Secrets and variables → Actions → Variables에서 `BMXV_LIMIT`(한 번에 검토할 글 수)과 `BMXV_MODEL`(Claude 모델, 기본 `sonnet`)을 바꿀 수 있습니다.

## 멈추기와 문제 해결

```sh
bmxv auto off   # 멈추기
bmxv auto on    # 다시 켜기
```

| 증상 | 할 일 |
| --- | --- |
| X 연결이 만료됐다는 안내 | `bmxv auto connect`를 다시 실행 |
| X 크레딧이 부족하다는 안내 | X 개발자 콘솔에서 충전 |
| 검토 프로그램 실패 | Claude 사용 한도를 확인하고, 토큰이 만료됐으면(발급 후 1년) 다시 연결 |
| BookmarXiv를 업데이트했을 때 | 자동 실행 코드는 연결 당시 버전에 고정되므로 다시 연결 |

완전히 끊으려면 `bmxv auto off` 후 X의 **설정 → 보안 → 앱 및 세션 → 연결된 앱**에서 앱을 해제하고, 보관함의 `BMXV_X_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` 시크릿과 `bmxv-auto` 브랜치를 삭제하세요.

## 토큰은 어디에 저장되나요?

- Claude 토큰과 암호화 키는 내 비공개 보관함의 GitHub Actions 시크릿에 저장됩니다.
- X 토큰은 사용할 때마다 바뀌므로, 위 키로 암호화해 보관함의 `bmxv-auto` 브랜치에 둡니다. 이전 토큰은 이력에 쌓지 않습니다.
- 검토하는 Claude에는 웹 검색과 웹 읽기만 허용합니다. X 토큰과 GitHub 토큰은 전달하지 않습니다.
