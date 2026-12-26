# HS-6 분리 배치 여정 인계

- 구현/합성 검사 상태: **complete — 서버 저장 근거 조회·검토·승인·동일 package AI0 재생과 cache 손실 검사**.
- 실환경 수용 상태: **부분 진행 — Android 녹화본 1건의 사람 승인과 승인본 정식 회귀 1회는 사용자 확인 완료**.
- 선행: HS-4 실제 배포와 HS-5 PC 등록. [운영 절차 5절](../../managed-pc/FLY_HOSTED_RUNBOOK.md#5-실제-수용-체크).

`test_hs3_remote_evidence.py`에서 정상 worker upload API→ACK 후 cache 손실/worker offline의 조회, 모의 private object에 저장한 source→사람 review/approval→동일 package actor AI0/healing OFF 재생을 확인했다. 실제 Postgres의 approval/package 원자성은 별도 HS-2 검사다. 모든 조합을 실제 배포에서 끝까지 실행한 것으로 합산하지 않는다.

## 실제 수용 조건

- [ ] 운영 모델 호출은 승인된 범위와 한도 안에서 진행한다. [이전 로컬 시험](../../history/2026-12-26/validation/tasks/AI-LIVE-03.md)과 구분해 실제 서버에서 Mobile-Agent를 통한 녹화와 승인본 재생을 기록한다. 월 3,000건 비용 환산은 RX-29에서 진행한다.


1. 다른 네트워크 브라우저로 운영 Supabase 이메일 로그인과 프로젝트 접근.
2. online Android worker의 작은 실제 AI 녹화와 동작별 PNG/log의 SQL metadata·Storage object·ACK 일치.
3. **사용자 확인 완료:** 시범 재생을 통과한 Android 녹화본 1건을 사람이 승인하고, 그 승인본으로 정식 회귀를 1회 실행했다. 같은 패키지의 실행 기록에서 셀프힐링 설정, 기본 동작 AI 호출 수, 별도 검증 결과를 대조하는 작업은 남아 있다.
4. worker PC OFF 및 서버 cache 없는 재시작 뒤 이미 ACK된 녹화·근거 검토/승인 가능. 새 녹화·재생은 불가.
5. worker 재연결 뒤 중단 native 자동 재실행 0. 사용자가 새 실행을 명시해야 한다.

운영자 승인 없이 전원을 끄거나 실제 유료 호출을 하지 않는다. 전체 여정 확인까지 HS-6 수용은 미완료다. 월3,000건 비용/처리량 RX-29와 Web VM 수용은 별도이며 위 합성 성공으로 완료하지 않는다.

## 2026-12-26 01:46 KST · 운영 사전조건

[HS-4](HS-4.md)·[HS-5](HS-5.md)의 실제 서버, 새 DB, AOS16 연결을 확인했다. 도쿄의 aiqa.model_bindings와 aiqa.secret_refs는 각각 0건이었다. 이 관측만으로 Fly 환경 변수의 존재 여부는 알 수 없다. [서버 비밀 등록 안내](../../managed-pc/HOSTED_SECRETS.md)에 따라 기존 설정 확인, 등록과 authoring 모델 연결, 허용 대상·호출 한도 확인 뒤 진행한다. 기존 로컬 키나 로컬 성공 기록으로 운영 녹화 성공을 대신하지 않는다.
