# Fly.io · Supabase · 워커 PC

개인 개발은 Fly.io 머신 한 대를 요청 시 시작하며, 별도 상시 운영 앱은 항상 켜 둔다. 데이터와 녹화 파일은 Supabase에 둔다. Android 에뮬레이터는 워커 PC 한 대에서 돌린다.

제품 동작은 유지한다. AI가 녹화하고, 동작마다 화면과 로그를 먼저 저장하고, 사람이 검토·승인한 뒤, 재생은 저장된 동작만 실행한다. 재생의 모델 호출은 0이다. healing은 기본 OFF다. 검증은 재생 동작과 별도다.

[2026-11-02 실행 PC 설계](../history/2026-12-26/superpowers/specs/2026-11-02-managed-pc-execution-design.md)의 접속 PC와 워커 분리는 유지한다. 집 Windows 공개, Windows 자격 증명 관리자, 상용 기기 팜은 이 배치의 전제가 아니다.

## 구성

```mermaid
flowchart LR
  U[아무 PC의 브라우저] -->|HTTPS| R[Fly.io의 웹·API]
  R --> S[(Supabase Postgres)]
  R --> A[Supabase Auth]
  R --> F[Supabase Storage]
  W[워커 PC] -->|outbound HTTPS| R
  W --> A[Android 에뮬레이터]
```

- [개인 개발용 GitHub 배포](../managed-pc/FLY_GITHUB_SETUP.md)는 유휴 정지 후 요청이 오면 다시 시작한다. 워커 통신이 계속되면 정지하지 않을 수 있다. 집 IP나 공유기 포트를 공개하지 않는다.
- Supabase Postgres는 케이스, 작업, 승인, 멤버십을 보관한다. 재배포 뒤에도 남는다.
- Supabase Storage는 동작별 PNG, 로그, 승인 패키지를 보관한다. 머신 로컬 디스크에 두지 않는다.
- Supabase Auth가 이메일과 비밀번호를 확인한다. Fly 서버는 확인된 사용자 UID와 등록된 프로젝트 권한을 대조한 뒤 AIQA 세션을 발급한다. Supabase 토큰은 브라우저와 워커에 보내지 않는다. 서버 키와 모델 키는 Fly 비밀 설정에 둔다.
- 워커 PC는 Android 에뮬레이터를 돌리고 Fly.io 주소로 밖으로만 접속한다. 들어오는 포트는 없다. 워커 PC를 꺼도 이미 저장된 조회의 검토·승인은 된다. 새 녹화와 재생은 워커가 다시 켜진 뒤 사용자가 명시 실행한다.
- Web 테스트의 브라우저는 같은 워커 PC에 나중에 붙인다. 워커 PC를 두 대 사지 않는다.
- 로컬 개발은 기존 SQLite, 로컬 파일, Windows 자격 증명 관리자를 유지한다. hosted 프로필만 Supabase와 Fly.io 비밀을 쓴다.

## 사용자가 만들 계정

Fly.io 앱과 Supabase 프로젝트 하나를 준비한다. Supabase Authentication에서 운영자용 이메일 계정을 만들고 서버 CLI에 User UID를 한 번 등록한다. 배포 후 브라우저에서 이메일과 비밀번호로 로그인한다. 워커가 꺼져 있어도 로그인과 저장본 검토는 가능하다.

## 작업 순서

| ID | 작업 | 완료로 보지 않는 것 |
|---|---|---|
| HS-1 | hosted 비밀 저장. Linux에서 Windows 자격 증명 관리자 없이 서버 키와 모델 키를 읽는다. 로컬 Windows 저장은 개발용으로 남긴다. | Fly.io 배포, 실사용 로그인 |
| HS-2 | hosted 프로필의 관리 데이터를 Supabase Postgres에 둔다. 로컬 개발의 SQLite는 유지한다. | 기존 로컬 DB를 운영 데이터로 올리기 |
| HS-3 | hosted의 동작별 PNG·로그·패키지를 Supabase Storage에 둔다. 워커는 파일을 직접 올리지 않고 API로 보낸다. | 저장소 공개 URL을 브라우저에 노출 |
| HS-4 | 개인 개발용은 요청 시 시작하고 별도 운영용은 상시 가동한다. 공개 HTTPS에서 Supabase 로그인과 프로젝트 권한을 확인한다. | 워커가 없는 녹화를 성공으로 처리 |
| HS-5 | 워커 PC가 Fly.io로 밖으로 접속해 Android 에뮬레이터를 등록한다. 들어오는 포트는 없다. | 상용 기기 팜, 집 IP 공개 |
| HS-6 | 다른 네트워크의 브라우저로 로그인하고, 워커 PC에서 녹화·승인·모델 없는 재생을 한 번 확인한다. 워커 PC를 끈 뒤 저장된 검토가 되는지도 확인한다. | fixture 통과를 이 수용으로 기록 |

[HS-1 코드/모의 통합 인계](../history/2026-12-26/validation/tasks/HS-1.md)와 [HOSTED_SECRETS](../managed-pc/HOSTED_SECRETS.md)에 비밀 설정 절차를 정리했다.

## 2026-11-27 구현 반영

HS-2~6의 계정 없이 준비할 코드와 합성 경로를 구현했다. 실제 배포 완료 상태와 구분한다. 현재 순서는 [NEXT_ACTION](../../NEXT_ACTION.md), 사용자 준비는 [체크리스트](../managed-pc/HOSTED_SETUP_CHECKLIST.md), 명령은 [Fly 운영 절차](../managed-pc/FLY_HOSTED_RUNBOOK.md)다. 11월25일의 HS-2 착수 기록은 이력이다.

- Postgres는 직접/session pooler만 사용하며 transaction pooler는 지원하지 않는다. 검토된 초기 schema와 guard drift 검증으로 기존 승인/원본/멱등 불변식을 보존한다. [DB 계약](../managed-pc/POSTGRES_STORE.md).
- Storage는 private object의 원격 hash/length 검증 뒤에만 ACK한다. cache는 소모 가능하며 worker가 없어도 이미 ACK된 근거는 API가 읽는다. recovery/export/APK retry는 같은 저장 identity를 사용한다. [파일 계약](../managed-pc/PRIVATE_STORAGE.md).
- 2026-12-25부터 새 배포는 Supabase Auth를 사용한다. 기존 OIDC는 별도 설정으로만 유지하며 같은 이메일을 근거로 권한을 이관하지 않는다. Fly는 API 한 프로세스와 머신 한 대, 워커는 PC에서 outbound HTTPS로 연결한다.
- 실제 Linux 컨테이너·Supabase Auth·DB·Storage·Fly·다른 네트워크/PC OFF 수용은 HS-4~6에서 확인한다. 첫 admin bootstrap만 제공하며 추가 구성원 관리 UI/CLI와 hosted backup/복원 provider는 아직 없다. 이 제한을 배포 성공으로 감추지 않는다.
