# 실행 공통 계약 · 제품 설계 v0.6 / 작업계획 v0.8

> **2026-11-02 배치 확정:** [중앙 관리·실행 PC 규범](../history/2026-12-26/superpowers/specs/2026-11-02-managed-pc-execution-design.md)이 실행 위치/수명의 우선 규범이다. 관리 서버·DB·증거는 실행 PC와 분리한다. 초기 실행 자원은 현재 PC이며 추가 PC/선택 cloud adapter로 확장한다. 접속 PC는 웹만 사용한다. 실행 PC offline에도 서버 저장본 조회/승인은 가능하고 재녹화/테스트는 불가하다. 실제 분리 배포·단절 감지/원격 실행의 완료는 별도 근거가 필요하다.

규범 기준일: 2026-10-31. **구현·검증할 계약**이며 이 문서만으로 DTO/API/DB/VM/시험 전체가 완료됐다는 뜻은 아니다. 실제 완료 범위는 WORK_PROGRESS와 인계를 따른다. 2026-11-01 보완: [계약 수정 결과](../history/2026-12-26/validation/reviews/2026-11-01-remediation-result.md).
[읽는 순서](../history/2026-12-26/execution/README.md) · [인계 양식](HANDOFF.md) · [검토·보완 기록](../history/2026-12-26/execution/REVIEW.md).
작업자는 담당 카드에 지정된 절과 선행 작업의 인계 기록을 읽는다. 이전 채팅은 필수 입력이 아니다.

## C00 · 실행 범위와 공통 완료 규칙

- 최초 설계 개정은 문서 작업이었다. 구현 요청 뒤 상세 작업 ID와 실제 인계로 진행한다. 현재 core 구현과 검토 보완의 증거는 WORK_PROGRESS를 따르며, 설치·모델/기기 실행·배포까지 완료됐다고 추정하지 않는다.
- 파일 경로는 저장소 root 기준이다. 제품 Python은 `src/aiqa/`, 시험은 `tests/`, 운영 런타임 DB/증거/키는 서비스가 소유한다. `%LOCALAPPDATA%/AIQA/`는 로컬 개발 profile이다.
- 큰 `contracts.py` 대신 `src/aiqa/contracts/{common,cases,recordings,jobs,resources,actions,evidence,models,checks,replay,reviews,healing,reports,benchmarks}.py`로 나눈다. `__init__.py`는 필요 시 재노출만 한다. root 계획의 과거 contracts.py 표기를 이 책임 경계로 구체화한다.
- API만 관리 DB에 접근한다. worker/격리 실행기는 인증 HTTP·정제 spool을 쓴다. 초기 hosted profile은 관리 호스트의 SQLite와 API 단일 writer를 계획한다. 긴 모델/파일 작업 중 DB transaction을 잡지 않는다.
- Web은 CUAWright authoring과 신뢰 driver의 승인 code replay다. Android는 Mobile-Agent authoring과 Android adapter의 저장 action replay다. [구현 경계](../managed-pc/RUNTIME_BOUNDARIES.md)에 고정 엔진 hook, AD-01 관찰 재사용과 실제 검증 카드를 지정한다. 두 플랫폼 모두 MVP다.
- TC는 선택이다. 케이스가 검증 정의/설정/녹화 절차/증거를 소유한다. 녹화 중 승인0, 미승인/실패/중단 기록도 먼저 저장한다.
- 일반 replay actor0, 검증 AI는 명시 check에만, healing은 기본OFF다. 실제 검증 실패와 원본·기본 실행본을 AI가 자동 변경하지 않는다.
- 상세 작업은 선행 근거 확인 → 지정 부정 시험/검증 → 해당 범위 구현 → 검사/화면/실제 환경 확인 → diff 검토 → 근거/인계 갱신 순서로 수행한다. 단순 CSS·문구는 필요한 화면 확인으로 검증한다.
- 시험 파일/함수·명령은 **미래 산출물**이다. 미실행 검사를 PASS로 쓰지 않는다. 장비/키가 없어 SKIP이면 자동 검사와 별도로 실제 gate는 차단/미실행이다.
- 상세 작업 완료는 체크와 인계 근거가 함께 있어야 한다. W 완료는 소속 상세 작업 전부 완료 + 상위 통합 조건 확인이다. 부모 W가 끝날 때까지 기다리는 대신 상세 작업 DAG를 따른다.
- 계약을 바꾸면 DTO 소유 작업·소비 작업·관련 root 설계/추적표를 함께 수정하고 영향을 기록한다. 사용자 결정 → 영역별 규범(DATA/UI/실행 spec) → 이 보완 계약 → 작업 카드 순으로 대조하며, 충돌 발견 시 REVIEW에 기록하고 해소 전 소비 구현을 차단한다.
- 문서 검사 통과는 제품 시험 통과가 아니다. 기존 prototype은 v0.5 모의 UI이며 실제 DB/engine 근거가 아니다.

## C01 · 공통 타입·API·오류·UI 상태

공통 타입의 UUID/hash는 실제 형식을 따른다. AUT/REC/RUN 같은 화면 ID·sha256:example 등 root 대표 JSON의 축약은 설명용이며 API fixture로 복사하지 않는다. CaseEditInput/CaseVersionView의 정식 필드는 settings다. 화면 예시의 execution_settings 표시는 같은 설정의 설명용 이름이며 별도 저장 원천이 아니다.

```text
UUID = UUID 문자열                    UtcInstant = timezone 있는 UTC ISO8601
Fingerprint = "sha256:" + 64자리 hex    Money = decimal 문자열 + ISO currency
EngineRef = {source_sha, patch_hash, dependency_lock_hash, adapter_version}
SecretRef = {project_id, ref_id, revision}; 실제 값/원문 hash는 저장 DTO에 없음
Actor = {actor_id, project_scope, is_local_owner}; WorkerScope = {worker_id, permitted_projects, permitted_purposes}
CursorPage[T] = {items: list[T], next_cursor: str|null, snapshot_seq: int}
ErrorResponse = {error: {code, message, fields: {field: [message]}, retryable, request_id, current_revision?}}
MutationReceipt = {request_id, resource_id, committed_seq, replayed: bool}
GateDecision = {passed: bool, reasons: [Reason], evidence_refs: [str]}
Reason = {code, field_or_owner?, message, action_href?}
```

API prefix는 `/api/v1`이다. 각 route의 project는 path/owner에서 서버가 확인한다.
browser session/actor/project scope + mutation CSRF/Origin과 worker token/purpose/generation은 별도다.
개인 모드도 인증 없는 mutation을 열지 않는다. 로컬 launcher가 일회용 nonce를 fragment로 전달하고 동일 Origin session bootstrap POST에서 소비하는 방식을 W04-03의 구현 선택으로 고정한다. nonce는 URL query/접근 로그/localStorage에 남기지 않고 60초 만료·1회 사용이다. worker enrollment는 인증된 browser 조작으로 별도 token을 발급한다. 이는 로컬 개발 인증 구현의 범위다. 중앙 서비스 로그인·프로젝트 권한·HTTPS·세션 만료/폐기는 cloud MVP 수용 대상이며, 로컬 nonce/is_local_owner를 인터넷 인증으로 재사용하지 않는다. SSO 방식은 별도 결정한다.

- 장기 작업은202 `{job_id, recording_id?, execution_id?, status_href}`, 동기 신규 저장201, 수정/동일 receipt 재전송200을 사용한다. 최초 응답은 원래 receipt와 함께 보존한다.
- schema/field422, revision·key/body·hash 충돌409, 권한403, 타 소속/존재 은닉404, 미인증401, 저장 공간 부족507, upload 크기413, 증거 파일 만료410이다. 응답에 stacktrace/secret을 넣지 않는다.
- mutation은 `Idempotency-Key`, version/pointer 수정은 `If-Match` 또는 명시 expected ID를 요구한다. (actor,project,operation,key)와 body hash를 7일 보관한다. 같은 body는 같은 receipt, 다른 body409, 7일 뒤는 새 요청이므로 client는 UUID를 재사용하지 않는다. manifest/approval의 업무 unique 제약은 7일 후에도 유지한다.
- 구현의 browser CRUD receipt는 business write와 같은 transaction에서 확정하며 재전송은 원 body/HTTP200을 반환한다. 민감 입력의 비교에는 원문 SHA가 아닌 OS 사용자 보호 key 기반 HMAC을 쓴다. 재접속해도 local owner actor는 유지하고 CSRF GET은 기존 cookie-bound token을 읽기만 한다. 최초 프로젝트 1개의 동일 Origin 로컬 setup 이후 프로젝트 생성에도 session/CSRF가 필요하다. 팀/원격 인증 완료라는 뜻은 아니다.
- cursor 기본25/최대100, filter/sort allowlist와 안정적인 ID tie-break를 사용한다. 목록 cursor·project commit seq·attempt local_seq는 다른 타입이다.
- UI 공통 상태는 loading(기존 값/마지막 갱신 유지·중복 제출 비활성), empty(다음 조작 안내), 422(입력 보존/필드 오류), 403, 409(서버 diff/재확인), stale(마지막 수신/연결 상태), missing/expired/corrupt, 미저장(저장/버리기/이동 취소)다.
- URL에는 filter/sort/page/선택 ID만, sessionStorage에는 비밀 없는 scroll/열 설정만 저장한다. secret/편집 buffer/실제 모델 key를 browser 저장소에 두지 않는다. 탭 재접속은 GET으로 복원하고 mutation을 다시 보내지 않는다.
- 1440px 기본/1024px 보조 패널 접기·keyboard/focus·색 외 상태 문구를 제공한다. 조작은 실제 API에 연결되거나 명시적 비활성 사유가 있어야 한다. 미구현을 성공 mock으로 채우지 않는다.
- 요청 거부 HTTP 오류와 claim 후 확정 ITEM의 BLOCKED/FAIL 등을 구별한다. preview 거부를 실제 검증 실패로 집계하지 않는다.

실행 PC 접속 상태는 저장본 승인/반려의 선행이 아니다. 서버 commit/ACK된 ready 증거와 기존 필수 OFF trial·검토/hash/보관 조건으로 판정한다. 새 녹화/재녹화·trial/정식/rerun은 접수·claim/dispatch에서 현재 자원/worker 상태를 다시 검사하고 offline 자동 예약을 만들지 않는다. PC-01은 명시 inventory/quarantine admission, PC-02가 서버 수신 heartbeat/자동 단절 감지·claim을 소유한다.

worker claim의 additive `snapshot.case_context`는 `case-context-v1`의 project/job/attempt/generation/purpose·REC/ITEM owner·고정 case version/hash·package ID/hash·objective/preconditions/steps/check/expected/path·target·참조-only secret descriptors/verifier SOURCE config와 `context_hash`다. 공급자는 [B2.1](../history/2026-12-26/validation/tasks/RX-87-B2-CONTEXT.md), 소비/검사 시점은 [B2.2/B2.3](../history/2026-12-26/managed-pc/CASE_CONTEXT_CONSUMER_TASKS.md)이다. context_hash는 metadata 식별자이며 새 lease/model grant가 아니다. 기존 main claim/finish digest를 소급 변경하지 않는다. 정상 worker의 current fence와 사후 저장본 승인 계약은 별도다. 정상 준비된 Android builder는 이 metadata를 필수로 요구하며 type/schema/context hash와 envelope·snapshot 중복 job/attempt ID, `revision_ref`의 REC/ITEM owner, 사용 가능한 version/content/manifest/package pin을 대조한다. 누락된 current fence는 준비/관찰을 허용하지 않는다. 직접 만든 개발 fixture의 없는 metadata seam만 별도 호환하며, 제공된 null/잘못된 metadata를 무시하지 않는다. metadata 수용은 앱 준비 완료나 실제 Check 수행을 뜻하지 않는다.

## C02 · 케이스·정의·버전·선택 TC

[QS-01~05](../history/2026-12-26/validation/tasks/QS-01-05.md) · 공통 절차는 프로젝트와 버전을 고정한다. 연결한 변수 이름만 공유하며 각 케이스에 새 단계·검사 ID를 부여한다. 선택한 초안에서만 원래 구간과 최신 버전을 대조해 갱신한다. 검증 기대값 변경은 기존 원본의 검증 연결과 분리하며 새 녹화·OFF 시범·사후 승인 전에는 기존 승인본이 유지된다.

```text
CaseDefinition = {raw_text, objective, preconditions: [str],
 variables: {name: typed_value}, secret_refs: {name: SecretRef},
 steps: [{id, instruction, expected: [CheckSpec]}],
 final_expected: [CheckSpec], path_policy: {must_use: [str], forbidden: [str]}}
CaseSettings = {target_kind: web|android, execution_mode: recorded_replay,
 environment_revision_id, app_build_id?, install_policy, reset_policy, cleanup_policy,
 limits: Limits, verifier_bindings, healing_policy: ApprovedHealingPolicy}
CaseEditInput = {definition, settings, recorded_steps, parent_version_id?, expected_head?, reason}
CaseRevisionInput = {definition, settings, recorded_steps, parent_version_id?, base_version_id?,
 source_manifest_id?, reason, expected_head?, proposal_id?}
CaseVersionView = {project_id, case_id, id, revision, creation_kind, parent/base IDs,
 definition, settings, recorded_steps, source_manifest_id?, replay_package_id?,
 content_hash, verification_digest, readiness: CaseReadiness}
CaseView = {metadata, latest_draft_version_id?, current_approval_id?, selected_version: CaseVersionView}
CaseMetadata = {name, folder_id?, tags: [str], priority?, assignee?, tc_reference?, archived_at?, lock_version}
```

- `canon-json-v1`은 UTF8/key 정렬/공백 없음/유한 수/금액 문자열/schema_version 고정이다. content hash에서 이름/태그/TC/live pointer/실제 secret/파일 가용성을 제외한다. verification_digest는 목적/조건/input schema/기대/필수 path의 의미 snapshot이다.
- (project,id) UNIQUE·동일 case composite FK·참조 row DELETE RESTRICT·불변 content UPDATE/DELETE trigger를 적용한다.
- `save_case_revision(actor, case_id, input, expected_head) -> CaseVersionView`는 revision/step/check projection/CAS/audit를 한 transaction에서 확정한다. 명시 branch는 head를 변경하지 않는다. 단계 복제는 새 ID, 의미 변경은 semantic_hash 갱신이다.
- 공개 편집 API는 CaseEditInput만 받는다. source_manifest/package/approval/produced version 같은 provenance 필드는 서버 materializer만 공급하며 client가 지정하면422다. proposal_id도 수락 API에서 검증해 내부 revision으로 넘긴다.
- 의미 편집은 새 version·package=null이다. 과거 package/REC/action review/approval을 복사하지 않는다. MVP의 절차/기대/핵심 설정 변경은 새 전체 REC→package→OFF trial→review다. 동일 source 재컴파일인 package_rebuild를 의미 편집의 대용으로 쓰지 않는다.
- `GET/POST projects/{p}/cases`, `GET/PATCH cases/{c}`(PATCH는 metadata), `GET/POST cases/{c}/versions`, `GET case-versions/{v}/diff?base={b}`, `POST cases/{c}/clone|archive`다. clone은 새 AUT/draft/provenance·approval0이다.
- `GET/POST projects/{p}/folders|tags`, `PATCH folders/{f}|tags/{t}`로 분류 metadata를 편집한다. folder parent는 동일 project·순환422, 참조 중 삭제 RESTRICT·보관 사용이다. 담당자는 개인 actor 표시이며 팀 계정 관리는 후속이다.
- TC는 `GET/POST projects/{p}/tcs`, `GET/POST tcs/{t}/versions`, `POST tcs/{t}/clone|archive`, `PUT/DELETE cases/{c}/tc-reference`다. 참조만 바뀌면 case hash/승인은 불변이다.
- `POST cases/{c}/tc-import-proposals`, `POST cases/{c}/proposal-acceptances`는 exact proposal/hash + expected_head를 사용한다. diff 명시 수락만 새 case version이다. TC 수정/보관은 자동 동기화/실행 차단을 일으키지 않는다.

