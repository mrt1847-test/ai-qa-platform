# AI QA 플랫폼 Implementation Plan v0.8 · 보관본

> **2026-11-02 배치 확정:** [중앙 관리·실행 PC 규범](superpowers/specs/2026-11-02-managed-pc-execution-design.md)이 실행 위치/수명의 우선 규범이다. 관리 서버·DB·증거는 실행 PC와 분리한다. 초기 실행 자원은 현재 PC이며 추가 PC/선택 cloud adapter로 확장한다. 접속 PC는 웹만 사용한다. 실행 PC offline에도 서버 저장본 조회/승인은 가능하고 재녹화/테스트는 불가하다. 실제 분리 배포·단절 감지/원격 실행의 완료는 별도 근거가 필요하다.

개정일: **2026-10-31**. [v0.3 계획](../v0.3/IMPLEMENTATION_PLAN.md)과 [v0.4 계획](../v0.4/IMPLEMENTATION_PLAN.md)은 보관했다.

**Current/실행 우선순위는 [NEXT_ACTION.md](../../../NEXT_ACTION.md), 전체 진행률은 [WORK_PROGRESS.md](../../../WORK_PROGRESS.md)가 담당한다.** 이 문서의 T0–T14는 상세 설계/인터페이스 추적 단위이며, 실제 진행은33개 상위 W 아래163개 상세 작업으로 기록한다. [영역별 실행 작업서](execution/README.md)의 카드 한 개와 직접 선행을 사용한다. 모의 프런트의 완료와 제품 구현 완료는 구분한다.

> **For agentic workers:** 이전 대화/특정 모델 skill을 가정하지 않는다. docs/execution의 지정 leaf 카드·공통 계약 절·직접 선행 인계를 읽고 한 카드씩 구현한다. 사용 가능한 실행 도구/skill은 해당 환경 지침을 따른다.
>
> **이번 개정은 문서 변경이다. 기존 W01-01 완료/W01-02 차단은 보존하고 새 구현/설치/모델 호출/배포는 실행하지 않는다. 현재 상태는 TASK_INDEX와 실제 인계를 따른다.**

**Goal:** 웹 UI에서 검증 정의/실행 설정/녹화 기록을 한 자동화 케이스로 관리하고, 각 녹화 동작의 화면/로그를 승인 없이 먼저 저장한 뒤 녹화 완료 후 사람이 검토·승인하여 단일/선택/묶음 수행과 리포트로 연결한다.

**Architecture:** Web은 CUAWright authoring→승인 code package replay, Android는 Mobile-Agent authoring→플랫폼 structured action replay다. Web code는 서비스 측에서 격리하고 신뢰 driver/IPC가 등록 PC browser를 제어한다. Android는 서비스 worker의 공급자 adapter로 등록 PC Android를 제어한다. 세션/protocol 호환성은 PC-04에서 확인한다. 영구 job queue는 REC/관리 작업과 정식 ITEM을 분리하고, 실행 부모 RUN과 exact case definition/settings/procedure/data/environment snapshot을 저장한다. 승인과 저장을 분리하고 원본 QA를 분석/재실행으로 덮지 않는다.

**Tech Stack:** Python 3.11 잠정, FastAPI/Jinja2/HTMX, SQLAlchemy/Alembic과 기존 SQLite/local artifact 개발 baseline, 운영 DB/storage/secret/auth backend 미정, 서비스 worker/runner·cloud adapter, 호환성 검증할 API 모델.

**Spec:** [실행·재생·셀프힐링 상세](superpowers/specs/2026-10-31-replay-and-self-healing-design.md), [DESIGN.md](../../design/DESIGN.md), UI/API 요약은 [UI_SPEC.md](../../design/UI_SPEC.md), 상세 DB·transaction·수명/분석 규범은 [DATA_DESIGN.md](../../design/DATA_DESIGN.md), upstream은 [RESEARCH.md](RESEARCH.md). 아래 파일/함수는 신규 플랫폼 제안이며 upstream API가 아니다.

## Global Constraints

- 등록 실행 PC의 Web·Android를 웹 UI로 제공한다. 접속 PC 설치는 요구하지 않으며 서버 저장본 승인은 실행 PC online 여부와 무관하다. CLI/API demo만으로 합격 불가.
- 케이스 version이 검증 정의/설정/녹화 절차·근거를 함께 소유한다. REC/RUN/ITEM은 해당 케이스의 기록이고 TC는 선택 metadata 참조다.
- TC 0개·tc_reference=null에서도 디바이스→정보/자연어 검증→AI 녹화→저장→완료후 승인→정식 실행이 가능해야 한다. TC 등록·연결·버전 일치 gate 금지.
- **녹화 중 승인은 없다. 미승인/중단/미완성도 저장하고 완료·보관 확정 후 저장본을 검토·승인한다.**
- 각 탭/입력/swipe/back 등 action마다 전후 PNG·로그·오류·검증을 저장한다. 대표 화면 하나로 대체 금지.
- 승인 대상은 AUT version과 source/trial evidence digest다. 정식 실행은 승인된 유효 버전만, trial은 미승인도 허용한다.
- 숨겨진 사고·비밀값 원문은 기록하지 않는다. 마스킹을 디스크/전송 전에 적용한다.
- 기본 한도는 job/ITEM 600초·action50·model call80·action retry1·model retry2·USD2.00 제안. 전체 attempt 자동 retry0.
- heartbeat10초/server lease45초/worker watchdog30초/행동 전 여유10초. 총 실행 slot1·기기당1개.
- runtime DB/증거/키는 서비스 측에서 관리한다. 기존 `%LOCALAPPDATA%/AIQA/`·127.0.0.1은 개발 profile이다. 중앙 인증/TLS/저장 backend는 별도 구현·수용 전이며 현재 loopback 제한을 임의 해제하지 않는다.
- 기록된 code/action replay·선택 verifier·bounded healing은 MVP다. 초기 실행 자원은 현재 PC다. 관리/저장 서버는 분리하며 상용 cloud 실행은 선택 후속이다. 수동 녹화/영상/pause·일반 Skill Factory 추천/자가 코드 변경은 후속이다. 실행 자원 비용과 모델 API 비용을 구분한다.

