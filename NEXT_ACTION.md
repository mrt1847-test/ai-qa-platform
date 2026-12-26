# Next Actions

2026-12-26 (Asia/Seoul) · [개발 현황](WORK_PROGRESS.md) · [실행 구조](docs/design/DEPLOYMENT.md) · [수용 조건](docs/managed-pc/ACCEPTANCE_TASKS.md)

작업 순서는 이 파일에서 관리한다. 각 카드의 직접 선행과 완료 기준을 유지하고, 외부 대기 중에도 실행할 수 있는 독립 작업을 계속 찾는다.

## Current

**실환경 · 서버·DB·워커 연결 확인, 수용 검증 진행 중** · 2026-12-26 01:42~02:01 KST

마지막 확인 환경은 Fly 도쿄 v11(`5bd28b8`)과 Supabase AIQA Tokyo다. API·로그인 화면은 200, 프로젝트 관리자와 비공개 버킷이 존재하며 현재 PC의 AOS16은 `ready`였다. 기존의 로컬 한정과 일괄 외부 대기는 해제했다. 초기 배포·프로젝트 생성·관리자 등록과 유효한 녹화 워커 등록을 반복하지 않는다. 미배포 변경의 검증 결과는 별도로 기록한다.

매 실행 시작 시 아래에서 새로 가능한 항목을 먼저 진행한다. 이미 확인한 설정은 만료·변경·오류가 있을 때만 다시 검사한다. 항목별로 독립 판단하며 로그인이나 모델 연결을 기다리는 동안에도 다음 구현을 진행한다.

