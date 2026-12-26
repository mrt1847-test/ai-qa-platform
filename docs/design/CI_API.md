# Android CI API 연동

어떤 CI에서든 서명한 후보 APK를 제출하고 승인된 테스트 묶음의 결과를 조회할 수 있다. 플랫폼 자체의 [GitHub 스모크 10건](../../tests/fixtures/quality/smoke.txt)은 이 API를 연동하는 앱의 머지 조건과 별도로 실행된다.

## 서버에서 프로젝트를 연결하는 방법

1. 프로젝트마다 테스트용 서명과 전용 Android 기기를 준비한다. 기기의 대상 앱 데이터는 각 케이스 실행 전에 초기화된다. [Android CI 전용 워커](../managed-pc/FLY_HOSTED_RUNBOOK.md#4-android-워커-등록)를 등록하고, 사람이 승인한 케이스로 같은 패키지와 기기를 사용하는 묶음 버전을 만든다. 필수 스모크에는 모델 없이 판정할 수 있는 검사를 선택한다.
2. 프로젝트별로 서로 다른 무작위 Bearer 토큰을 발급한다. 예를 들어 보안 터미널에서 Python의 `secrets.token_urlsafe(32)`로 생성한다. 원문은 해당 프로젝트의 CI 비밀 저장소에 `AIQA_CI_TOKEN`으로 보관한다. 서버에는 원문의 SHA-256 소문자 64자리만 전달한다. 줄바꿈은 해시에서 제외한다.
3. 서버의 `AIQA_CI_SCOPES_JSON`에 아래 배열을 한 값으로 등록한다. 꺾쇠 값은 실제 UUID 또는 해시로 교체한다. 두 번째 프로젝트는 선택형 AI 검사까지 허용하는 예다.

```json
[
  {
    "token_sha256": "<A 토큰 SHA-256>",
    "project_id": "<A 프로젝트 UUID>",
    "suite_version_id": "<A 묶음 버전 UUID>",
    "resource_id": "<A 물리 자원 UUID>",
    "signer_sha256": "<A APK 서명 인증서 SHA-256>",
    "timeout_seconds": 3600
  },
  {
    "token_sha256": "<B 토큰 SHA-256>",
    "project_id": "<B 프로젝트 UUID>",
    "suite_version_id": "<B 묶음 버전 UUID>",
    "resource_id": "<B 물리 자원 UUID>",
    "signer_sha256": "<B APK 서명 인증서 SHA-256>",
    "feature_actor_id": "<B 실행 권한자 UUID>",
    "feature_environment_revision_id": "<B Android 환경 리비전 UUID>",
    "feature_stage": "STG"
  }
]
```

- 시간 제한은 1~86,400초이며 기본값은 3,600초다. AI 검사 설정 3개는 함께 지정하며 DEV 또는 STG에서만 허용한다. 앱 자체의 테스트 데이터와 네트워크 격리는 별도로 준비한다.
- 토큰이 프로젝트, 묶음 버전, 물리 기기, 서명을 결정한다. 같은 네 값을 유지하고 토큰 해시만 교체하면 실행 이력을 이어받는다. 묶음 버전 등을 바꾸면 기존 실행은 새 범위에서 조회되지 않는다. 진행 중인 실행을 마치고 전환한다.
- 목록을 설정하면 기존 단일 프로젝트 환경변수를 무시한다. 빈 값, 중복 토큰, 중복 범위, 알 수 없는 필드, 잘못된 항목은 전체 설정 오류로 처리한다. 목록 변수가 없을 때만 [기존 단일 프로젝트 설정](PR_FEATURE_TESTS.md#준비와-연결)을 사용한다.

## 요청과 결과

| 메서드와 경로 | 성공 응답 |
|---|---|
| `POST /api/v1/ci/runs` | APK 원본 바이트를 접수해 202와 `run_id` 반환 |
| `GET /api/v1/ci/runs/{run_id}` | 200과 진행 상태, 설치 확인, 케이스별 Assertion·화면 링크, `deployable` 반환 |
| `POST /api/v1/ci/runs/{run_id}/feature-tests` | 별도 키와 [요구사항 JSON](PR_FEATURE_TESTS.md#api와-화면-계약)을 접수해 202와 `feature_id`, `advisory=true` 반환 |
| `GET /api/v1/ci/runs/{run_id}/feature-tests` | 200과 요구사항별 검증 여부, 후보·증거·검토 링크, 참고 판정 반환 |

모든 요청은 HTTPS와 `Authorization: Bearer <token>`을 사용한다. APK 제출에는 아래 헤더가 필요하다.

| 헤더 | 값 |
|---|---|
| `Content-Type` | `application/vnd.android.package-archive` 또는 `application/octet-stream` |
| `Idempotency-Key` | 동일 요청 재시도에 같은 값 사용. 영문, 숫자, `_.:-` 조합 1~128자 |
| `X-APK-SHA256` | APK 파일 SHA-256 64자리 hex |
| `X-Commit-SHA` | 빌드한 Git 커밋의 전체 해시 40자리 또는 64자리 |
| `X-CI-Run-ID` | 외부 실행 ID. 영문, 숫자, `_.:-` 조합 1~80자. 기존 GitHub 호출은 이 헤더 대신 `X-GitHub-Run-ID` 양의 정수 1~20자 사용 |

동일 범위·키·내용이면 이전 실행 ID를 반환한다. 헤더 형식을 바꾸지 말고 같은 요청을 재시도한다. 조회 결과의 `ci_run_id`는 외부 실행 ID다. 기존 GitHub 헤더를 사용한 경우에만 `github_run_id`에도 값이 들어간다.

## CI에서 호출하기

[표준 라이브러리 기반 클라이언트](../../tools/ci_pr.py)를 신뢰하는 위치에 두고 Python 3.11 이상을 사용한다. CI 환경에 `AIQA_ORIGIN`(HTTPS 서버 원점), `AIQA_CI_TOKEN`, `AIQA_CI_RUN_ID`(외부 실행 ID), `AIQA_COMMIT_SHA`를 주입한다. 아래 예시는 Bash와 jq를 사용한다.

```bash
set -eu
receipt=$(python3 -I tools/ci_pr.py submit --apk candidate.apk)
AIQA_RUN_ID=$(printf '%s' "$receipt" | jq -er .run_id)
AIQA_APK_SHA256=$(printf '%s' "$receipt" | jq -er .apk_sha256)
export AIQA_RUN_ID AIQA_APK_SHA256
python3 -I tools/ci_pr.py smoke
```

GitHub Actions에서는 `GITHUB_OUTPUT`이 있으면 제출 결과를 step 출력으로 받는다. `AIQA_CI_RUN_ID`를 생략하면 `GITHUB_RUN_ID`를 사용한다. [예제 워크플로](pr-checks.example.yml)는 연동하는 앱 저장소용 참고 자료다.

- 필수 검사에서는 응답의 실행 ID, 외부 실행 ID, 커밋, APK 해시를 제출값과 대조한다. `queued`와 `running`은 대기한다. `passed`와 `deployable=true`를 함께 확인해야 성공이다. 클라이언트 종료 코드 0은 통과, 1은 실패 또는 서버 시간 초과, 2는 통신·계약 오류 등으로 확인 불가다. 대기 시간은 `AIQA_WAIT_SECONDS`로 조정한다.
- AI 검사는 제출 후 별도 작업으로 실행한다. `feature`의 종료 코드는 머지 기준에 넣지 않는다. 결과의 `verdict`와 `coverage`를 확인한다. 회귀 편입에는 사람 승인이 필요하다. 증거와 상세 링크는 웹 프로젝트 접근 권한으로 연다.
- 오류 본문의 `error`를 확인한다. 401은 토큰 거절, 403은 AI 설정·권한 거절, 404는 해당 범위에서 조회 불가, 409는 키 충돌 또는 기기 사용 중, 413·415·422는 본문 또는 APK·묶음 검증 실패, 503은 서버 설정 또는 워커 가용성 문제다.