- 재녹화는 기존 승인본을 유지한 새 전체 녹화다. approved/default/pin/audit는 원자 확정, 기존 suite/RUN은 exact 이전본 유지·교체 명시, revoke는 별도/no fallback이다.
- 최소 결과/승인/lineage·commit cursor/usage ledger는 장기 보존하고 상세 payload90일/PNG30일과 분리한다. provenance와 artifact 보호는 별도 테이블이다.

- 기본 `recorded_replay`의 actor는0, verifier는 check별 명시, healing은 defaultOFF·승인 scope 안에서 접수 ON/OFF snapshot이다. 결정적 검사/OFF는 모델 key 없이 동작해야 한다.
- ITEM당 치유 episode1·healer 모델 합계2회(전송 retry 포함)·30초 제안. read-only lookup 실패·미dispatch·동일 target 결정적 증명만 허용, 실제 QA 위반/불명 결과의 재클릭은 금지한다.
- 치유 후 PASS는 기존 PASS의 healing_used 부분집합, unassisted와 별도 집계한다. 원본 package/기본본은 수정하지 않고 repair proposal→새 전체 REC→OFF clean trial→사후 승인이다.
- 월1회3,000 TC의 authoring/verification/healing/maintenance 비용·시간·저장량을 표본 계측한다. 고정 월 예산과 실제 결과는 미확정이다. [v0.5 보관본](../v0.5/IMPLEMENTATION_PLAN.md)을 참조한다.

## Review Focus

1. 저장 전 승인 또는 녹화 중 review gate가 생기지 않아야 한다(T5/T6).
2. 한 목표 step에 여러 action일 때 각각의 전후 PNG/로그와 출처를 잃지 않아야 한다(T4/T5).
3. 케이스 정의/기록 수정·최신 draft/approved 혼재·다른 증거 hash는 엄격히 검증하되, 선택 TC 없음/변경/보관은 케이스를 막지 않아야 한다(T2/T6/T7).
4. 취소/lost·증거 누락·보조 job에 무조건 QA verdict를 부여하지 않아야 한다(T1/T5/T9).
5. 리포트의 7개 terminal 결과+진행=N, 최초 실패·마지막 시도·새 재실행을 혼동하지 않아야 한다(T8/T9).
6. DATA_DESIGN §11의22개 부정/경합/재녹화/분석/만료·복원 시나리오를 적정 T2/T5/T6/T8/T9/T10에서 검증한다. 단순 문서 합격을 DB 합격으로 대신하지 않는다.

## 1. 단계·의존관계

**최초 구현은 [W00-01–04](execution/00-bootstrap.md)**다. 아래 표는 기능 영역 요약이며 core 전체를 P0 환경 성공 뒤로 묶는 실행 큐가 아니다. 실제 직접 선행/환경/검증 등급은 각 카드·C14, 우선순위는 NEXT_ACTION을 따른다.


| 단계 | 작업 | 선행 | 완료 기준 |
|---|---|---|---|
| P0 기술 검증 | T0–T1 | 해당 source/환경/모델 준비, 기존 근거 재사용 | 두 플랫폼 제어·action capture boundary·Windows/좌표/IME·정리 근거 |
| P1 자산과 UI | T2–T3 | W00와 필요한 core 계약, VM 성공 불필요 | project·통합 case/data·선택 TC 카탈로그·exact revision·권한·검색/편집 UI |
| P2 실행/증거 | T4 | T2 | action별 마스킹 PNG/로그·spool/usage/예산·정형 이벤트 |
| P3 녹화·저장 | T5 | T1–T4 | UI 녹화→중간 기록→완료/중단 저장→AUT draft, 승인 불필요 |
| P4 완료 후 검토 | T6 | T5 | saved case/evidence review·trial·approve/reject·정의/동작 누락 차단 |
| P5 수행·리포트 | T7–T8 | T6 | 독립/선택/suite RUN·순차 ITEM·7결과·분모·분석/export |
| P6 내구성·출시 | T9–T10 | T8 | 두 플랫폼 UI·부정/장애·탭/PC·저장/승인 순서·리포트 gate |
| 재생 package gate | T12 | T2/T4/T5의 source 보존 | Web 격리/신뢰 driver·승인 script·Android plan·동작 actor0/OFF trial |
| bounded healing | T13 | T6/T12·승인 capability | ON/OFF·typed override·미dispatch·원본 불변/수정제안 |
| 비용 gate | T14 | T8/T12/T13 | 대표30–50 TC 표본·월3,000 TC 조건부 추정 |
| 배치 전환 | PC-04 | 최신 지시 | 중앙 관리·실행 PC 규범/계획을 먼저 따르고 기존 W를 재사용·수정·개발 전용·cloud 수용으로 매핑 |
| P7 후속 | T11 | 별도 요청 | 일반 추천·고급 녹화는 새 ADR·실측 gate |

P0는 플랫폼별 engineer2일의 탐색 한도를 제안한다. 실제 성공/일정을 보장하지 않는다. CUAWright Web authoring/계측·격리/direct replay 또는 Android 변환 gate 실패 시 엔진/배치를 재결정한다. replay를 없애거나 격리 없는 실행으로 자동 축소하지 않는다. Android만 성공해도 최종 범위를 축소하지 않는다.

위 표는 기능 묶음이며 실제 선행 관계는 WORK_PROGRESS의 W 단위를 따른다. T1의 최소 환경 탐색은 T0와 함께 하지만 영구 queue/lease 구현은 T2의 canonical DB 뒤에 진행한다. T6에 필요한 미승인 시범은 W17에서 공통 RUN/ITEM/runner로 먼저 만들고, T7/W20에서 같은 접수·실행 경로에 정식 승인 정책을 확장한다. 임시 메모리 queue나 시범 전용 runner를 제품의 별도 경로로 만들지 않는다.

## 2. 제안 제품 파일 구조 — 아직 생성하지 않음