## C03 · 독립된 readiness·artifact 가용성

```text
CaseReadiness = {saved: bool, recordable: bool, replayable: bool, reviewable: bool,
 formal_runnable: bool, reasons: [Reason]}
RecordingView = {id, case_id, input_case_version_id, input_hash, base_case_version_id?,
 storage_status: local|spooling|stored, outcome: completed|interrupted|error|null,
 procedure_readiness: complete|incomplete|needs_review,
 evidence_completeness: complete|incomplete, latest_manifest_id?, job_id}
ArtifactView = {id, hash, bytes, content_type, storage_state, capture_metadata,
 redaction_policy_version, availability: ready|missing|expired|corrupt|pending,
 retention: {protections, expires_at?, releases}}
```

reason code는 적어도 DEFINITION_AMBIGUOUS / VARIABLE_MISSING / RESOURCE_UNAVAILABLE /
CAPABILITY_UNSUPPORTED / MODEL_BINDING_UNAVAILABLE / BUDGET_UNAVAILABLE / PACKAGE_MISSING /
PACKAGE_INVALID / EVIDENCE_INCOMPLETE / SOURCE_INCOMPLETE / TRIAL_MISSING / TRIAL_NOT_CLEAN /
TRIAL_NOT_PASS / REVIEW_INCOMPLETE / APPROVAL_MISSING / APPROVAL_REVOKED / SCOPE_MISMATCH를 구별한다.
저장 허용과 recordable/replayable/reviewable/formal을 하나의 status로 합치지 않는다.
draft 저장도 schema·secret 제약을 지켜야 한다. trial은 ready package와 현재 검사가 필요하지만 승인은 필요 없다. 정식은 exact 유효 승인도 필요하다.

typed artifact ref는 action/check/source/review/build/export/package/healing/proposal 중 정확히 한 owner를 가진다.
resource_probe의 읽기 capture는 resource_observations(project/resource/probe job/attempt/captured_at/geometry/artifact)와 artifact_refs.resource_observation_id로 소유를 연결한다. 다른 실행의 action 후 PNG로 재사용하지 않는다.
provenance ref는 영구 pin이 아니다. 같은 project라도 다른 ITEM/attempt 증거는 membership transaction에서 거부한다.
후에 missing이 드러나도 과거 QA/hash를 고치지 않고 새 승인/새 수행의 가용성을 차단한다.

## C04 · job·lease·session·취소

```text
JobPurpose = recording|trial|regression|structure|app_inspect|app_install|resource_probe|
 model_check|export|evidence_sync|package_rebuild|backup
JobSpec = {id, purpose, project_id, recording_id?, case_run_id?, payload_hash,
 source_refs, limits, status}
Lease = {resource_key?, worker_id, job_id, generation, expires_at}
EnvironmentSpec = {target_kind, environment_revision_id, resource_id, app_build_id?,
 install/reset/cleanup policies, engine_ref, viewport/geometry, allowed_scope}
SessionHandle = {session_id, attempt_id, generation, target_kind, driver_handle_ref}
CleanupReport = {released: bool, quarantined: bool, reasons, proof_refs}
```

**보완 결정:** backup을 관리 job enum에 명시한다. app_inspect는 저장 APK metadata 검사다.
실제 USB installed-package 관찰은 physical lease가 있는 resource_probe다.
recording은 REC만, trial/regression은 ITEM만, 관리 job은 두 owner null + 별도 source_refs다.
execution purpose reverification의 worker job은 regression이다.
structure는 authoring role, model_check는 maintenance role 호출이며 둘 다 관리 QA=null이다.
backup/evidence_sync/package_rebuild는 기기/browser/model 제어 권한이 없다. app_inspect도 APK code 실행은 없다.
resource_probe는 읽기 전용 관찰, app_install/reset은 명시 허용 설정으로만 한다.

- `claim_job(worker, now) -> JobLease|null`, `renew_lease(worker, token) -> LeaseView`, `acknowledge_attempt(lease, nonce) -> AttemptReceipt`, `cancel_job(actor,id,expected) -> JobSnapshot`을 사용한다.
- claim transaction이 queued 조건부 변경+lease+attempt를 만들며 ACK는 그 attempt 확인이다. 중복 ACK가 새 attempt/runner를 만들지 않는다.
- total slot1, 같은 (worker,native serial) 물리 기기1이다. project별 별칭도 같은 lease key이며 관리 job도 slot1이다.
- poll2초 / heartbeat10초 / lease45초 / worker watchdog30초 / 행동 전 lease 잔여10초 이상이다.
- 취소 유예5초 / 정리30초, process/context/IME/resource 정리 증명이 없으면 quarantine이다. lease 만료만으로 ready로 만들지 않는다.
- 전체 attempt 자동 retry0. action retry1은 미dispatch가 증명된 전달 전 실패에만 허용한다. read-only lookup/poll은 외부 명령 재전송과 구별한다. dispatch_started 이후 timeout/ACK 누락은 자동 재전송 금지다.
- job 상태는 root DESIGN §6.1과 같다: queued→preparing→running→finalizing→completed, preparing/running→cancel_requested→finalizing, queued→completed(skip)/cancelled, preparing/running/finalizing→error/lost. terminal은 completed/error/cancelled/lost다. leased/cancelling을 새 status로 추가하지 않는다.
- finalizing/terminal의 **새** 취소 요청은409다. 같은 Idempotency-Key의 기존 취소 재전송은 원래 receipt를 반환한다. UI phase replaying/verifying/healing은 job status와 별개다.
- API 재시작 중 동일 live runner의 지속은 유효 generation/watchdog 안에서만 가능하다. PC 복귀/runner 사망 뒤 checkpoint 자동 재개는 없다.
- terminal 뒤 늦은 event는 stale inbox/audit로 분리하고 결과를 덮지 않는다.

## C05 · 행동·관찰·증거·dispatch

MA05a1: worker failure/error/crash finish는 해당 REC를 stopped/error/stored/incomplete, lost/cancelled/interrupted는 stopped/interrupted/stored/incomplete로 저장한다. accepted 사용자 취소는 handler의 일반 error보다 우선한다. stored는 서버 ACK prefix의 보관이며 완전성/PASS/승인을 뜻하지 않는다. source manifest·새 version/package·approval은 생성하지 않는다. 같은 finish key/body는 원 receipt, 다른 key의 재종료와 이미 종료된 REC의 browser stop/finish는409다. 기존 성공 seal의 same-key 재확인은 유지한다. 실패 저장본의 timeline/ACK 파일 조회는 실행 PC presence를 요구하지 않는다. typed unknown 행동 로그는 별도 MA05a2다.

MA05a2: reserved ma-call before는 planned/known0이다. observed step-v1은 same-call 원본 typed action/worker/generation/before ACK, 전후 이벤트 exact pair/hash/순서/연속 prefix, 같은 geometry PNG를 요구한다. diagnostic failure-v1은 log-only로 unknown0 / acknowledged1 / known not_sent(lookup_failed1)를 저장하고 history/physical event/source 승격을 하지 않는다. 같은 call/role ACK bytes는 불변이다. normal packet이 시작되면 그 exact payload만 재확인한다. ACK 미확인은 내부 pending evidence 상태이며 finish body를 아직 만들지 않는다. metadata-only confirm_turn 후 정확한 cursor로 error/incomplete 종료하며 새 claim/native/model/capture0, 재시작 no-resume을 유지한다. 모델 turn 이전 실패 로그는 MA05a3다.

MA05a3: registered before 뒤 정상 모델 turn 수용 전 오류는 authoring-failure-v1 진단으로 구분한다. exact original policy·worker/attempt/call·관찰/before ACK에 묶고 planned/known0·native0을 유지한다. 청구/dispatch는 model receipts가 근거다. 진단은 history/실행 ACK가 아니며 ACK된 진단이 있는 원본 attempt의 cached action과 새 observation/model 요청을 모두 차단한다. 로그 복구는 고정 metadata만 확인한다. 이미지/관찰 등록 자체가 불명일 때 caller snapshot을 추정하지 않는다.

MA05a4: 서버 reconcile의 lost와 queued→cancelled도 같은 transaction에서 해당 REC만 stopped/interrupted/stored/incomplete로 끝낸다. 이 stop은 물리 cleanup 증거가 아니며 quarantine/no-resume을 유지한다. 기존 terminal REC/승인/source/다른 REC와 trial/regression QA는 바꾸지 않는다. 늦은 worker error는 저장 사실만 확인하고 source를 만들지 않는다.

MA05b1: REC 검토와 offline readiness는 실제 materialized produced version에만 묶고 None을 최신 case 후보로 fallback하지 않는다. 재녹화 base는 해당 REC의 produced/input 버전이며 준비 화면만 연다. 화면/로그 보관 표시는 complete flag뿐 아니라 해당 타임라인의 실제 stored before/after/log를 확인한다. UI 요약으로 QA/사후 승인을 생성하지 않는다.

MA05b1.2: timeline 표시 필드는 additive이며 원본 IDs/dispatch/QA와 독립이다. owner/hash 확인된 bounded known log로만 동작을 이름 붙이고 unknown/미전송/control 미관찰을 실행 성공으로 표시하지 않는다. observed도 실제 before/after/log가 모두 stored일 때만 화면·로그 수신으로 표시한다. SSR/poll은 canonical selected_action_id를 유지하며 action ID는 URL 인코딩하고 untrusted 문자열은 textContent로 넣는다. 저장 focus는 presentation 전용/no-resume이다.

MA05b1.3: 선택 상세의 typed 명령/physical 좌표는 same REC/call/ACK before/hash/원본 engine/관찰 geometry와 완료 model receipt를 로컬 pinned parser로 대조한 뒤만 표시한다. 미확인·ITEM/legacy는 일반 기록이며 명령·좌표를 추정하지 않는다. unknown은 요청, nativeNone은 제어 단계다. 서버 보관 시각과 실제 캡처 시각을 구별한다. path/read/hash/UTF8/protocol 해석 실패는 확인 필요로 표시하며 raw bytes/metadata/source/승인을 변경하지 않는다. 모델·native 호출0이다.







2026-11-01 runtime 보완: PreparedAction의 attempt identity는 Observation ID와 다르다. 같은 attempt/action의 dispatch_started 이후에는 재호출·프로세스 재시작으로 전송을 반복하지 않는다. 실제 dispatch 전과 journal flush 후에 제어/lease 여유를 검사하며, phase 객체를 다시 만들어 예산을 초기화하지 않는다.

```text
ActionProposal = {step_id, action_id, type, intent, target_binding?, coordinates?,
 input: LiteralInput|SecretRef?, approved_path_ref}
CaptureGeometry = {physical_width,height, model_width,height, transform, rotation, content_bounds}
Observation = {captured_at, geometry, sanitized_png_ref, sanitized_dom_or_hierarchy?,
 scope_fingerprint, observation_id}
ActionEnvelope = {attempt_id, action_seq, step_id, action_id, package_step_id?,
 proposal_hash, dispatch_state, before_ref?, after_ref?, log_ref?, error?, outcome_known}
EventEnvelope = {attempt_id, local_seq, captured_at, type, minimum_facts, payload_hash, body_hash}
DispatchState = planned|lookup_failed|dispatch_started|acknowledged|observed|unknown
```

- tap/type/swipe/back와 Web click/fill/scroll/select 등 P0에서 확인한 subset만 지원한다. compound step도 실제 행동마다 전후 PNG/log/시각/명령/결과/오류를 남긴다.
- capture→메모리 관찰 filter→보관용 정제 이미지/DOM/log→spool이다. secret/hidden reasoning 원문은 debug에도 저장/전송 금지다. filter/전 캡처 실패는 command0, 후 실패는 incomplete/unknown이다.
- 현재 filter는 실제 PNG의 CRC/geometry/압축 데이터를 검사하고, 신뢰할 픽셀 정제를 보장할 수 없는 민감 캡처는 거부한다. 문자열을 PNG bytes에서 치환해 정제했다고 주장하지 않는다. Native authoring에서 픽셀 정제 coverage를 연결하기 전 `secrets=()`로 이 차단을 우회하지 않는다.
- `PolicyGate.authorize(proposal, context) -> ActionDecision`, `prepare_action(proposal, observation) -> PreparedAction`, `dispatch_action(prepared, control) -> DispatchReceipt`, `observe_action(receipt, control) -> ActionObservation`을 사용한다.
- **native API보다 먼저 dispatch_started를 durable local journal에 flush**한다. 실패하면 command0, 이후 navigation/ADB timeout을 lookup_failed로 되돌리지 않는다.
- Web driver만 raw Playwright/CDP를 소유하고 script는 package에 속한 typed IPC만 쓴다. VM만 마련하고 동일 권한 script를 안전하다고 간주하지 않는다. 권한/egress/credential/host mount 분리를 실제 검증한다.
- Android는 host 지정 serial의 argument list, raw shell 없음이다. geometry/rotation/content bounds가 불명이거나 바뀌면 중지/BLOCKED, 비율 추정 tap은 없다. secret ref는 허용 input 때만 해석하고 IME는 finally 복구·실패 quarantine이다.
- 원래 미전송 capture와 나중 재관찰은 별개다. 후자는 after_delayed이며 즉시 후 PNG 누락을 채우지 않는다.
- artifact는 staging→같은 볼륨 tmp flush/hash→rename→DB ready/ref/ACK다. ready 파일이 없거나 바뀌면 missing/corrupt다.
- runtime `ArtifactUpload`는 `project_id, owner_kind(REC|ITEM), owner_id, attempt_id?, action_id?, check_id?, role, filename, media_type, declared_hash, declared_length, body`다. before/after는 해당 attempt의 action, check는 check ref가 필수다. 그 외 recording source/log는 REC ref로 보존한다. 다른 management owner는 후속 소유 작업에서 typed 관계를 구현하기 전에는 거부한다. MIME와 소속을 확인하기 전에 dedup/ACK하지 않는다. Worker HTTP upload도 같은 key/body의 원 receipt와 다른 body409를 보존하며 lease 판단에는 서버 시각을 쓴다.
- spool 7일 자동 정리는 **ACK된 것만**이다. 미ACK는 기한으로 버리지 않고 공간 부족 시 새 행동 중지/부분 보존/복구 안내다. server receipt/hash 확인 없이 삭제하지 않는다.
- ACK 파일을 지워도 prefix/seq/hash metadata는 유지한다. 새 recovery manifest의 파일은 기존 경로를 덮어쓰지 않고 별도 object 경로를 쓰며 prior manifest를 연결한다. 복구 파일 stage/flush와 DB writer transaction을 분리하고, metadata/job receipt만 원자 확정한다. delayed는 여전히 즉시 후 증거가 아니다.

