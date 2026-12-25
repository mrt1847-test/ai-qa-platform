# HS-4 Fly와 Supabase 로그인 인계

- 코드 상태: **complete — 계정 없이 준비할 코드/설정/모의 통합**.
- 실제 환경에서 `cae2b2c`의 이미지 실행 후 필수 설정 11개 누락으로 종료된 로그를 확인했다. 새 GitHub 설정과 실계정 로그인, 자동 정지·시작은 별도 수용한다.
- [개인 개발용 GitHub 배포](../../managed-pc/FLY_GITHUB_SETUP.md)는 앱 한 대, 유휴 정지, 요청 시 시작을 적용한다. 서버 비밀이 없는 첫 배포에 한해 별도 안내 화면에서 프록시를 확인한다. 초기 화면은 API 준비 상태가 아니다. 기존 CLI 운영 방식은 별도 앱에 사용한다.

## 제공 interface

`python -m aiqa.hosted.preflight`는 설정 이름만으로 오류를 보고하고 오프라인 검사만 한다. hosted entry는 Postgres/private Storage/고정 receipt key/Supabase Auth/TLS/승인 proxy를 요구한다. 실제 migration과 기존 queue reconciliation 후 API 한 프로세스를 `0.0.0.0:8000`에 실행한다. Windows launcher/worker는 시작하지 않는다. 알 수 없는 이전 runner는 lost/quarantine을 유지하고 native 동작을 자동 재실행하지 않는다.

Dockerfile은 Python3.12 slim/nonroot이며 runtime data/비밀을 build context에서 제외한다. 서버에서 필요한 pinned Mobile-Agent protocol 원본과 manifest/license만 포함한다. 별도 상시 운영 예제는 머신 하나/자동정지 OFF, TCP liveness, Uvicorn의 별도 proxy 처리를 OFF로 둔다. 비밀 없는 `proxy_probe`와 별도 manifest는 새 앱의 실제 socket peer를 관찰하기 위한 진단이다. 정상 API의 HTTPS gate를 열지 않는다. 관찰 뒤 정상 config로 교체하고 exact peer를 설정한다.

새 배포는 `AIQA_SUPABASE_PUBLISHABLE_KEY`로 이메일 로그인을 선택한다. `POST /ui/login`에서 Supabase Auth에 비밀번호를 확인하고 반환된 토큰으로 사용자 정보를 재확인한다. 계정 UID와 issuer에 연결된 활성 프로젝트 멤버십으로 AIQA 세션을 발급한다. 권한을 부여한 순서대로 프로젝트를 선택하며 보관하지 않은 프로젝트를 우선한다. 로그인 주소에서 특정 `project_id`를 지정하면 해당 프로젝트만 대조한다. 세션은 Supabase 응답의 유효 시간 이내이며 최대 8시간이다. `POST /ui/logout`은 현재 AIQA 세션을 삭제한다. Supabase 계정 변경은 이미 발급된 AIQA 세션을 즉시 취소하지 않는다. 프로젝트 권한 회수는 다음 요청부터 적용된다.

기존 배포의 OIDC는 실제 discovery/code exchange/JWKS/RS256 ID token 검증을 한다. PKCE·nonce·issuer/audience/azp/시간/알고리즘을 검증하고 browser-bound Secure state cookie로 다른 브라우저의 state 복사를 거절한다. HTTP/JWT 작업 중 SQL writer/event loop를 점유하지 않는다. finalize에서 state/nonce/권한/만료를 다시 확인한다. 모의 IdP injection은 테스트용으로 유지하며 운영 인증을 모의 HMAC으로 통과시키지 않는다.

`aiqa.hosted.bootstrap`은 서버 shell에서 첫 프로젝트/admin/확인된 Supabase 사용자 UID를 원자적으로 생성한다. 재시도는 멱등이며 기존 identity/admin을 덮어쓰지 않는다. 추가 구성원 관리 UI/CLI는 아직 제공하지 않는다. hosted 설정 화면은 배포된 모델 키의 참조만 연결하고 원문 write는 거절한다.

## 검사와 검토 범위

2026-12-25 `test_supabase_auth.py`에서 모의 Supabase HTTP와 임시 SQLite·PostgreSQL을 사용했다. 배포 설정, 최초 계정 검사, 로그인과 개요 진입, 권한 회수, 로그아웃 뒤 기존 쿠키 거부, 외부 Origin과 잘못된 인증 응답 거부를 검사했다.