```text
src/aiqa/contracts/                  # Case(검증정의+설정+절차)/REC/Execution/ITEM·선택 TC DTO
src/aiqa/api/{catalog,recordings,cases,executions,reports,resources,auth}.py
src/aiqa/domain/{versions,approvals,verdicts,suites,reporting}.py
src/aiqa/store/{models,queue,evidence,artifacts}.py
src/aiqa/worker/{service,runner,processes,resources}.py
src/aiqa/recording/{service,action_executor,review_manifest}.py
src/aiqa/adapters/{base,cuawright_web,mobile_agent_android}.py
src/aiqa/environments/{base,isolated_local_chromium,usb_android,app_builds}.py
src/aiqa/models/{client,compatibility}.py
src/aiqa/validation/{web,android,visual}.py
src/aiqa/web/templates/                # UI_SPEC 기본15화면·선택TC1화면
src/aiqa/web/static/                   # HTMX·최소 JS/CSS
src/aiqa/launcher.py                   # API/worker 지속 프로세스·상태/종료 안내
migrations/                           # canonical schema
third_party/{mobile_agent,cuawright}/  # 원본 SHA/subtree/LICENSE/NOTICE 구분
patches/{mobile-agent,cuawright}/      # 연동·계측 패치/변환기 버전
src/aiqa/replay/{packages,web_runner,android_runner,action_executor}.py
src/aiqa/replay/{driver,ipc}.py        # browser handle 독점·step별 신뢰 경계
src/aiqa/healing/{service,policy,proposals}.py
src/aiqa/worker/isolated_web.py        # 로컬 VM/session 수명
src/aiqa/models/broker.py             # 역할·check/episode·예산 게이트
tests/{unit,integration,acceptance}/
docs/validation/                      # 실제 측정/시나리오 근거
```

## T0: upstream·모델·action 계측 가능성 검증

**Files:** `models/compatibility.py`, `tests/integration/test_upstream_contracts.py`, `patches/mobile-agent/README.md`, `docs/validation/upstream.md`, dependency lock.

**Interfaces:** `check_binding(binding: ModelBinding, fixture: CompatibilityFixture) -> CompatibilityReport`; `describe_capture_boundaries(engine: EngineRef) -> CaptureCapability`. DTO는 T2 contracts로 승격한다.

- [ ] file URI/한글·공백 경로·provider/endpoint/action schema·unknown action 거부/usage null의 실패 fixture를 작성·실행한다.
- [ ] MobileAgent SHA `81fa28b564ef7a695521500bc15a0e1324b2b394`·CUAWright SHA `35dbcf389ce2d9a77eb22f539c79a1274ea53559`를 시작점으로 patch/lock·출처를 기록한다. README와 실제 code의 차이를 해결한다.
- [ ] CUAWright source/승인 code 변환·신뢰 driver/IPC·raw CDP/LLM 우회 차단·로컬 VM 가능성과 Android plan의 원본 model loop 없는 재생을 확인한다.
- [ ] **매 tap/swipe/type/back의 직전·반환 후** capture/log hook을 직접 연결할 수 있는지 확인한다. 기존 pre-step PNG/stdout만으로 완료 처리하지 않는다. 복합 행동은 하위 action 계측이 필요하다.
- [ ] 향후 허용한 API 모델로 이미지·좌표/행동 schema·timeout·usage 최소 시험, Web/Android 각1회 실제 관찰/행동/후 캡처를 기록한다. 데모1회는 안정성 근거가 아니다.
- [ ] `pytest tests/integration/test_upstream_contracts.py -q`와 실기록을 검토하고 commit한다. 둘 중 한쪽 또는 필수 capture boundary 미확보면 gate 실패다.

## T1: 환경 session·job/lease·취소 기반

**Files:** `environments/*`, `worker/*`, `store/queue.py`, `tests/integration/test_sessions_queue.py`.

**Interfaces:** `acquire_environment(spec: EnvironmentSpec, lease: Lease) -> SessionHandle`; `release_environment(session: SessionHandle) -> CleanupReport`; `claim_job(worker_id: UUID) -> JobSpec | None`; `cancel_job(job_id: UUID) -> JobSnapshot`.

- [ ] 원자 claim/동시 기기1개·중복 ack/runner1개·generation·취소/완료 race·watchdog을 fake clock으로 실패 시험한다.
- [ ] Windows 호스트·USB권한/IME·resize/회전·실제 touch·격리 로컬 VM Chromium/context·driver/IPC·VM 취소/Job Object 정리 근거를 확인한다. WSL/container가 필요하면 USB/ADB/화면/파일 경계를 별도 검증한다.
- [ ] job과 부모 RUN을 분리한다. REC/관리 job의 모든 terminal verdict는 null, trial/정식 ITEM만 QA 집계 경로를 사용한다.
- [ ] lease expiry는 종료 증명이 아니므로 quarantine, cleanup/recover proof 뒤 해제한다. 모델 대기 중 취소도 늦은 응답 행동을 막는다.
- [ ] `pytest tests/integration/test_sessions_queue.py -q`와 실제 Windows 종료/USB 시험을 확인하고 commit한다.

## T2: canonical 데이터·불변 버전·권한

**Files:** `contracts/`, `store/models.py`, `domain/versions.py`, migrations, `api/auth.py`, `tests/integration/test_assets_versions.py`.

**Interfaces:** `save_case_revision(case_id: UUID, spec: CaseDefinition, expected_revision: int, actor: Actor) -> CaseVersion`; `compute_case_readiness(case: CaseVersion, capabilities: CapabilitySet) -> CaseReadiness`; `set_tc_reference(case_id: UUID, reference: TCReference | None, actor: Actor) -> CaseMetadata`. CaseDefinition이 원문/검증·설정·녹화 절차를 소유하며 필수 tc_id/tc_version_id는 없다.

