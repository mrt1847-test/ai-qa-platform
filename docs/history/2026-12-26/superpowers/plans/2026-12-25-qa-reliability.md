# AI QA 회귀 신뢰성과 Step 재사용 구현 계획

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**목표** 실제 결함이 PASS로 확정되는 경로와 잘못된 입력을 먼저 줄인다. 여러 케이스가 공통 절차를 쓸 때 변경 영향을 확인하고 필요한 초안만 갱신할 수 있게 한다.

**구조** Fly의 웹/API와 Supabase의 인증·PostgreSQL·비공개 증적 저장소를 유지한다. 등록 PC 워커가 승인된 실행 패키지를 처리한다. Mobile-Agent와 CUAWright는 녹화에 사용한다. 검사와 재생 개선은 기존 워커·서버 판정 경로에 연결한다.

**기술** Python 3.11 이상, FastAPI, SQLite 및 PostgreSQL, Jinja/JS, pytest, Android ADB, 격리된 Web 실행 환경.

**설계 근거** [기본 설계 §5](../../../../design/DESIGN.md) · [실행 계약 C02~C10](../../../../execution/CONTRACTS.md) · [재생과 치유 §4~6](../specs/2026-10-31-replay-and-self-healing-design.md) · [Assertion과 대기](../specs/2026-11-19-assertion-readiness-design.md) · [배치](../../../../design/DEPLOYMENT.md)

## 이번에 수용하는 범위

2026-12-25 로컬 `master`의 코드와 문서를 대조했다. 표의 파일은 구현 근거이며 실서비스 합격을 뜻하지 않는다. 세부 체크박스가 각 카드의 상태 원본이다. 실행 순서는 [NEXT_ACTION](../../../../../NEXT_ACTION.md) 한 곳에서 바꾼다.

