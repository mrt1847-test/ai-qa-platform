# AI QA

Web과 Android에서 검증할 내용을 자연어로 입력하면 AI가 화면을 보며 테스트 절차를 녹화합니다. 사람이 저장본을 검토하고 승인하면 해당 버전을 회귀 테스트에 반복해서 사용할 수 있습니다.

[개발 현황](WORK_PROGRESS.md) · [다음 작업](NEXT_ACTION.md#current) · [문서 안내](docs/README.md)

## 헤드폰 색상을 고르면 장바구니에 담을 수 있을까요?

[자막 영상 보기 · 2분](docs/media/android-target-demo.mp4) · [브라우저 녹화 원본 · 5분 24초](docs/media/android-target-original.webm) · [촬영 기록](docs/media/README.md)

색상을 골라도 ‘장바구니 담기’ 버튼이 비활성 상태라면 구매를 이어갈 수 없습니다. [Android Target](https://github.com/mrt1847-test/ai-qa-android-target)에서 무선 헤드폰의 차콜 옵션을 선택한 뒤 **차콜이 선택됐는지, 담기 버튼이 활성화됐는지** 함께 확인했습니다. 실제로 상품을 담지는 않았습니다.

시범 실행은 **PASS**였습니다. 저장한 탭 두 번을 AI 없이 재생했고, 마지막 화면을 판정할 때만 AI를 한 번 호출했습니다. 영상에는 Fly.io 웹에서 녹화한 절차와 시범 실행 결과를 대조하는 과정이 담겨 있습니다.

## PR에서 바뀐 기능 검증

Android 후보 APK의 승인된 스모크 검사를 병합 필수 조건으로 설정할 수 있습니다. 별도 AI 검사는 변경 명세에서 테스트를 만들고 사람 승인 없이 녹화하고 시범 재생합니다. **AI 생성 테스트**에서 미검증 항목과 결함 의심 화면을 확인하고, 장기 회귀에 사용할 버전만 검토해 승인합니다. 스모크 묶음 편입은 별도로 결정합니다.

각 Android 프로젝트의 CI는 서명된 APK를 같은 서버에 제출할 수 있습니다. 서버는 토큰별로 허용한 프로젝트, 승인된 묶음 버전, 전용 기기와 서명을 확인합니다. [CI API 연동과 실행 예제](docs/design/CI_API.md) · [PR 검증 설계](docs/design/PR_FEATURE_TESTS.md)

## 녹화에서 회귀 테스트까지

1. **대상을 선택합니다.** 실행할 기기나 브라우저를 고르고 앱 또는 URL, 사전조건, 검증할 내용을 입력합니다. 검증 목표와 녹화 이력은 한 케이스에서 관리합니다. 기존 테스트 케이스(TC)와의 연결은 선택 사항입니다.
2. **AI가 녹화합니다.** Android는 Mobile-Agent, Web은 CUAWright를 사용합니다. 녹화가 끝나면 동작과 단계별 스크린샷·로그를 새 후보로 저장합니다.
3. **저장본을 검토하고 승인합니다.** 필수 증거가 저장되고 셀프힐링을 끈 시범 재생이 통과하면 사람이 동작과 검증 근거를 확인합니다. **승인한 버전이 테스트용으로 승격됩니다.** 재녹화하면 기존 승인본을 유지하면서 새 후보를 저장합니다.
4. **승인본을 실행합니다.** Android는 저장한 탭·스와이프·입력 등을, Web은 저장한 재생 코드를 사용합니다. 실행 후 단계별 화면과 판정 근거를 녹화 당시와 비교합니다.

**기본 동작을 재생할 때는 AI를 호출하지 않습니다.** 검증에 AI가 필요하거나 셀프힐링을 켠 상태에서 허용된 오류가 발생했을 때만 정책과 호출 한도에 따라 사용합니다. 복구한 동작이 승인본에 자동 반영되지는 않습니다.

플랫폼별 검증 범위는 [Android 녹화 기록](docs/history/2026-12-26/validation/tasks/AI-LIVE-03.md)과 [Web 로컬 Chrome 재생 기록](docs/history/2026-12-26/validation/tasks/QW-01-02.md)에서 확인할 수 있습니다.

[실시간 화면과 단계별 증거 보는 법](docs/ANDROID_GUIDE.md) · [이전 G마켓 시범 영상](docs/media/android-no-code-demo.mp4)

## 실행 구조

| 구성 | 역할 |
| --- | --- |
| 접속 PC | 브라우저로 녹화를 요청하고 저장본을 검토·승인합니다. 워커와 같은 PC를 써도 됩니다. |
| Fly.io 관리 서버 | 웹과 API를 제공하고 권한 확인, 작업 배정, 결과 관리를 담당합니다. |
| Supabase | 이메일·비밀번호 로그인, PostgreSQL 데이터, 비공개 저장소의 스크린샷과 로그를 관리합니다. |
| 워커 PC | 서버에 연결해 할당받은 작업을 실행하고 증거를 전송합니다. Android 기기나 에뮬레이터를 직접 제어합니다. |

관리 서버에 접속할 수 있으면 워커가 꺼져 있어도 서버에 저장된 녹화본을 검토하고 승인 조건을 충족한 버전을 승인할 수 있습니다. 녹화·재녹화·시범 재생·테스트 실행에는 연결된 실행 자원이 필요합니다.

[개인 개발 서버 설정](docs/managed-pc/FLY_GITHUB_SETUP.md) · [첫 관리자와 배포 준비](docs/managed-pc/HOSTED_SETUP_CHECKLIST.md) · [워커 등록](docs/managed-pc/FLY_HOSTED_RUNBOOK.md#4-android-워커-등록) · [모델 설정](docs/managed-pc/MODEL_REQUEST_CONFIGURATION.md)

## 로컬 개발 빠른 시작

Python 3.11 이상이 필요합니다. 저장소 루트에서 Windows PowerShell을 열고 실행합니다.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" -c requirements.lock
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m uvicorn aiqa.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

[프로젝트 화면](http://127.0.0.1:8000/ui/projects)과 [API 상태](http://127.0.0.1:8000/api/v1/health)를 확인합니다. 서버를 종료하려면 터미널에서 **Ctrl+C**를 누릅니다.

- 이 명령은 웹과 API를 시작합니다. 기본 모의 모델(`fixture`)로 화면과 API를 확인할 때는 키가 필요 없습니다. 실제 AI 녹화에는 워커 프로세스와 서버 측 모델 연결, 사용 권한과 비용 설정이 필요합니다.
- 로컬 데이터 기본 경로는 `%LOCALAPPDATA%\AIQA`입니다. 변경하려면 서버 시작 전에 `AIQA_RUNTIME_ROOT`를 지정합니다. [서버 설정](src/aiqa/config.py)은 프로세스 환경변수를 읽으며 루트의 `.env`는 자동으로 불러오지 않습니다. API 키는 저장소에 올리지 마세요.

### API와 화면 기본 검사

이 저장소의 [Platform smoke](.github/workflows/qa-regression.yml)는 PR과 `master` 푸시 때 [핵심 10건](tests/fixtures/quality/smoke.txt)을 검사합니다. 로그인·권한 회수, 승인본 보존, 증거와 판정, CI 접수·재시도, 워커 장애, AI 참고 검사 분리를 확인합니다. 격리된 PostgreSQL과 테스트 대역을 사용해 운영 DB, 실제 기기, 유료 AI 없이 실행합니다. [전체 회귀](.github/workflows/qa-full.yml)는 GitHub Actions에서 수동으로 실행합니다.

```powershell
.\.venv\Scripts\python.exe -B -m pytest tests/unit/test_bootstrap.py tests/integration/test_bootstrap_http.py tests/acceptance/test_bootstrap_page.py -q
```

## 공개 코드와 라이선스

Mobile-Agent와 CUAWright의 사용 범위·고정 버전·변경점은 해당 출처 기록을 따릅니다. 저장소에 포함된 공개 코드의 라이선스는 각각의 파일을 확인하세요.

- Mobile-Agent · [연동 안내](third_party/mobile_agent/README.md), [원본 라이선스](third_party/mobile_agent/upstream/LICENSE)
- CUAWright · [공개 원본](third_party/cuawright/upstream/README.md), [변경 관리](patches/cuawright/README.md)