- [ ] 검증 부족 case draft 저장 허용·target/project scope·불변 content·승인 미복제를 먼저 시험한다. TC테이블0행/참조null에서도 case/REC/trial/approval/execution 생성 성공, TC참조 변경/보관이 기존 case hash/approval/readiness를 바꾸지 않는 시험을 포함한다.
- [ ] DATA_DESIGN §3–5의 PK·project/case composite FK·UNIQUE/CHECK·ON DELETE RESTRICT·불변 trigger·revision CAS를 migrations에 구현한다. case_steps/checks는 version 내부 projection, recording_manifests/materializations·review_evidence_entries·typed artifact owner/protection·payload 분리를 포함한다. FK 연결마다 활성화·같은 project의 다른 REC/ITEM/attempt 근거 혼입도 시험한다. UI_SPEC §7의 case+선택TC/REC/execution/ITEM/jobs·versioned datasets·analysis 관계를 구현한다. v0.2 tests/runs API를 동시에 만들지 않는다.
- [ ] replay_packages/package_steps·0..1 relation/비순환 hash·healing episode/events/override/proposals·dispatch journal·resolved ON/OFF snapshot·role model usage와 project_commit_clock·created/finalized commit_seq·item_lifecycle_events·usage_adjustments의 장기 이력을 같은 transaction에 기록한다. detail_payloads 만료가 불변 core/최소 facts를 수정하지 않는지 시험한다.
- [ ] local session/CSRF·worker enrollment/token scope·OS secret ref·감사 기록을 연결한다. 모든 하위 ID/artifact에 project 권한을 확인한다.
- [ ] 선택 TC참조는 case metadata/audit에 두고 승인 manifest와 분리한다. TC내용을 명시 가져오면 diff 제안만 만들고, 수락해 실제 case.definition을 수정할 때 새 case version/재승인을 요구한다. TC 최신 원문 자동 조회/동기화와 current/historical TC gate는 만들지 않는다.
- [ ] `pytest tests/integration/test_assets_versions.py -q`로 재시작 복원·교차 project 차단을 확인하고 commit한다.

## T3: 케이스 통합 UI·디바이스 먼저 녹화·선택 TC

**Files:** `api/catalog.py`, `api/cases.py`, `api/resources.py`, `web/templates/`, `launcher.py`, `tests/acceptance/test_asset_ui.py`.

**Interfaces:** `list_cases(project_id: UUID, query: AssetQuery) -> CursorPage[CaseView]`; `register_app_build(request: BuildRequest) -> AppBuild`; `prepare_app(session: SessionHandle, policy: SetupPolicy) -> AppPreparationResult`.

- [ ] UI01–04/06/14/15와 선택UI16의 빈 상태·검색/분류/컬럼/filter/page·미저장/409/403·복제/보관·설정/secret 미반환을 먼저 시험한다.
- [ ] UI03의 케이스 목록, UI04의 검증 내용/녹화 단계/실행 설정/실행 이력/검토·버전 탭을 구현한다. 새 녹화는 디바이스/테스트 브라우저→앱·URL/data등 정보→자연어 검증→AI 수행 순서다. TC 선택 단계는 없다. UI16의 별도 TC CRUD/선택 참조·명시 내용 가져오기는 보조 기능으로 둔다.
- [ ] installed package 기본 선택과 APK/hash/metadata·minSdk/ABI·명시 설치/초기화·dataset revision을 연결한다. 매 run 재설치하지 않는다.
- [ ] 시작 도구가 API/worker를 브라우저 탭의 자식이 아닌 프로세스로 시작하고 상태를 안내하게 한다. UI가 ADB/셸을 직접 호출하지 않게 한다.
- [ ] `pytest tests/acceptance/test_asset_ui.py -q`로 실제 웹 조작/복원을 확인하고 commit한다.

## T4: action별 전후 PNG·정제 로그·spool·usage

**Files:** `recording/action_executor.py`, `replay/action_executor.py`, `replay/driver.py`, `store/evidence.py`, `store/artifacts.py`, `models/client.py`, `tests/integration/test_action_evidence.py`, `tests/unit/test_usage_budget.py`.

**Interfaces:** `execute_action(proposal: ActionProposal, context: ActionContext) -> ActionRecord`; `append_evidence(batch: list[EvidenceEnvelope]) -> IngestReceipt`; `invoke_model(request: ModelRequest, control: RunControl) -> ModelResponse`.

- [ ] S1의 tap/type/swipe3개에 action3개·전후PNG6개·로그3개, 정상/명령실패/캡처실패·timestamp/transform 연결의 실패 시험을 만든다.
- [ ] 메모리 캡처→민감 영역/문자열 마스킹→local spool→artifact/event ACK를 구현한다. 비마스킹 원본 디스크 기록·hidden reasoning 저장 금지다.
- [ ] Web generated script는 제한 qa_runtime IPC를 사용하고 별도 신뢰 driver가 browser handle을 독점한다. read-only lookup과 dispatch를 나누고 command 전에 dispatch_started journal을 flush한다. navigation/ADB timeout은 lookup_failed로 되돌리지 않는다.
- [ ] 전 캡처 실패면 행동 중지, 후 캡처 실패면 무조건 재동작 없이 불명 상태·지연 캡처 표기를 남긴다. 누락은 기록 보존·승인 차단 정보다.
- [ ] seq/hash 멱등성·staging/ready·spool 재전송·필수 증거 pin/만료·용량 한도를 시험한다. model 역할/retry의 nullable usage·tariff·예산 예약을 계측한다.
- [ ] `pytest tests/integration/test_action_evidence.py tests/unit/test_usage_budget.py -q`와 실제 양 플랫폼 action 예시를 검토하고 commit한다.

## T5: 녹화→먼저 저장→AUT 초안

**Files:** `recording/service.py`, `api/recordings.py`, `web/templates/recording.html`, `tests/acceptance/test_recording_save_before_approval.py`.

**Interfaces:** `start_recording(request: RecordingRequest, key: str, actor: Actor) -> RecordingReceipt`; `finish_recording(recording_id: UUID, actor: Actor) -> StorageReceipt`; `stop_recording(recording_id: UUID, actor: Actor) -> StorageReceipt`; `materialize_case_draft(recording_id: UUID, manifest_id: UUID, key: str) -> CaseVersion`.

