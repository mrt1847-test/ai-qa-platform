# HS-5 outbound PC 워커 인계

- 코드 상태: **complete — 기존 worker의 hosted 접속 entry/env 격리/실행 안내**.
- 실환경 상태는 녹화 워커 연결 복구. 12/25 Fly 배포 후 현재 PC의 AOS16과 녹화 준비 링크를 확인했다.
- 선행: HS-4 실제 서버/첫 admin. [운영 절차 4절](../../managed-pc/FLY_HOSTED_RUNBOOK.md#4-android-워커-등록).

`python -m aiqa.hosted.worker`, `deploy/run-worker.ps1`/`.sh`, `deploy/worker.env.example`을 제공한다. 기존 outbound HTTPS worker client와 목적별 enrollment/heartbeat/claim/native handler를 재사용한다. API Docker 이미지가 emulator를 실행하지 않는다. 현재 PC에 SDK/AVD를 두고 들어오는 포트 없이 서버로 접속한다.

새 자식 환경은 OS 실행/Android SDK/명시 worker 값만 허용한다. project/serial/AVD/video/model-mode/기존 approved pin과 선택 Web guest 전용 값은 전달하지만, 서버 DB/Storage/OIDC/모델/receipt 비밀과 알 수 없는 AIQA 설정은 제거한다. worker TLS OFF는 시작 전에 거절한다. token은 기존 purpose/project 범위와 만료·취소 계약을 따른다.

환경 allowlist와 실제 worker 진입점의 전달 값은 `test_hs4_hosted_runtime.py`에서 합성 검사했다. 이 합성 검사에서는 모델과 ADB를 호출하지 않았다. 실제 ADB와 Fly에서 확인한 범위는 아래에 기록한다.

## 2026-12-25 운영 서버 접속 기록

- Windows에서 AOS16 한 대를 기동하고 ADB로 이름, `emulator-5554`, 부팅 완료를 확인했다. Android QA의 관리자 화면에서 `recording` 전용 코드 발급 후 같은 PC의 워커에서 교환했다. 운영 서버 측 등록 목록과 Supabase의 해당 워커 상태만 읽어 기기 `ready` 저장을 확인했다.
- 21시 34분 50초 KST에 마지막 응답이 256초, 기기 보고가 250초 전이었다. 21시 35분 45초에는 각각 49초, 306초였다. 기기 보고가 있어도 마지막 응답이 45초 이상 경과하면 실행할 수 없다. 작업 점유와 실시간 영상 연결이 각각 0건인 것을 확인하고 이 워커 프로세스를 중지했다.
- Fly의 `post_claim`과 `get_resources`에서 DB 연결 획득이 10초를 넘겨 `psycopg_pool.PoolTimeout`이 발생했다. 실행 환경 페이지의 500 응답 하나는 약 447초가 걸렸다. 실제 원인별 기여도는 배포 환경 재검증이 필요하다.
- 로컬 수정은 `src/aiqa/api/video.py`와 `src/aiqa/api/resources.py`다. 영상 요청 본문을 수신할 때 연결을 보유하지 않고, 영상 세션 복원·저장과 실행 환경 관리자 조회에서 요청의 단일 연결을 재사용한다. 기기 목록·환경 페이지의 동기 DB 작업은 FastAPI의 스레드 풀에서 실행한다. 서버에는 아직 반영하지 않았다.
- `tests/integration/test_live_video_api.py`의 분할 요청 검사에서 본문 수신 중 연결 수가 1개에서 0개로, 첫 영상 조회와 환경 화면의 최대 동시 점유가 각각 2개에서 1개로 줄었다. `tests/acceptance/test_managed_pc_availability_ui.py`는 [기존 실패](REGRESSION_BASELINE_2026-12-25.md)의 문구 의존성을 제거하고 해당 기기의 실제 마지막 응답 값과 time 요소를 대조한다.
- Windows에서 `python -B -m pytest -q tests/integration/test_live_video_api.py tests/unit/test_video_worker.py tests/unit/test_video_privacy.py tests/unit/test_video_sessions.py tests/integration/test_hs4_hosted_runtime.py tests/acceptance/test_rx_78.py tests/unit/test_android_hierarchy.py tests/integration/test_android_hierarchy_reader.py --tb=short` 실행. 샌드박스에서는 151 통과와 RX-78 두 건의 TLS 인증서 생성 실패가 있었다. 같은 가상환경에서 샌드박스 밖으로 재실행해 153개 통과했다. 두 건은 QR-02에서 환경 차이로 분류할 후보로 남긴다.
- 운영 DB와 분리된 루프백 PostgreSQL에서 `AIQA_TEST_POSTGRES_URL`을 지정하고 `python -B -m pytest -q tests/integration/test_hosted_page_performance.py tests/integration/test_hs2_worker_postgres.py tests/acceptance/test_managed_pc_availability_ui.py tests/integration/test_android_inventory.py tests/integration/test_worker_presence.py --tb=short`로 확인했다. 기존 19개 통과. 추가한 동시 요청 검사는 테스트용 UUID 설정을 고친 후 단독 재실행으로 통과했다. 영상 요청 4개의 본문 전송을 보류하는 동안 워커 응답과 기기 보고, 목록의 실행 가능 판정 및 환경 화면 조회가 성공했고 4개 요청도 정상 종료했다. 외부 로그인은 모의이며 로컬 테스트 DB는 종료했다.

## 같은 날 재연결과 지연 수정

- 서버가 응답을 재개해 머신을 재시작하지 않았다. 21시 51분경 같은 워커 ID와 `recording` 목적으로 새 코드를 교환했다. 현재 PC에서 `AIQA_ANDROID_VIDEO=0`으로 실시간 영상 조회를 끄고 HTTP 제한을 40초로 설정했다. 단계별 증적 정책과 45초 오프라인 판정은 유지했다. 이 프로세스는 자동 시작 서비스가 아니며 자격의 기본 수명은 24시간이다.
- Supabase에서 해당 기기만 읽어 확인했다. 21시 56분에는 워커 보고가 82초 전에 멈춘 표본도 있었다. 21시 58분 36초, 21시 59분 49초, 22시 01분 39초, 22시 05분 31초, 22시 06분 35초의 응답 경과는 각각 10·19·16·15·10초였다. 기기 보고도 갱신됐다. 22시 07분경 운영 화면에서 AOS16의 ‘실행 PC 연결됨’, ‘기기 상태 준비’, ‘이 기기로 녹화 준비’ 활성화를 확인하고 개요로 돌아왔다. 이전 배포본에서 관찰한 결과이며 무중단 보장은 아니다.
- 실행 환경의 공통 템플릿과 개별 템플릿이 모두 `pc_availability.js`를 불러와 한 번의 클릭에 두 처리기가 실행됐고 주기적 조회도 중복됐다. 공통 로드만 유지하고 발급·취소·폐기 처리 중에는 재요청을 막았다. 기기 목록 탭이 숨겨지면 조회를 멈추고 복귀 시 다시 확인한다. 녹화 준비 폼의 동작은 유지했다.
- 상태 보고, 기기 등록, 작업 조회, 실시간 영상, CSRF 조회, 등록 코드 발급·교환을 포함한 경로의 동기 DB 작업을 요청 처리 루프에서 분리했다. 기기별 추가 조회를 한 문장으로 통합하고 단순 조회에서 쓰기 잠금을 제거했다. 예전 데이터의 빈 별칭만 쓰기 트랜잭션에서 복구한다. 프로젝트·권한·기기 점유·토큰 검사 및 미확인 상태의 실행 차단은 유지했다.
- 로컬 PostgreSQL과 모의 외부 로그인에서 91개 통과. `tests/integration/test_hosted_page_performance.py`에서 실제 코드 발급과 교환, 영상 본문 네 개 동시 대기, 상태 보고·인벤토리·빈 작업 조회·기기 목록·미리보기·환경 페이지를 함께 검사했다. DB가 이벤트 루프 스레드에서 실행되지 않고, 연결 확인과 인증을 포함한 드라이버 명령 수가 기기 목록과 미리보기 각각 5개 이하, 환경 페이지 8개 이하인지 확인했다.
- UI 반영 후 `python -B -m pytest -q tests/acceptance/test_rx_28.py tests/acceptance/test_managed_pc_availability_ui.py tests/integration/test_live_video_api.py` 7개와 `node --test tests/web/pc_availability.test.cjs tests/web/live_video.test.cjs` 11개 통과. 별도 Chrome 로컬 테스트에서 빠른 두 번 클릭에 발급 요청 1회, 10초 간격 기기 조회 1회씩 확인했다. 임시 DB와 서버는 정리했다.
- 12/25 22시대에 원격 master의 `01607e5`를 Fly의 기존 앱에 배포해 성공 화면을 확인했다. 로그인된 Android QA에서 실행 환경을 열고 AOS16 기기 준비, 실행 PC 연결됨, 녹화 준비 링크를 확인했다. 연결 기준 45초가 지난 뒤 페이지를 다시 불러와도 준비 상태였고 프로젝트 개요로 복귀했다. 이는 관찰 시점의 연결 증거다. 전 구간 보고 지연 상한을 측정하지 않았다.
- 운영 등록 코드를 다시 발급하지 않았다. 중복 방지는 로컬 이중 클릭 1회 발급으로 검증했다. 운영에서 다음 정상 등록 때 요청 수를 확인한다. 실시간 영상은 별도 부하 검증 후 활성화한다. 실제 AI 녹화·승인·재생은 HS-6, Web guest는 RX-22/24에서 추적한다.

## 2026-12-26 01:44~01:45 KST · 도쿄 이관 후 실제 확인

- 로컬 PC에 워커 프로세스가 실행 중이었다. `adb devices -l`에서 emulator-5554 device, AVD 이름 AOS16, sys.boot_completed=1을 확인했다. 선택 앱 com.ebay.kr.gmarket이 설치되어 있다.
- 도쿄 DB의 worker_presence.last_seen은 01:44:05, resource_inventory의 관찰은 01:45:21에 ready였다. 서버의 새 DB에 실제 워커 보고가 도달한다. 재등록·중복 기동·초기화·프로세스 중지 없음.
- 02:01 KST 도쿄 DB의 worker_tokens 발급 이력 2건은 모두 `recording`이었다. `trial`과 `regression`은 각 0건이다. 두 녹화용 발급 건의 만료 예정 시각은 12월 26일 21:29와 21:51 KST다. 발급 건수로 활성 워커 수나 취소 여부를 판단하지 않는다.
- 다음 녹화 전 현재 워커의 접속과 기기 상태를 확인한다. [목적 전환 절차](../../managed-pc/FLY_HOSTED_RUNBOOK.md#4-android-워커-등록)에 따라 녹화 종료·자원 반환 후 같은 워커에 시범용 권한을 사용한다. 사람 승인 뒤 정식 재생용으로 전환한다. 이번 조회에서 발급·취소·중지는 수행하지 않았다. 영상 부하는 별도로 확인한다.