## C06 · 모델 역할·Check·usage·예산

B2.3b3a: exact ITEM package.source_manifest의 annotation만 optional case-context-v1.check_bindings로 투영한다. Android replay의 immutable input/source-content/derived-manifest/binding hash와 resolved NativeSource의 frozen manifest_id/hash를 대조하고 불변 boundary/target pin으로 보존한다. raw claim을 바꿔 다른 source를 섞거나 최신 head로 fallback하지 않는다. 기록/Web annotation은 거절한다. 저장/투영/worker의131072bytes는 compact UTF8 논리 문서 한도이며 escaped JSON/envelope로 재정의하지 않는다. valid pin은 검증/모델/승인 grant가 아니고 b3b/c 전 required unknown을 유지한다.

B2.3b3b0: UIAutomator XML은 strict UTF8/NUL·DTD·ENTITY 거절/단일 root·exact rotation/byte·UI node·depth 한도를 지키는 pure 포트에서 명시 package/resource 사실만 반환한다. private/missing/duplicate/unreadable는 redacted/missing/ambiguous/unavailable이며 QA 결과가 아니다. visible/value를 node 존재/text로 추정하지 않는다. local raw text는 repr/오류 context에서 제외하고 저장·정제/실제 관찰 시점 권한은 reader/evaluator 소유다.

RX-87 검증 연결 편집: 녹화 페이지는 검증 시점 후보만 저장한다. 실행 적용은 아직 지원하지 않으며, 승인된 연결이 없으면 단계 검증을 성공으로 처리하지 않는다. 저장 manifest hash가 다음 CAS이고 검토 링크는 그 version만 연다. 새 후보는 승인이 아니다.

원본 자식이 모델 응답 뒤에 파이프를 닫으면 부모는 `child_closed`로 멈춘다. 그 경로의 native 전송은 0이고, 같은 자식을 다시 실행해 재클릭하지 않는다. 녹화 세션도 그 종료를 source나 승인으로 만들지 않는다. source v2의 swipe는 모델 좌표가 아니라 물리 픽셀과 지속 시간으로 봉인되고, Back은 keycode 4다. 케이스 변수에 있는 문자는 그 값 그대로 봉인되고, 변수에 없는 문자는 전송하지 않는다. 논리 단계와 그 검증은 source 봉인 뒤에도 남고, native 동작 id로 바뀌지 않는다. 정상 handler의 두 번째 모델 요청은 서버가 만든 직전 이력을 쓰고, 동작 journal은 observed까지 기록한다. worker 연결을 닫아도 봉인된 version의 검토 화면은 열리고, 그 방문은 승인이 아니다. 그 package의 trial pin은 봉인된 물리 좌표만 재생하고 모델 좌표로 다시 쓰지 않는다. 재생의 탭·스와이프·입력·키는 별도 wait 동작 없이, 입력 전에 저장된 대상 또는 안정된 화면을 보고 한 번만 보낸다. 리소스가 없는 최종 Assertion은 `ai_visual`일 때 시각 검증 결과로만 판정하고, Mobile-Agent의 녹화 중 `terminate`를 재생 성공으로 쓰지 않는다. 정의 화면에서 고른 화면 의미는 `kind=visual`로 저장되고, 시각 검증 정책이 없으면 성공이 아니다. 그 문장은 녹화 목표에 `final:{id}:visual:{문장}`으로 실리며, 목표 문자열 자체가 재생 성공은 아니다.

RX-87 fixture check: `require_case_context`가 꺼진 Android replay는 `context.checks`를 제품 판정이나 모델 호출로 쓰지 않는다. 서버 pin 평가는 그 경로가 켜진 replay만 한다. replay worker 호출과 `model_call_facts`는 모두 0이다. 실기기 수용은 RX-23이다.

RX-87 상위 대조: OFF 반복, locator만 복구, episode 상한, 취소·임대, OFF0/ON/소진/실패/재사용은 로컬 증명으로 체크했다. replay 모델 호출량과 RX-98 서버 gate의 일치, 그리고 `require_case_context`가 꺼진 경로의 fixture check 분리는 아직이다.

RX-87 claim 재사용: 한 Android replay handler가 서로 다른 API claim을 이어서 받아도 둘째 claim의 행동 수는 1이고 healer·dispatch 누적과 이전 시계의 시간 초과로 막히지 않는다. package hash는 두 claim이 같다. 이 상태 닫기는 PASS가 아니다. 실기기 수용은 RX-23이다.

RX-87 취소·임대: 저장된 FAIL이 있으면 실행 취소는 409이고 package hash는 유지된다. cleanup은 임대를 반환하고 격리하지 않는다. `cancel_requested`와 임대 소진은 재생 동작 0이며 snapshot package hash를 바꾸지 않는다. 실기기 수용은 RX-23이다.

RX-87 OFF claim: 실제 worker claim의 OFF pin은 승인 동작만 재생하고 actor·healer·verifier 호출은 0이다. `text_mismatch`는 그 호출 한 번으로 끝나고 복구하지 않는다. 다음 claim은 이전 실패·healer·dispatch 횟수를 물려받지 않는다. 실기기 수용은 RX-23이다.

RX-87 claim runtime: 실제 worker claim의 ON pin은 recovery client가 없으면 `healing_runtime_unavailable`이며 동작은 0이다. client가 있어도 정상 재생의 healer·actor 호출은 0이다. `max_actions` 1은 두 번째 승인 동작 앞에서 `action_budget`으로 멈춘다. 실기기 수용은 RX-23이다.

RX-90 후속: 묶음·선택 준비에서 체크와 사유가 함께 있을 때만 `confirmed` 제외가 된다. 그 항목과 사유는 `execution_exclusions`에 남고 실행 항목에서는 빠진다. 사유가 없거나 `silent_exclusions`가 있으면 접수하지 않는다. 수행 화면은 제외 건수를 실행 성공과 따로 보여 준다.

RX-90: 시범·선택·묶음·재실행 준비는 1대상, 2환경·데이터, 3사전 점검, 4최종 확인을 같은 순서로 연다. 최종 확인의 버전·승인·환경·기기·배포·초기화·실패 정책·검증 방식·행동/검증 호출 상한·복구 상한은 preview `confirmation`의 값이다. 호출 상한은 예상이며 실제 비용이 아니다. 검사 전 최종 확인과 조용한 제외로는 접수하지 않는다. 명시 제외 사유 화면은 후속이다.

RX-89: 묶음/선택 정식 준비의 healing 토글은 기본 OFF다. 켠 요청만 preview가 승인 capability·키·예산·episode/호출/시간 상한과 항목별 차단을 반환하고, 그 차단이 있으면 접수 버튼을 열지 않는다. 변경은 다시 검사하고, 응답 유실의 재시도는 같은 요청이다. trial 토글은 비활성이며 진행 중 수행 화면의 토글은 실행 중에 바뀌지 않는다. 서버가 ready로 주지 않은 복구 성공을 표시하지 않는다.

QP-08 · 워커는 복구 예약 전 실패 원인과 전송 여부를 확인한다. 승인·JOB·lease 한도 내의 최초 유효 예약만 제안을 요청한다. 이미 사용한 예약, 만료·취소·판정 실패는 새 요청을 허용하지 않는다. 모델 제안 요청 수와 채택 여부를 구분한다.

RX-88: Web replay는 claim의 healing pin과 max_actions를 재생 전에 적용한다. trial은 healing OFF다. regression ON은 recovery client가 있을 때만 시작한다. `target_not_found`/`layout_shift`만 원래 allowlisted step을 한 번 실행하게 하고, assertion 실패와 전송 후 실패는 재클릭하지 않는다. actor AI 호출은 0이고 package digest는 유지한다. 실 VM 수용은 RX-24다.

RX87 D: locator 실패(`target_not_found`,`layout_shift`)만 한 번 재동작할 수 있다. 제품 assertion 실패, ambiguous, 이미 전송됐거나 unknown인 dispatch, 예약 소진, 취소된 제어, 다른 action/path는 재동작하지 않는다. 후보는 현재 관찰에서 유일한 visible/enabled 대상이고 승인된 action/input/path와 같아야 한다. 재동작은 원본 QA 결과를 바꾸지 않는다. ON pin은 recovery client가 있을 때만 재생을 시작하고, client가 없으면 `healing_runtime_unavailable`이다. 정상 재생의 healer 호출은 0이다.

RX87 C: healing 예약은 이름 있는 미전송 action에만 열린다. 같은 attempt의 다른 action이 이미 dispatch_started여도 그 사실을 이 action의 전송으로 보지 않는다. dispatch_started/acknowledged/observed/unknown인 action은 예약하지 않는다. action_id가 없으면 기존 attempt 전체 차단을 유지한다. `POST /api/v1/worker/healing-episodes`는 현재 regression claim, lease, package, healing binding, 취소 여부를 서버가 확인하고, 본문의 episode_id/allowed는 권한이 아니다. 예약은 item당 1개, 호출은 2 이하, 시간은 30초 이하이며 같은 key는 같은 행을 반환한다. authoring role은 거절한다. violated check와 승인 package는 바꾸지 않는다. native 재동작은 D다.

B2.3b3c: worker finish의 check 행은 서버 source의 check ID/kind/expected/경계 action과 ready ITEM after/log artifact가 맞을 때만 `check_results`에 들어간다. expected는 source 값이고 관찰 원문과 worker expected는 저장하지 않는다. source hash는 그 action의 case version content hash와 같아야 한다. violated는 ITEM FAIL이며 같은 check의 이후 satisfied로 바뀌지 않는다. unknown이거나 required가 빠지면 INCONCLUSIVE다. required가 모두 satisfied이고 outcome이 completed일 때만 ITEM PASS다. finish는 승인을 만들지 않는다. worker의 required_violation 플래그는 판정이 아니다. 모델 healing grant와 실기기 PASS는 C/D다.

B2.3b3b1b: 재생 워커는 원본 NativeSource action ID와 저장 boundary가 같은 동작 뒤에서만 step check를 평가하고 final check는 마지막 승인 동작 뒤에만 평가한다. logical ordinal로 gesture를 추정하지 않는다. 승인된 deterministic 정책과 명시 resource만 한 번에 읽고, 그 호출에는 현재 read-only checkpoint와 남은 시간/명령 cap을 넘긴다. 추가 PNG/모델/입력 차감은 0이며 마지막 입력 예산을 다 써도 이 조회를 막지 않는다. text는 실제 text와 exact 비교하고 state는 enabled/checked/selected/focused/visible의 true/false만 비교한다. 없는 value/visible을 text나 node 존재로 추정하지 않는다. 정책 없음, 대상 없음, missing/ambiguous/redacted/unavailable, 지원하지 않는 kind, 읽기 실패는 unknown이다. unknown은 남은 sealed gesture를 지우지 않고 ITEM 완료도 되지 않는다. violated는 FAIL로 즉시 멈추며 healing하지 않는다. 호출자가 넣은 fixture check/expected는 source CheckSpec을 대체하지 않는다. deterministic 평가의 모델 호출은 0이다. 결과 영속은 c다.

B2.3b3b1a: 기존 CLI XML 수집은 공통 AndroidHierarchyReader로 추출한다. observe_targets는 check-time/noPNG/noModel 사실이며 capture_once의 raw DOM/PNG는 local이며 caller 정제를 거친다. managed 녹화의 원본 vision/default PNG 경로는 XML을 요구하지 않는다. observer의 optional deadline/checkpoint/command_timeout은 개별 cap·잔여 시간의 최솟값을 전달하고 각 native read와 최종 projection 뒤 현재 제어를 확인한다. 원래 wire 크기/공식 suffix/선택 serial·AVD·foreground·전후 geometry를 검증한다. source/replay XML 한도는 공통1MiB다. known read transition만 제한 재시도하며 취소/wrong target/invalid evidence는 즉시 중단한다.

```text
ModelBinding = {id, revision, role, provider, endpoint_kind, endpoint, model,
 secret_ref, prompt_ref, prompt_hash, compatibility_hash, tariff_id}
ModelRequest = {call_id, role, owner_kind, owner_id, check_id?|episode_id?,
 binding_revision, sanitized_inputs, token_output_limit, deadline}
ModelResponse = {call_id, actual_model?, content, usage?, measurement_status, provider_request_id?}
CheckSpec = {id, step_id?, required, subject, kind, expected, method,
 verifier_binding_id?, allow_unknown_supplement: bool}
CheckResult = {check_id, status: satisfied|violated|unknown|not_run, method,
 expected_snapshot, sanitized_observed, reason, artifact_refs, observed_at}
Limits = {timeout_seconds:600, max_actions:50, max_model_calls:80,
 max_action_retries:1, max_model_retries:2, max_attempt_retries:0, budget:"2.00", currency:"USD"}
```

숫자는 검토용 초기 profile이며 API 가격·성공률·실제 청구 hard cap의 보장이 아니다.
모든 모델 전송과 transport retry를 세며 role은 authoring/verification/healing/maintenance다.
정상 replay actor0, script에는 binding secret/직접 LLM 경로가 없다.
check method는 deterministic / ai_visual / deterministic_then_ai_unknown이다.

서버의 Android 이미지 검증 응답에서 `satisfied`는 관찰 1~5개의 subject가 각각 고정한 기대 문구 전체와 일치해야 한다. 긍정 관찰은 이미지 기준 0~1000 정수 박스가 필요하고 텍스트·상태는 `matches`, 화면 관찰은 `visible` 또는 `matches`만 허용한다. 대상 이름 뒤에 공백과 `visible=false` 또는 `미노출`이 붙은 검사는 `absent`, `bounds=null`, `search_bounds=[0,0,1000,1000]`, `complete=true`가 모두 필요하다. 서버가 action·check·좌표계·이미지 해시를 결합하고 ITEM 확정 시 같은 작업의 ACK된 after PNG 참조와 대조한다. XML 박스는 원본 픽셀이다.