- [ ] **승인 레코드 0건인 상태에서** 정상/중단/실패·검증 부족 REC/AUT가 먼저 저장되는 시험을 작성한다. 녹화 중 approve 요청은 거부하고 기록은 지속 보존해야 한다.
- [ ] UI05에 미리보기·action/전송 count·메모·완료/중단만 제공한다. 승인 버튼/동작 승인 대기는 구현하지 않는다.
- [ ] 녹화 시작 전 입력 case version/hash를 저장하고 REC에 snapshot한다. finish/stop은 새 행동 차단→seal/flush/cleanup→stored→입력 정의/설정+실제절차/근거를 결합한 새 case version 자동 저장이다. TC 없음에도 항상 동일하다. produced version은 새 revision이고 input 덮어쓰기·뒤늦은 latest pointer overwrite를 방지한다.
- [ ] 전체 재녹화의 base version/reason·의도 유지/명시 diff·새 input/produced branch를 구현한다. 최신 draft와 current approval을 분리해 중단/오류/반려·동시/늦은 finish에도 기존 승인본이 유지되게 한다. stored/outcome/procedure/evidence/review 축을 별도 표시하고 불완전 후보를 완성본으로 자동 승격하지 않는다.
- [ ] source manifest/recovery receipt revision·manifest별 materialization UNIQUE를 연결한다. 같은 key/body 재전송은 같은 version, 다른 body409, 복구는 새 manifest/version이며 기존 source/approval/final/export 불변이다.
- [ ] T12 compiler가 준비되기 전에는 package 없음/사유 있는 draft를 저장할 수 있다. 준비 뒤 finish는 sealed source→compile/artifact ready→package/version 원자 materialization이다. 실패/나중 컴파일은 package_rebuild receipt/new version이며 기존 version에 hash를 attach하지 않는다.
- [ ] 서버 단절 시 local/spooling을 표시하고 ACK 전 stored로 표시하지 않는다. crash/terminal job 뒤에는 새 제어 권한 없이 read-only evidence 복구를 허용하며 원본 QA/terminal job 결과를 바꾸지 않는다.
- [ ] `pytest tests/acceptance/test_recording_save_before_approval.py -q`를 UI로 실행하고 Web/Android tap·type/swipe/back의 저장된 전후PNG/로그를 확인해 commit한다.

## T6: 저장 완료 후 동작 검토·trial·AUT 승인

**Files:** `recording/review_manifest.py`, `domain/approvals.py`, `validation/*`, `web/templates/case_review.html`, `tests/integration/test_post_recording_approval.py`.

**Interfaces:** `request_review(case_version_id: UUID, actor: Actor) -> ReviewSnapshot`; `review_action(review: ActionReviewRequest, actor: Actor) -> ActionReview`; `approve_case(case_version_id: UUID, evidence: EvidenceDigestSet, expected_current_approval_id: UUID | None, actor: Actor, reason: str) -> Approval`.

- [ ] recording/storing 중 승인·다른 manifest/REC/trial·필수 검증 정의/전후PNG/로그/review 누락·trial non-PASS는 승인 거부 시험을 작성한다. 거부/반려가 저장본을 삭제하지 않아야 한다.
- [ ] ‘승인 및 기본 실행본으로 사용’은 approved event·required artifact_protections·current_approval CAS·audit를 한 transaction에서 확정한다. 부분 실패 rollback·GC/철회/동시 승인409·review 임시 보호 만료를 시험한다. 기존 승인을 자동 철회하지 않고, 별도 revoke는 보호90일 유예/현재 pointer 정리/no fallback·queued 차단/진행 취소를 원자 기록한다.
- [ ] UI07에 source/trial 범위·동작별 전후/명령·검증·retry·검토함/수정 필요와 review counts를 구현한다. 저장은 선행 완료 상태다.
- [ ] completed source·complete procedure/evidence만 승인하고 source REC와 exact trial ITEM의 action→attempt→job membership·artifact hash를 검증한다. 전체 재녹화 실패/중단/반려에서도 이전 default/suite/RUN은 유지되는지 확인한다.
- [ ] 동일 AUT/replay package의 새 trial은 healing OFF·일반 actor0·현재 QA oracle로 수행한다. 필요한 verifier는 허용하고 model key 없는 결정적 trial을 검증한다. engine done/click 성공만으로 PASS 금지·필수 경로 latch를 적용한다.
- [ ] approve/reject/revoke의 actor/time/reason·case 정의/설정/절차/source/trial/action digest를 결합한다. TC 조회/연결이 승인 조건으로 끼어들지 않게 하며 새 revision에 승인을 복사하지 않는다. 원본 REC·승인 evidence는 pin한다.
- [ ] `pytest tests/integration/test_post_recording_approval.py -q`와 UI 승인/반려→새 draft→trial/재승인 동선을 검토하고 commit한다.

## T7: 단일·선택·묶음 공통 수행

**Files:** `api/executions.py`, `domain/suites.py`, `store/queue.py`, `web/templates/{execution_setup,execution,suites}.html`, `tests/integration/test_execution_items.py`.

**Interfaces:** `preview_execution(request: ExecutionRequest, actor: Actor) -> ExecutionPreview`; `enqueue_execution(request: ExecutionRequest, key: str, actor: Actor) -> ExecutionReceipt`; `cancel_item(item_id: UUID, actor: Actor) -> ItemSnapshot`; `skip_item(item_id: UUID, reason: str, actor: Actor) -> ItemSnapshot`.

