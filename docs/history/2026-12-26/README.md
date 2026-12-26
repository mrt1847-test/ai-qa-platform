# 2026-12-26까지의 보관 문서

[현재 작업](../../../NEXT_ACTION.md#current) · [현재 개발 현황](../../../WORK_PROGRESS.md) · [문서 안내](../../README.md)

완료한 작업과 이전 단계의 기록을 보존합니다. 당시 미완료였거나 후속 계획으로 대체된 항목도 포함됩니다. 실제 실행 순서는 현재 작업 문서를 따릅니다.

## 작업 ID로 찾기

| 찾는 자료 | 위치 |
| --- | --- |
| W·PC·AD·UX·RX·AI-LIVE 등 작업별 검증 근거 | [검증 기록 폴더](validation/tasks)에서 ID로 검색 |
| 이전 체크리스트와 설계 근거 | [누적 진행표](WORK_PROGRESS.md) · [초기 구현 계획](IMPLEMENTATION_PLAN.md) · [공개 코드 조사](RESEARCH.md) |
| 초기 작업 분해와 후속 계획 | [W 작업서](execution/README.md) · [설계 보완](superpowers/specs) · [개발 계획](superpowers/plans) |
| 워커와 관리 서버 구현 | [작업서](managed-pc) · [RX 색인](../../managed-pc/IMPLEMENTATION_TASKS.json) |
| 화면 검토와 개선 | [UX 결과](validation/ux/README.md) · [검토 보고서](validation/reviews) |

## 품질 개선 기록

[수용 범위와 우선순위](superpowers/plans/2026-12-25-qa-reliability.md) · [남은 실서비스 측정](../../validation/tasks/QB-04.md)

| 영역 | 완료한 작업과 근거 |
| --- | --- |
| [회귀 복구](managed-pc/QUALITY_BASELINE.md) | [기존 실패 35건](validation/tasks/QR-35.md) · [자동 검사](validation/tasks/QR-08.md) · [최종 결과](validation/tasks/QR-09.md) |
| [판정 신뢰성](managed-pc/QUALITY_ASSERTIONS.md#qa) | [판정 근거](validation/tasks/QA-02-04.md) · [사람 검수](validation/tasks/QA-05.md) · [복합 조건](validation/tasks/QA-06-07.md) |
| [측정 준비](managed-pc/QUALITY_ASSERTIONS.md#qb) | [합성 표본](validation/tasks/QB-01.md) · [오판 집계](validation/tasks/QB-02.md) · [반복 실행 보고서](validation/tasks/QB-03.md) |
| [재생 안정성](managed-pc/QUALITY_REPLAY.md) | [요소 탐색과 대기](validation/tasks/QP-01-07.md) · [복구 정책](validation/tasks/QP-08.md) · [복구 이력](validation/tasks/QP-09.md) |
| [실무 생산성](managed-pc/QUALITY_PRODUCTIVITY.md) | [공통 단계](validation/tasks/QS-01-05.md) · [모듈 분리](validation/tasks/QM-01-02.md) · [데이터 격리](validation/tasks/QD-01-02.md) · [실패 분석](validation/tasks/QF-01-02.md) · [Web 재생](validation/tasks/QW-01-02.md) |

## Android 실행과 증거

- [RX87 B2.3b0 · 기록한 native 동작의 정확 재생](managed-pc/ANDROID_NATIVE_TRACE_TASKS.md)
- [RX87 B1 · Android replay의 claim 한도·현재 제어](managed-pc/ANDROID_REPLAY_CONTROL_TASKS.md)
- [RX-87 · Android 실행 연결의 작업 단위](managed-pc/ANDROID_RUNTIME_TASKS.md)
- [RX87 B2.2b · 선택 앱 준비/저장 근거](managed-pc/ANDROID_TARGET_TASKS.md)
- [RX87 B0.6 · 증거 저장 I/O 구현 단위](managed-pc/EVIDENCE_IO_TASKS.md)

## 검증 조건과 케이스 정보

- [RX87 B2.2 · 고정 metadata의 worker 소비](managed-pc/CASE_CONTEXT_CONSUMER_TASKS.md)
- [RX87 B2.1 · 고정 case 검증·대상 metadata 공급](managed-pc/CASE_CONTEXT_TASKS.md)
- [RX87 B2.3b2 · 녹화 검증 연결 편집 UI와 정확한 후보 검토](managed-pc/CHECK_BINDING_EDITOR_TASKS.md)
- [RX87 B2.3b3 · 저장 검증 연결의 재생 워커 소비](managed-pc/CHECK_BINDING_RUNTIME_TASKS.md)
- [RX87 B2.3b1 · 저장된 녹화와 검증 시점의 불변 연결](managed-pc/CHECK_BINDING_STORAGE_TASKS.md)
- [RX87 B2.3a · 고정 필수 검증의 누락 방지](managed-pc/PINNED_CHECK_COVERAGE_TASKS.md)

## Mobile-Agent와 모델 호출

- [Luna 실제 녹화·관찰 가능한 추론 평가](managed-pc/LUNA_RECORDING_EVALUATION_TASKS.md)
- [MA04c2 · Original engine registration and admission](managed-pc/MOBILE_AGENT_ENGINE_ADMISSION_TASKS.md)
- [MA04b1 · 원본 녹화 증거의 durable delivery](managed-pc/MOBILE_AGENT_EVIDENCE_DELIVERY_TASKS.md)
- [MA05a · 원본 실패 녹화의 저장 상태와 증거](managed-pc/MOBILE_AGENT_FAILURE_EVIDENCE_TASKS.md)
- [Actual Mobile-Agent Luna recording and deterministic replay](managed-pc/MOBILE_AGENT_LUNA_RECORD_REPLAY_TASKS.md)
- [MA04b2 · 원본 recording session coordinator](managed-pc/MOBILE_AGENT_RECORDING_SESSION_TASKS.md)
- [MA05b · 원본 저장본 검토·사후 승인·AI0 실행](managed-pc/MOBILE_AGENT_REVIEW_JOURNEY_TASKS.md)
- [MA04c1 · Original runtime handler](managed-pc/MOBILE_AGENT_RUNTIME_HANDLER_TASKS.md)
- [MA03b · 서버 소유 원본 Mobile-Agent 대화](managed-pc/MOBILE_AGENT_SERVER_CONTEXT_TASKS.md)
- [MA03a · 원본 Mobile-Agent main의 격리 프로세스와 bounded RPC](managed-pc/MOBILE_AGENT_SUBPROCESS_TASKS.md)
- [MA04a · 원본 worker model callback와 관찰/증거 경계](managed-pc/MOBILE_AGENT_WORKER_PORT_TASKS.md)
- [실제 OpenAI 녹화·저장·AI 없는 재생 기술 시험](managed-pc/OPENAI_RECORDING_SMOKE_TASKS.md)
