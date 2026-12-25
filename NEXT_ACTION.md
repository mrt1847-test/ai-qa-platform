# Next Actions

Updated: **2026-12-25 (Asia/Seoul)** — [Fly.io · Supabase · 워커 PC](docs/superpowers/specs/2026-11-20-render-supabase-worker-design.md)가 현재 배치다. 웹·API는 유휴 시 멈추고 요청 시 시작하는 개발용 Fly.io 머신 한 대, 이메일 로그인과 데이터, 녹화 파일은 Supabase, Android 에뮬레이터는 워커 PC 한 대다. 접속은 브라우저만 하고 집 IP는 열지 않는다. 상용 기기 팜은 나중 선택이다.

실행 PC offline에도 서버에 commit/ACK된 녹화 조회·검토·승인은 가능하다. 재녹화·trial·정식/묶음·재실행·기기 진단은 불가하며 재연결 후 사용자가 명시 실행한다. 필수 증거/기존 OFF trial/승인 불변성은 유지한다. [정상 진입점 보완](docs/managed-pc/ENTRY_COMPLETION_TASKS.md) RX-63~71의 기존 증거는 보존한다. QA 결과·워커 정리·실제 driver의 기존 인계는 [RX-72~78](docs/managed-pc/RESULTS_AND_NATIVE_TASKS.md)에 보존한다.

기존 W 완료126/163·상위6/33, AD-01·UX-01~03 완료(4/7), RX-01~20·RX-28·RX-30~86·RX-91~99 완료는 보존한다. 현재 PC HTTPS/AVD 녹화·모의 HTTPS operational·목표 고정·Android 다스텝·타임라인·재생 패키지·claim 고정 시범/회귀·시범 승인·묶음 회귀·Check/제한 healing·자연어 구조화·Android 설치 앱 조회·명시 설치/초기화·모델 연결 검사·운영 브라우저 OIDC 로그인·Web guest 실행 연결·복수 워커 물리 자원 임대·Web 녹화/승인 패키지 재생 공통 계약·앱 조회/설치 워커 등록·구조화 모델 binding·TrustedWebDriver 로컬 실행 포트·브라우저 접수→승인본 회귀·실행 finish→ITEM QA·워커 cleanup 임대 반환·APK 영속 저장·ADB 설치 driver·실 브라우저 CDP 포트·QA·자원 복귀 여정·W11/W12 launcher 회귀까지 확인했다. 이 수는 새 분리 배치의 완료율이 아니다. 문서 수정으로 제품 완료를 추가하지 않는다. 실행 순서는 이 파일만 관리한다. 기능 구현과 실환경 수용을 별도 트랙으로 추적한다.

## Current

