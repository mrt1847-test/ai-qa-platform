# AI QA 개발 현황

2026-12-26 기준 · [현재 작업과 다음 순서](NEXT_ACTION.md#current) · [문서 안내](docs/README.md)

**로컬 회귀 검사를 마쳤고, 도쿄 환경에서 실제 녹화부터 승인본 재생까지 확인하는 단계입니다.** 아래 수치는 서로 다른 작업 목록을 집계한 값입니다. 제품 전체의 완료율로 합산하지 않습니다.

## PR 검증 추가 작업

- [플랫폼 스모크](.github/workflows/qa-regression.yml) 구성과 동일한 10건을 로컬 격리 PostgreSQL에서 검증했다. 누락·건너뛰기 0건. [전체 회귀](.github/workflows/qa-full.yml)는 수동 실행으로 분리했다. 이전 [전체 검사 실패](https://github.com/mrt1847-test/ai-qa-platform/actions/runs/51922472242)는 별도 추적 대상이다.
- [범용 Android CI API](docs/design/CI_API.md)에 토큰별 프로젝트·승인 묶음·기기·서명 연결, 외부 CI 실행 ID, 응답 명세와 호출 도구를 추가했다. CI·PR·검사 도구 선별 테스트 44건 통과. 스모크와 일부 중복된다. 운영 설정, 배포, 실제 외부 파이프라인 연동은 이 기록에 포함하지 않는다.

[PR-01~05](docs/design/PR_FEATURE_TESTS.md) · PR 기능, 기존 CI, 워커, 모델 증거, DB 이전 관련 선별 테스트 73건 통과. [GitHub 작업 예시](docs/design/pr-checks.example.yml)의 YAML 구문과 필수·참고 검사 간 의존 관계도 확인했다.

기존 필수 스모크 실행에 선택형 AI 검사를 연결했다. Markdown 요구사항에서 후보 생성, 앱 초기화, 원본 녹화 작업 배정, 단일 시범 재생, 증거 기반 판정 및 승인 화면 연결을 로컬에서 검증했다. 데이터베이스는 SQLite와 격리된 PostgreSQL을 사용했다. 모델 응답과 ADB는 대역이며 녹화와 재생의 일부 증거는 테스트 픽스처다. 실제 운영 앱 배포, GitHub 필수 검사 설정, 유료 모델·기기 수용과 사람이 직접 승인하는 과정은 PR-06에 남겨 둔다. 아래 과거 집계에는 신규 작업을 합산하지 않는다.

## 어디까지 확인했나

| 범위 | 완료 | 확인한 내용과 남은 일 |
| --- | ---: | --- |
| [등록 PC 기능 구현](docs/managed-pc/IMPLEMENTATION_TASKS.json) | 53 / 53 | 등록, 작업 배정, 녹화·재생, 증거 전송과 결과 처리를 로컬에서 검증했습니다. |
| [품질 개선](docs/validation/tasks/QB-04.md) | 41 / 42 | 실제 서비스에서 [후보 50개](docs/validation/tasks/QB-04.md)를 확정하고 각각 20회 이상 재생하는 QB-04가 남았습니다. |
| [실환경 수용](docs/managed-pc/ACCEPTANCE_TASKS.md) | 0 / 8 | [RX-21](docs/validation/tasks/RX-21.md)은 진행 중입니다. 운영 로그인, 실제 기기와 모델, Web VM, 장애 복구와 비용 측정은 각 항목에서 따로 확인합니다. |

등록 PC 작업 색인 99개 중 91개를 완료했습니다. 이 수에는 위 기능 구현 53개와 기반 작업 38개가 포함됩니다. 나머지 8개가 실환경 수용입니다.

## 실행 환경별 근거

- **로컬 제품 커밋 `019767c`**에서 [Python 2,281건과 Node 71건](docs/history/2026-12-26/validation/tasks/QR-09.md)이 통과했습니다. PostgreSQL 23건은 Python 결과에 포함됩니다.
- **도쿄 운영 환경**의 [마지막 확인 기록](docs/validation/tasks/HS-4.md)은 Fly v11 `5bd28b8`입니다. Supabase 계정·관리자 권한·비공개 버킷과 [AOS16 워커 연결](docs/validation/tasks/HS-5.md)을 확인했습니다. 이 기록만으로 이후 배포 여부는 확인할 수 없습니다.
- **실제 녹화와 재생**은 이전 [Mobile-Agent 시험](docs/history/2026-12-26/validation/tasks/AI-LIVE-03.md)과 도쿄 환경의 [HS-6](docs/validation/tasks/HS-6.md)을 구분합니다. **사용자 확인 완료:** 시범 재생을 통과한 Android 녹화본 1건을 사람이 승인하고, 그 승인본으로 정식 회귀를 1회 실행했습니다. 해당 실행의 AI 호출 수와 워커 오프라인 검증은 HS-6에 남아 있습니다.

## 남은 개선과 검증 범위

- **Android 앱 빌드**  프로젝트 APK 등록, 설치본 확인, 녹화·실행별 빌드 선택과 결과 추적을 로컬에 반영했습니다. 에뮬레이터에서 파일 일치와 불일치를 확인했습니다. [USB·배포 검증과 후속 P1·P2](docs/managed-pc/DEVICE_FARM_ROADMAP.md)에 다중 기기와 외부 디바이스팜 작업을 분리했습니다.

- **모듈 분리**  Android 워커의 증거 처리와 재생을 분리했습니다. 녹화·앱 설치·모델 연결과 긴 재생 함수는 [후속 검토 대상](docs/history/2026-12-26/validation/tasks/QM-01-02.md#분리한-범위와-남은-책임)입니다.
- **실제 환경 검증**  Android 위치 변경 복구는 모의 모델과 로컬 서버, 데이터 격리는 임시 에뮬레이터, Web 재생은 격리된 로컬 Chrome에서 확인했습니다. 실서비스 오판율과 재생 성공률은 측정 전입니다.

[완료 항목별 근거와 이전 진행표](docs/history/2026-12-26/README.md) · [진행 중인 검증](docs/validation/tasks)