Android 검증 연결의 각 check_targets에는 선택적으로 `product`를 둔다. `container_id`, `identity_id`, `ready_id`와 검증 대상 resource_id는 같은 앱의 서로 다른 ID다. `identity`는 승인할 상품 코드이며 `field`는 name, price 또는 image다. 텍스트 검사만 연결한다. 이미지 판정에는 앱의 렌더링 결과 loaded 또는 error가 필요하다. 같은 리소스에 다른 상품 범위를 중복 연결할 수 없다. 범위를 선언한 검사는 전역·시각 대체를 금지한다. 새 범위가 없는 기존 저장본의 직렬화는 유지한다. Web DOM은 승인한 단순 ID와 고유한 부모 안의 하위 ID만 결정적으로 비교한다. [관찰 조건과 예외](../history/2026-12-26/validation/tasks/QA-02-04.md)를 따른다.

Android 시각 검증의 정상 응답 예시는 `{"status":"satisfied","evidence":[{"subject":"상품명","finding":"visible","bounds":[10,20,300,400]}]}`이다. 근거 누락·빈 목록·불확실하거나 상충하는 관찰은 `unknown / ai_visual_insufficient_evidence`로 기록한다. 형식 오류는 `unknown / provider_response_invalid`다. 자유 서술은 근거로 쓰지 않는다. 필수 미확정은 다른 확정 위반이 없을 때 ITEM INCONCLUSIVE다. 위반·취소·중복 요청 처리 규칙은 유지한다.
unknown 보완은 사전 허용 check만, violated를 AI로 satisfied로 바꾸지 않는다.
AI parse 실패/가림/증거 부족/timeout/예산 부족은 unknown이며 키가 필수면 preflight 차단이다. 검사 생략 PASS는 없다.
짧은 관찰/판정 이유는 남기지만 hidden reasoning은 요구하거나 저장하지 않는다.

`invoke(request, control) -> ModelResponse` 전 `reserve_model_call`로 call/time/최대비용을 원자 예약하고 `settle_model_call`로 정산한다. strict 가격 불명은 새 호출 불가, 명시 estimate mode는 불완전 표시다.
input/output/cache/image usage는 nullable, measured/estimated/unreported다. 실제 전송 없음은 calls0/actual model=null+not_used, 계측 누락은 unknown이다.
복수 통화는 분리하고 늦은 청구/보정은 commit_seq가 있는 append ledger다. 취소 후 응답은 기록해도 행동은 금지다.
healer는 ITEM당 episode1/모든 전송 최대2회/30초가 더 엄격한 상한이며 transport retry도2에 포함한다.

### 정상 녹화 모델 호출 (RX-98)

DB recording attempt의 모델 요청은 고정 authoring pin/동결 intent와 실제 claim·ACK·lease/worker session·generation·owner·purpose를 서버에서 확인한다. client actor_id나 다른 역할/owner를 권한으로 쓰지 않는다. 정확한 binding/key revision과 현재 key availability를 재검사하며 endpoint·provider·endpoint_kind가 실제 adapter와 일치해야 한다. fixture는 명시 fixture/loopback 연결에만 사용하고 운영 연결의 대체 성공을 만들지 않는다. 키는 서버 resolver만 읽으며 provider가 키를 응답에 되돌려도 worker/영속 receipt에 원문을 남기지 않는다. vendor protocol 수용은 별도다.

model_request_receipts는 action/check와 독립된 authoring 전송 예약과 정착을 소유한다. SQLite 단일 원자 예약을 commit한 뒤 provider I/O를 하며 같은 attempt의 미정착 호출은 하나뿐이다. project/attempt/요청 key와 call_id·목적·역할·owner·generation·고정 revision·원 요청 내용·intent hash를 묶고 같은 요청 재수신은 provider를 다시 호출하지 않는다. 서버 메모리 유실 후에도 예약/실패/성공/불명 호출의 한도를 복구한다. 전송 전 거절은0, 실제 전송 후 실패는1, 불명/미정착은 보수적으로1이며 자동 재전송하지 않는다. 불명 예약을 지우거나 같은 attempt를 자동 재개하지 않는다.

기본 AIQA_MODEL_PRICE_MODE=strict는 운영 tariff quote가 없으면 unknown_price로 전송을 거절한다. 명시 estimate를 선택한 정상 녹화만 미측정 비용으로 진행한다. measurement_status=unreported, price_mode=estimate, cost_status=unknown, reserved_cost/토큰=null, incomplete=true를 남긴다. 저장 budget USD 준수나 청구 hard cap/실제 토큰 계측을 호출 수로 대신하지 않는다. 다른 모델 역할의 가격·episode 권한은 해당 소비 카드가 연결해야 한다.

전송 직전(credential 해석/대기 후)과 응답 후에도 서버 제어 gate를 확인한다. 뒤늦은 응답은 기록하되 행동 근거로 반환하지 않는다. 정상/기존 등록 정책의 모델 I/O와 gateway lock 대기는 event loop 밖에서 수행해 heartbeat/취소를 처리하며 관리 DB transaction을 유지하지 않는다. 알 수 없는 기존 정책은 lock 전에 비차단 조회로 거절한다. 과거 성공 receipt는 원 worker의 recording 목적 토큰으로 읽되 action_allowed를 현재 gate로 다시 판정한다. 새 pin의 Android provider는 action_allowed=true일 때만 내용을 사용한다. ErrorResponse는 provider_dispatched=true/false/null(불명)·replayed를 추가하며 다른 worker API 계약을 유지한다.

### 녹화 모델 접수 고정

녹화 접수의 모델 pin (RX-97): 새 start/rerecord는 동일 프로젝트 logical binding의 latest revision 중 현재 authoring 역할을 결정적으로 선택하고 그 고정 key ref/revision의 available 메타데이터를 검사한다. 선택된 최신 후보의 부적합/키 없음은 과거 정상 후보로 우회하지 않는다. 작업 limits에 authoring-admission-v1·binding/key 개정·입력 version/hash·timeout/actions/model_calls/budget/USD를 고정하며 policy_ref의 canonical hash를 claim digest에 포함한다. 전역 600초/50행동/80호출/2USD를 확대하지 않으며 저장된 좁은 한도는 유지한다. 키/endpoint 원문은 pin에 포함하지 않고 credential/provider probe도 실행하지 않는다. 예산0·모델 호출0이면 새 녹화는 거절한다.

같은 시작 요청은 저장 job limits를 재사용하므로 키 폐기/모델 회전 후에도 영수증을 읽는다. 재녹화 실패는 새 버전/head/녹화/job/receipt 전체 rollback이며 같은 재녹화의 재전송은 새 작업을 만들지 않는다. 과거 timeout-only job/receipt는 유지한다. worker는 새 pin의 외부 policy_ref·내부 hash·typed caps·동결 intent의 입력 버전/hash 일치를 공통 gate에서 검증하며 Android authoring은 고정 revision을 전송한다. 이는 서버 모델 권한/호출량(RX-98) 또는 플랫폼별 시간·행동 cap 소비(RX-87/88)의 완료를 뜻하지 않는다.

## C07 · source→package→trial→repair

[QP-01~07](../history/2026-12-26/validation/tasks/QP-01-07.md)에서 신규 Android 단계의 `target_binding`과 `wait_limit_seconds`를 원본 매핑에 포함한다. 과거 승인본에 이동 권한을 소급하지 않는다. 지정 앱에서 선택 정보·화면·문맥·이미지·제어 권한이 모두 일치할 때만 허용된 탭을 같은 크기 영역으로 평행 이동한다. 모호한 입력은 재전송하지 않는다. 단계 상한은 1~30초이며 실제 남은 작업 시간과 임대 여유, 실행 설정을 초과할 수 없다.

`RecordingStartInput = {case_id, input_case_version_id, input_manifest_hash, resource_id}`다. input_manifest_hash는 저장된 입력 CaseVersion.content_hash와 비교하는 wire 이름이다. `RecordingReceipt = {recording_id, job_id, input_case_version_id, input_manifest_hash, status_href}`다.

`POST recordings/{r}/finish|stop`의 browser 입력은 `{expected_state, reason?}`뿐이다. 완료 버튼은 새 행동 중지/flush 요청이며 browser가 source/QA/완결 상태를 확정하지 않는다. 신뢰 worker가 `RecordingFinishInput = {recording_id, attempt_id, generation, final_seq, outcome, source_artifact_hashes, action_mapping, evidence_completeness}`을 인증 finish 경로로 제출하고 서버가 manifest/hash를 확정한다.

```text
RecordingManifest = {id, recording_id, case_id, revision, kind, prior_manifest_id?,
 input_version_hash, source_artifact_hashes, action_mapping, evidence_completeness,
 request_key, body_hash}; compiled hash/output version ID/hash는 body에 없음
ReplayPackageBody = {schema_version, source_manifest_id/hash, raw_source_hash,
 approved_code_or_plan_hash, runtime_ref, compiler_ref, lock_hash, step_mapping_hash}
CompiledPackage = {body: ReplayPackageBody, body_hash, ready_artifact_ids, steps: [PackageStep]}
MaterializationReceipt = {manifest_id, produced_case_version_id, replay_package_id?, committed_seq}
ReplaySpec = ExecutionSpec + {package_id/hash, runtime/lock, resolved_healing_policy}
ReplayOutcome = {termination_reason, actual_summary, action/check refs}; 최종 QA가 아님
```

- 입력/실패/부분 draft는 package0, ready exact version은1이다. sealed source→compile/계측 검사→artifact ready→한 transaction에서 version/package/steps/receipt/CAS를 확정한다. version hash에 package hash를 넣고 역방향은 hash body 밖 receipt라 순환하지 않는다. 양방향 composite FK는 DEFERRABLE INITIALLY DEFERRED다.
- compiler가 없는 W16-05도 raw source/manifest와 package=null/사유 있는 draft를 저장한다. W29/W30 뒤 W16-07에서 ready compiler를 finish에 통합한다.
- receipt가 있는 manifest 재전송은 같은 version이다. 후에 성공해도 옛 draft에 attach하지 않는다. package_rebuild 새 manifest(원 capture/source hash+새 compiler/lock)→새 version/trial/review다. creation_kind는 recorded, manifest.kind로 rebuild를 구별한다.
- `POST recordings/{r}/package-rebuilds`는 {source_manifest_id, compiler_ref, lock_ref, expected_draft_head?, reason}을 받는 관리 job이다. source ref 연결·QA=null·physical/model 제어 없음이다.
- `ReplayRunner.run(spec,sink,control) -> ReplayOutcome`는 code/plan 직접 재생·매번 새 관찰/check다. 일반 actor0이고 원래 engine model loop를 재시작하지 않는다.
- healer는 target 후보만 typed로 낸다. 신뢰 코드가 승인 role/name+container 또는 resource-id/text/context·unique/visible/enabled로 동일 target을 증명한다. action/input/path/expected/new popup/navigation 변경, visual-only/canvas/rotation/크기 변경·불명 dispatch는 MVP 범위 밖이다.
- `HealingService.propose(context) -> HealingProposal`, `validate_healing_proposal(proposal, observation) -> HealingDecision`, `apply_runtime_override(accepted, control) -> ActionObservation`을 사용한다.
- override는 해당 ITEM/attempt/package에 append한 부속 사실이다. proposal은 불변 diff/근거이며 `POST healing-episodes/{e}/repair-proposals`로 저장한다. 채택은 rerecordings의 repair_proposal_id→새 전체 REC→OFF trial→사후 승인이다. 기존 code/default/suite/export 변경0이다.

## C08 · review·approve·재녹화

```text
ReviewSnapshot = {id, case_version_id/hash, source_manifest_id/hash,
 trial_case_run_id/final_result_hash, evidence_entries, evidence_set_hash,
 expected_current_approval_id?, created_commit_seq}
ReviewEvidenceEntry = {owner_kind: REC|ITEM, owner_id, attempt_id, action_id,
 artifact_ref_id, role, expected_hash, evidence_digest}
ActionReviewInput = {review_id, entry_key, evidence_digest,
 state: reviewed|needs_change|evidence_missing, comment}
ApprovalInput = {review_id, version_hash, evidence_set_hash,
 expected_current_approval_id?, reason}
RerecordInput = {base_case_version_id, input_case_version_id, input_manifest_hash, expected_draft_head?,
 reason, resource_id, repair_proposal_id?}
```

recording/storing 중 review/approval은 없다.
completed source + complete procedure/evidence + ready exact package + 같은 hash의 **OFF/actor0/PASS trial** + 필수 action review + evidence 가용성을 요구한다. 명시 AI verifier 사용은 허용한다.
source REC와 trial ITEM의 A001은 별도 entry다. owner/attempt/action/artifact 경로를 transaction에서 검사하고 표시 번호만 맞추지 않는다.
review30일 pin/연장 append, 승인은 approved event+source/trial/package required pin+default pointer+audit의 원자 CAS다. 실패 시 rollback, 옛 승인을 자동 철회하지 않는다.
반려는 reason/actor/time/hash를 남기고 기록/옛 default를 유지한다. 새 버전에 옛 review/approval을 복사하지 않는다.
철회는 별도 event, 현재 default면 null/no fallback, exact old approval의 queued는 BLOCKED·running 취소를 영구 기록한다. 과거 terminal은 불변, pin release+90일 유예·다른 유효 pin은 유지다.
재녹화는 같은 AUT의 전체 흐름·새 input/output version·base/reason이며 default를 유지한다. latest draft는 CAS, 늦은 finish는 branch다.
`request_review`/`review_action`/`approve_case`/`reject_case`/`revoke_approval`은 이 exact snapshot을 소비한다.

## C09 · RUN/ITEM·묶음·결과

QD-01~02 · `GET /api/v1/projects/{project_id}/datasets/{version_id}/choices?environment_revision_id=…&case_version_id=…`는 권한과 저장된 실행 조건을 확인한 뒤 `rows[{id,label}]`만 반환한다. 여러 행이면 실행 요청에 `row_id`를 지정한다. 단일 행은 자동 선택 가능하다. 선택 정식 실행은 각 행에 별도 entry_id와 ITEM을 배정한다. 데이터 버전·내용 해시·행·케이스·환경 개정·비밀 참조와 만료 시각을 dataset_pin에 넣고 execution_snapshot에 해시를 고정한다. 새 데이터 개정의 스키마·계정 참조·케이스 범위가 달라지면 기존 승인으로 교체할 수 없다. 승인된 케이스 변수 `row_input_<1~50 단계>_<열 이름>`의 값과 해당 단계에 녹화된 문자열이 같을 때만 Android text, Web fill에 적용한다. 선택 입력의 해시는 dataset_pin에, 필요한 열만 row_inputs로 인증된 claim에 포함한다. 앱 격리 미지원 시 승인 변수를 실행하지 않는다. [QD-02 인계](../history/2026-12-26/validation/tasks/QD-01-02.md).