**QR-01 · Windows 대용량 XML 테스트의 setup·teardown 오류 해소** · `not_started` · 직접 선행 없음. [QR-01 절](docs/managed-pc/QUALITY_BASELINE.md#qr-01)과 [C00](docs/execution/CONTRACTS.md)만 읽고 시작한다. 짧은 매개변수 ID로 실제 대용량 입력과 오류 정제 검사를 모두 실행한다. 인계는 `docs/validation/tasks/QR-01.md`에 남긴다. 다음은 QA-01이다.

[회귀 신뢰성·Step 재사용 계획](docs/superpowers/plans/2026-12-25-qa-reliability.md)의 카드는 모두 계획 상태로 시작한다. [12/25 비교](docs/validation/tasks/REGRESSION_BASELINE_2026-12-25.md)는 1,899 통과·148 실패·2 오류·18 건너뜀이다. 150건 모두 이전 커밋에서도 같은 ID로 재현됐으며 원인 전수 분류는 남아 있다. 12/21의 138건과 합산하지 않는다.

## Next

앞에서부터 **직접 선행이 충족된 첫 미완료 카드 하나**를 고른다. 같은 행에서는 왼쪽부터 확인하고 일부가 막혀도 뒤의 독립 카드를 계속 찾는다. 범위·직접 선행·체크 상태는 링크의 해당 ID가 원본이다. 완료된 ID는 이 표에서 제거한다.

| 순서 | 카드 | 목표 |
|---|---|---|
| 1 | [QA-01](docs/managed-pc/QUALITY_ASSERTIONS.md#qa) | AI가 근거 없이 만족을 반환하는 경로를 서버와 최종 ITEM까지 재현·차단 |
| 2 | [QR-02](docs/managed-pc/QUALITY_BASELINE.md#qr-02) | 기존 실패·오류 대장과 새 회귀 비교 |
| 3 | [QB-01 → QB-02](docs/managed-pc/QUALITY_ASSERTIONS.md#qb) | 정상·결함·미확정 기준 자료와 오판 보고서 |
| 4 | [QA-02 → QA-03 → QA-04 → QA-05](docs/managed-pc/QUALITY_ASSERTIONS.md#qa) | 근거·구조·동일 상품·사람 판정 비교 |
| 5 | [QR-03~08](docs/managed-pc/QUALITY_BASELINE.md) | 경로·보존 시계·증적·격리·UI·필수 회귀 CI |
| 6 | [QP-01~07](docs/managed-pc/QUALITY_REPLAY.md) | 승인 대상 재생과 동적 화면 대기 |
| 7 | [QB-03](docs/managed-pc/QUALITY_ASSERTIONS.md#qb) · [QR-09](docs/managed-pc/QUALITY_BASELINE.md) | 반복 보고서와 회귀 복구 마감. 미달이면 원인별 후속 편성 |
| 8 | [QS-01~05](docs/managed-pc/QUALITY_PRODUCTIVITY.md#qs) | 공통 Step 버전·영향 조회·선택 갱신과 검증 편집 |
| 9 | [QM-01~02](docs/managed-pc/QUALITY_PRODUCTIVITY.md#qm) · [QD-01~02](docs/managed-pc/QUALITY_PRODUCTIVITY.md#qd) | 증적·재생 모듈 분리와 입력 데이터 관리 |
| 10 | [QA-06~07](docs/managed-pc/QUALITY_ASSERTIONS.md#qa) · [QP-08~09](docs/managed-pc/QUALITY_REPLAY.md) | 복합 조건과 제한 치유 |
| 11 | [QF-01~02](docs/managed-pc/QUALITY_PRODUCTIVITY.md#qf) · [QW-01~02](docs/managed-pc/QUALITY_PRODUCTIVITY.md#qw) | 원인·통계·Web 자동화 경계 |

## 실환경 수용 대기

로컬 수정과 검증 범위를 유지한다. 아래 작업은 이번 계획 작성으로 실행·승인되지 않았다. [HS-2 Postgres](docs/validation/tasks/HS-2.md)·[HS-3 Storage](docs/validation/tasks/HS-3.md) 코드와 기존 합성 증거를 보존한다.

| 카드 | 남은 확인 | 직접 선행 |
|---|---|---|
| [HS-4](docs/validation/tasks/HS-4.md) | 사용자 로그인 보고가 있다. [Fly 설정](docs/managed-pc/FLY_GITHUB_SETUP.md)을 초기화하지 않고 적용 버전·권한·로그아웃·유휴 정지 후 재시작과 [응답 시간](docs/managed-pc/HOSTED_PAGE_PERFORMANCE.md)을 확인 | 실환경 작업 범위와 접근 가능 상태 |
| [HS-5](docs/validation/tasks/HS-5.md) | 등록 PC의 SDK/AVD와 목적별 enrollment로 접속 | HS-4 실제 서버·관리자 |
| [HS-6](docs/validation/tasks/HS-6.md) | 외부 브라우저→AI 녹화→비공개 파일 저장·재조회→OFF 시범→사람 승인→AI0 재생→PC OFF 검토 | HS-5 실제 접속, 허용 모델·대상 |
| [QB-04](docs/managed-pc/QUALITY_ASSERTIONS.md#qb) | 표준 TC 50개×20회 이상 재생과 별도 독립 결함 표본 평가 | QB-03, 해당 플랫폼 수용, 허용 범위·비용 한도 |
| RX-29 | 월 3,000건 비용·처리량 환산 | 기존 양 플랫폼 최종 수용 조건 유지 |

## 외부 대기와 재사용

아래 조건은 실환경 수용을 여는 조건이다. 같은 기능의 로컬 구현과 독립 카드는 계속 진행한다.

| 대상 | 상태·재개 조건 | 막히는 범위 |
|---|---|---|
| 독립 관리 서버 | 집 Windows 공개는 사용하지 않는다. HS-1~6 준비 코드/합성 경로 완료. HS-4 실제 수용 시 [준비 체크리스트](docs/managed-pc/HOSTED_SETUP_CHECKLIST.md)를 따른다. 이전 [RX-21](docs/validation/tasks/RX-21.md) 기록은 보존 | Fly.io·Supabase Auth 실제 배포 수용 |
| Android·모델 키 | [AD-01](docs/validation/tasks/AD-01.md)·[RX-44](docs/validation/tasks/RX-44.md)·[RX-45](docs/validation/tasks/RX-45.md)·[RX-46](docs/validation/tasks/RX-46.md) 완료. **운영 모델 키**·독립 호스트 확인 시 RX-23 | 운영 키를 쓰는 Android 녹화·재생 최종 수용 |
| Web VM | 지원 VM·테스트 대상 준비 후 [RX-22](docs/validation/tasks/RX-22.md)/[RX-24](docs/managed-pc/ACCEPTANCE_TASKS.md#rx-24). RX-42·RX-60·RX-61 fixture 완료 | Web 실환경 및 양쪽 전원 종료 수용 |
| 장애·경합 검증 | 다른 접속 PC, 승인된 전원/통신 단절, 추가 워커와 공유 테스트 자원 준비 시 RX-25~27. RX-62 fixture 완료 | 실제 전원 종료·불명 행동·두 워커 수용 |
| AD-02~04 | 개발 이력으로 보존. 적용 범위는 [구현 경계](docs/managed-pc/RUNTIME_BOUNDARIES.md#카드-선택과-기존-이력)에 매핑 | 자동 선택 제외 |
| CF-01 | `future_optional_provider`, 상용 provider 선택 조사로 이동 | 현재 PC 기반 MVP의 필수 선행 아님 |
| 민감 증거 | 정제 coverage/권한/서버 ACK 없으면 실제 전송·승인 근거 준비 미완료 | 해당 실제 경로만. fixture로 제품 성공을 만들지 않음 |

## 차단되었을 때 다음 작업 선택

1. 현재 범위에서 해결할 결함은 해결한다. 외부 조건이면 ID·원인·재개 조건·영향·인계를 기록하고 소유 색인에 blocked를 남긴다.
2. Next에서 **미완료·blocked 아님·직접 선행 전부 complete+인계 보유·알려진 unavailable 환경 없음**인 구현 후보로 Current를 바꾼다. 완료로 가장하거나 진짜 선행/보안/QA gate를 지우지 않는다.
3. 위 네 품질 카드 문서의 미완료·추가 원인 카드를 먼저 확인한다. 후보가 없으면 TASK_INDEX(기존 W)·DEV_FOLLOW_UP_INDEX(AD/UX)·PC_EXECUTION_INDEX(전환)·[IMPLEMENTATION_TASKS](docs/managed-pc/IMPLEMENTATION_TASKS.json)(RX)를 ID로 합쳐 요약만 조회한다. RX 색인의 feature_implementation을 먼저 선택한다. release_acceptance가 blocked여도 구현 후보를 유지한다. 기존 W/AD는 [구현 경계](docs/managed-pc/RUNTIME_BOUNDARIES.md)의 매핑을 따르며 CLOUD_TASK_INDEX의 future_optional_provider는 자동 선택하지 않는다.
4. 후보도 없으면 [정상 경로 보완 카드](docs/managed-pc/ENTRY_COMPLETION_TASKS.md)의 완료 인계가 일반 브라우저/API/worker 진입점까지 확인했는지 대조한다. 제품 요청에서 fixture 기본값·미등록 handler·무동작 성공·증거 없는 완료가 보이면 구현 결함으로 카드에 남긴다. 확인한 기능 공백이 없을 때 재개 조건을 보고한다. 새 근거/환경 변화가 있을 때만 차단을 재평가한다. 고객 접속 PC 설치나 상용 provider 가입을 우회 필수 조건으로 만들지 않는다.

## 매 실행의 최소 입력과 종료

1. 이 파일→Current 카드→지정 CONTRACTS 절→직접 선행 인계의 interface/검증/제약→관련 코드/저장소 지침만 읽는다.
2. Current 하나를 수행·검증한다. source audit·임시 DB/fixture·실제 PC/배포 수용을 구분하고 UI 변경은 실제 브라우저/키보드·오류·샘플 UI 일관성을 확인한다.
3. `docs/validation/tasks/<ID>.md`에 파일/interface·명령/결과·등급/fixture·제약/재개 조건을 남긴다. [인계 형식](docs/execution/HANDOFF.md#완료-인계-파일)을 따른다.
4. 카드 체크·소유 색인·[WORK_PROGRESS](WORK_PROGRESS.md)·관련 spec/추적표를 동기화한다. 완료면 다음 준비 후보, 외부 차단이면 독립 후보로 이동한다. 외부 차단 아닌 미완료는 Current를 유지한다.
5. ID/상태/카드/계약/선행/인계/Updated/Next를 함께 갱신한다. 한 실행 후 멈추며 연속 실행 요청이 있을 때만 다음 카드를 이어간다.
6. 사용자 DB 초기화·이력 삭제·범위 밖 인프라/권한/예약·구매·배포 금지. 실제 quota/rate limit은 기록하고 자동 구매/재설정하지 않는다.

## Cursor에 전달할 한 문장

```text
master에서 NEXT_ACTION.md의 Current 기능 하나를 실제 진입점에 구현하고 로컬 검증·인계·큐를 갱신해줘. 운영 키·독립 서버·VM 대기는 실환경 카드에 남기고, 구현에는 로컬 fixture를 써. 차단되면 색인의 다른 feature_implementation 후보를 먼저 조회해. 실환경 완료는 별도 증거로만 기록해.
```