| 제안 | 확인한 출발점 | 수용할 차이와 소유 카드 |
|---|---|---|
| ① 회귀 안정화 | 12/21과 12/25 실행 조건·수량이 다름 | [QR](../../managed-pc/QUALITY_BASELINE.md) 원인별 복구, 로컬 필수 검사와 CI 구분 |
| ② Assertion, ⑩ 복합 검증 | `worker/bound_check_evaluation.py`의 text/state, `models/replay_verification.py`의 시각 응답, `store/replay_check_results.py`의 서버 판정 | [QA](../../managed-pc/QUALITY_ASSERTIONS.md) 결함 대조군, 근거 없는 성공 방지, 같은 상품·금액과 3값 논리 |
| ③ 재생, ⑤ 동적 UI | 녹화 직전 보호, `replay/readiness.py`의 입력 전 대기와 화면 안정화, `replay/targets.py`의 fixture 탐색 | [QP](../../managed-pc/QUALITY_REPLAY.md) 실제 저장 패키지와 워커 경로의 동일 대상 검증, 제한된 재관찰 |
| ④ 실서비스, ⑬ 비용 | `domain/costs.py`와 `contracts/benchmarks.py`에 비용 집계 계약 존재 | [QB](../../managed-pc/QUALITY_ASSERTIONS.md#qb) 오프라인 측정부터 만들고 실측은 별도 수용. RX-29와 중복 금지 |
| ⑨ 공통 Step, ⑫ 편집 | `domain/versions.py`에 추가·복제·삭제·이동·변수 바인딩, `api/step_comparison.py`에 비교 경로 존재 | [QS](../../managed-pc/QUALITY_PRODUCTIVITY.md#qs) 정의 템플릿 버전과 영향 조회, 초안에 명시 반영, 기존 녹화 보존 |
| ⑥ 분리, ⑦ 치유 | `worker/android_jobs.py` 외에 이미 `healing/`, `models/`, `replay/`가 있음 | [QM](../../managed-pc/QUALITY_PRODUCTIVITY.md#qm) 변경 구간별 분리, [QP](../../managed-pc/QUALITY_REPLAY.md) 제한 정책과 거절 근거 |
| ⑧ 데이터, ⑪ 분류 | `domain/datasets.py`의 버전·비밀 참조, `domain/analysis.py`의 분석 이력 | [QD·QF](../../managed-pc/QUALITY_PRODUCTIVITY.md#qd) 승인 범위의 데이터 조합, 판정과 독립적인 원인·통계 |
| ⑭ Web | `worker/web_jobs.py`의 녹화·재생과 VM 연결 경계 | [QW](../../managed-pc/QUALITY_PRODUCTIVITY.md#qw) locator·대기·세션 격리, 실제 VM은 RX-22/24 재사용 |
| P2 보안·운영·통계 | `security/redaction.py`, `domain/analytics.py`, HS-3·5, RX-25~27 | 새 증거·입력·보고서에 즉시 적용. 저장·복구·권한 회귀를 기존 수용에 연결 |

경로의 제품 코드 기준은 `src/aiqa/`다. QR·QA·QB·QP·QS·QM·QD·QF·QW는 이번 계획 전용이며 기존 RX·HS 완료 수를 바꾸지 않는다.

## 공통 제약

- 녹화가 끝나면 실패·중단도 저장한다. 사람은 서버가 수신 확정한 저장본을 검토한다. 동일 패키지의 치유 OFF 시범 PASS와 필수 증적·검토가 있어야 승인된다. 재녹화·수정은 새 후보로 남긴다.
- 기본 재생의 행동 선택 AI 호출은 0회다. 결정적 검사 우선, 승인된 `ai_visual` 또는 허용한 unknown 보완만 검증 모델에 보낸다. 판정 모델과 치유 예산은 별도다. 워커가 꺼져도 수신 확정된 자료의 조회·검토·승인은 유지한다.
- 원본 증거·판정·승인·접수된 RUN은 덮어쓰지 않는다. 확정된 필수 위반이 우선한다. 필수 근거가 부족하면 PASS를 차단한다. 취소·사전 차단·실행 도중 불확실은 C04·C09의 기존 상태를 구분한다.
- 운영 계정·실서비스·유료 모델·클라우드 변경은 로컬 구현의 선행이 아니다. 권한이 필요한 작업은 별도 수용 행에만 둔다. 실서비스 결함 주입, 결제, 주문, 삭제, 임의 권한 승인, 무제한 반복은 포함하지 않는다.

## 검토에서 놓치기 쉬운 경계

| 위험 | 반드시 남길 반례 |
|---|---|
| AI가 성공만 답하고 상품과 가격 근거를 제시하지 않음 | QA-01·02에서 실제 ITEM과 승인 가능 여부 확인 |
| 이미지 영역이 유효하지만 다른 상품의 가격임 | QA-04에서 같은 카드의 대상과 값만 인정 |
| 대기 도중 취소되거나 전송 후 응답이 유실됨 | QP-04·06에서 실제 입력 횟수 0 또는 1, 재전송 0 |
| 공통 Step을 수정하는 사이 다른 사용자가 초안을 저장함 | QS-04에서 충돌 응답과 승인본·묶음 해시 보존 |
| 실패 표본을 누락하거나 unknown으로 돌려 수치만 개선 | QB-02에서 표본 수 보존, 미판정률·실제 결함 검출률 병기 |

## 이번 범위에서 제외하거나 나중에 재검토할 제안

| 판단 | 항목과 이유 |
|---|---|
| 제외 | 임의 좌표 비율 변환, 이미지 유사도만으로 이동 탭, AI의 자유로운 대체 경로, 결함을 지우는 치유, 불명 입력 재전송. 승인한 대상·경로와 입력 안전을 보장할 수 없다. |
| 제외 | 공통 동작 최신판 자동 반영, 승인 패키지 직접 편집, 녹화 조각 이어 붙이기, 중간부터 재실행한 결과를 정식 PASS로 사용, TC 간 암묵적 상태 공유. 동일 실행을 재현할 수 없다. |
| 조건부 후속 | 구간 디버깅·부분 재녹화는 시작 상태 재현과 새 증거 계보 계약부터 필요하다. Appium 생산성·유지보수 비교는 동등한 기존 스크립트와 작업 시간 기록이 있는 경우만 한다. |
| 별도 확장 | 제품의 외부 실행 API·CLI·Webhook·JUnit·TestRail, 읽기 전용 API/DB·Databricks 검증, 로컬 모델, 대규모 병렬 스케줄링은 별도 권한·계약 또는 실측 수요가 필요하다. 저장소 회귀 CI와 구분한다. |
| 별도 확장 | 다중 브라우저·다중 탭·대상 사이트 파일 전송, iOS, Figma 비교, 기획서 기반 자동 생성, 탐색 자동화, 변경 감지·추천·중복 탐지·자동화 적합성 평가·모델 학습은 이번 Web/Android 회귀의 합격 조건에 넣지 않는다. |

## 카드 한 장의 실행 방법

1. [현재 카드](../../../../../NEXT_ACTION.md)와 해당 파일의 공통 조건, 직접 선행 인계만 읽는다. 각 행의 **선행**은 직접 필요한 ID만 적었다. `—`는 독립 실행이다. 기존 경로가 있으면 부정 테스트로 공백을 먼저 확인한다.
2. 행의 테스트 파일에 반례를 추가하고 `python -m pytest -q <경로>::<테스트명>`으로 실패 원인을 확인한다. 이미 통과하면 실제 진입점까지 같은지 확인해 중복 구현을 생략한다. 조사·실측 카드는 분모·입력·재현 결과를 납품한다.
3. 최소 변경 후 같은 테스트와 관련 파일을 실행한다. UI는 키보드와 오류·빈 상태, 저장/재진입을 확인한다. DB 변경은 SQLite·임시 PostgreSQL 모두 검사한다. 공개 계약을 바꿀 때는 DESIGN·DATA_DESIGN·UI_SPEC·CONTRACTS 중 해당 소유 문서를 함께 수정한다.
4. `docs/validation/tasks/<ID>.md`에 변경 파일, 입력·출력, 실패 전후, 로컬/실환경 구분, 한계와 재개 조건을 기록한다. 카드 체크와 진행표 및 큐를 함께 갱신한다. 선행의 실패가 독립 카드까지 차단하지 않는다.
