# 승인된 대상 재생과 동적 화면 대응 카드

[전체 계획과 공통 제약](../superpowers/plans/2026-12-25-qa-reliability.md) · [실행 순서](../../../../NEXT_ACTION.md) · [계약](../../../execution/CONTRACTS.md)

**P0 · C04~C07**. [녹화 시 보호](../validation/tasks/ANDROID_RECORDING_FRAME_GUARD.md)는 Mobile-Agent가 본 화면과 실제 입력 직전을 비교한다. 녹화 시점의 보호가 승인본 재생까지 보장하지는 않는다. `replay/targets.py`의 fixture는 참고용이다. `worker/android_jobs.py`의 실제 claim→패키지→입력 직전 경로와 증거를 검증한다. 제품 경로는 `src/aiqa/` 기준이다.

### 입력 허용 규칙

1. 승인 패키지·대상 앱·기기·방향·크기·content bounds·변환과 현재 lease를 확인한다. 불일치하면 좌표를 비율로 환산하지 않는다. 사전 차단과 실행 중 중단을 구분한다.
2. 새로 승인한 요소 기반 동작은 저장한 resource ID 또는 접근성 설명, 역할·상위 컨테이너·상품 문맥을 확인한다. 텍스트는 승인한 조합에서만 사용한다. 유일하고 표시·활성 상태이며 같은 의미인 대상만 선택한다.
3. 고정 좌표 방식은 기존 승인 좌표와 원래 화면 조건을 유지한다. 이미지 비교는 대기·기존 지점 확인에만 쓴다. ID가 다르거나 후보가 여러 개인 상황을 픽셀 유사도로 덮지 않는다. 기존 패키지에 새 탐색 권한을 소급 적용하지 않는다.
4. 정상 탐색이 실패하면 OFF는 중단한다. ON도 미전송·동일 의미·승인된 대체 조건·남은 예산이 모두 확인될 때만 제한 치유를 검토한다. 결제·삭제·주문·권한 확인·불명 입력에는 자동 보정과 재전송을 하지 않는다.

### 구현 카드

