# 필수 회귀 복구 카드

[전체 계획과 공통 제약](../superpowers/plans/2026-12-25-qa-reliability.md) · [실행 순서](../../../../NEXT_ACTION.md) · [계약](../../../execution/CONTRACTS.md)

**P0 · C00·C03·C05·C08·C14**. [12/25 비교 목록](../../../validation/tasks/REGRESSION_BASELINE_2026-12-25.md)에서 출발한다. [12/21의 86개 경로 민감 사례와 2개 증적 사례](../validation/tasks/ANDROID_RECORDING_FRAME_GUARD.md)는 재현 가설이다. 특정 원인에 150건을 일괄 배정하지 않는다.

[35건 재검사, QR-04~07](../validation/tasks/QR-35.md) · [QR-08 CI 검증](../validation/tasks/QR-08.md)

### QR-01

- [x] **대용량 XML 테스트를 Windows에서도 본문까지 실행한다.** 독립. `tests/unit/test_android_hierarchy.py`의 `test_invalid_or_excessive_xml_has_a_fixed_nonsensitive_error`가 대상이다. [QR-01 인계](../validation/tasks/QR-01.md)
  1. `python -m pytest -q tests/unit/test_android_hierarchy.py -k invalid_or_excessive --tb=short`로 setup·teardown의 환경 변수 길이 오류와 수집 ID 길이를 확인한다. 원본 입력을 로그에 복사하지 않는다.
  2. 1,048,577바이트 입력과 과도한 깊이·노드 수의 실제 바이트를 유지하고 `pytest.param(..., id="over-byte-limit")`처럼 짧은 고유 ID를 지정한다. 입력 길이 검증이나 정제 오류 검사를 완화하지 않는다.
  3. 같은 명령과 파일 전체를 재실행한다. 본문에서 `hierarchy_invalid`가 발생하고 민감 문자열이 노출되지 않으며 setup·teardown 오류가 0이어야 한다. 인계에 기존 긴 ID와 새 ID의 대응을 남긴다.

### QR-02

- [x] **회귀 비교와 원인 대장.** 독립. `tools/regression_inventory.py`와 `tests/unit/test_regression_inventory.py`를 추가한다. 실패 1, 동일 테스트의 setup·teardown 오류 2, 새 실패 1로 중복 집계와 누락을 먼저 재현한다. 기존 목록과 현재 pytest 결과를 `파일·함수·매개변수·발생 단계`로 비교한다. 원시 메시지·환경 변수·입력 원문은 출력하지 않는다.
  - `python -m pytest -q tests/unit/test_regression_inventory.py` 후 격리된 임시 경로에서 `python -m pytest -q --tb=short`를 실행한다. 코드 버전, OS, Python·의존성, 임시 경로 특성, 병렬도, 수집·실행·제외 수를 남긴다. 외부 테스트는 명시적으로 구분한다.
  - `docs/validation/tasks/QR-02.md`에 기존 150건 각각의 현재 상태·재현 명령·원인 근거·수정 소유 ID를 남긴다. 새 실패·사라진 ID·재현 불가는 별도 열로 관리한다. 미분류 묶음마다 독립 조사 카드를 만들어 QR-08 전에 넣는다. QR-01 ID 변경은 대응표를 쓴다.

[QR-02 대장·추가 조사 카드](../validation/tasks/QR-02.md) · [QR-03 결과](../validation/tasks/QR-03.md) · [QR-06-01·QR-07 후속](../validation/tasks/QR-06-01.md)

### 원인별 복구

- [x] **QR-03 · 경로** — 독립. `tests/integration/test_ma04_mobile_runtime_handler.py`와 `test_ma05_failure_evidence.py`를 짧은 경로와 공백·한글·깊은 경로에서 같은 입력으로 실행한다. `worker/mobile_agent_handler.py`의 하위 프로세스 시작·세션 파일·증적 ACK 중 첫 차이를 특정한다. 경로 영향이 입증된 지점만 수정한다. 두 조건 모두 준비·실제 입력 횟수·증적 해시·거부 사유가 일치해야 한다. 짧은 경로로 옮겨도 실패하면 별도 원인으로 분리한다.
- [x] **QR-04 · 시각과 보존** — 독립. `tests/integration/test_ma05b2_same_package.py`에서 발급·관찰·승인 시계를 한 기준으로 고정하고 유효·경계·만료를 구분한다. 실제 보존 계약대로 유효한 테스트만 승인, 만료된 증거는 차단한다. 보호 참조가 있는 경우와 없는 경우를 둘 다 검증한다. 운영 보존 기간을 늘리지 않는다.
- [x] **QR-05 · 증적 요청** — 독립. `tests/integration/test_ma03b_recording_endpoint.py`의 unknown native log 사례에서 요청과 현재 서버 검증의 차이를 필드 단위로 확인한다. 정상 요청은 저장되고 손상 요청은 422, 불명 입력 재전송은 양쪽 모두 0회다. 테스트와 서버 중 계약에서 벗어난 쪽을 고친다.
- [x] **QR-06 · 격리** — QR-02. `tests/conftest.py`에서 DB·임시 디렉터리·프로세스·시계·환경 변수 공유를 의심하는 쌍을 단독, 역순, 병렬로 비교한다. 실제 간섭이 있는 fixture만 분리한다. 종료 후 남은 자원과 다른 테스트의 상태 변화가 0인지 확인한다.
- [x] **QR-07 · 기존 UI·통합** — QR-02. 첫 카드 대상은 `tests/acceptance/test_ux_project_search.py`의 페이지 이동이다. 실제 2번째 항목, 전체 수, 필터·커서·프로젝트 유지와 표시 문구를 분리해서 확인한다. UI_SPEC과 충돌하면 구현을 고친다. 나머지 원인은 `QR-07-01`부터 한 증상군씩 별도 인계한다. 한꺼번에 스냅샷을 교체하지 않는다.
- [x] **QR-08 · 필수 회귀와 CI** — QR-02. `.github/workflows/qa-regression.yml` 초안에 로컬 필수 모음, Windows 경로 검사, 격리 PostgreSQL을 별도 job으로 구성한다. 실제 키·단말·운영 DB 없이 실행한다. 기존 실패 목록과 비교해 새 실패·누락·새 skip·수집 오류를 보고하고 실패한 전체 job은 실패로 남긴다. 합성 실패 1건과 수집 0건이 성공으로 처리되지 않는지 확인한다. 원격 활성화·브랜치 보호 변경은 별도 운영 작업이다.
- [x] **QR-09 · 복구 마감** — QR-01~08 및 추가 원인 카드. [제품 커밋 `019767c` 검사 결과](../validation/tasks/QR-09.md)에서 필수 명령이 전체 모음을 수집함을 확인했다. 전체 실행과 필수 목록 대조를 마쳤다. 필수 대상 명세를 고정하고 실행 대상 100% 통과, 오류·미분류·누락·우회 skip 0을 확인한다. 환경이 없는 실서비스 수용은 별도 목록에 이유와 재개 조건을 남긴다. 결과가 미달하면 해당 수정 카드만 다시 연다.

QR-03~07은 해당 파일에서 최소 재현 테스트와 파일 전체를 각각 실행한다. 제품 코드 경로 기준은 `src/aiqa/`다. QR-09는 회귀 복구 완료 기준이며 QA·QB·QP·QS 구현의 선행이 아니다.