**[QA-05 독립 검수](../history/2026-12-26/managed-pc/QA05_REVIEW.md) · C06 연계**. 프로젝트 operator·admin과 해당 범위의 로컬 소유자는 최종 실행의 검사별 저장 화면을 검수할 수 있다. 제출 전에는 모델 답과 근거 영역, 타인 의견을 전달하지 않는다. 제출 시 권한·시도·동작·검사·기대값과 원본 PNG를 다시 확인한다. 검수자별 최초 의견은 별도로 보존하며 같은 키와 본문의 재시도는 최초 영수증을 반환한다. 수행 비교에서 들어온 사후 검토(`followup`)와 독립 검수(`blind`)를 구분한다. 검수 의견은 실행 결과·녹화 승인·테스트 버전을 변경하지 않는다.

`ExecutionSelection = {items: list[ExecutionItemChoice]?, suite_version_id?}`다. choice는 `{entry_id, case_version_id, approval_id?, dataset_version_id?, row_id?, environment_revision_id, resource_id, install_policy}`다. preview가 hash와 승인/policy/binding/secret ref revision을 고정해 resolved_items로 반환한다. 접수의 `items`는 `ExecutionItemInput = choice + {manifest_hash, replay_package_id, replay_package_hash, healing_policy_hash}`다. manifest_hash는 CaseVersion.content_hash와 대조하는 wire 이름이고 client approval_id는 preview/exact scope와 일치할 때만 쓴다. request에 exact_items라는 별도 필드는 만들지 않는다.

```text
ExecutionPreviewInput = {name, purpose: trial|regression|reverification,
 source: single|selection|suite|rerun, selection: ExecutionSelection, self_healing_enabled:false,
 release_label?, failure_policy, exclusions, rerun_reason?}
ExecutionPreview = {preview_hash, resolved_items, exclusions, blockers,
 proposed_N, resolved_approval_ids, snapshot_hashes, expires_if_inputs_change}
ExecutionCreateInput = {preview_hash, name, purpose, source, items: list[ExecutionItemInput],
 exclusions, self_healing_enabled, release_label?, failure_policy}
ExecutionReceipt = {execution_id, item_ids, job_ids, committed_seq}
CaseRunFacts = {case/version/verification/package hashes, approval_id?, data/env/target/build,
 status, verdict, disposition, display_result?, first/latest_attempt, violations,
 requested_at, created/finalized seq, healing_used/outcome, unassisted_pass, role_usage}
ApprovedHealingPolicy = {allowed, default_enabled:false, scope, model_binding_ref,
 max_episodes_per_item:1, max_model_calls_per_item:2, max_seconds:30}
ResolvedHealingPolicy = {requested_enabled, effective_enabled, approved_policy_hash,
 effective_limits, binding_revision, resolution_hash}
```

- preview는 예약이 아니다. enqueue/claim에서 exact approval/revoke·package/policy/data/env/실제 환경을 재검사한다. client의 임의 approval 값을 신뢰하지 않는다.
- 명시 ON의 resolved item은 healing_resolution/binding을 함께 고정하고 job limits에 healing_schema=healing-admission-v1·healing_policy_hash/healing_snapshot을 저장한다. policy_ref의 healing-admission-v1:sha256 참조는 전체 정책·binding/key 개정을 claim digest에 연결한다. typed echo 불일치/키 폐기/손상 ON은 접수·claim·worker preflight에서 거절하며 OFF로 낮추지 않는다. OFF/trial의 기존 wire shape는 유지한다. 같은 구성 재실행은 원본의 명시 ON/OFF·data·배포·lineage를 보존하고 동일 키는 같은 저장본을 반환한다.
- 복구 provider port가 있으면 실제 응답 JSON만 검사하며 static fixture target으로 대체하지 않는다. 표적 locator는 관측 전체에서 unique이며 action/input/path/동일 표적 proof를 만족해야 한다. 공급자로 전송된 timeout·잘못된 응답·HTTP 실패는 호출 상한에서 차감하고 timed_out/invalid_response/provider_failed로 보존한다. 사전 정책 거절은0이며 실패 호출 차감은 토큰/청구 실측과 별개다.


- trial은 승인 불필요/OFF 강제, 정식은 exact 유효 승인 필수다. 유효 과거본 명시 선택은 사유와 함께 허용하고 최신으로 자동 교체하지 않는다. 한 RUN에 trial/정식 혼합은 없다.
- RUN+전체 ITEM/jobs+명시 exclusions+receipt는 원자 생성이다. ITEM=case version×data 행×target, N1..100, N0/101이상422다. 제외는 범위 확정 전 명시 확인, 확정 후 미실행은 NOT_RUN 등으로 분모 안이다.
- suite는 exact version/hash/approval·entryID/data/env/순서/failure policy의 불변 revision이다. 새 승인 알림은 diff만, 명시 새 suite revision으로 교체한다. mixed는 target별 resource 필수·암묵 의존/병렬 없음이다.
- continue는 안전한 다음 항목, stop_on_non_pass는 나머지 NOT_RUN이다. 사용자 취소 CANCELLED, 미시작 skip은 SKIPPED/자원 없음, running skip409다. 모든 ITEM terminal 뒤 부모 terminal이다.
- 필수 위반은 FAIL latch 최우선이다. 위반 없고 전제 환경/사람 입력 불가면 BLOCKED, 실행/증거 불명이면 INCONCLUSIVE, 모든 필수 현재 check/path 만족이면 PASS다. REC/관리 QA는 항상 null이다.
- terminal display7종은 PASS/FAIL/BLOCKED/INCONCLUSIVE/SKIPPED/CANCELLED/NOT_RUN, +진행=N이다. FAIL+cancel은 FAIL1회, healed PASS는 PASS 안 badge이며8번째 결과가 아니다.
- 완료율=terminal/N, 검증통과=P/(P+F), 전체통과=P/N, 미검증=B+I+SKIPPED+CANCELLED+NOT_RUN이다. 분모0은null/산출불가다. N10/P6/F2/B1/NOT_RUN1→100%/75%/60%/미검증2다.
- unassisted_pass=PASS이면서 action error/retry/recovery/healing 없음이다. verifier 사용은 별도 축이다. 새 rerun은 새 RUN/ITEM+원본/root lineage/사유이며 옛 FAIL은 불변이다.
- 월3000TC×1data×1환경은 최소30RUN을 release_label로 조회/집계한다. 3000 ITEM 단일 RUN/자동 batch 기능은 추가하지 않는다.

## C10 · 장기 facts·비교·as_of·export·보관

- parent requested_at의 UTC[from,to), UI는KST다. REC/관리 제외·trial 기본 제외, attempt retry1관측/rerun새관측이다.
- project commit seq는 변경과 같은 transaction이다. created seq≤as_of만 분모, finalized seq≤as_of만 terminal, actual fingerprint/usage도 관찰/정산 seq 이전만 쓴다. 미래 값을 과거에 소급하지 않는다.
- series=(project,case,verification_digest,target,env profile revision,data fingerprint,oracle policy)다.
- strict는 series+actual build/device OS/browser/viewport DPR/engine patch/model prompt+package/runtime/lock+요청 healing ONOFF/policy+verifier method/binding이다. key schema version을 고정하고 secret 원문 hash는 제외한다.
- all_observations 기본, latest_terminal은 strict마다 requested_at/executionID/ITEMID 순 마지막1개다. 더 최신 진행은 별도 badge다. 혼합 조건은 명시 배너/내역, 검증 완화는 다른 series다.
- model 미사용 not_used와 실행/계측 불명 unknown을 합치지 않는다. NOT_RUN/준비 전 취소 duration=null, p50/p95는 관측 수/조건과 함께 표시한다.
- export는 CSV/printable_html만, as_of/criteria/filter/cohort/source IDs/생성UTC를 고정한다. 늦은 정산으로 덮지 않고 secret/hidden reasoning 제외·CSV 수식/XSS 안전화를 적용한다. localhost 링크를 공개 공유라고 표시하지 않는다.
- core facts/approval/lineage/manifest/hash/ledger는 project 보관 중 장기, detail90일/PNG log30일/ACK spool7일/정제 debug24시간이다. provenance와 active pin은 별개다.
- 유효 과거 승인도 package/source/trial required pin이며 default 교체로 해제하지 않는다. review30일 연장 가능·철회90일 유예다. GC는 무보호 ready만 claim→delete_pending→파일삭제→tombstone이다.
- 전체 파일20GB(project 합산 파일 저장소)/REC·ITEM500MB 제안이다. 보호 파일을 몰래 지우지 않고 새 행동 중지/부분 저장한다. archive는 이력을 지우지 않는다. 파괴적 이력 purge UI는 MVP 밖이며 별도 요구/영향 승인으로 다룬다.
- 기존 개발 profile의 백업은 local_owner 전용 ‘이 PC 전체 저장소’ 작업이다. project URL은 요청 이력 namespace이며 project-only 백업을 의미하지 않는다. API 소유 storage service가 SQLite online snapshot+project별 commit cursor map+ready artifact manifest/hash+GC 임시 중지/보호를 만든다. worker는 목적/만료/manifest로 제한된 HTTP bytes 복사만 하고 SQLite를 열지 않는다. 비공개 backup receipt/파일은 일반 project artifact 조회로 노출하지 않고 owner 전용 endpoint로 받는다. 누락은 incomplete·OS secret 평문 복사 금지다.
- 복원은 local_owner 전용·PC 전체 영향이다. 별도 경로에서 schema/FK/integrity/hash/누락 검증→모든 project 진행 작업 정리→API storage 유지보수 모드의 명시 활성화다. 옛 queued/running 재투입0·lease/token/session 폐기·resource quarantine→probe·key 재설정, 과거 QA 불변이다.

## C11 · 추가 route와 UI 책임 경계

root UI_SPEC §7 route를 계승하고 빠져 있던 route를 아래처럼 고정한다. project scope/CSRF/receipt는 C01을 따른다.

| 조작 | route | 담당 |
|---|---|---|
| 선택 기기 화면 | GET resources/{r}/preview, 없으면 POST resources/{r}/probes | W11-01 / W11-07 |
| 설치 앱 관찰 | POST resources/{r}/probes kind=installed_apps | W11-04, physical lease 필수 |
| 원 source 재컴파일 | POST recordings/{r}/package-rebuilds | W16-07 / W29 |
| 시범/정식 | POST projects/{p}/execution-previews, POST projects/{p}/executions | W17-01 / W20 |
| 제안 diff 수락 | POST cases/{c}/proposal-acceptances | W10-07 / W16-02 |
| 묶음 갱신 후보 | GET suites/{s}/upgrade-proposals | W21-03 |
| 검토 보호 연장 | POST review-requests/{r}/retention-extensions | W18-05 |
| 수정 제안 저장 | POST healing-episodes/{e}/repair-proposals | W31-05 |
| 분석 | GET/POST case-runs/{i}/analysis-records | W23-03 |
| pin/해제 | POST artifacts/{a}/retention-protections, POST retention-protections/{p}/release | W26-02 |
| 공간 계획 | GET projects/{p}/storage, POST projects/{p}/retention-previews | W26-03 |
| 백업/복원 | POST projects/{p}/backups, GET backups/{b}, GET backups/{b}/download, POST backups/{b}/restore-validations, POST restore-validations/{v}/activations | W26-04 / W26-05 |
| 모델 검사 | POST model-bindings/{b}/checks, GET model-bindings/{b}/compatibility | W15-04 |
| 활동/worker | GET projects/{p}/audit, GET projects/{p}/workers, POST projects/{p}/worker-enrollments, POST workers/{w}/revoke | W11-08 |
| project event | GET projects/{p}/events?after_commit_seq= | W12-02 |
| attempt event | GET attempts/{a}/events?after_local_seq= | W08-04 / W12-02 |
| 로컬 상태/종료 | GET local-status, POST local-shutdown | W12 |

기기 선택 시 화면은 권한 있는 최근 정제 capture+시각이다. busy면 읽기 권한 있는 session만, 미관찰/만료는 사유를 표시한다.
MVP는2초 polling 관찰 화면이며 live video/수동 원격 제어는 후속이다. 읽기 preview도 lease 없이 ADB/CDP를 호출해 만들지 않는다.
UI04/07/11은 EvidenceViewer/PackageView를 공유하되 owner/version을 명시한다. 화면 부품을 공유한다고 source/trial 실체를 섞지 않는다.
UI15의 global/default 변경은 case 승인 범위를 확대하거나 진행 snapshot을 변경하지 않는다.

## C12 · 제안·메모·관찰의 영속 소유 보완

- `case_edit_proposals`: project/case/base version/hash·kind(structure|tc_import)·정제 body/hash·source_job_id 또는 tc_version_id. 같은 case structure job 또는 같은 project TC만 연결한다. raw model reasoning/secret은 저장하지 않는다.
- `case_proposal_decisions`: proposal_id·accept/reject·actor/time/commit_seq·produced_case_version_id nullable. 수락은 proposal/hash/expected_head 검사+새 version+decision+audit 원자 확정, proposal당 수락1·동일 key/receipt·stale409다. 거부는 case 내용 변경0이다.
- `recording_notes`: project/REC/id/actor/time/commit_seq/text/request_key. browser 메모는 worker local_seq를 배정하지 않고 별도 append만 한다. 검증 목표/제어/approval hash를 바꾸지 않는다.
- `resource_observations`: project/resource/probe_job/attempt/captured_at/geometry/scope_hash/artifact. 읽기 capture이며 actual action의 before/after 대체 불가다. artifact_refs의 resource_observation_id를 정확히1 owner CHECK에 포함한다.
- manual protection release는 manual만 처리한다. approval/review/backup/build 보호는 해당 도메인 수명 API에서만 해제한다.
- 보완 소유는 W06-01(notes), W06-08(observations), W06-09(proposals)다. UI/API 소비 전에 완료해야 한다.

백업 내부 전송은 `POST worker/jobs/{j}/backup-snapshots`, `POST worker/jobs/{j}/backup-completions`로 분리한다. 유효 generation·purpose=backup·owner의 전체 저장소 grant·정확한 manifest/receipt만 허용하며 일반 worker token으로 live DB/임의 파일을 읽게 하지 않는다. DB snapshot은 API 저장 계층이 만들고 worker는 opaque bytes만 다룬다.

W04-03은 worker/enrollment 기본 schema, W06-10은 전역 물리 자원 key/project 별칭, W06-02는 해당 key를 참조하는 lease/job/attempt를 소유한다. 자원 inventory 서비스보다 먼저 FK 대상 schema를 확정한다. 결과7종/비율의 순수 kernel(W23-01)은 W06-06 뒤에 구현해 W09/시범/UI의 첫 사용 전에 준비한다. 전체 리포트 UI는 W22 이후 별도 작업이다.