- [ ] preview/enqueue/claim에 exact replay package/hash·runtime/lock·resolved healing ON/OFF/scope를 snapshot한다. ON은 승인 capability/binding·예산을 확인하고 trial은 OFF다. 진행 중 토글하지 않는다.
- [ ] single1/selectionN/suiteN에 새 RUN·exact ITEM/jobs가 생성되고 중복 key·data 확장 최대100·케이스 정의 미완성·명시 제외/분모가 정확한지 시험한다. **미승인 exact case version의 purpose=trial 접수는 성공, 정식 regression/reverification은 유효 승인 없으면 거부**하는 시험을 각각 둔다. preview/enqueue/claim이 같은 purpose별 규칙을 사용해야 한다.
- [ ] UI03의 케이스 단독/선택 실행, UI08 구성/복제·명시 새 version 교체, UI09 4단계 preview/설정/접수를 연결한다.
- [ ] resource1·순차·cleanup/quarantine·continue/stop·취소/skip/finalizing race·재시작 후 중복 ITEM 없음 규칙을 구현한다.
- [ ] 새 approval/default로 전환해도 기존 suite/queued/running RUN의 exact version/approval은 고정한다. 묶음 교체는 명시 diff·새 suite_version, old revoke만 새 claim을 막는다.
- [ ] selected 실패 재실행은 새 RUN/ITEM+원본 ref/사유다. 기존 parent 결과/버전은 변경하지 않는다.
- [ ] `pytest tests/integration/test_execution_items.py -q`와 mixed UI 수행을 확인하고 commit한다.

## T8: ITEM 분석·7결과 리포트·CSV/HTML

**Files:** `domain/reporting.py`, `api/reports.py`, `web/templates/{case_run,report,comparison}.html`, `tests/unit/test_report_math.py`, `tests/acceptance/test_reports_ui.py`.

**Interfaces:** `summarize_execution(execution_id: UUID, as_of: ProjectCommitCursor) -> ExecutionReport`; `derive_display_result(item: ItemSnapshot) -> DisplayResult | None`; `add_analysis(item_id: UUID, record: AnalysisRequest, actor: Actor) -> AnalysisRecord`; `export_report(execution_id: UUID, format: ExportFormat) -> JobReceipt`.

- [ ] 7terminal+진행=N·확정 전 제외/후skip·취소직전FAIL·분모0·N10(P6/F2/B1/NOT_RUN1) 수학을 실패 시험한다. 100%완료/75%검증통과/60%전체통과/미검증2를 확인한다.
- [ ] UI10–13의 상태/판정/분석 분리·동작별 증거 확대·첫 실패/시도/설정·trial 기본 제외·단일 리포트를 구현한다.
- [ ] projects/{p}/analytics와 UI12 누적 분석을 구현한다. ITEM 관측/parent requested UTC [from,to)·KST 경계·REC/관리/trial 기본 제외·전체 이력/strict_cohort별 최근 완료를 검증한다. 원본 FAIL+새 rerun PASS는 전체2개/최근1개, 같은 ITEM attempt는1개다.
- [ ] series_key와 strict_cohort_key에 verification/data/env/build/device/browser/engine/model/prompt/oracle fingerprint를 저장해 조건 차이/혼합을 표시한다. 기대/필수 경로 변경은 다른 series, 절차 개선은 조건 확인 비교다. 최종 최소 facts는 상세 파일 없이도 조회/재집계된다.
- [ ] created/finalized commit_seq·usage ledger 기반 as_of 재현성을 시험한다. 접수 당시 진행→이후 terminal/late 비용 보정 뒤에도 과거 export의 분모/상태/비용이 바뀌지 않아야 한다.
- [ ] 결과7종을 유지하며 PASS 안의 healing_used/정상 unassisted를 분리하고 원래 lookup 오류·치유 성공/거부/실패·역할별 호출/비용을 보여준다. package/runtime/lock·요청 ON/OFF/policy와 verifier 조건을 cohort 축으로 추가한다.
- [ ] 분석/이의 의견·issue URL을 별도 저장하고 원본 verdict/최초 실패를 변경하지 않는다. 새 재실행 통과와 first/latest attempt를 함께 표시한다.
- [ ] CSV/printable HTML export의 as_of/criteria_version/snapshot·권한·마스킹/CSV안전·중간보고/만료 상태를 구현한다. localhost 외부 공유를 보장하지 않는다.
- [ ] `pytest tests/unit/test_report_math.py tests/acceptance/test_reports_ui.py -q`를 실행해 검토 후 commit한다.

## T9: 장애·보관·원본 보호 통합

**Files:** `tests/integration/test_fault_matrix.py`, `tests/integration/test_storage_review_integrity.py`, `docs/validation/faults.md`.

- [ ] REC와 ITEM 각각 모델대기취소·USB/browser/worker 중단·서버 재시작·중복/late event·업로드 단절·disk full을 시험한다. 부분 기록은 보존하고 승인 없이는 저장 안 하는 흐름이 없어야 한다.
- [ ] 늦은 model/action은 차단하고 필요한 read-only evidence 복구만 허용한다. source digest 변경은 새 보관 revision/review이며 원본 terminal 결과는 불변이다. 선택 TC 수정/보관/연결 해제가 과거/진행 case run·approval을 바꾸지 않는지도 검증한다.
- [ ] 탭 종료는 계속·재접속 복원, PC 종료/절전은 lost/정리·quarantine과 새 수행을 안내한다. runtime 지속/자동 재개를 보장하지 않는다.
- [ ] 장기 최소 facts/버전/lineage/승인·상세 payload90일/PNG·정제로그30일/ACKspool최대7일/정제debug24시간을 분리한다. provenance artifact_refs와 active protection/release를 구분해 valid old approval도 pin·revoke90일 유예·review30일 임시보호/연장·GC 경합을 시험한다. expire 뒤 참조 ID/hash·통계/승인 이력은 유지한다.
- [ ] 20GB/REC·ITEM500MB와 DB facts 공간을 구분하고, staged 파일 rename/ready ACK 사이 crash·missing/hash mismatch·delete_pending 경합을 시험한다. 일관 SQLite backup+그 시점 artifact manifest/hash 임시 보호·복원 FK/integrity/최소 facts 검사를 포함한다. secret/hidden reasoning 비저장은 유지한다.
- [ ] 각 장애 최소3회·`pytest tests/integration/test_fault_matrix.py tests/integration/test_storage_review_integrity.py -q` 결과를 기록하고 commit한다.

## T10: 양 플랫폼 UI 출시 gate

