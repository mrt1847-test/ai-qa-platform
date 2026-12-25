# Next Actions

Updated: **2026-12-26 (Asia/Seoul)** — [Fly.io · Supabase · 워커 PC](docs/superpowers/specs/2026-11-20-render-supabase-worker-design.md)가 현재 배치다. 웹·API는 유휴 시 멈추고 요청 시 시작하는 개발용 Fly.io 머신 한 대, 이메일 로그인과 데이터, 녹화 파일은 Supabase, Android 에뮬레이터는 워커 PC 한 대다. 접속은 브라우저만 하고 집 IP는 열지 않는다. 상용 기기 팜은 나중 선택이다.

실행 PC offline에도 서버에 commit/ACK된 녹화 조회·검토·승인은 가능하다. 재녹화·trial·정식/묶음·재실행·기기 진단은 불가하며 재연결 후 사용자가 명시 실행한다. 필수 증거/기존 OFF trial/승인 불변성은 유지한다. [정상 진입점 보완](docs/managed-pc/ENTRY_COMPLETION_TASKS.md) RX-63~71의 기존 증거는 보존한다. QA 결과·워커 정리·실제 driver의 기존 인계는 [RX-72~78](docs/managed-pc/RESULTS_AND_NATIVE_TASKS.md)에 보존한다.

실행 순서는 이 파일에서 관리한다. 현재 작업과 운영 검증을 각각 추적한다.

## Current

**실환경 · 서버·DB·워커 연결 확인, 수용 검증 진행 중** · 2026-12-26 01:42~02:01 KST

Fly 도쿄 v11(`5bd28b8`)과 Supabase AIQA Tokyo를 사용한다. API·로그인 화면은 200, 프로젝트 관리자와 비공개 버킷이 존재하며 현재 PC의 AOS16은 `ready`였다. 기존의 로컬 한정과 일괄 외부 대기는 해제했다. 초기 배포·프로젝트 생성·관리자 등록과 유효한 녹화 워커 등록을 반복하지 않는다. 미배포 변경의 검증 결과는 별도로 기록한다.

매 실행 시작 시 아래에서 새로 가능한 항목을 먼저 진행한다. 이미 확인한 설정은 만료·변경·오류가 있을 때만 다시 검사한다. 항목별로 독립 판단하며 로그인이나 모델 연결을 기다리는 동안에도 다음 구현을 진행한다.