FK 대상 schema는 소비 service보다 먼저 만든다. W05-02=case/folder/tag 기본, W05-04=TC, W05-05=env/data/model binding, W06-02=suite/entry+RUN/ITEM/job/attempt/lease, W06-04=artifact/protection+app_builds/backup_receipts/manual_retention_requests, W06-06=장기 facts+analysis_records다. 실제 동작 서비스는 후속 담당에 남긴다. W06-07은 모든 FK 대상 존재 및 nullable FK를 가진 실제 insert를 검사해 미래 테이블 누락을 잡는다.

서로 FK를 참조하는 schema 카드(W06)는 전체 부모 구현 전에도 test-only 부모 key fixture를 갖춘 독립 SQLite에서 해당 CHECK/UNIQUE/불변 제약을 검사할 수 있다. 이 fixture는 제품 migration/부모 구현을 대체하지 않으며 foreign_keys를 꺼서 통과시키지 않는다. 실제 DB 통합 PASS는 모든 해당 정의가 있는 canonical migration head의 upgrade/FK/integrity/insert 검사(W06-07)다. W06-08/09 추가 후 같은 전체 검사를 재수행하고, W07은 마지막 W06-09 통과에 의존한다. 따라서 schema 카드의 단위 PASS와 제품 DB 통합 PASS를 인계에서 구분한다.

## C13 · 먼저 만드는 최소 실행 기반

W00-01→W00-02→W00-03→W00-04가 첫 구현 경로다. 기존 W01-01 완료와 W01-02 차단은 보존한다.
초기 기반은 VM/USB/모델 키 없이 구현·검증하며 실제 DB/domain/worker/agent 기능은 후속 작업이다.

- W00-01: Python3.11 기준 src-layout·distribution `aiqa`·editable install·최소 runtime(FastAPI/Uvicorn/Jinja2)/dev(pytest/httpx)·전이 버전 constraints `requirements.lock`·pytest를 구성한다. 현재 src/tests/conftest·완료 probe를 읽고 필요한 차이만 수정한다.
- install 재현 명령: `python -m pip install -e ".[dev]" -c requirements.lock`, `python -m pip check`. lock 생성 도구/명령·실제 Python/OS/버전을 W00-01 인계에 남긴다. 현재 문서 작성에서 실행하지 않는다.
- 과거 source 조사용 코드가 일부 존재한다. package import가 pytest의 sys.path 보정에만 의존하지 않게 하고, 저장소 밖 cwd의 editable import와 기존 W01-01 선택 회귀를 확인한다.
- 최소 기반 lock에 Mobile-Agent/CUAWright/model SDK·VM/ADB를 넣지 않는다. W03-02가 나중에 실제 호환 검증 후 필요한 의존성만 확장한다. key/비밀번호를 pyproject/lock/.gitignore 예시에 쓰지 않는다.
- product runtime 경로는 비동기화 LOCALAPPDATA/AIQA다. 초기 import/health/page는 DB나 외부 client를 만들거나 실제 기기를 관찰하지 않는다.

```text
AppSettings = {host: "127.0.0.1", port: int(default8000), runtime_root: Path}
load_settings(env: Mapping[str,str] | None = None) -> AppSettings
create_app(settings: AppSettings | None = None) -> FastAPI
GET /api/v1/health -> 200 {"status":"ok","component":"api"}
GET / -> Jinja2 기본 실행 안내 HTML
GET /static/app.css -> CSS
```

- 환경 이름은 AIQA_HOST/AIQA_PORT/AIQA_RUNTIME_ROOT다. 개인 MVP bind는127.0.0.1로 제한하고 잘못된 host/port를 명시 거부한다.
- health는 API process liveness만 뜻한다. DB/worker/VM/모델/device/QA의 준비·PASS가 아니다.
- C01 인증 도입 전 공개 범위는 비밀/업무 데이터 없는 GET health/기본 페이지/static뿐이다. 업무 mutation과 project/REC/RUN API를 fake 성공으로 제공하지 않는다.
- 기본 페이지는 새 제품 server의 template/static 연결을 확인하는 화면이다. prototype의 localStorage/가짜 device/승인/통계를 옮기지 않는다. HTMX 동작과 실제 메뉴는 W10부터 확장한다.
- template/static은 package-data로 포함해 cwd 밖에서도 동작해야 한다. 기존 app factory/layout을 W04/W10이 확장하며 두 번째 앱/샘플 서버를 새 사실 원천으로 만들지 않는다.
- 기본 CLI: `python -m uvicorn aiqa.api.app:create_app --factory --host 127.0.0.1 --port 8000`. W12가 이 실행 경로에 일상 launcher·worker/process 수명 관리를 붙인다.
- W00-04는 테스트가 소유한 subprocess와 loopback HTTP로 시작/health/page/static/종료/port 해제를 검증한다. 다른 process를 종료하지 않고 실제 browser 확인을 남긴다.
- baseline은 bootstrap 검사들과 기존 W01-01을 선택 실행한다. W01-02의 알려진 차단 시험을 삭제/성공 조작/자동 skip해서 전체 suite green으로 표시하지 않는다.
- 뼈대 작업이 모두 끝나도 네이티브 engine 검증을 완료로 올리지 않는다. W00 인계는 local app 실행 근거만 남긴다.

## C14 · 차단된 가지와 독립 구현의 진행

Current/우선순위는 NEXT_ACTION이 소유한다. 기존 W는 TASK_INDEX, AD/UX는 DEV_FOLLOW_UP_INDEX, 초기 PC 전환은 PC_EXECUTION_INDEX, 실행 구현·수용 RX는 [IMPLEMENTATION_TASKS](../managed-pc/IMPLEMENTATION_TASKS.json)가 직접 선행·환경·등급을 소유한다. 기존 W 완료 수는 local baseline 이력이다. [RX 매핑](../managed-pc/RUNTIME_BOUNDARIES.md)과 AD-02~04의 development_only 범위를 적용한다.
과거 A→B 전체 직렬 gate 대신 **실제 interface/fact를 소비하는 선행**으로 좁힌다.
VM/key/device 부족은 그 환경을 쓰는 실환경 수용만 막는다. RX의 feature_implementation에는 운영 환경이나 release_acceptance를 직접 또는 간접 선행으로 두지 않는다. 구현의 로컬 계약이 통과하면 인계를 남기고 소비 카드로 이동한다. 운영 환경에서의 결과와 출시 완료는 release_acceptance에 기록한다.

### 선택·전환

1. 현재 작업의 code/검증 결과를 기록한다. 환경·권한·quota 등 외부 조건 때문에 진행 못 하면 blocked와 원인/재개 조건/근거를 남긴다.
2. blocked를 complete로 바꾸거나 의존 작업을 임의로 열지 않는다. 후보는 미완료·blocked 아님·직접 선행 전부 complete+실제 인계 존재인 작업이다.
3. `environment_requirements`에 알려진 unavailable 조건이 있으면 준비 후보에서 제외한다. unknown은 가벼운 사전 확인으로만 판별하고 같은 알려진 부재 검사를 반복하지 않는다.
4. Next 중 준비된 작업을 먼저 고른다. 없으면 W·AD/UX·PC·RX 색인을 ID로 합쳐 등록 PC 목표의 후보를 필터한다. 준비된 feature_implementation을 먼저 고른다. release_acceptance는 환경이 준비되고 구현 후보가 없거나 사용자가 그 수용을 지시한 경우에 선택한다. development_only는 명시 요청 시에 고른다. RX에 대응되는 과거 local gate는 기본 후보로 중복 선택하지 않는다. bootstrap→core→환경 준비된 integration 순으로 후보 요약만 조회한다.
5. 선택한 ID/이유를 Current에 올리고 차단 항목은 외부 대기 절에 남긴다. 이전 Current가 차단되어 있어도 독립 후보로 넘어간다.
6. 독립 후보도 없으면 완료 인계의 일반 진입점과 코드 경로를 대조한다. 제품 기본 경로의 fixture 선택·미등록 handler·실행 포트 없는 성공·근거 없는 완료는 구현 결함으로 기록해 보완한다. 실제 기능 공백이 없을 때 조건/준비 결과를 보고한다. 실패한 task의 진짜 선행을 삭제하거나 fake PASS를 만들어 진행하지 않는다.
7. 알려진 환경 변경/사용자 제공/새 evidence가 생겼을 때 해당 blocked 가지를 재평가한다. 환경 설정을 몰래 변경·구매·권한 확대해 해소하지 않는다.

### 검증 등급과 완료 의미

- `bootstrap`: 최소 Python/app/page/process의 실제 실행. VM/key/device가 필요 없다.
- `core_contract`: 실제 API/SQLite/파일/브라우저/host process로 계약·상태·불변성/오류를 검사한다. 외부 관찰/모델 응답은 tests 전용 fixture/transport/provider를 써서 경계 조건을 재현할 수 있다.
- `source_audit` / `source_audit_design`: pinned source/위치/hash/라이선스·공식 공급자 능력/연결점·설계 산출물 근거. 실제 엔진/provider 세션 실행과 구별한다.
- `live_integration / tool_integration / integration_gate`: 해당 VM/USB/provider/도구의 실제 evidence가 필수다. 없는 환경은 blocked이며 contract fixture가 대체하지 않는다.
- `final_gate`: 모든 관련 실제 검증과 UI/DB/QA/비용·격리가 충족된 최종 수용이다.

core 완료를 위해 fixture를 product runtime·일반 프로젝트 DB에 넣지 않는다. tests 전용 DB/파일/관찰임을 인계에 명시한다.
생산 경로에서 adapter/호환 모델/필수 근거가 없으면 명시 unavailable/BLOCKED/unknown을 반환한다.
초기 core UI의 진짜 기능은 조회/편집/원자 접수·차단 사유/이벤트/분석 등의 계약이며, native 미구현을 성공 callback/no-op/가짜 화면으로 채우지 않는다.

카드의 `live_acceptance_tasks`는 core 계약 이후 실제 엔진으로 수용할 담당이다. 해당 실제 조건은 이관해 유지하며 삭제하지 않는다.
W13의 실제 capture는 W16-04/W29-03/W30-03, W17–19의 실제 source/trial/승인은 W17-04/W19-04,
치유는 W31-07, 실제 mixed 수행/리포트는 W22-04, 장애/품질/비용은 W27/W28/W32에서 요구한다.
W31-06은 관리 UI/기록 계약, W31-07은 실제 치유 gate다. 일반 actor0·필수 FAIL 유지·불명 재dispatch금지·원본 불변은 모든 등급에서 그대로 적용한다.

상위 W 완료는 소속 leaf 전부 + `parent_gate_tasks` + 원래 상위 통합 조건을 만족해야 한다.
따라서 core leaf가 진척되어도 live gate가 남은 parent와 MVP는 미완료다.
known_environment는 **문서상의 환경 관찰 메모**이지 실행 worker capability 증명/설정이 아니다. 실제 실행 전 preflight/claim 재검증을 그대로 수행한다.

### RX-99 · 녹화 관찰 참조와 provider 이미지 경계 (C00/C04/C05/C06/C14)

- 정상 녹화 모델 요청은 model_observation_id를 요구한다. POST worker/model-observations는 기존 ready/ACK REC/attempt image/png artifact를 현재 worker/세대/ACK·lease·intent·고정 policy와 같은 call/request fingerprint에 묶는다. project/attempt/key 동일 본문 재조회는 동일 receipt, 바뀐 본문은409다. 화면 등록 자체는 action/check가 아니다.
- 서버 model_observations는 migration0050의 불변 metadata이며 기존 artifact bytes를 참조한다. 파일 크기/hash·PNG CRC/해상도·전체 CaptureGeometry와 captured_at(30초·미래 skew5초)을 검증한다. 파일 I/O 동안 DB write transaction을 유지하지 않는다. credential/lock 대기 후 전송 직전 및 응답 후 현재 권한·관찰을 재검사한다.
- worker는 filter_capture 후 기존 evidence ACK→관찰 등록→모델 요청 순서다. 모델 입력은 서버가 읽은 PNG bytes와 geometry다. worker URL/images를 신뢰하거나 임의 fetch하지 않는다. 알려진 대상 SecretRef의 pixel coverage 미증명은 업로드/provider0이며 raw DOM/XML·숨은 reasoning은 추가 전송하지 않는다.
- custom /v1/complete images=[{media_type,data_base64,hash,geometry}] 포트의 로컬 HTTP 검증이다. 실제 vendor adapter/모델 화면 이해·운영 기기 수용을 대체하지 않는다. 저장 receipt/사후 승인은 현재 프레임 수명과 독립이며 과거 receipt의 action_allowed는 현재 권한/관찰로 재판정한다.

### RX87 B0 · 현재 worker 실행 fence (C00/C01/C04/C05/C14)

POST worker/checkpoints는 현재 인증 project/purpose/worker·job/attempt/ACK·최신 세대·incarnation/lease margin·취소/상태·고정 job deadline을 조회한다. worker now/과거 allowed/같은 key 캐시는 권한이 아니다. thread/DB lock 대기 뒤 서버 시각을 읽고 Cache-Control:no-store로 응답한다. worker는 응답 소유·phase·타입과 전체 왕복 지연을 검사하며 recording runtime이 모델 전/실제 native 전송 직전에 소비한다. 이 포트는 model grant/호출 quota 차감/임대 갱신/장기 keepalive/자동 재개를 제공하지 않는다. B0.3 lifecycle과 B/C/D는 별도다.

### RX87 B0.5 · evidence/event 권한 시각 (C00/C04/C05/C14)

두 HTTP 경로는 worker now를 metadata로 검증하고 server clock callable을 writer transaction 취득 뒤 읽는다. project/purpose는 실제 job과 일치해야 하며 cached receipt에도 적용한다. 과거 저장 receipt는 lease 만료 뒤에도 읽지만 새 late/stale 데이터를 활성 승인 근거로 올리지 않는다. trusted core fixture time seam은 HTTP가 선택하지 못한다. 별도 worker/artifacts의 pre-wait 시각과 파일 I/O/DB 점유는 B0.6 후속이다.


### RX87 B2.2b · 선택 Android 앱 준비·증거 (C00/C01/C04/C05/C14)