**Files:** `tests/acceptance/test_mvp_ui_matrix.py`, `docs/validation/mvp-results.md`, 운영/알려진 제약 안내.

- [ ] UI_SPEC §9의21개 합격 시나리오와 DATA_DESIGN §11을 UI로 실행한다. TC생성없이 디바이스→정보/자연어 검증→REC→동작별저장→완료→저장본 검토/승인→독립/선택/suite→리포트/분석/재실행을 포함한다.
- [ ] Web/Android 정상 각20회(첫attempt≥18/20·허용 retry포함≥19/20 제안), 값불일치/요소부재/timeout 각5회, UI위치/문구변경 각5회, 거짓PASS0을 사람 oracle과 대조한다. 기준은 초기 제안이며 일반 성공률 보장이 아니다.
- [ ] artifact·로그·review 누락 승인이0, 녹화중승인0, 미승인저장성공, 중복기기소유/외부행동·terminal덮어쓰기·secret유출0을 확인한다.
- [ ] 합성 ITEM10,000/action100,000에서 metadata 추세 p95≤1초/이벤트200개 page≤500ms 제안 목표의 query plan/실측을 기록한다. 미달 시 원인/인덱스/query를 조정하며 입증 전 성능 보장으로 쓰지 않는다.
- [ ] 시간p50/p95·모델 measured/estimated/partial·점유/저장량, 프로젝트/버전/분모·PC/탭·키보드/복원/오류 UI를 측정한다.
- [ ] `pytest tests/acceptance/test_mvp_ui_matrix.py -q`와 근거 RUN/REC/ITEM·human label을 검토해 설계/사용 안내를 실제 구현과 맞춘다. 두 플랫폼+모든 핵심 UI 동선 충족 전 MVP 완료로 표시하지 않는다.

## T12: 승인 code/action package·직접 replay·격리

**Files:** `replay/{packages,web_runner,android_runner,driver,ipc,action_executor}.py`, `worker/isolated_web.py`, migrations, `tests/integration/test_replay_packages.py`, `tests/integration/test_replay_isolation.py`.

**Interfaces:** `compile_replay_package(source_manifest_id, target_kind) -> ReplayPackage`; `validate_replay_package(package_id) -> ReplayReadiness`; `ReplayRunner.run(spec: ExecutionSpec, sink: EventSink, control: RunControl) -> ReplayOutcome`; `ReplayActionExecutor.execute(action: RecordedAction, context: ActionContext) -> ActionRecord`. 상세은 실행 상세 §3–4·7이다.

- [ ] 입력/부분 package0·ready1개·hash 비순환·compiler 실패 보존·package_rebuild/new version·중복 materialization을 먼저 시험한다. package_rebuild purpose/schema·동일 case source ref·관리 job owner null/QA null·worker slot만 사용·physical session/기기/브라우저/모델 제어 권한 없음도 검증한다.
- [ ] CUAWright source script/trace→승인 IPC script/lock/mapping을 만들고 source/hash/변환 lineage를 보존한다. raw Playwright/CDP·임의 LLM/helper·직접 network/action 우회를 거부한다. 별도 권한/네트워크의 신뢰 driver가 browser와 전후 capture·lease를 독점한다.
- [ ] 서비스 측 격리 환경의 폐기 디스크/계정/egress·secret 무주입·취소/정리를 확인한다. 기존 같은 PC VM 검증은 local 제공자 이력이다. 임시 폴더/Job Object/정적 검사만으로 격리 성공 처리하지 않는다.
- [ ] Android recorder output→stable step/target/좌표/condition plan을 신뢰 ADB runner로 재생한다. 원본 Mobile-Agent model loop를 호출하지 않으며 rotation/해상도/미지원 상태 불일치를 차단한다.
- [ ] `python -m pytest tests/integration/test_replay_packages.py tests/integration/test_replay_isolation.py -q`와 실제 양 플랫폼의 모델 key 제거·endpoint 차단·결정적 검사/OFF trial을 확인한다. actor/verifier/healer0회·각 실제 action 증거가 필수다. W16/승인 회귀 시험도 재실행한다.

## T13: bounded self-healing·수정 제안

**Files:** `healing/{service,policy,proposals}.py`, `models/broker.py`, `replay/action_executor.py`, `api/executions.py`, `web/templates/{execution_setup,case_run,case_review}.html`, `tests/integration/test_self_healing.py`.

**Interfaces:** `HealingService.propose(request: HealingRequest, control: RunControl) -> HealingProposal`; `validate_healing_proposal(proposal, approved_policy, observation) -> HealingDecision`. DTO/정책은 실행 상세 §5·7, schema는 DATA_DESIGN §3.2.1이다.

- [ ] default OFF/승인 capability·접수 ON/OFF snapshot/동시 episode 멱등·ITEM당1개/모델 합계2회(전송 retry 포함)/30초를 실패 시험한다. normal replay에는 healer 호출0이다.
- [ ] read-only lookup 실패·dispatch_started 없음·동일 target의 결정적 role/name/context 또는 resource-id/text/화면 조건·unique/visible/enabled일 때만 structured override를 수락한다. 임의 code를 즉시 실행하지 않는다.
- [ ] 유효 QA/path 위반·새 navigation/입력 변경·visual-only target·rotation mismatch·click navigation timeout/ADB 결과 불명/후 캡처 누락은 치유 재dispatch 금지다.
- [ ] PASS+healing_used와 unassisted·원래 오류/정책/전후 증거/role usage를 저장한다. existing terminal/violation FAIL을 지우지 않는다. repair proposal 채택은 새 전체 녹화/OFF trial/사후 승인으로만 default를 바꾼다.
- [ ] `python -m pytest tests/integration/test_self_healing.py tests/integration/test_post_recording_approval.py -q`와 실제 ON/OFF·제품 결함/locator 변화·불명 결과를 확인한다.

## T14: 월3,000 TC 비용·안정성 계측

**Files:** `tools/validation/benchmark_replay.py`, `tests/integration/test_cost_accounting.py`, `docs/validation/replay-costs.md`.