`test_fly_github.py`는 실제 로컬 Uvicorn 소켓, IPv4/IPv6 확인 번호 대조, 위조 전달 헤더 무시, 초기 API 차단, 일부 키 설정 시 시작 거부, 정상 서버 진입과 개인용 설정을 검사한다. 임시 PostgreSQL을 포함한 관련 검사 97건이 통과했다.

관련 Python 테스트 249건과 웹 테스트 66건이 통과했다. 워커 heartbeat와 APK 조회는 브라우저 로그인 없이 워커 토큰으로 검사했다. 녹화 승인 테스트에서 고정 날짜가 30일 보관 기간을 넘어 실행 시점의 시각을 사용하도록 테스트 데이터만 수정했다. 운영 절차의 PowerShell 코드 7개를 구문 검사하고, 예제 설정에 합성 값을 대입해 오프라인 검사를 통과했다. 로컬에서 만든 Python wheel에 로그인 모듈과 HTML·CSS가 포함된 것을 확인했다.

`test_hs4_hosted_runtime.py`, `test_hs4_oidc_browser.py`, `test_hs4_oidc_jwt.py`, `test_hosted_portability.py`와 기존 RX16/17/37/41/59를 사용했다. 합성 RSA IdP/ASGI, first-admin rollback, worker env, 제한 peer 관찰, protocol packaging, slow IdP 중 heartbeat/독립 writer, copied-state GET/POST 거절, finalize 중 권한 변경을 확인했다. 이전 집중 실행은 86 passed; 통합 회귀 최종 집계는 구현 계획 ledger에 기록한다.

fresh review에서 Linux winreg import, OIDC browser correlation/느린 HTTP, endpoint trailing slash, hosted dependency, worker allowlist와 모델 TLS 설정 결함을 수정했다. Windows registry/DLL을 숨긴 자식 검사와 정적 Docker/source 검사는 **실제 Linux 이미지 빌드가 아니다**. 이 PC에는 Docker/설치된 WSL 배포판이 없어 runbook에 재현 명령을 남겼다. 실제 계정/키/유료 호출은 사용하지 않았다.

패키지 검사: isolated build tool로 `pip wheel --no-deps --no-build-isolation`을 실행했고, 생성 wheel에 SQL/JSON snapshot, hosted entry/OIDC 모듈, settings template/JS가 들어 있음을 확인했다. 이는 Linux 이미지 빌드/실제 cloud boot 검사와 별개다.

## 정확한 재개 조건

개인용 GitHub 배포 안내 1~4단계를 진행한다. 실제 Linux import/protocol load, Postgres TLS/role, private bucket, observed proxy의 HTTPS, 실계정 로그인과 Secure cookie, 로그아웃을 확인해 이 파일에 환경·시각·증거를 추가한다. 단위 검사나 TCP health를 이 수용의 PASS로 바꾸지 않는다. HS-2/3/4 코드를 다시 구현할 필요는 없다.

## 2026-12-26 01:42~01:47 KST · 도쿄 운영 확인

- Fly 대시보드의 [배포 2547120](https://fly.io/apps/ai-qa-platform/deployments/2547120/deploy)에서 v11 완료, NRT, 소스 `5bd28b8`을 확인했다. 로컬 HEAD `17e76a4`의 차이는 테스트 두 파일이며 미커밋 제품 변경은 배포되지 않았다.
- 현재 PC에서 HTTPS GET `/api/v1/health` 200 및 API ok 0.198초, `/ui/login` 200 0.140초를 관측했다. 실행 중 단일 표본이며 인증 처리 시간이나 콜드 스타트가 아니다.
- Supabase의 새 AIQA Tokyo 프로젝트(ap-northeast-1)에서 기존 Auth 사용자의 존재와 aiqa 스키마의 Android QA 프로젝트, 활성 admin 멤버십, Storage private-evidence의 Public bucket 꺼짐을 확인했다. 이전 아일랜드 프로젝트를 변경하지 않았다.
- Chrome 서비스 페이지는 로그인 화면이다. 인증된 프로젝트 접근과 로그아웃, 유휴 재기동은 이번에 확인하지 않았다. 기존 워커를 중지해 강제 정지시키지 않는다.
