# AI QA 문서 안내

[프로젝트 소개와 실행 방법](../README.md) · [개발 현황](../WORK_PROGRESS.md) · [다음 작업](../NEXT_ACTION.md#current)

개발을 이어갈 때는 **다음 작업**에서 실행할 항목 하나를 고르고, 해당 항목에 연결된 문서만 읽습니다.

## 사용과 운영

| 필요한 일 | 문서 |
| --- | --- |
| Android PR 검증 | [필수 스모크와 AI 참고 검사, 회귀 편입](design/PR_FEATURE_TESTS.md) |
| Android 녹화와 승인 | [화면 연결과 증거 검토](ANDROID_GUIDE.md) · [녹화 추론 평가](validation/AI_RECORDING_REASONING_CHECKLIST.md) |
| 서버를 처음 구성할 때 | [환경 준비](managed-pc/HOSTED_SETUP_CHECKLIST.md) · [개인용 Fly 배포](managed-pc/FLY_GITHUB_SETUP.md) |
| 워커나 모델을 연결할 때 | [워커 등록과 목적 전환](managed-pc/FLY_HOSTED_RUNBOOK.md#4-android-워커-등록) · [비밀 관리](managed-pc/HOSTED_SECRETS.md) · [모델 설정](managed-pc/MODEL_REQUEST_CONFIGURATION.md) |

## 설계와 개발

| 필요한 일 | 문서 |
| --- | --- |
| 제품 동작 확인 | [제품 설계](design/DESIGN.md) · [화면 명세](design/UI_SPEC.md) · [데이터 설계](design/DATA_DESIGN.md) |
| 서버와 워커 구성 | [배치 구조](design/DEPLOYMENT.md) · [PostgreSQL](managed-pc/POSTGRES_STORE.md) · [비공개 저장소](managed-pc/PRIVATE_STORAGE.md) |
| 구현 변경 | [공통 계약](execution/CONTRACTS.md) · [실행 범위](managed-pc/RUNTIME_BOUNDARIES.md) · [작업 인계](execution/HANDOFF.md) |
| 남은 검증 | [실환경 수용 조건](managed-pc/ACCEPTANCE_TASKS.md) · [실서비스 벤치마크](validation/tasks/QB-04.md) |

[보관함](history/README.md)에서 완료한 작업, 이전 계획과 검증 근거를 찾을 수 있습니다. 이전 기록의 작업 순서와 체크박스는 작성 당시 상태입니다.

## 저장소 구조

```text
src/aiqa/
  api/          API와 인증·권한 진입점
  web/          UI 템플릿과 정적 파일
  domain/       케이스·승인 등 도메인 규칙
  store/        DB·작업 큐·증거 저장
  worker/       등록 실행 PC의 작업 처리
  adapters/     Mobile-Agent·CUAWright 연결
  recording/    녹화와 저장 원본 처리
  replay/       저장 동작·승인본 재생
  models/       모델 포트·권한·사용량
third_party/    고정 공개 원본·출처·라이선스
patches/        공개 코드 변경 관리
prototype/      초기 인터랙티브 샘플 UI
tests/         단위·통합·수용·웹 검사
tools/         개발·실제 시험 보조 도구
docs/          작업서·계약·검증 근거
```

`prototype/`은 초기 화면 검토용 모의 샘플입니다. 제품 UI는 `src/aiqa/web/`에 있으며, 샘플 실행 방법은 [prototype/README.md](../prototype/README.md)에 있습니다.
