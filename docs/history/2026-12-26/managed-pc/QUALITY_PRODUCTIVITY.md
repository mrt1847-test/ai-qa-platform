# 공통 Step과 실무 운영 카드

[전체 계획과 공통 제약](../superpowers/plans/2026-12-25-qa-reliability.md) · [실행 순서](../../../../NEXT_ACTION.md) · [계약](../../../execution/CONTRACTS.md)

**P1 · C02·C05~C12**. 제품 경로는 `src/aiqa/` 기준이다. 각 카드의 테스트 파일에서 반례를 먼저 실행하고 연결한 API와 UI에서 같은 결과를 확인한다. 새 저장 구조는 기존 마이그레이션과 PostgreSQL 스냅샷을 함께 갱신한다.

## QS

[사용 방법과 로컬 검증](../validation/tasks/QS-01-05.md)

재사용 단위는 프로젝트 내 **절차 정의의 특정 버전**이다. 예를 들어 ‘로그인→상품 검색’을 두 케이스에서 사용해도 각 케이스의 녹화와 검토 증거는 독립적이다. 로그인 절차 v2를 만들면 v1을 사용한 케이스 목록을 확인하고 선택한 초안만 갱신한다.

- [x] **QS-01 · 독립 · 정의 저장**. `domain/versions.py`의 `apply_step_edit`와 `contracts/cases.py`를 기준으로 신규 `domain/step_templates.py`에 선택한 연속 논리 Step, 기대 조건, 입력 변수 스키마와 버전 해시를 보관한다. `tests/integration/test_step_templates.py`에서 다른 프로젝트, 원문 비밀번호·세션·녹화 파일·실행 코드 포함, 미해결 참조를 거절한다. 중첩 호출은 첫 범위에서 제외한다.
- [x] **QS-02 · QS-01 · 초안 삽입**. `api/cases.py`, `web/templates/case_steps.html`, `web/static/step_editor.js`에 선택→버전 미리보기→변수 매핑→삽입을 연결한다. `tests/integration/test_step_templates.py`에서 두 케이스의 새 step/check ID, 참조 재연결, 템플릿 버전 출처, 중복 제출 1회 저장을 확인한다. 다른 녹화의 경계·검토 기록을 복사하지 않는다.
- [x] **QS-03 · QS-02 · 영향 조회**. `domain/step_templates.py`와 `web/templates/case_steps.html`에서 프로젝트별 v1 사용 초안·승인 버전·묶음을 구분해 표시한다. `tests/integration/test_template_impact.py`에서 v2 저장만으로 기존 케이스·예약 실행·묶음이 바뀌지 않고, 참조가 없는 케이스나 다른 프로젝트가 보이지 않음을 확인한다.
- [x] **QS-04 · QS-03 · 선택 갱신**. `domain/versions.py`와 `api/cases.py`에서 변경·추가·삭제와 무효화할 매핑을 비교하고 선택한 케이스에만 `expected_head`로 새 초안을 만든다. `tests/integration/test_template_impact.py`로 동시 수정 409, 부분 충돌 재시도, 원래 승인 해시 유지, 새 녹화·OFF 시범·사후 승인 전 승격 금지를 검증한다. 되돌리기는 과거 정의로 새 후보를 만드는 방식이다.
- [x] **QS-05 · 독립 · 검증만 수정**. `recording/check_bindings.py`, `api/recording_check_bindings.py`와 `tests/integration/test_review_domain.py`에서 기존 Assertion 편집과 경계 고정을 검사한다. 변경된 기대 조건을 새 버전으로 저장하고 이전 trial 결과를 무효화한다. 동일 원본 재사용은 기존 계약이 허용하고 모든 매핑이 유효한 경우에만 한다. 허용되지 않으면 전체 재녹화를 안내한다. 기존 승인본은 계속 실행 가능해야 한다.

## QM

- [x] **QM-01 · QP-01 · 증적 분리**. `worker/android_jobs.py`의 `android_evidence_events`와 `android_evidence_artifacts`를 신규 `worker/android_evidence.py`로 옮긴다. 기존 호출부 호환과 `tests/integration/test_rx87_step_evidence.py`의 역할·순번·해시·ACK·실패 경계를 보존한다.
- [x] **QM-02 · QM-01 · 재생 분리**. Android의 claim 해석과 재생 처리만 별도 `worker/android_replay.py`로 옮긴다. `worker/mobile_agent_handler.py`와 기존 모델·비용 모듈은 유지한다. `tests/integration/test_assertion_readiness_runtime.py`와 `test_ma04_mobile_runtime_handler.py`에서 전후 입력 순서, 취소, 증거 누락, 모델 호출 수를 대조한다. Web과 공통화할 범위는 동일 의미의 결과·취소·비용 이벤트에 한정한다.

