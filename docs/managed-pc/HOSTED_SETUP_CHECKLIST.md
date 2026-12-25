# Fly.io 배포를 시작할 때 사용자가 할 일

개인 개발 서버의 첫 배포는 [GitHub 배포 안내](FLY_GITHUB_SETUP.md)를 따른다. 진행 상황은 [WORK_PROGRESS](../../WORK_PROGRESS.md), 작업 순서는 [NEXT_ACTION](../../NEXT_ACTION.md)에 기록한다.

## 1. Fly.io와 Supabase 준비

- [ ] 운영 데이터용 **Supabase 프로젝트**를 새로 만든다. Connect에서 직접 연결 또는 **session pooler** URL을 준비한다. transaction pooler는 지원하지 않는다. 비밀번호의 예약 문자는 URL encoding하고 TLS를 사용한다. 기존 로컬 DB는 올리지 않는다.
- [ ] **Supabase 파일 저장소**에서 `private-evidence` 버킷을 만들고 비공개로 둔다. 업로드 MIME은 `application/octet-stream`을 허용하고 파일 크기 제한은 녹화 증거와 APK에 맞춘다.
- [ ] **로그인 계정**을 만든다. 같은 Supabase 프로젝트의 Authentication → Users → Add user → Create new user에서 본인 이메일과 비밀번호를 등록한다. 본인이 소유한 이메일이면 Auto Confirm User를 선택하거나 이메일 인증을 완료한다. 만든 계정의 **User UID**를 복사해 둔다. 최초 관리자 등록 때 한 번 쓴다.
- [ ] **Supabase 접속 정보**를 준비한다. 프로젝트 URL과 Settings → API Keys에 있는 로그인용 Publishable key(`sb_publishable_…`), 서버 전용 Secret key(`sb_secret_…`)를 구분해 보관한다. 비밀번호는 로그인할 때만 입력한다.
- [ ] Fly.io에서 기존 `ai-qa-platform` 앱을 사용한다. 별도 로그인 앱이나 콜백 등록은 필요 없다.

키와 DB 주소는 채팅이나 저장소에 보내지 않는다. Fly의 Secrets에 입력한다.

## 2. 서버 배포

- [ ] [GitHub 배포 안내](FLY_GITHUB_SETUP.md) 1~2단계에서 `master`의 최신 커밋과 `fly.toml` 적용을 확인하고 첫 화면의 확인 번호를 Fly 로그와 대조한다.
- [ ] 3단계에서 `AIQA_TRUSTED_PROXIES`를 포함한 여섯 값을 Fly Secrets에 함께 등록한다. 모델 키는 나중에 등록한다.
- [ ] 앱 머신 한 대, 자동 정지와 자동 시작, 로그인 화면을 확인한다. 워커가 주기적으로 접속하면 서버가 계속 실행될 수 있다.
- [ ] [운영 절차 3절](FLY_HOSTED_RUNBOOK.md#3-첫-프로젝트와-관리자)에 따라 서버에서 `aiqa.hosted.preflight`를 실행하고 `aiqa.hosted.bootstrap --user-id`에 복사해 둔 User UID와 프로젝트 정보를 넣는다. 출력된 프로젝트 ID를 보관한다. 브라우저로 `https://<앱 이름>.fly.dev/`에 접속해 등록한 이메일과 비밀번호로 로그인하고 프로젝트 개요가 열리는지 확인한다.

상시 운영용 별도 앱은 [CLI 운영 절차](FLY_HOSTED_RUNBOOK.md)와 [Docker 환경 예시](../../deploy/hosted.env.example)를 따른다. DB 조건은 [POSTGRES_STORE](POSTGRES_STORE.md)를 참고한다.

## 3. 모델과 현재 PC 워커

- [ ] 첫 프로젝트 UUID를 받은 뒤 [HOSTED_SECRETS](HOSTED_SECRETS.md)에 따라 모델 키를 서버 비밀에 추가하고 metadata를 등록한다. 설정 화면에서 **등록된 키 참조**로 authoring 모델을 연결한다. 기존 receipt 키와 모델 키 revision은 보존한다. 실제 모델 호출 전에는 비용이 발생하지 않는다.
- [ ] 현재 PC의 Android SDK/AVD를 준비하고 emulator를 켠다. `adb devices`로 serial을 확인한다. 운영 절차 4절대로 worker용 가상환경과 환경 변수를 설정한다. DB/Storage/모델 원문 키를 worker에 넣지 않는다.
- [ ] 로그인한 admin이 목적별 일회용 enrollment code를 발급하고 PC에서 교환한다. `deploy/run-worker.ps1`로 실행한다. 코드와 token은 로그/채팅에 출력하지 않는다. 기본 token 만료는 24시간이므로 만료 후 재등록한다.

## 4. 실제 사용 확인

- [ ] 다른 네트워크 브라우저에서 로그인하고, 작은 AI 녹화의 동작별 PNG/로그가 서버에 저장되는지 확인한다. 저장 후 사람이 검토·승인해 테스트용으로 승격한다.
- [ ] 같은 승인 package를 healing OFF로 재생하고 actor 모델 호출 0을 확인한다. 검증/예외 healing 호출은 별도 정책이다.
- [ ] worker PC를 끄고 서버 캐시가 사라진 재시작에서도 이미 ACK된 녹화·근거 검토와 승인이 되는지 확인한다. 새 녹화/재생은 막혀야 한다. 재연결만으로 중단 동작을 자동 실행하지 않는다.
- [ ] 실제 환경·시각·결과를 HS-4/5/6 인계에 기록한다. Supabase DB와 Storage의 backup/복원 정책도 운영 전에 정한다. 기존 SQLite archive는 hosted backup을 제공하지 않는다.

계정 준비 뒤 재개할 작업은 **HS-4 실제 Linux/Fly/Supabase 로그인 수용 → HS-5 PC 등록 → HS-6 실제 녹화·승인·재생·PC offline 수용**이다. 이미 구현된 Postgres/Storage/entry 코드를 다시 만드는 순서가 아니다.