- 공식 Android 녹화/재생은 ACK된 claim의 immutable case_context target.android_package만 시작한다. builder 생성 중 native0이며 새 현재 fence/serial·AVD 검증 뒤 고정 MAIN/LAUNCHER am start -W argv를1회 전송한다. 엄격 package 문법, bounded stdout/stderr/deadline, 전송 직전 fence/journal을 적용한다. 명령 ACK와 동일 package의 현재 focused window를 함께 확인한다. Settings fallback/자동 native 재전송/설치·reset·권한 승인은 하지 않는다.
- 준비 operation은 attempt당1회이며 global native50 중1회를 쓴다. 공식 recording gesture cap=min(요청 cap,49), replay50줄 이상은 준비 전 action_budget으로 거절한다. per-pin gesture/model/time 상한은 별도로 유지한다. 준비 로그 model_calls=0은 모델 없는 앱 시작이며 assertion 검증 성공이 아니다. UI의 요청 한도50와 effective49 설명은 B2.3 Minor 후속이다.
- 예약 action_id는 prepare-<attempt UUID>, evidence key는 evidence-<attempt>-prepare-1이다. 같은 commit의 events=[]이며 gesture prefix를 전진시키지 않는다. before PNG+구조화 app_prepare log, 관찰 성공 때 after PNG를 저장한다. observed는 before/after/log가 필수이며 unknown은 before/log와 가능한 after를 둔다. 서버가 예약 identity·role·log operation/state/attempt/model_calls를 검증해 actions.dispatch_state/outcome_known을 보존한다. unknown을 observed로 승격하거나 다른 body로 같은 ready disposition을 바꾸지 않는다.
- 예약 준비 증거는 REC/ITEM 타임라인에서 조회하지만 시범 gesture의 준비 완료·review candidates·직접 review entry로 수용하지 않는다. artifact dedup identity에는 project/attempt/hash/role뿐 아니라 owner kind/id/action/media가 포함된다. 같은 이미지라도 다른 step 소유를 합치지 않는다. 원본 package/FAIL/승인은 바꾸지 않는다.
- filter_capture 뒤 정제 before를 native 전에 fsync하고, 정제 after/log와 scope/context/time/key가 고정된 payload를 ACK 전 fsync한다. SecretRef pixel coverage가 없으면 capture/native/upload 전 거절한다. 같은 process의 evidence-only 재확인은 고정 본문/시각만 사용한다. 재생성 시 저장 scope/context/hash를 검사해 ACK만 복구하고 no-resume으로 중단한다. 과거 ACK 확인은 execution checkpoint와 독립이나 서버 인증/late·cached 구분을 우회하지 않는다. 복구에서 capture/native/model은0이다. payload를 쓰기 전 process crash는 journal로 재전송을 막고 남은 정제 spool은 수동 조사한다. 미ACK spool의 자동 TTL은 아직 없으며 승인/완료로 취급하지 않는다.


### RX87 B2.3a · 고정 required coverage (C04/C05/C08/C14)

정상 require_case_context=True Android 재생은 고정 source의 필수 step/final 검증을 worker fixture tuple로 바꾸지 않는다. StepMapping의 gesture ID/ordinal을 logical StepSpec이나 resource_id로 추정하지 않는다. 실제 마지막 action의 유효 후속 관찰 뒤에만 final_expected의 coverage를 보고하며, 논리 경계/subject/전용 verifier 연결이 없으면 required unknown→error/INCONCLUSIVE다. 모델/치유 호출0이며 원본 FAIL/승인은 불변이다. 실제 평가와 normalized check_results 저장은 B2.3b/c다. require_case_context=False 직접 개발 constructor의 fixture 검증은 supplied metadata를 검증한 뒤에만 기존대로 유지하며 HTTP가 이 모드를 선택하지 못한다.

저장 log에는 check/phase/source version·hash·context/status/method/reason/time과 expected_hash만 기록한다. expected 원문은 고정 source에서 조회하며 strict replay의 raw stdout/observed text는 복제하지 않는다. source steps/총check 각각256, metadata label UTF8 256bytes 초과는 native 준비 전에 check_coverage_limits다. expected 자체는 크기 제한 표현(hash)으로 저장한다. 관찰 시각은 timezone-aware ISO/64자 이하를 ACK/dispatch 전에 검사하며 잘못된 final frame 때문에 앞선 prefix를 버리거나 final check 성공을 만들지 않는다. 원문과 미평가를 실제 검증 증거로 승격하지 않는다.


### RX87 native trace v2와 실제 모델 기술 시험 (C00/C04/C05/C06/C14)

새 Android 녹화는 android-native-trace-v2로 실제 typed tap/text/key/swipe의 좌표·문자·키코드·시간과 physical geometry를 모두 저장한다. source가 받은 native 수와 event 수, planned/observed final_seq=2*수는 같아야 한다. compiler/lock은 android-native-plan-v2/android-native-lock-v2이며 표시 plan은 physical: 접두사를 가진다. 기존 v1 manifest/package bytes는 바꾸거나 누락 값을 추정해 업그레이드하지 않는다. schema/native/count/physical geometry 중 surviving v2 표식이 있으면 v1 fallback을 금지한다.

v2 seal은 ready/ACK된 같은 project·REC owner·source role·text/plain·hash/byte length·같은 recording job/attempt/generation의 source artifact를 요구한다. finish 본문에서 새 digest를 계산하는 것만으로 저장 원본 증명이 되지 않는다. 불명/손상 source는 승인 가능한 새 package를 만들지 않는다. 기존 v1의 저장 이력 계약은 유지한다.

정상 case_context는 서버 DB package의 replay_compiler_ref를 context_hash에 포함한다(recording은 null). 정상 strict replay는 이 필드를 요구하고 native v2 compiler이면 native_source witness를 필수로 검증한다. witness는 project/package ID/hash/source manifest ID/hash/원본 mapping이며 worker 재compile hash·표시 plan이 같아야 한다. 표시 plan/witness가 빠져도 worker 전역 plan으로 v2를 실행하지 않는다. 원래 observation의 model/physical geometry·bounds·정제를 먼저 검사하고 identity physical frame에서 typed driver를 호출해 이중 rescale을 막는다. context-v1에 새 compiler metadata를 추가하므로 이 strict producer/consumer를 함께 갱신한다; 직접 개발 seam의 구형 fixture 호환은 정상 runtime 권한이 아니다.

AI-LIVE-01의 OpenAIProviderHttp/tools/android_openai_smoke.py는 명시 로컬 파일의 키와 fixed OpenAI TLS origin을 사용하는 별도 기술 시험이다. 정상 factory/서버 비밀 참조/admission/비용 저장/사람 승인으로 해석하지 않는다. 이미지 입력, store=false, 호출/출력 한도, incomplete/refusal 거절, 오류 후 latch/no retry를 적용한다. 단일 Back의 저장 bytes hash·개수/허용 동작을 dispatch 전에 대조하고 양쪽 native1/acknowledged를 확인한다. 실제 기록1회2387+22tokens/저장본 AI0 재생의 근거가 있고, 일반 자율 다단계·실제 check 평가 수용은 남아 있다.


### AI-LIVE-02 · Luna 녹화 추론 평가의 경계 (C00/C05/C06/C14)

사용자 선택 gpt-6-luna를 로컬 단일Back/평가 도구의 기본으로 사용한다. OpenAI port는 명시 effort(none/low 등), 실제 reasoning/cache metadata, 기본3/최대12 model cap을 지원한다. 평가 도구는10회/출력1024/전송 cutoff240초를 고정하며 현재 진행 중인 요청·증거·정리는 개별 timeout 내 drain할 수 있다. 실제 생성6회/5native의 공개 검색 증거와 AR01~14 체크리스트는 정상 서버 공급자/model binding·예산 admission·QA/사람 승인/새 저장본 재생의 완료가 아니다. 모델 성공 선언과 관찰 판정/사람 승인을 분리한다. 추론 토큰은 출력에 포함되므로 다시 더하지 않는다.

평가 도구는 이름이 고정된 G마켓 emulator만 받고 capture 전후 foreground를 결합한다. native 직전 새 AVD/geometry/foreground와 paid/native 전송 시간 경계를 검사하고, cleanup 직전도 현재 AVD 이름을 확인한다. 권한/외부 화면은 Back만, 텍스트는 과제에 지정한 mouse만 허용한다. 앱 내부의 구매/로그인 의미 판단은 이 수동 기술 시험의 과제 규칙과 관찰에 의존하며 범용 시각 정책 엔진으로 해석하지 않는다. 불명 전송/관찰 실패에서 재시도0, acknowledged/observed 수를 구분해 저장한다. 관찰 요약은 hidden chain-of-thought가 아니다.


### RX87 B2.3b1 · 검증 연결 저장 후보 (C00/C02/C05/C08/C14)

새 native v2 원본에 한해 recording input case version의 logical step→after_action_id와 check ID→선택 package resource_id를 immutable annotation으로 저장한다. expected/목표/실제 native bytes/기존 승인/FAIL은 수정하지 않는다. source 단계 순서는 nondecreasing, 같은 boundary와 부분 연결은 가능하다. binding hash를 새로운 package_rebuild manifest/body hash에 넣고 새 version/package를 만든다. 현재 approval/late draft pointer는 유지한다. 새 후보는 실제 UTC 생성 시각을 쓰며 과거 이력을 보정하지 않는다.

migration0051은 annotation의 derived manifest/recording/prior source/hash/input version/native bytes/완료 상태를 함께 묶는 insert guard와 UPDATE/DELETE 금지를 가진다. expected source CAS와 actor/body/request key의 retry를 구분하고 savepoint로 원자화한다. generic rebuild는 annotation을 유실시키는 대신 거절하며 연결 변경 API를 사용한다. GET/POST projects/{project}/recordings/{recording}/check-bindings는 정상 세션/CSRF/Origin/프로젝트와 요청 제한을 확인하고 worker/model 없이 저장본을 처리한다. POST는128KiB 이전에 chunk copy를 거절하고 정확한 본문만 허용한다. 이 후보 저장은 trial/승인/QA/모델 grant가 아니며 UI·worker 소비/실제 평가·정규화 결과 저장은 후속이다.


### AI-LIVE-03 · 실제 upstream 실행과 정상 제품 경로의 구분 (C00/C04/C05/C06/C14)

third_party/mobile_agent는 고정81fa28b564ef7a695521500bc15a0e1324b2b394의 원본 main/prompt/history/parser/rescale를 실행한다. 원본 hash/최소 import 패치·라이선스를 보존하며 manifest 자체와 필수 파일 집합도 고정한다. Luna image1000square/최종 단일 행동 codec과 관찰 가능한 typed driver I/O만 변환한다. Responses commentary를 action에 합치지 않으며 final_answer를 보존한다. 실제 성공4native/5generation과 동일 source 4native/AI0 재생, 단계별 before/after·hierarchy/usage/log의 근거는 AI-LIVE-03이다.

이 CLI 경로는 키 없는 별도 재생 프로세스·명시 source/pin SHA·target/complete·before image/hierarchy SHA를 확인하고 같은 좌표/문자만 보낸다. source/native를 추정 보정하거나 retry/healing하지 않는다. 유일한 클릭 리소스/같은 위치·속성 또는 bounded interaction pixels가 달라지면 차단한다. 읽기 전용 전환 관찰은 최대10회이며 native/model 재전송과 다르다. CLI의 로컬 증거/assistant 관찰은 서버 DB evidence ACK/실제 사람 승인/QA assertion 수용이 아니다. 정상 모델 factory/서버 비밀 참조/권한·usage/worker IPC 연결은 MOBILE_AGENT_SERVER_WIRING_TASKS.md의 MA01~05에서 구현한다. API 키를 로컬 env에서 자동 등록하거나 worker에 전달하지 않는다.


### MA01 · 정상 OpenAI factory와 실제 전송 여부 (C00/C04/C06/C14)

AIQA_MODEL_PROVIDER_MODE=openai는 고정 api.openai.com/v1/responses/public CA verification/trust_env=False와 유한 timeout<=60을 사용한다. 기본 fixture·기존 operational은 보존한다. 키는 서버 secret resolver가 호출 단위로 주며 로컬 env를 자동 읽지 않는다. 서버 adapter는 한 요청당 bounded port1개로 global12회 latch를 만들지 않고 실제 send만 역할 count에 기록한다. 명시 provider_dispatched=False의 로컬 거절은 gateway quota를 차감하지 않으며 실제/불명/기존 provider 미지정은 차감한다. maintenance도 기존 역할 권한 뒤에만 전송한다. 현재 정상 recording_requests의 openai grant는 MA02a 전까지 fail-closed이며 이 factory만으로 원본 녹화/정산/승인 수용을 완료하지 않는다.


### MA02 · 정상 녹화의 OpenAI grant·전송 시각·실측 receipt (C04/C05/C06/C14)

정상 OpenAI grant는 provider=openai와 origin/canonical Responses endpoint가 일치하는 정확한 서버 adapter에만 허용한다. operational로 downgrade하지 않으며 최초 승인한 객체를 실제 send까지 고정한다. request 준비 뒤 실제 HTTP 직전 관찰·lease/키·정책·provider identity를 다시 확인한다. 전송 전 거절은 charged0이고 실제/불명 send는 charged1이다. 예약 transaction 안에서 동일 키를 재확인해 concurrent pending을 unsent conflict로 바꾸지 않는다.

정산 token_scope는 call이다. input/output/cached_input/reasoning은 실제 보고 정수 또는 null이며 total=input+output, 추론/캐시는 부분집합이다. 역할 call count는 attempt 누적이라 per-call token과 더하지 않는다. 정상 response_json에 영속하고 같은 키/재시작은 재전송·중복 정산 없이 읽는다. 이미 측정한 늦은403에도 usage를 보존하고 action content는 제거한다. unusable 응답 오류는 usage 생략/charged1을 unknown으로 해석하며0token으로 표시하지 않는다. gateway memory ledger도 project/call로 분리한다. 실제가격/월간 집계 UI는 후속이고 비용 필드는unknown/null을 유지한다. 원본 main의 정상 worker/IPC·서버 소유 이력은 MA03~05이며 model API 연결과 구분한다.


### MA03a · 실제 main 자식과 부모 소유 I/O (C04/C05/C06/C14)

run_mobile_agent_process는 필수 secrets tuple·현재 allowed와 bounded capture/model/dispatch ports를 받는다. 실제 pinned main은 키/worker token 없는 고정 자식에서만 실행한다. 부모는 검증한 source bytes를 직접 compile하고 pyc/재읽기를 사용하지 않으며 cwd/absolute imports를 보존한다. 원본 prompt/history를 대조하고 한 run tag·순차 캡처·명시 capture/model/native 단계를 강제한다. 모델-facing frame은 검증 PNG/geometry/관찰ID/시각/platform만 포함하고 raw reasoning/DOM/stdout/messages를 전달하지 않는다. 민감 픽셀 정제를 증명할 수 없으면 child/model 저장·전송 전 차단한다.

