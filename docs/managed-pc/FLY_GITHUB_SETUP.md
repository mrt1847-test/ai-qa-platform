# GitHub에서 AIQA 개인 개발 서버 배포하기

대상은 Fly.io의 `ai-qa-platform` 앱과 GitHub `master`의 [fly.toml](../../fly.toml)이다. 이미 앱이 만들어져 있으면 그대로 사용한다. Fly가 첫 배포에서 제안한 자동 생성 파일은 병합하지 않는다.

로그인과 화면 전환이 느릴 때는 [호스팅 응답 속도 점검](../history/2026-12-26/managed-pc/HOSTED_PAGE_PERFORMANCE.md)을 참고한다.

## 1. 첫 배포 확인

1. Fly 대시보드에서 해당 앱을 열고 GitHub 배포의 브랜치가 `master`, 작업 위치가 저장소 루트, 설정 경로가 `fly.toml`인지 확인한다. 자동 배포가 꺼져 있으면 최신 커밋으로 **Deploy now**를 실행한다. [GitHub 배포 설정](https://docs.fly.io/flyctl/cmd/fly_deployments_source_update)
2. **Machines**에서 앱 머신 수와 지역을 확인한다. 목표는 도쿄(`nrt`) 한 대다. 설정의 최소 실행 수 0은 총 대수를 제한하지 않는다. 여러 대가 있다면 개발용 앱의 실행 작업이 없을 때만 [머신 수 조절](https://fly.io/docs/flyctl/scale-count/) 절차로 한 대로 맞춘다.
3. **아직 Secrets를 입력하지 않은 상태에서** [AIQA 첫 화면](https://ai-qa-platform.fly.dev/)을 연다. **AIQA 초기 설정**이 나오면 다음 단계로 간다. 이때 로그인과 API는 닫혀 있고 `/api/v1/health`는 503이다. 최초 안내 화면은 서버와 프록시 연결만 확인한다.

## 2. 프록시 확인

1. 첫 화면의 **프록시 확인 번호 받기**를 누른다. 새로 발급된 12자리 번호를 복사한다.
2. Fly의 **Logs & Errors**에서 그 번호를 찾는다. 같은 줄의 `AIQA_PROXY_CHECK code=… peer=…`에서 `peer=` 뒤 값을 끝의 `/32` 또는 `/128`까지 복사한다.
3. **새 번호 받기**를 눌러 같은 방법으로 다시 확인한다. 가능하면 다른 네트워크에서도 확인한다. 본인이 요청한 번호와 일치한 주소만 사용한다. 여러 주소가 반복해서 확인되면 쉼표로 구분한다. 번호가 맞지 않거나 확인이 어려우면 값을 추측하지 않는다.

번호는 요청을 로그와 대조하는 용도다. 화면이나 요청 헤더가 프록시를 등록하지 않는다. 실제 TCP 연결 상대만 기록하며 DB와 제품 API는 시작하지 않는다. 이 경로는 설정이 끝나면 닫힌다.

## 3. Fly의 Secrets에 한 번에 등록

[Supabase 준비](HOSTED_SETUP_CHECKLIST.md#1-flyio와-supabase-준비)를 끝낸 뒤 앱의 **Secrets**에 아래 여섯 항목을 한 번에 저장한다. 변경을 보류하는 방식이면 모두 준비한 뒤 적용한다. [Fly Secrets](https://docs.fly.io/apps/secrets)

| 이름 | 입력할 값 |
|---|---|
| `AIQA_TRUSTED_PROXIES` | 2단계에서 확인한 주소와 마스크 |
| `AIQA_SUPABASE_URL` | Supabase 프로젝트의 HTTPS URL |
| `AIQA_SUPABASE_PUBLISHABLE_KEY` | 같은 프로젝트의 `sb_publishable_`로 시작하는 Publishable key |
| `AIQA_SUPABASE_SERVICE_KEY` | 같은 프로젝트의 `sb_secret_`로 시작하는 서버 전용 Secret key |
| `AIQA_DATABASE_URL` | Connect에서 복사한 Postgres 직접 연결 또는 Session pooler URI. DB 비밀번호의 특수 문자는 URL 인코딩하고 `sslmode=require` 이상을 지정한다. Transaction pooler는 지원하지 않는다. |
| `AIQA_RECEIPT_HMAC_KEY` | 최초 한 번만 생성한 32바이트 무작위 값의 표준 Base64 문자열 |

처음 설정할 때 아래 명령을 본인 PC의 PowerShell 7.1 이상에서 한 번 실행하면 마지막 키가 클립보드에 복사된다. 비밀 보관소에 여분을 보관하고 Fly에 붙여넣은 뒤 클립보드를 지운다. 기존 키가 있으면 그대로 유지한다. 저장소, 채팅, 화면 캡처에 값을 남기지 않는다.

```powershell
[Convert]::ToBase64String([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)) | Set-Clipboard
```

모델 키를 등록하는 `AIQA_HOSTED_SECRETS_JSON`은 지금 생략할 수 있다. 키가 일부라도 등록되면 초기 화면 대신 정상 서버의 설정 검사를 거친다. 적용 후 설정이 빠져 있으면 앱은 종료되고 **Logs & Errors**에 누락된 이름이 표시된다. 누락된 항목을 추가한 다음 같은 커밋을 다시 배포한다.

## 4. 로그인과 자동 정지 확인

- [상태 확인](https://ai-qa-platform.fly.dev/api/v1/health)에서 정상 JSON이 반환되고 [앱 주소](https://ai-qa-platform.fly.dev/)에 로그인 화면이 나오는지 확인한다. 첫 프로젝트와 관리자는 [운영 절차 3절](FLY_HOSTED_RUNBOOK.md#3-첫-프로젝트와-관리자)에서 앱 이름에 `ai-qa-platform`을 넣어 한 번 등록한다. 셸 작업 중에는 워커나 테스트 실행이 없는지 확인한다.
- 개인 개발용 설정은 [Fly의 자동 정지와 자동 시작](https://docs.fly.io/launch/autostop-autostart)을 사용한다. 작업을 마치면 워커를 종료하고 실시간 화면과 자동 조회 탭을 닫는다. 유휴 상태에서 **Machines**가 멈추는지 확인한 뒤 사이트를 다시 열어 로그인과 저장본 조회를 확인한다. 재시작에는 시간이 걸릴 수 있다. 워커의 주기적인 통신은 서버를 깨울 수 있다.
- 모델 등록과 PC 연결은 [체크리스트 3절](HOSTED_SETUP_CHECKLIST.md#3-모델과-현재-pc-워커)을 따른다. GitHub로 배포할 때는 모델 키를 추가할 때도 같은 앱의 Secrets에서 `AIQA_HOSTED_SECRETS_JSON`만 추가 또는 갱신한다. [모델 키 참조 등록](HOSTED_SECRETS.md)을 따르고 기존 여섯 값은 보존한다.

## 문제가 생기면

- 첫 화면이 시간 초과되면 배포된 커밋과 Fly의 **fly.toml**에서 `python -B -m aiqa.hosted.fly_entry`, 내부 포트 8000, `AIQA_PUBLIC_ORIGIN`을 확인한다. `cae2b2c`는 GitHub용 설정이 들어가기 전 커밋이다.
- 이미 운영 중인 앱에 연결 문제가 생기면 비밀값을 삭제해 초기화하지 않는다. 프록시 주소 변경이 의심되면 Fly 지원으로 실제 연결 경로를 확인한다. 신뢰 범위를 임의로 넓히지 않는다.
- 상시 운영 목적의 별도 앱은 [CLI 운영 절차](FLY_HOSTED_RUNBOOK.md)를 사용한다. 두 배포 방식의 설정 파일을 혼용하지 않는다.