## QD

[행별 격리 검증](../validation/tasks/QD-01-02.md) · 승인한 입력 바인딩과 세션 격리를 연결했다. 전용 AVD에서 취소·성공 후 행별 복원을 확인했다.

- [x] **QD-01 · 독립 · 사전조건**. `worker/case_context.py`와 `domain/datasets.py`에 기존 환경·계정 참조·앱 패키지·URL·상품 fixture의 검사 누락만 보완한다. `tests/integration/test_dataset_preflight.py`에서 잘못된 환경·만료 계정·데이터 누락은 입력 전에 차단한다. DEV/STG를 분리하고 PROD에서 임의 주문·데이터 생성·삭제를 하지 않는다.
- [x] **QD-02 · QD-01 · 반복 데이터**. `api/datasets.py`, `web/static/dataset_editor.js`, `domain/suites.py`와 `tests/integration/test_dataset_matrix.py`에서 유효한 회원 유형×결제수단×환경 조합만 미리 보여 준다. 행별 dataset 버전·케이스·환경과 비밀 참조를 고정해 각 ITEM을 독립 실행한다. 승인 스키마 안의 값 변경과 권한·스키마 변경을 구분한다. 실패 후 다른 행에 세션·변수가 남지 않아야 한다.

## QF

[실패 분석과 보고서 인계](../validation/tasks/QF-01-02.md)

- [x] **QF-01 · 독립 · 원인 분류**. `domain/analysis.py`의 product·automation·environment·data·unclassified를 유지하고 세부 사유를 근거와 연결한다. `tests/integration/test_failure_analysis.py`에서 제품 위반·탐색 실패·화면 변화·네트워크·기기·모델·데이터·사전조건·판단 불가를 구분한다. Assertion 실패만으로 제품 버그를 확정하지 않는다. 재실행 가능 여부와 수동 정정은 이력으로 보존하고 원판정은 유지한다.
- [x] **QF-02 · QF-01·QB-03 · 운영 통계**. `domain/analytics.py`, `domain/reporting.py`, `web/templates/reports.html`에 같은 케이스 버전·검사·사유 그룹, 불안정 비율, 모델별 성공·지연·비용·누락과 치유 사용 여부를 연결한다. `tests/integration/test_quality_reporting.py`에서 최초 시도와 재실행, 통화·모델 버전, 근거 없는 비용 0 처리, 다른 프로젝트 노출을 검증한다. 성공률로 모델을 자동 교체하지 않는다.

## QW

- [x] **QW-01 · 독립 · Web 재생**. `worker/web_jobs.py`와 `environments/web_browser.py`에서 CUAWright 기록→승인 패키지→locator 재생을 연결 확인한다. `tests/integration/test_web_quality_replay.py`의 로컬 HTML에서 지연 렌더, 목록 재정렬, 중복 locator, 다른 origin과 가려진 요소를 검사한다. 승인 조건을 우선하고 네트워크 응답만으로 PASS를 만들지 않는다. 기본 동작 AI 0, 모호한 클릭 0을 보장한다.
- [x] **QW-02 · QW-01 · 지원 경계**. 같은 테스트 파일에서 iframe, 열린 Shadow DOM, 모바일 viewport, 세션 분리를 각각 점검한다. 지원하지 않는 조합은 실행 전 명시적으로 차단하고 임의 좌표 클릭으로 대체하지 않는다. 앱 계정·프로젝트 간 쿠키 공유와 호스트 브라우저 접근을 금지한다. 실제 VM과 서비스 반복은 RX-22/24에 남긴다.

**대표 인수 시나리오** 두 케이스에 공통 검색 절차 v1을 넣고 서로 다른 상품 데이터로 실행한다. v2를 만든 후 첫 케이스만 갱신한다. 두 번째 케이스와 기존 묶음은 v1을 유지한다. 첫 케이스의 새 후보가 가격 오류로 실패하면 기존 승인본은 유지되고 보고서에는 해당 상품·버전·체크·실패 근거가 연결돼야 한다.