- [x] **QP-01 · 독립 · 입력 기준선**. `tests/integration/test_assertion_readiness_runtime.py`에 버튼 이동, 같은 모양의 다른 상품, 회전, 중복 대상, 입력 ACK 유실을 추가한다. 기존 `worker/android_jobs.py`의 실제 드라이버 호출 수, 마지막 프레임, 중단 이유와 모델 호출을 기록한다. 위험한 입력이 재현되면 해당 경로에서 먼저 입력을 막고 QP-02~04로 정상 대상 복구를 분리한다.
- [x] **QP-02 · 독립 · 녹화 대상 저장**. `recording/mobile_agent_frames.py`와 `worker/mobile_agent_handler.py`에서 확인된 탭만 정제된 선택 정보·원본 좌표·화면 크기·앱 및 근거 해시에 묶는다. 신규 `tests/integration/test_recorded_target_binding.py`에서 고유 ID 없음, 비밀 입력, 두 후보, 화면 전환을 검증한다. XML 전체·자유 텍스트·개인정보를 영속화하지 않는다. 녹화 AI를 다시 호출하지 않는다.
- [x] **QP-03 · QP-02 · 버전과 승인 고정**. `replay/android_plan.py`, `replay/packages.py`와 `recording/review_manifest.py`에서 선택 정보를 버전 있는 manifest와 hash에 포함한다. 검토 화면에 고정 좌표/요소 방식·허용 조건·변경 차이를 제시한다. `tests/integration/test_recorded_target_binding.py`에 이전 버전 해시 불변, 선택 정보 위조 거절, 새 권한의 OFF 시범·재승인 필요를 추가한다.
- [x] **QP-04 · QP-01·03 · 실제 입력 직전 검증**. `replay/targets.py`의 판정과 `environments/android_hierarchy.py`의 관찰을 연결하고 `worker/android_jobs.py`의 전송 직전 lease·취소·화면을 재확인한다. `tests/integration/test_android_bound_dispatch.py`에서 승인된 요소가 같은 화면 내 이동한 경우만 현재 영역 안에 1회 입력한다. 고정 좌표 이동, 다른 상품, 중복, 앱 이탈, 불명 ACK, 취소는 추가 전송 0이다. 탐색 성공과 실제 전송 영수증을 분리한다.
- [x] **QP-05 · 독립 · 로딩과 애니메이션**. `replay/readiness.py`, `worker/bound_check_evaluation.py`에 정적인 스켈레톤과 실제 대상 준비 상태를 구분하는 승인 조건을 연결한다. `tests/unit/test_replay_readiness.py`에 스켈레톤→정상, 영구 로딩, 애니메이션 종료, 무관한 배너 변화, 가림을 넣는다. 화면 안정만으로 검사를 통과시키지 않는다. 시간 초과 시 마지막 증거와 원인, 취소 시 즉시 중단을 확인한다.
- [x] **QP-06 · QP-05 · 대기 한도**. `worker/replay_limits.py`와 `worker/android_jobs.py`에서 기존 1~30초 Android 대기 설정, 단계별 승인 한도, 남은 job·lease 중 가장 짧은 한도를 사용한다. `tests/integration/test_assertion_readiness_runtime.py`로 반복 관찰마다 시간이 초기화되지 않고 취소·ACK 후 같은 동작이 반복되지 않음을 확인한다. UI에서 기존 실행 설정과 다른 단계만 표시하고 범위를 넓히면 새 승인을 요구한다.
- [x] **QP-07 · QP-04·05 · 목록 및 팝업**. `worker/android_jobs.py`와 `tests/integration/test_android_dynamic_screen.py`에서 목록 순서·광고 변화에도 같은 항목인지 확인한다. 스크롤은 기록된 방향·횟수·범위 안에서만 수행한다. 진전 없음·끝·한도에서 멈춘다. 명시한 닫기 동작 외의 이벤트·업데이트 팝업이나 보안 확인창은 증거를 남기고 멈춘다.
- [x] **QP-08 · P1 · 독립 · 치유 거절 정책**. `healing/policy.py`, `healing/recovery.py`와 `tests/integration/test_rx87_healing_recovery.py`에서 대상 미발견·위치 변경과 일시 로딩·제품 위반·명령 결과 불명을 구분한다. OFF와 승인용 시범은 치유 0회다. ON도 ITEM당 최대 1 episode, 모델 합계 2회, 30초 및 더 낮은 승인 한도를 지킨다. [Android 등록 워커의 위치 변경 복구](../validation/tasks/RX-87-E.md)는 이 범위 안에서 한 번만 요청한다. 단순 대기는 치유로 세지 않는다.
[치유 이력 인계](../validation/tasks/QP-09.md)

- [x] **QP-09 · P1 · QP-04·08 · 치유 이력**. `healing/proposals.py`, `store/healing.py`와 `api/step_comparison.py`에 기존 원인·전후 근거·실제 호출/비용·거절 사유·사용자 선택을 연결한다. `tests/integration/test_step_comparison.py`로 원래 위반과 승인본을 보존하고 수정 채택 시 전체 재녹화 후보만 만드는지 확인한다. 회복 후 필수 검사가 모두 충족된 건과 단순 재탐색 성공 건을 분리 집계한다.

[QP-01~07 로컬 검증과 한계](../validation/tasks/QP-01-07.md)

### 통합 마감 시 검사

`python -m pytest -q tests/unit/test_replay_readiness.py tests/integration/test_assertion_readiness_runtime.py tests/integration/test_ma05b2_same_package.py tests/integration/test_rx87_healing_recovery.py`와 변경 파일의 신규 검사를 실행한다. fake driver에서 전송 횟수를 직접 세고 기존 패키지의 actor 호출 0, 중단 사유·전후 PNG·로그 ACK를 확인한다. 실제 AVD 확인은 허가된 화면에서 별도 증거로 남긴다.
