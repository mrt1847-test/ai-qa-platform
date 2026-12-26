# 판정 정확도와 성능 측정 카드

[전체 계획과 공통 제약](../superpowers/plans/2026-12-25-qa-reliability.md) · [실행 순서](../../../../NEXT_ACTION.md) · [계약](../../../execution/CONTRACTS.md)

**C05·C06·C07·C09·C10**. 제품 경로는 `src/aiqa/` 기준이다. 로컬에서는 합성 PNG·XML·DOM과 모의 모델 응답을 사용한다. 실제 모델 정확도는 별도 표본으로만 발표한다.

## QA

[QA-02~04 검증 기록](../validation/tasks/QA-02-04.md) · 로컬에서 확인한 범위와 앱 관찰 조건을 포함한다.

`models/replay_verification._result`는 `contracts/check_evidence.visual_basis`의 검증을 통과한 지지 관찰이 없으면 성공을 미확정으로 낮춘다. [QA-01 증거](../validation/tasks/QA-01.md)에서 최종 ITEM까지 확인했다. 기존 서버의 필수 검사 집계와 유효한 위반 보존을 그대로 사용한다.

- [x] **QA-01 · P0 · 근거 없는 성공 차단** — 독립. `tests/integration/test_replay_visual_evaluations.py`의 `visual_job`에 `{"status":"satisfied"}`, 빈 근거, 가려짐·로딩과 만족의 모순, 유효 근거를 넣는다. `tests/integration/test_assertion_replay_journey.py`에서 서버 기록→finish→ITEM까지 재현한다. 성공을 뒷받침할 관찰이 없으면 `unknown`과 정제 사유를 저장한다. 다른 확정 위반이 없고 필수 검사가 미확정이면 INCONCLUSIVE, 승인 불가다. 이미 유효한 FAIL은 유지한다. 정상 성공, 재요청 시 추가 호출 0, 유효 위반과 취소 경합을 함께 확인한다. 기존 응답 계약·프롬프트·fixture의 정상 예시도 동기화한다.
- [x] **QA-02 · P0 · 화면과 근거 결합** — QA-01. `contracts/check_evidence.py`, `models/replay_verification.py`, `store/replay_check_results.py`를 대조한다. 다른 action·해시·검사·상품, 잘못된 좌표계와 화면 밖 박스를 거부한다. 시각 박스는 0~1000 정규화, XML은 원본 픽셀이다. 위치가 필수인 긍정 판정은 관련 대상과 영역이 모두 필요하다. 부재 검사는 확인한 탐색 영역·관찰 완전성을 요구하며 없는 대상의 가짜 박스를 만들지 않는다. `tests/integration/test_replay_check_results.py`에 잘못된 근거와 필수 unknown이 PASS가 되지 않는 반례를 추가한다.
- [x] **QA-03 · P0 · 구조 기반 검사** — 독립. `worker/bound_check_evaluation.py`와 `worker/web_jobs.py`에서 승인된 Android resource와 Web locator의 관찰 경로를 각각 확인한다. 정확한 값 불일치는 violated, 관찰 불가·중복·불완전 트리는 unknown이다. 유일하고 안정된 대상 영역에서 확인한 필수 요소 부재와 단순 탐색 실패를 구분한다. `tests/unit/test_bound_check_evaluation.py`와 신규 `tests/integration/test_web_check_policy.py`에 결정적 성공·위반 시 모델 0회, 허용된 unknown 보완만 호출, 명시 시각 전용 정책 보존을 넣는다.
- [x] **QA-04 · P0 · 같은 상품 검증** — QA-02·03, QB-01. `recording/check_bindings.py`와 `worker/bound_check_evaluation.py`에 승인된 상품 컨테이너 안의 ID·가격·이미지 관계를 고정한다. 화면에 가격이 있어도 옆 상품의 값이면 정상으로 처리하지 않는다. `tests/integration/test_product_assertion.py`에서 표의 여섯 사례와 상품 순서 교체를 실제 검사→최종 판정으로 확인한다. 로딩 재관찰은 QP-05와 통합하며 그 전에는 미확정으로 보존한다.
- [x] **QA-05 · P0 · 사람과 판정 비교** — QA-02·QB-02. [독립 검수](QA05_REVIEW.md)에서 동일 PNG와 기대값을 보고 라벨을 저장한 뒤 판정·근거 영역과 비교한다. 수행 비교에서 시작한 사후 검토는 구분한다. 녹화 승인과 결과 원본을 유지한다. [로컬 검증 기록](../validation/tasks/QA-05.md).
[복합 검증·금액 비교 인계](../validation/tasks/QA-06-07.md)

- [x] **QA-06 · P1 · 복합 조건** — QA-03. `contracts/checks.py`와 신규 `domain/check_expressions.py`에서 기존 check ID를 참조하는 버전 있는 AND·OR·NOT 트리를 정의한다. 순환·미등록 ID·빈 조건을 저장 전에 거부한다. `tests/unit/test_check_expressions.py`로 3값 진리표를 검사한다. NOT unknown은 unknown이며 독립 필수 위반을 OR 안에 숨길 수 없다. 저장·해시·화면 편집·서버 집계에서 같은 정의를 사용하고 기존 단일 검사를 보존한다.
- [x] **QA-07 · P1 · 금액과 전후 비교** — QA-06. `domain/check_expressions.py`와 `tests/integration/test_cart_amount_checks.py`에 같은 상품의 상세 판매가=장바구니 단가, 수량 2의 합계=단가×2를 추가한다. 통화·정밀도·할인 기준을 명시하고 부동소수점 비교를 피한다. 잘못된 값은 위반, 다른 통화·미관찰은 unknown이다. 개수·범위·정렬은 같은 타입 계약이 검증된 뒤 연산자별 카드로 분리한다. 임의 코드 실행은 금지한다.