전송 직전 before_send는 현재 제어·cutoff·한도를 확인한다. model_requests는 위임 횟수이며 청구 횟수와 구분한다. ACK된 native prefix와 마지막 ambiguous_dispatch를 보존하고 재전송하지 않는다. 부모→자식 쓰기도 감독 가능해야 하며 읽기 중단에 cutoff/cleanup을 보장한다. 자신의 child만 kill/reap하고 진단 로그 실패가 실행 결과를 덮지 않는다. trusted bounded 콜백의 진행 I/O는 포트 timeout으로 drain한다. Python socket 차단은 OS sandbox가 아니다. 현재 source-checkout/Pillow 지원이며 정상 server 대화/handler/evidence ACK·승인 여정은 MA03b~05다. 실제 Luna/AI0 CLI 증거와 모의 subprocess83검사는 각각 별도 근거다.


### MA03b B1 · 서버 내부 원본 대화 context (C04/C05/C06/C14)

MobileAgentContext는 서버 내부 frozen intent/관찰/settled 응답을 원본 SYSTEM_PROMPT/build_messages/history로 직렬화한 immutable JSON snapshot이다. 권한 token이 아니며 B2 producer가 project/attempt/worker/policy/source/실제 ACK 경계를 별도로 확인한다. 현재+최근4개 이미지만 validated pixel-only1000square로 전송하고 원본 ICC/text/exif·raw reasoning·worker URL/path를 전달하지 않는다. 오래된 요약도 canonical 비공백 Action summary 하나와 원본 tool/parser/native 검증을 통과해야 한다. terminal 뒤 이어가기와 frozen native literal 외 type을 거절한다.

명시 authoring/Luna context는 다른 observation/sanitized_inputs와 혼합하지 않는다. schema의 type enum은 frozen 비밀 아닌 변수 중 기존 native validator가 허용하는 값만 사용하고 없으면 type을 제외한다. 기존 smoke mouse schema/단일 관찰 경로는 보존한다. context 구현만으로 normal handler/evidence ACK/승인 수용을 완료하지 않는다.


### MA03b B2a · optional 원본 engine marker (C04/C05/C14)

authoring_engine은 kind/upstream_commit/manifest_sha256/protocol의 exact source ref다. 명시 서버 freeze에만 넣고 authoring policy hash에 포함한다. marker가 없으면 legacy hash 계산식을 유지한다. 부분/null/unknown marker는 원본 hash를 다시 계산해도 거절하며 legacy로 해석하지 않는다. 반환 pin의 extension도 deepcopy한다. worker caps는 exact supported_engine을 요구하고 기존 plan_provider는 새 marker를 전송 전에 거절한다. 일반 접수 default/실제 새 engine handler는 아직 선택하지 않는다. 이 consistency contract가 DB 소유권·current lease·실제 native ACK를 대체하지 않는다.


### MA03b B2b0 · server-internal gateway context (C04/C05/C06)

Gateway의 mobile_context 인수는 내부 포트이며 worker DTO/HTTP에는 노출하지 않는다. exact context와 단독 입력을 cache 조회 전 검사하고 context SHA를 멱등성에 포함한다. ModelBroker admission은 기존 frozen request로 하고 transport만 원본 대화/빈 inputs를 사용한다. exact OpenAI/recording/authoring/Luna만 전송하며 서버 resolver/최종 send fence/실측 정산을 보존한다. 정상 endpoint producer는 B2b1에서 DB 소유권/source/실제 native ACK를 검증해야 하며 내부 context 타입은 그 증명이 아니다.


### MA03b B2b1 · DB/native ACK history producer (C04/C05/C06)

History는 같은 project/attempt/worker/policy의 완료 모델 receipt와 exact call 관찰만 쓰고 모델 성공을 native 완료로 보지 않는다. ma-<call UUID> before/after/log가 ready/ACK된 같은 action이어야 한다. mobile-agent-step-v1 로그는 원본 parser/rescale의 physical typed native·native_calls1(wait0)·전후 hash와 정확히 일치하고 after/log가 같은 worker evidence commit에 함께 포함돼야 한다. current와 과거 source capture ID는 중복 불가, 동일 pixels의 다른 capture는 허용한다.

evidence commit 완료 response_body의 server_committed_at은 파일 준비 후 metadata writer 안의 서버 시각이다. staging created_at과 구분하고 캐시에서도 원래 값을 보존하며 public DTO/DB schema는 유지한다. 이력 proof는 모델 완료 이후 시작하고 각 다음 캡처 등록은 proof 완료 이후여야 한다. 시간 없는 legacy receipt는 새 engine의 이력 ACK로 사용하지 않는다. PNG/log 검증·모델 이미지 처리는 writer 밖에서 하고 마지막 snapshot 후 exact current frame의 freshness까지 재확인한다. producer는 내부 포트이고 정상 endpoint의 engine 선택/최종 fingerprint는 B2b2, 실제 handler는 MA04다.


### MA03b B2b2 · normal marked-engine request (C04/C05/C06/C14)

정상 model API는 verified server grant의 engine_kind만으로 original context producer를 선택하고 worker가 messages/engine flag를 직접 지정하지 못한다. 실제 before_send에서 source fingerprint와 현재 관찰/lease/key/provider/policy를 다시 확인한다. current reply는 canonical original tool/native/frozen literal과 actual_model=Luna를 검증한다. invalid action/model은 consumed502/usage 보존/content 제외이며, 최종 의미 검증 이후 freshness도 다시 검사해 늦은403에도 측정을 남긴다. terminal response는 사람 승인/finish 자동 생성이 아니다.

같은 call의 after/log ready 증거가 있으면 캐시 receipt의 action_allowed=false이고 unknown native도 재전송하지 않는다. 기본 marker 없는 API는 기존 single-frame 동작을 유지한다. MA03b server 경로 완료와 MA04 실제 main handler/admission·MA05 승인본 여정 수용은 분리한다.


### MA04a · parent worker model port (C04/C05/C06)

MobileAgentModelPort는 exact engine의 detached claim과 canonical stripped frame만 사용하며 child messages를 전송하지 않는다. marked upload는 ma-call before ACK→등록 관찰→마지막 callback boundary→normal model API 순서다. response call/attempt/gen/model/obs/hash/action flag를 확인해 content/typed physical action/audit를 immutable pending turn으로 보존한다. 모델 불명/실패는 stopped·자동 재시도0, model_requests는 HTTP 시도 count다.

후속 native/wait after+log ACK 전 다음 모델 요청은 금지다. canonical ordered distinct UUID·same attempt·late=false와 consumed artifact 재사용을 검사한다. fresh ACK의 동일 upload/call 연결은 MA04b trusted uploader 책임이며 서버의 native/source 검증을 대체하지 않는다. legacy 관찰 filename/role은 유지하고 actual handler/default 등록은 MA04b/c다.

### MA04b1 · durable mobile evidence delivery (C05/C06)

mobile namespace만 logical80+source81과 선택 durable journal을 사용한다. 정제 packet과 ACK를 owner·checksum·strict schema/cursor로 검증하고 atomic write 이후 HTTP를 보낸다. lost ACK/재시작은 같은 key/time/body의 metadata만 복구하며 capture/model/native는 호출하지 않는다. 기존 step/prepare51은 유지한다. clock은 aware이며 full-state checksum은 인증 수단이 아니다. native prefix의 독립 보존과 handler 연결은 MA04b2, runtime/admission 전환은 MA04c다. [인계](../history/2026-12-26/validation/tasks/AI-LIVE-04-MA04B1.md).

### MA04b2 · original session/native ACK/source (C04/C05/C06)

MobileAgentRecordingSession은 새 attempt 전용 directory에서 실제 upstream child와 정상 model/evidence API를 연결하는 내부 포트다. 모델 제안과 dispatch typed action/frame을 대조하고 fresh frame guard→STARTED fsync→최종 authority→OS send를 지킨다. physical ACK를 journal/native-prefix에 독립 저장한 후 parent에 반환하고 after capture를 수행한다. 후속 실패에도 native count를 보존하며 unknown 재전송0이다. wait/terminal은 logical evidence만 저장하고 native0이다.

같은 turn after/log ACK 후에만 다음 model을 요청한다. session cutoff는 finalization까지 유지하며 callback/capture/source ACK 뒤 authority를 재확인한다. source ACK 뒤 취소는 ACK/IDs를 보존하되 compile-ready mapping/review 후보를 반환하지 않는다. 원본 success·nonempty physical source-v2·전후 증거·현재 authority·source ACK가 모두 필요하며 사람 승인은 별도다. zero-native replay는 미지원이다. durable owner는 모델/native 전 검증한다. runtime target/lease/finish·접수 marker 등록은 MA04c, canonical attempt 경로도 그 소유다. [인계](../history/2026-12-26/validation/tasks/AI-LIVE-04-MA04B2.md).

### MA04c1 · original runtime handler/result/cleanup (C04/C05/C06)

OriginalAndroidRecordingHandler는 exact engine·owner·Android case/serial·유효 instruction·필수 remote/live capture/preparer를 준비 전에 검증한다. 첫 remote lookup부터 elapsed budget을 측정하고 canonical attempt directory 생성은 앱 준비 전이며 충돌은 ambiguous 정지다. 선택 앱 준비의 최종 STARTED 뒤1회 before_dispatch charge하고 session에는 남은 action/time만 허용한다. parent allowed는 local 상태만 읽고 before_native만 dispatch phase, model은 model phase, 나머지는 lookup phase로 매핑한다.

model before artifact IDs와 preparation/failure ACK IDs는 확인 경계에서 current owner/context에만 보존한다. HandlerResult의 source refs는 preparation+model before+after/log/source를 포함한다. wait/terminal은 PNG/log/action row를 저장하지만 physical event prefix를 늘리지 않는다. final_seq=2*physical native의 기존 server seal은 유지한다. 사람 승인 이벤트는 자동 생성하지 않는다.

ProcessResult/SessionResult/HandlerResult cleanup_failed는 child teardown 실패를 known count/cursor와 함께 전달한다. runtime은 ambiguous_dispatch 또는 cleanup_failed일 때 generic attempt-closed proof로 대체하지 않고 빈 cleanup proof를 보내 기기를 격리한다. lost finish 확인에서도 이 분류를 보존한다. 기존 missing preparation after capture의 unknown 분류는 유지한다. 실제 operational factory/admission은 MA04c2다. [인계](../history/2026-12-26/validation/tasks/AI-LIVE-04-MA04C1.md).

### MA04c2 · current authoring report and selected-PC claim (C04/C05/C06/C14)

worker heartbeat는 authoritative boot/session을 반환한다. 실제 prepared Original 또는 ExplicitFixture recording route만 mode/원본 ref/current boot+session을 보고하고, 서버는 project/worker/recording token/purpose/current incarnation을 검증해 authoring_report를 덮어쓴다. generic ready·probe token·미지원/빈 metadata는 fixture 권한이 아니다. 기존 global inventory JSON은 project-scoped stamp를 재사용하지 않으며 credential expiry도 확인한다.

정상 Android 녹화는 actual OpenAI gateway+estimate(quote 미구현)·OpenAI Luna 공식 endpoint와 immutable input 제약(민감 참조 제외/준비 포함2 actions/구성 goal12KB/literals)을 enqueue와 preview에서 대조한다. 키는 읽지 않는다. Web/명시 fixture는 별도이고 idempotent accepted pin은 기존값을 보존한다. marked 및 새 Android authoring pin의 claim은 lease 전에 selected physical owner/current report를 다시 검사한다. 다른 PC의 같은 emulator serial은 신원이 아니다. 운영 source 누락은 authoring만 비활성화한다.

Settings UI official endpoint는 OpenAI provider를 유지하고 기존 동일 endpoint의 provider를 보존한다. canonical endpoint predicate는 normal send와 공유한다. source/control/저장본 human approval은 별개다. 실패 recording의 상태와 remote unknown log 공백은 MA05a에 남아 있으며 완료 QA로 해석하지 않는다. [인계](../history/2026-12-26/validation/tasks/AI-LIVE-04-MA04C2.md).

### 2026-12-26 · 반복 실행·복합 검증·분석 (C04/C05/C08/C09/C14)

- QD-02 기준 AVD 스냅샷은 테스트 전용 워커의 로컬 설정이다. 일반 기기에서는 지정하지 않는다. 데이터 행은 새 세션과 승인한 입력만 사용하며 정리 실패는 `cleanup_failed`로 전달한다. Web은 승인 주소와 실행 환경 주소를 대조한다.
- QA-06/07 `check_expression`은 선택 필드다. v1의 `operands`는 개별 필수 검사에서 분리해 식으로 평가할 ID다. `root`는 AND·OR·NOT 트리 또는 같은 상품의 판매가·단가·수량·합계 검증 CART_KRW다. 편집 시 ID와 구조를 검사하고 본문·검증 해시·워커 문맥에 고정한다. 개별 결과는 지우지 않는다. 서버는 확인된 증거만 집계한다.
- QP-09/QF-01 결과 종료 요청의 선택 필드 `diagnostics`는 stop·locator·recovery 코드만 받는다. 위반 판정, 권한이나 재실행 허가로 사용하지 않는다. 분석의 reason_code와 retry_policy는 의견에만 추가한다. QF-02는 기존 실행·완료·호출·비용 기록을 읽고 비용 미확정을 0으로 바꾸지 않는다.

### RX-87-E · 승인된 Android 요소의 전송 전 위치 이동 (C04·C05·C08·C14)

- 승인된 Android native 패키지에서 등록 워커는 원래 탭을 전송하기 직전에 대상과 위치를 다시 확인한다. 같은 요소가 이동한 경우에 한해 정식 ON 실행에서 미전송 기록과 정제된 이동 화면을 별도 `-lookup` 식별자로 먼저 저장한다. 재생 동작과 별도이며 입력 수를 증가시키지 않는다.
- `POST /api/v1/worker/healing-episodes`에는 프로젝트·작업·시도·동작 ID, 허용된 이유와 요청 키를 보낸다. 기존 UUID와 현재 시도의 재생 ID를 지원한다. 워커의 `max_seconds`와 `max_calls`는 서버 정책을 줄일 수만 있다. 만료·다른 lease·이미 전송한 동작·검증 위반·중복 예약으로 새 호출을 열지 않는다.
- `POST /api/v1/worker/layout-proposals`는 같은 시도와 세대의 예약 ID, 동작 ID, 저장된 before 증거 ID·해시·geometry·시각만 받는다. 클라이언트가 모델·권한·기대값·동작을 보내지 않는다. 서버가 승인본, 선택 앱, 비밀 참조, 현재 임대와 남은 예산을 재검사한다. 한 예약에서 하나의 영속 요청 키와 호출 ID만 사용한다.
- 응답은 `episode_id`, `provider_dispatched`, `replayed`, `bounds`로 제한한다. 정규화된 영역 [좌, 상, 우, 하]는 0~1000 정수이고 불명은 null이다. 워커는 유일한 구조상 대상, 승인된 변위, 영역 일치, 최종 제어 확인이 모두 성립할 때만 원본 탭을 한 번 보낸다. 원래 검사와 승인본은 그대로 보존한다. [인계와 실측 한계](../history/2026-12-26/validation/tasks/RX-87-E.md)