- [ ] [HS-4](docs/validation/tasks/HS-4.md) · 확인 시 앱은 로그인 화면이었다. 로그인 세션이 준비되면 Android QA 접근과 권한을 확인한다. 로그아웃과 자연 유휴 후 재기동은 별도 확인한다.
- [ ] [HS-5](docs/validation/tasks/HS-5.md) · 02:01 KST 발급 이력은 `recording` 2건, `trial`·`regression` 각 0건이다. 녹화 전 기존 연결의 유효성을 확인한다. 작업 종료와 자원 반환 후 [목적 전환 절차](docs/managed-pc/FLY_HOSTED_RUNBOOK.md#4-android-워커-등록)에 따라 관리자가 같은 워커에 시범용, 사람 승인 후 정식용 권한을 차례로 발급한다.
- [ ] [HS-6](docs/validation/tasks/HS-6.md) · 도쿄 DB의 모델 참조와 연결은 각각 0건이었다. [서버 설정](docs/managed-pc/HOSTED_SECRETS.md)을 확인하고 키 사용 범위와 비용 한도 확정 후 모델을 연결한다. 실제 녹화와 단계별 증거 저장 → 셀프힐링 OFF 시범 → 사람 검토·승인으로 테스트용 승격 → 승인본 기본 동작 AI 호출 0회 재생 순으로 확인한다. 검증용 AI 호출은 별도 집계한다.

**다음 실작업 · [RX-21](docs/validation/tasks/RX-21.md)과 [RX-23](docs/managed-pc/ACCEPTANCE_TASKS.md#rx-23)**

- 인증된 세션이 있으면 HS-4부터, 운영 모델 사용 범위와 한도가 확인되면 HS-6의 녹화부터 진행한다. 별도 PC가 필요한 항목은 해당 단계에서만 보류한다.
- 현재 배포본은 `5bd28b8`이다. 새 복합 검사·행 격리·Android 위치 이동 복구를 실환경에서 확인하려면 배포 허용 후 서버와 워커 모두 제품 커밋 `019767c` 이상을 사용한다. 기존 버전의 로그인과 워커 상태 확인은 독립적으로 가능하다.
- [QR-09](docs/validation/tasks/QR-09.md)는 로컬 마감 완료다. 변경이나 신규 결함 없이 전체 검사를 반복하지 않는다. 운영 확인 기록·실패 이력과 [로컬 진행표](WORK_PROGRESS.md)를 구분한다.

## Next

앞에서부터 **직접 선행이 충족된 첫 미완료 카드 하나**를 고른다. 같은 행에서는 왼쪽부터 확인하고 일부가 막혀도 뒤의 독립 카드를 계속 찾는다. 범위·직접 선행·체크 상태는 링크의 해당 ID가 원본이다. 완료된 ID는 이 표에서 제거한다.

| 순서 | 카드 | 목표 |
|---|---|---|
| 1 | [QB-04](docs/validation/tasks/QB-04.md) | 해당 플랫폼의 HS/RX 수용 후 읽기 전용 후보를 대상 환경에서 검증한다. 비용·범위 확정 전 대량 실행 금지 |

## 실환경 검증 범위와 증거

HS-4~6은 실행 대상이다. 이전 Supabase에서 진행한 등록·접속 이력은 참고용이다. [HS-2 Postgres](docs/validation/tasks/HS-2.md)·[HS-3 Storage](docs/validation/tasks/HS-3.md)의 로컬 검증과 배포 환경에서 관찰한 결과를 구분한다.

| 카드 | 남은 확인 | 직접 선행 |
|---|---|---|
| [HS-4](docs/validation/tasks/HS-4.md) | API·로그인 화면 200, 계정·프로젝트 관리자 존재 확인. 로그인 이후 권한·로그아웃·유휴 재시작 확인 | 앱 세션과 자연 유휴 상태 |
| [HS-5](docs/validation/tasks/HS-5.md) | 새 도쿄 DB의 워커 응답과 AOS16 ready 확인. 다음 정상 등록 때 단일 발급 확인, 영상 부하 분리 | 관리자 세션과 유휴 워커. 해당 목적 권한이 없거나 무효일 때만 발급 |
| [HS-6](docs/validation/tasks/HS-6.md) | 외부 브라우저→AI 녹화→비공개 파일 저장·재조회→OFF 시범→사람 승인→AI0 재생→PC OFF 검토 | 운영 모델과 대상·비용 한도는 녹화에 필요. 시범·정식 권한은 각각 해당 단계에서 필요. 전원 중단은 별도 승인 후 진행 |
| [QB-04](docs/managed-pc/QUALITY_ASSERTIONS.md#qb) | 표준 TC 50개×20회 이상 재생과 별도 독립 결함 표본 평가 | QB-03, 해당 플랫폼 수용, 허용 범위·비용 한도 |
| RX-29 | 월 3,000건 비용·처리량 환산 | 기존 양 플랫폼 최종 수용 조건 유지 |

## 경로별 추가 조건

이미 설정된 Fly·새 Supabase·현재 PC는 즉시 확인한다. Web VM, 별도 PC, 비용 측정 등은 해당 경로에서만 실제 가용 여부를 판단한다.

| 대상 | 상태·재개 조건 | 막히는 범위 |
|---|---|---|
| 독립 관리 서버 | 집 Windows 공개는 사용하지 않는다. HS-1~6 준비 코드/합성 경로 완료. [초기 설치 안내](docs/managed-pc/HOSTED_SETUP_CHECKLIST.md)의 빈 체크박스는 운영 미설정 근거로 쓰지 않는다. [RX-21](docs/validation/tasks/RX-21.md) 진행 중 | Fly.io·Supabase Auth 실제 배포 수용 |
| Android·모델 키 | [AD-01](docs/validation/tasks/AD-01.md)·[RX-44](docs/validation/tasks/RX-44.md)·[RX-45](docs/validation/tasks/RX-45.md)·[RX-46](docs/validation/tasks/RX-46.md) 완료. 도쿄 서버에서 운영 모델 연결과 실행 권한 확인 시 RX-23 | 운영 키를 쓰는 Android 녹화·재생 최종 수용 |
| Web VM | 지원 VM·테스트 대상 준비 후 [RX-22](docs/validation/tasks/RX-22.md)/[RX-24](docs/managed-pc/ACCEPTANCE_TASKS.md#rx-24). RX-42·RX-60·RX-61 fixture 완료 | Web 실환경 및 양쪽 전원 종료 수용 |
| 장애·경합 검증 | 다른 접속 PC, 승인된 전원/통신 단절, 추가 워커와 공유 테스트 자원 준비 시 RX-25~27. RX-62 fixture 완료 | 실제 전원 종료·불명 행동·두 워커 수용 |
| AD-02~04 | 개발 이력으로 보존. 적용 범위는 [구현 경계](docs/managed-pc/RUNTIME_BOUNDARIES.md#카드-선택과-기존-이력)에 매핑 | 자동 선택 제외 |
| CF-01 | `future_optional_provider`, 상용 provider 선택 조사로 이동 | 현재 PC 기반 MVP의 필수 선행 아님 |
| 민감 증거 | 정제 coverage/권한/서버 ACK 없으면 실제 전송·승인 근거 준비 미완료 | 해당 실제 경로만. fixture로 제품 성공을 만들지 않음 |

## 차단되었을 때 다음 작업 선택

1. 현재 범위에서 해결할 결함은 해결한다. 외부 조건이면 ID·원인·재개 조건·영향·인계를 기록하고 소유 색인에 blocked를 남긴다.
2. 실환경 항목별로 재개 가능한 단계를 확인하고 Next에서 직접 선행과 인계가 준비된 미완료 구현 후보를 고른다. Current에서 구현 카드만 교체하고 실환경 체크리스트는 보존한다. 완료로 가장하거나 진짜 선행/보안/QA gate를 지우지 않는다.
3. HS-4~6에서 실행 가능한 실환경 경로와 네 품질 카드 문서의 미완료·추가 원인 카드를 먼저 확인한다. 후보가 없으면 TASK_INDEX(기존 W)·DEV_FOLLOW_UP_INDEX(AD/UX)·PC_EXECUTION_INDEX(전환)·[IMPLEMENTATION_TASKS](docs/managed-pc/IMPLEMENTATION_TASKS.json)(RX)를 ID로 합쳐 요약만 조회한다. RX 색인의 feature_implementation을 먼저 선택한다. release_acceptance가 blocked여도 구현 후보를 유지한다. 기존 W/AD는 [구현 경계](docs/managed-pc/RUNTIME_BOUNDARIES.md)의 매핑을 따르며 CLOUD_TASK_INDEX의 future_optional_provider는 자동 선택하지 않는다.
4. 후보도 없으면 [정상 경로 보완 카드](docs/managed-pc/ENTRY_COMPLETION_TASKS.md)의 완료 인계가 일반 브라우저/API/worker 진입점까지 확인했는지 대조한다. 제품 요청에서 fixture 기본값·미등록 handler·무동작 성공·증거 없는 완료가 보이면 구현 결함으로 카드에 남긴다. 확인한 기능 공백이 없을 때 재개 조건을 보고한다. 새 근거/환경 변화가 있을 때만 차단을 재평가한다. 고객 접속 PC 설치나 상용 provider 가입을 우회 필수 조건으로 만들지 않는다.

## 검증 범위

- 문서만 바뀌면 링크·수치·상태만 확인한다. 기능 변경은 바뀐 동작과 직접 영향받는 경로의 테스트만 선택한다. 실패하면 원인을 좁혀 해당 사례부터 재확인한다.
- 이미 통과한 경로는 관련 코드나 전제가 달라질 때 다시 확인한다. 공통 코드 변경으로 범위를 넓힐 때는 영향받는 경로와 이유를 먼저 적는다. DB·브라우저 검사도 같은 원칙을 적용한다.
- 로컬 전체 회귀는 QR-09처럼 전체 결과가 필요한 마감 작업이나 사용자의 명시적 요청이 있을 때만 실행한다. 카드 전환 때마다 반복하지 않는다. 기존 CI 병합 검사는 유지한다.

## 매 실행의 최소 입력과 종료

1. 이 파일→Current 카드→지정 CONTRACTS 절→직접 선행 인계의 interface/검증/제약→관련 코드/저장소 지침만 읽는다.
2. Current의 실환경과 구현 중 지금 가능한 한 항목을 수행·검증한다. source audit·임시 DB/fixture·실제 PC/배포 수용을 구분하고 UI 변경은 영향을 받는 조작과 화면만 실제 브라우저에서 확인한다.
3. `docs/validation/tasks/<ID>.md`에 파일/interface·명령/결과·등급/fixture·제약/재개 조건을 남긴다. [인계 형식](docs/execution/HANDOFF.md#완료-인계-파일)을 따른다.
4. 카드 체크·소유 색인·[WORK_PROGRESS](WORK_PROGRESS.md)·관련 spec/추적표를 동기화한다. 완료면 다음 준비 후보, 외부 차단이면 독립 후보로 이동한다. 외부 차단 아닌 미완료는 Current를 유지한다.
5. ID/상태/카드/계약/선행/인계/Updated/Next를 함께 갱신한다. 한 실행 후 멈추며 연속 실행 요청이 있을 때만 다음 카드를 이어간다.
6. 사용자 DB 초기화·이력 삭제·범위 밖 인프라/권한/예약·구매·배포 금지. 실제 quota/rate limit은 기록하고 자동 구매/재설정하지 않는다.

## 보존할 기존 이력

기존 W 완료126/163·상위6/33, AD-01·UX-01~03 완료(4/7), RX-01~20·RX-28·RX-30~99의 로컬 구현 완료는 보존한다. [RX-87-E](docs/validation/tasks/RX-87-E.md)는 모의 모델로 검증했고 실제 모델 수용은 RX-23에서 진행한다. 현재 PC HTTPS/AVD 녹화·모의 HTTPS operational·목표 고정·Android 다스텝·타임라인·재생 패키지·claim 고정 시범/회귀·시범 승인·묶음 회귀·Check/제한 healing·자연어 구조화·Android 설치 앱 조회·명시 설치/초기화·모델 연결 검사·운영 브라우저 OIDC 로그인·Web guest 실행 연결·복수 워커 물리 자원 임대·Web 녹화/승인 패키지 재생 공통 계약·앱 조회/설치 워커 등록·구조화 모델 binding·TrustedWebDriver 로컬 실행 포트·브라우저 접수→승인본 회귀·실행 finish→ITEM QA·워커 cleanup 임대 반환·APK 영속 저장·ADB 설치 driver·실 브라우저 CDP 포트·QA·자원 복귀 여정·W11/W12 launcher 회귀까지 확인했다. 이 수는 새 분리 배치의 완료율이 아니다. 문서 수정으로 제품 완료를 추가하지 않는다.

## Cursor에 전달할 지시문

```text
master에서 NEXT_ACTION.md의 Current부터 진행해. Fly 도쿄·Supabase AIQA Tokyo·현재 PC 워커는 연결을 확인했으니 재설정하지 말고 HS-4·5·6에서 새로 가능한 단계부터 실행해. 막힌 단계만 근거와 재개 조건을 남기고 가능한 다른 실환경 검증과 독립 구현을 계속해. 변경 경로만 검증하고 인계·진행표·큐를 갱신해. 로컬 결과와 운영 결과를 구분하고 실행 가능한 작업이 없을 때까지 이어가.
```