첫 검증 명령은 `python -m pytest -q tests/integration/test_replay_visual_evaluations.py tests/integration/test_assertion_replay_journey.py tests/integration/test_replay_check_results.py`다. 이후 카드의 신규 파일을 해당 실행에 추가한다.

## QB

- [x] **QB-01 · P0 · 로컬 정답 세트** — 독립. `tests/fixtures/quality/manifest.json`과 `tests/unit/test_quality_manifest.py`를 만든다. `sample_id, group_id, case_version, frame_hash, subject, expected, label, region, source, split`과 관찰 순서를 저장한다. 실고객 정보가 없는 합성 자료로 시작한다. 원본·변형·반복 프레임을 같은 group에 묶어 조정용과 평가용 중복을 거부한다. 수정 전 판정도 버전과 함께 별도 보존한다.

| 입력 | 기대 동작 | 오판 방지 기준 |
|---|---|---|
| 상품 A의 이름·가격·이미지 정상 | PASS | 모두 같은 상품에 속하고 필수 근거 존재 |
| 렌더 완료 후 A의 필수 가격 누락 | FAIL | 정상 탐색 범위가 확인된 경우 |
| A의 이미지 깨짐 | FAIL | 실제 렌더 오류를 확인한 경우. XML의 이미지 노드 존재만으로 PASS 금지 |
| 상품 B의 가격을 A에 잘못 표시 | FAIL | 기준 가격과 상품 ID를 고정 |
| 스켈레톤에서 정상으로 전환 | 재관찰 후 평가 | 대기 중 판정·입력 금지. 끝까지 불명확하면 INCONCLUSIVE |
| 허용되지 않은 팝업이 대상 영역을 가림 | INCONCLUSIVE | 임의 닫기·치유·통과 금지 |

- [x] **QB-02 · P0 · 오판·일관성 보고서** — QB-01. 신규 `tools/quality_report.py`와 `tests/unit/test_quality_report.py`에서 표본별 결과를 읽어 기준 버전별 혼동 행렬과 미판정 사유를 JSON·Markdown으로 출력한다. 중복 결과·누락·분모 0·모두 unknown·한 표본 20회 반복을 테스트한다. 결함 10개 중 1개 PASS, 7개 FAIL, 2개 미판정이면 False PASS 10%, 결함 검출률 70%, 미판정률 20%다.
- [x] **QB-03 · P0 · 반복 재생 보고서** — QB-02. `domain/costs.summarize_workload_cost`, `store/usage.py`와 실행 이력의 식별자를 연결한다. `tests/integration/test_quality_run_report.py`에서 중단·재시도·영수증 중복·가격 미상·표본 누락을 검증한다. 녹화, 기본 행동, 검증, 치유 호출과 비용, 성공/실패별 평균·P95, 시범과 정식 실행을 분리한다. 미보고 비용은 0원으로 계산하지 않는다. 실행기나 새 비용 원장은 만들지 않는다. [로컬 API와 검증 기록](../validation/tasks/QB-03.md).
- [ ] **QB-04 · 실환경 수용** — [Android 후보 50개와 판정 기준](../../../validation/tasks/QB-04.md). QB-03과 해당 플랫폼의 HS/RX 실제 수용 후. 허가된 대상·계정·비용 상한·중단 기준을 확보하고 소수의 읽기 전용 케이스로 먼저 점검한다. 검색·목록·상세·필터·상태 전환에서 표준 50개를 확정해 각 20회 이상, 최소 1,000회 **재생**한다. 녹화 시도와 판정 데이터는 별도 모집단이다. 버전·기기·앱 빌드·검사 정책·모델·치유 OFF를 고정하고 실패·재시도를 전부 기록한다. 비용 상한이나 대상 이상이 감지되면 중단한다. 월 3,000건 환산은 RX-29에서만 한다.

### 측정 규칙

제안 목표로만 사용한다. 미측정·표본 부족을 합격으로 표시하지 않는다.

| 지표 | 계산 및 목표 |
|---|---|
| 녹화 성공률 | 정해진 목표와 필수 증거를 갖춘 저장본 / 전체 녹화 시도 ≥90%. 수동 승인율 별도 |
| 정상 재생 성공률 | 사전 지정 정상 환경에서 필수 경로·증거와 판정을 만족한 최초 실행 / 계획한 실행 ≥98%. 미실행·실패·중단도 표시 |
| 동일 조건 일관성 | 동일 화면·기대·정책·모델 버전별 반복 중 판정이 모두 일치한 그룹 / 2회 이상 평가한 그룹 ≥99%. 모두 unknown인 그룹 수 병기 |
| False PASS / False FAIL | 결함 정답 중 PASS <1%, 정상 정답 중 FAIL <3%. 독립 표본별 첫 판정으로 계산한다. 반복 시도는 일관성에만 사용한다. |
| 표본 충분성 | 혼동 행렬에 INCONCLUSIVE·미실행도 남기고 정상·결함별 판정 가능 비율과 95% 신뢰구간을 함께 보고한다. 결함 0건 오판이면 단측 이항 상한 `1−0.05^(1/n)`이 1% 미만이 되려면 독립 결함 표본이 최소 299개 필요하다. 서로 종속된 화면은 같은 그룹으로 묶는다. |
| 기본 행동 AI | 승인본의 기본 행동 선택 호출 합계 0. AI 검증·치유 호출을 별도 표기하며 치유 ON 결과를 기본 성공률에 섞지 않는다. |

비교 가능한 Appium 자산이 있다면 같은 테스트·환경·변경분에서 최초 제작 인시, 변경 후 수정 인시와 재검증 시간을 기록한다. 외부 장비나 유료 호출이 없어도 QB-01~03은 끝낼 수 있다.