**Interfaces:** `benchmark_replay(workload: WorkloadSpec, policies: list[ExecutionPolicy]) -> BenchmarkReport`. 보고 fields/정의는 실행 상세 §8을 따른다. 구체 model/provider 가격은 실행 시점 공식표/계측 tariff를 기록한다.

- [ ] role/check/episode별 모든 호출·retry·누락=null·not_used0·cache/output·as_of 보정의 계측/합계를 시험한다.
- [ ] 대표30–50 TC에 정상/제품 FAIL/locator 변경/결과 불명·각 구성3회 제안으로 결정적/OFF, 선택 verifier/OFF, 선택 verifier/ON을 같은 조건에서 비교한다. authoring/전체 재녹화 비용은 별도다.
- [ ] 월1회3,000 TC×1data×1환경을 기준으로 모델 비용 p50/p95·role 호출·정상/치유 PASS·거짓PASS/미검증·시간·저장량을 추정하고 표본/조건/미계측 범위를 표시한다. 가상 가격을 보장값으로 고정하지 않는다.
- [ ] `python -m pytest tests/integration/test_cost_accounting.py -q`와 실제 표본 보고를 확인한다. 비용이 낮아도 거짓PASS/증거/격리 기준을 완화하지 않는다.

## T11: 배치 전환과 후속 확장

현재 배치 전환은 PC-01→PC-02의 admission/접속 수명부터 수행한다. PC-04는 독립 관리 서버 인증/TLS·운영 DB/artifact/secret·원격 worker와 등록 PC driver/격리/가속/수명/증거 업로드를 작은 후속 카드로 확정한다. 상용 remote browser/device farm은 선택 후속이며 도입 시 제어API·TTL/release/고아·요금/사내망을 별도로 실측한다. Appium 지원만으로 Mobile-Agent 호환을 주장하지 않는다.

수동 조작 녹화·영상·pause/resume·부분 step 병합·일반 Skill Factory 추천/자가 코드 변경은 후속이다. 승인 code/action replay·검증/치유 분리·격리/모델0회 gate는 T12–T14의 MVP 범위다. 기본 AI 녹화 기록 저장과 혼동하지 않는다. 예약/CI/알림·TC CSV 가져오기·PDF 자동 생성은 후속이다.

## 3. 현재 상태

설계 문서와 v0.5 보관본이 있고, 후속 요청으로 [모의 프런트](../../../prototype/README.md) 및 [그 확인 기록](../../../prototype/VALIDATION.md)을 작성했다. 실제 제품의 DB/API/worker/기기·모델 연동/배포는 미착수다. 샘플의 화면/모의 상태 관리가 제품 구현 완료를 뜻하지 않는다. 구현 진행률·현재/다음 작업·완료 근거는 [WORK_PROGRESS](../../../WORK_PROGRESS.md)에서 관리한다. 총33개 W 단위이며 새 W29/Web replay·W30/Android replay·W31/healing·W32/비용을 선행 관계에 맞춰 배치한다.

v0.6의 T0–T14(T11 후속)가 상세 계획이며 필수 주 TC·TC version FK/변경차단은 제거했다. 이전 버전의 분리/동기화 규칙은 보관본 기록이며 구현하지 않는다. 화면/상태/API 요약은 UI_SPEC, 데이터 제약·원자성/재녹화·누적 facts/보관은 DATA_DESIGN, 운영/QA는 DESIGN, upstream 사실은 RESEARCH를 기준으로 삼는다.

## v0.7 실행 분해·검토 결과

T0–T14는 기능/설계 추적 단위이며 한 모델에게 통째로 맡길 작업 단위가 아니다. [WORK_PROGRESS](../../../WORK_PROGRESS.md)는33개 W를, [실행 작업서](execution/README.md)는163개 leaf/15개 영역을 관리한다. UI94개 조작·P0 32개/P1 3개·UI21/DATA22/실행10 시나리오를 직접 담당에 연결했다.

[공통 계약](../../execution/CONTRACTS.md)의 C00–C12가 파일/DTO/API/오류/소속·불변성·재컴파일·제안/메모/기기 관찰 소유·백업/복원과 모델 인계의 보완이다. contracts/는 common/cases/recordings/jobs/resources/actions/evidence/models/checks/replay/reviews/healing/reports/benchmarks 모듈로 나누며 각 카드가 정확한 경로를 지정한다.

기존 큰 작업을 단순 분할한 것에 더해 W10-11(case 설정 편집), W06-08(preview observation 소속), W06-09(영속 diff/수락)를 추가하고 notes/backup purpose·live app 관찰 session·ACK spool·불명 action retry·cursor·restore를 보완했다. [검토 기록](execution/REVIEW.md)에 근거/담당/실제 gate를 남겼다.

실제 순서는 leaf DAG다. W16-05→W29/W30→W16-07 compile 통합, W17 미승인 trial→W19 승인→W31 healing→W20 정식 확장이다. 제품 구현 진행률은0/33 W·1/163상세이며 문서 검사로 실제 동작을 보장하지 않는다. 기존 v0.6은 [보관본](../v0.6/IMPLEMENTATION_PLAN.md)에 남겼다.

## v0.8 뼈대와 차단 경로

W00-01(package/lock/pytest)→W00-02(app/settings/health)→W00-03(template/static)→W00-04(real HTTP 시작/종료)부터 진행한다. 기존 src/tests/probe/완료 인계를 재사용한다.
W04는 이 app factory에 저장/인증을, W10은 기본 layout에 업무 UI를, W12는 같은 실행 경로에 일상 launcher를 확장한다.
core 계약 구현과 live 수용을 분리하고, 외부 차단 시 독립 준비 작업으로 Current를 바꾼다. W31-07은 기존 치유 조건의 실제 수용을 보존한다. 자세한48개 직접 선행 교정/부모 gate는 [SCHEDULING](execution/SCHEDULING.md)·C13/C14다.
현재33 W/163 leaf/15영역·완료1/차단1이며 새 코드/설치/VM/모델 실행은 이번 변경에서 하지 않는다.