- [ ] [HS-4](docs/validation/tasks/HS-4.md) · 확인 시 앱은 로그인 화면이었다. 로그인 세션이 준비되면 Android QA 접근과 권한을 확인한다. 로그아웃과 자연 유휴 후 재기동은 별도 확인한다.
- [ ] [HS-5](docs/validation/tasks/HS-5.md) · 02:01 KST 발급 이력은 `recording` 2건, `trial`·`regression` 각 0건이다. 녹화 전 기존 연결의 유효성을 확인한다. 다음 정상 등록에서 단일 발급을 확인하고 영상 부하를 별도로 측정한다. 작업 종료와 자원 반환 후 [목적 전환 절차](docs/managed-pc/FLY_HOSTED_RUNBOOK.md#4-android-워커-등록)에 따라 관리자가 같은 워커에 시범용, 사람 승인 후 정식용 권한을 차례로 발급한다.
- [x] HS-6 · **사용자 확인 완료** — 시범 재생을 통과한 Android 녹화본 1건을 사람이 승인하고, 그 승인본으로 정식 회귀를 1회 실행했다.
- [ ] [HS-6 잔여 검증](docs/validation/tasks/HS-6.md) · 해당 정식 실행의 기본 동작 AI 호출 수와 검증용 AI 호출 수를 실행 기록에서 구분해 확인한다. 외부 브라우저에서 비공개 증거를 다시 열어 본다. 별도 전원 중단 승인 후 워커가 꺼져 있을 때 서버에 저장·ACK된 증거를 검토하고 기존 OFF 시범 통과본 승인 가능 여부와 실행 차단을 확인한다.

**다음 실작업 · [RX-21](docs/validation/tasks/RX-21.md)과 [RX-23](docs/managed-pc/ACCEPTANCE_TASKS.md#rx-23)**

- 인증된 세션이 있으면 HS-4부터, HS-6은 위 잔여 검증부터 진행한다. 별도 PC가 필요한 항목은 해당 단계에서만 보류한다.
- 새 복합 검사·행 격리·Android 위치 이동 복구를 실환경에서 확인하려면 배포 허용 후 서버와 워커 모두 제품 커밋 `019767c` 이상을 사용한다. 기존 버전의 로그인과 워커 상태 확인은 독립적으로 가능하다.
- [QR-09](docs/history/2026-12-26/validation/tasks/QR-09.md)는 로컬 마감 완료다. 변경이나 신규 결함 없이 전체 검사를 반복하지 않는다. 운영 관찰은 로컬 결과와 구분해 기록한다.

## Next

직접 선행이 충족된 항목부터 진행한다. 같은 작업을 다시 시작하기 전에 카드의 최신 인계를 확인한다.

| 작업 | 시작 조건과 목표 |
| --- | --- |
| [PR-06 · PR 신규 기능 검증](docs/design/PR_FEATURE_TESTS.md#현장-수용-체크리스트) | PR-01~05 로컬 구현. 격리된 테스트 APK·서명·전용 CI 워커와 별도 GitHub 검사 연결 후 정상/결함 비교, 사람이 승인한 버전만 회귀에 추가되는지 확인한다. 기존 스모크와 AI 참고 검사의 결과는 분리한다. |
| [APK-USB · APK-HOSTED](docs/managed-pc/DEVICE_FARM_ROADMAP.md) | USB 기기 승인과 새 버전 배포는 각각 해당 검증만 기다린다. 다중 기기와 디바이스팜 P1·P2는 후속 범위로 구분한다. |
| [RX-22, RX-24~27](docs/managed-pc/ACCEPTANCE_TASKS.md) | 아래 경로별 조건에 따라 Web 실행, 단절과 경합을 각각 확인한다. |
| [QB-04](docs/validation/tasks/QB-04.md) | QB-03과 해당 플랫폼 수용 후 허용 범위와 비용 한도 안에서 읽기 전용 표준 TC 50개를 각 20회 이상 재생한다. 오판율은 독립 결함 표본으로 평가한다. |
| [RX-29](docs/managed-pc/ACCEPTANCE_TASKS.md#rx-29) | 양 플랫폼의 최종 수용 조건 충족 후 월 3,000건의 비용과 처리량을 환산한다. |

## 경로별 추가 조건

이미 설정된 Fly·새 Supabase·현재 PC는 즉시 확인한다. Web VM, 별도 PC, 비용 측정 등은 해당 경로에서만 실제 가용 여부를 판단한다.

| 대상 | 상태·재개 조건 | 막히는 범위 |
|---|---|---|
| 독립 관리 서버 | 집 Windows 공개는 사용하지 않는다. HS-1~6 준비 코드/합성 경로 완료. [초기 설치 안내](docs/managed-pc/HOSTED_SETUP_CHECKLIST.md)의 빈 체크박스는 운영 미설정 근거로 쓰지 않는다. [RX-21](docs/validation/tasks/RX-21.md) 진행 중 | Fly.io·Supabase Auth 실제 배포 수용 |
| Android·모델 키 | [AD-01](docs/history/2026-12-26/validation/tasks/AD-01.md)·[RX-44](docs/history/2026-12-26/validation/tasks/RX-44.md)·[RX-45](docs/history/2026-12-26/validation/tasks/RX-45.md)·[RX-46](docs/history/2026-12-26/validation/tasks/RX-46.md) 완료. 도쿄 서버에서 운영 모델 연결과 실행 권한 확인 시 RX-23 | 운영 키를 쓰는 Android 녹화·재생 최종 수용 |
| Web VM | 지원 VM·테스트 대상 준비 후 [RX-22](docs/validation/tasks/RX-22.md)/[RX-24](docs/managed-pc/ACCEPTANCE_TASKS.md#rx-24). RX-42·RX-60·RX-61 fixture 완료 | Web 실환경 및 양쪽 전원 종료 수용 |
| 장애·경합 검증 | 다른 접속 PC, 승인된 전원/통신 단절, 추가 워커와 공유 테스트 자원 준비 시 RX-25~27. RX-62 fixture 완료 | 실제 전원 종료·불명 행동·두 워커 수용 |
| AD-02~04 | 개발 이력으로 보존. 적용 범위는 [구현 경계](docs/managed-pc/RUNTIME_BOUNDARIES.md#카드-선택과-기존-이력)에 매핑 | 자동 선택 제외 |
| CF-01 | `future_optional_provider`, 상용 provider 선택 조사로 이동 | 현재 PC 기반 MVP의 필수 선행 아님 |
| 민감 증거 | 정제 coverage/권한/서버 ACK 없으면 실제 전송·승인 근거 준비 미완료 | 해당 실제 경로만. fixture로 제품 성공을 만들지 않음 |

## 차단되었을 때 다음 작업 선택

1. 현재 범위에서 해결할 결함은 해결한다. 외부 조건이면 ID·원인·재개 조건·영향·인계를 기록하고 소유 색인에 blocked를 남긴다.
2. 실환경 항목별로 재개 가능한 단계를 확인하고 Next에서 직접 선행과 인계가 준비된 미완료 구현 후보를 고른다. Current에서 구현 카드만 교체하고 실환경 체크리스트는 보존한다. 완료로 가장하거나 진짜 선행/보안/QA gate를 지우지 않는다.
3. [실환경 수용](docs/managed-pc/ACCEPTANCE_TASKS.md)과 [QB-04](docs/validation/tasks/QB-04.md), [RX 색인](docs/managed-pc/IMPLEMENTATION_TASKS.json)의 미완료 항목을 확인한다. 실행 가능한 기능 구현을 우선한다. 이전 W·AD·PC 작업과 선택형 클라우드 조사 문서는 자동 선택하지 않는다.
4. 후보가 없으면 최근 관찰과 정상 브라우저·API·워커 경로를 대조한다. 실제 진입점에서 모의 응답, 미등록 처리기, 동작이나 증거가 없는 성공을 확인하면 결함과 완료 기준을 새 카드로 등록한다. 새 근거가 없으면 막힌 단계와 재개 조건을 보고한다. 상용 서비스 가입이나 접속 PC 설치를 선행 조건으로 추가하지 않는다.

## 검증 범위

- 문서만 바뀌면 링크·수치·상태만 확인한다. 기능 변경은 바뀐 동작과 직접 영향받는 경로의 테스트만 선택한다. 실패하면 원인을 좁혀 해당 사례부터 재확인한다.
- 이미 통과한 경로는 관련 코드나 전제가 달라질 때 다시 확인한다. 공통 코드 변경으로 범위를 넓힐 때는 영향받는 경로와 이유를 먼저 적는다. DB·브라우저 검사도 같은 원칙을 적용한다.
- 개발 중에는 변경 경로만 로컬에서 확인한다. [플랫폼 스모크 10건](tests/fixtures/quality/smoke.txt)은 PR과 master 푸시 때 [GitHub Actions](.github/workflows/qa-regression.yml)에 맡긴다. 스모크 구성 변경이나 실패 재현이 필요할 때만 해당 검사를 로컬에서 실행한다. [전체 회귀](.github/workflows/qa-full.yml)는 마감 또는 명시적 요청 시 수동으로 실행한다.
- 외부 앱의 [CI API](docs/design/CI_API.md)는 플랫폼 측 계약과 격리만 관리한다. Android Target 저장소의 워크플로와 시크릿은 사용자가 관리한다.

## 매 실행의 최소 입력과 종료

1. 이 파일→Current 카드→지정 CONTRACTS 절→직접 선행 인계의 interface/검증/제약→관련 코드/저장소 지침만 읽는다.
2. Current의 실환경과 구현 중 지금 가능한 한 항목을 수행·검증한다. source audit·임시 DB/fixture·실제 PC/배포 수용을 구분하고 UI 변경은 영향을 받는 조작과 화면만 실제 브라우저에서 확인한다.
3. `docs/validation/tasks/<ID>.md`에 파일/interface·명령/결과·등급/fixture·제약/재개 조건을 남긴다. [인계 형식](docs/execution/HANDOFF.md#완료-인계-파일)을 따른다.
4. 카드 체크·소유 색인·[WORK_PROGRESS](WORK_PROGRESS.md)·관련 명세를 동기화한다. 완료한 작업서와 검증 기록은 [보관함](docs/history/README.md)으로 옮기고 참조와 색인을 함께 갱신한다. 진행 중인 항목과 자동 검사에 필요한 파일은 유지한다. 완료면 다음 준비 후보, 외부 차단이면 독립 후보로 이동한다. 외부 차단 아닌 미완료는 Current를 유지한다.
5. ID/상태/카드/계약/선행/인계/Updated/Next를 함께 갱신한다. 한 실행 후 멈추며 연속 실행 요청이 있을 때만 다음 카드를 이어간다.
6. 사용자 DB 초기화·이력 삭제·범위 밖 인프라/권한/예약·구매·배포 금지. 실제 quota/rate limit은 기록하고 자동 구매/재설정하지 않는다.

## Cursor에 전달할 지시문

```text
master에서 NEXT_ACTION.md의 Current부터 진행해. Fly 도쿄·Supabase AIQA Tokyo·현재 PC 워커는 연결을 확인했으니 재설정하지 말고 HS-4·5·6에서 새로 가능한 단계부터 실행해. 막힌 단계만 근거와 재개 조건을 남기고 가능한 다른 실환경 검증과 독립 구현을 계속해. 변경 경로만 검증하고 인계·진행표·큐를 갱신해. 로컬 결과와 운영 결과를 구분하고 실행 가능한 작업이 없을 때까지 이어가.
```
