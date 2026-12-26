# AI QA Platform 실행 엔진 확장 검토

**2026-12-21 KST** · 기준 브랜치 `codex/demo-current-20261126` · `3525226c859f5a23d724ea97e75186f9ae92acaf`  
**검토 결과**　기존 실행 경로를 유지하고 관찰 기능부터 비교할 가치가 있다. 두 후보를 운영에 투입하거나 기존 승인본의 실행 경로를 바꿀 근거는 아직 부족하다.  
[PoC 설계와 판정표](poc.md) · [버전과 출처](#sources) · [회귀 재검증](#tests)

## 1. 지금 결정할 내용

| 대상 | 권고 | 채택 여부를 가르는 질문 |
|---|---|---|
| Android 녹화·재생 | Mobile-Agent 원본과 기존 ADB 드라이버 유지 | 현재 승인된 동작을 같은 물리 입력으로 재현하는 보장이 유지되는가? |
| Callstack Agent Device | 필요한 검증 시점에 한해 트리 관찰을 비교한다. 초기에는 결과에 반영하지 않는다. | 현재 XML 리더가 놓치는 **이미 지정된 대상**을 더 정확히 읽는가? |
| Web 녹화·재생 | CUAWright 기록 형식과 제한된 실행 계약을 유지한다. 실제 격리 게스트에서 동작별 증거와 중복 방지를 먼저 확인한다. | 서버가 승인한 소스와 게스트가 실행한 단계가 동일하다는 사실을 입증하는가? |
| Microsoft Playwright CLI | 독립된 브라우저에서 접근성 트리와 대상 탐색을 평가한다. 그 뒤에만 제한된 실행 경로를 비교한다. | 기존 CDP 경로보다 유일한 대상 식별·준비 대기 성능이 좋아지고, 전송 여부를 계속 판별할 수 있는가? |

**우선순위**　먼저 기존 승인 회귀와 Web 다단계 실행의 증거 단위를 확인한다. Android 관찰 실험은 그와 독립적으로 진행할 수 있다. 같은 동작을 두 도구로 보내는 자동 전환은 제외한다. 도구를 바꿔도 이미 모델 호출이 0인 기본 재생에서 절감할 호출은 없다. 유효한 개선 지표는 검증 불가율, 녹화당 호출 수, 화면 대기 시간, 재녹화 빈도다.

### 무엇이 달라지는가

- **Android에서 관찰 수단을 더할 때** 기존 모델이 선택한 탭과 저장 좌표를 그대로 둔다. 새 트리가 동일한 앱·화면·대상을 관찰했는지 먼저 비교한다. 일치하지 않으면 원인을 남기고 판단은 보류한다.
- **Web에서 실행 수단을 바꿀 때** 현재 DOM 이벤트를 발생시키는 방식과 Playwright의 실제 포인터 동작은 결과가 다를 수 있다. 동일한 `click`이라도 가려진 버튼, 비활성 상태, 포커스 변화에서 다른 부작용이 생길 수 있다. 새 실행 방식은 새 후보로 검토한다.
- **플랫폼 전체에서** 자연어 목표를 해석하고 다음 행동을 결정하는 주체, 승인권, 비용 원장, 원격 실행 권한은 그대로 유지한다. 두 후보의 SKILL.md는 외부 에이전트가 도구를 쓰는 절차다. 그 자체로 UI를 판단하는 모델이나 승인 가능한 테스트 패키지를 제공하지 않는다.

## 2. 설계 문서와 실행 코드의 차이

[README](../../README.md)와 [설계](../../docs/design/DESIGN.md#L15-L31)는 제품 목표를 설명한다. [T12~T14](../../docs/history/2026-12-26/IMPLEMENTATION_PLAN.md#L248-L282), [저장·승인 규칙](../../docs/design/DATA_DESIGN.md#L199-L255), [기존 엔진 조사](../../docs/history/2026-12-26/RESEARCH.md#L104-L174), [공통 계약](../../docs/execution/CONTRACTS.md)을 현재 소스와 대조했다. 현황과 배치는 [진행표](../../WORK_PROGRESS.md), [작업 순서](../../NEXT_ACTION.md), [최신 배치안](../../docs/design/DEPLOYMENT.md)을 우선했다. 루트에 AGENTS.md는 없었다. [개발 지침](../../docs/history/2026-12-26/execution/README.md)과 [CUAWright 하위 지침](../../third_party/cuawright/upstream/AGENTS.md)에서 작업 범위와 Web·Desktop 분리 원칙도 확인했다.

| 영역 | 확인한 구현 | 일반화하면 안 되는 부분 |
|---|---|---|
| 관리 서버와 워커 | 서버가 작업·임대·승인·모델 권한을 관리한다. 워커가 HTTPS로 작업을 받고 증거를 올린다. 접속 브라우저는 관리 화면을 사용한다. | Fly.io와 Supabase는 목표 배치다. 현 브랜치는 HS-1까지 기록했고 HS-2가 다음이다. 독립 배포와 실제 단절 수용은 별도다. |
| Android | operational에서 원본 main과 부모 프로세스의 모델·기기 포트를 연결한다. fixture 응답 경로는 별도다. | 실제 기기 관찰, 임시 DB에서의 승인 시험, 독립 서버 전체 수용의 검증 범위가 다르다. |
| Web | 제한된 기록 추출·컴파일, 격리 증명 검사, 게스트 IPC, 신뢰 드라이버와 CDP 포트가 있다. | 기본 진입점은 테스트용 조립이다. 실제 CUAWright 모델 녹화부터 운영 VM의 승인본 실행까지 연결됐다는 근거가 없다. |
| Assertion | Android에서 검증 경계·대상을 고정하고, 트리로 text/state를 비교하거나 명시된 검증 모델을 호출할 수 있다. | 모든 자연어 기대가 자동으로 검증 대상과 연결되지는 않는다. Web의 결과 저장 경로도 동일 수준으로 확인되지 않았다. |
| Self-healing | 정책 결정·예약·동일 대상 확인·제안 및 실패 차단을 구현하고 모의 클라이언트로 검사한다. | 기본 워커 조립에서는 두 경로 모두 healing 클라이언트 주입이 확인되지 않았다. 권한 ON만으로 실제 복구가 가능하지 않다. |

### Android 실행 경로

1. **접수와 모델 선택**　[녹화 접수](../../src/aiqa/recording/service.py#L212-L222)가 설정을 고정한다. [원본 엔진 식별자](../../src/aiqa/contracts/mobile_agent_engine.py#L1-L16)는 종류·커밋·manifest 해시·부모 RPC 버전을 정확히 대조한다. [워커 시작](../../src/aiqa/worker/runtime.py#L793-L855)이 테스트 응답과 operational을 분리한다.
2. **최초 녹화**　[OriginalAndroidRecordingHandler](../../src/aiqa/worker/mobile_agent_handler.py#L29-L95)가 선택 자원과 목표를 확인한다. [부모](../../src/aiqa/worker/mobile_agent_process.py#L51-L76)가 제한한 환경으로 [자식](../../src/aiqa/worker/mobile_agent_child.py#L8-L40)을 시작한다. [어댑터](../../src/aiqa/adapters/mobile_agent_upstream.py#L42-L123)가 고정 원본을 로드하고 UI 탐색 루프를 실행한다. 캡처·모델 요청·네이티브 실행은 부모가 중개한다. 모델 키는 서버에 둔다.
3. **행동과 증거**　[녹화 세션](../../src/aiqa/worker/mobile_agent_recording.py#L111-L203)은 모델이 본 화면과 직전 재캡처를 비교한다. 선택한 단일 행동, 화면 크기와 회전, 제어 권한을 확인하고 전송 시작을 기록한다. [AndroidDeterministicDriver](../../src/aiqa/replay/android_runner.py#L134-L206)는 고정 serial에 `tap / swipe / keyevent / text`를 인자 배열로 전달한다. 물리 응답과 후속 관찰·서버 증거 수신을 구분한다. 대기·종료 응답은 물리 입력 횟수에 넣지 않는다.
4. **저장과 반복**　[저장 처리](../../src/aiqa/recording/service.py#L440-L506)가 원본과 미승인 버전, 준비된 패키지를 연결한다. [android-native-trace-v2](../../src/aiqa/replay/android_native_trace.py#L10-L68)에 물리 동작, 좌표계, 선택적 준비 조건과 대기가 담긴다. [원본 재검사](../../src/aiqa/worker/native_source.py#L21-L54)가 claim의 소스와 계획을 대조한다. [재생](../../src/aiqa/worker/android_jobs.py#L1357-L1393)은 원본 모델을 다시 실행하지 않는다. [준비 대기](../../src/aiqa/worker/android_jobs.py#L1716-L1742)는 입력 전에 읽기를 반복하고 조건이 맞지 않으면 중단한다.

**확장 지점**　현재 [세션 생성자](../../src/aiqa/worker/mobile_agent_recording.py#L56-L73)는 실제 `AndroidDeterministicDriver` 타입을 요구한다. 단순히 CLI 경로를 바꾸는 방식은 맞지 않는다. 첫 비교는 [hierarchy_observer](../../src/aiqa/worker/android_jobs.py#L2234-L2264)가 받는 대상 집합과 시점을 활용한다. [기존 리더](../../src/aiqa/environments/android_hierarchy_reader.py#L35-L114)에는 이미 serial 확인, 전경 확인, UIAutomator XML 수집과 시간 제한이 있다. [기존 중복 검토](../../docs/history/2026-12-26/managed-pc/MOBILE_AGENT_RESPONSIBILITY_AUDIT.md)도 이 경계를 지지한다.

### Web 실행 경로

| 단계 | 소스에서 확인한 사실 | 도입 판단 |
|---|---|---|
| 기록 생성 | [CuawrightWebAdapter](../../src/aiqa/adapters/cuawright_web.py#L106-L168)는 원본을 import하지 않고 trajectory의 코드와 요약을 분리한다. [입력 변환](../../src/aiqa/worker/web_jobs.py#L106-L129)은 hook/code가 없으면 제공된 기본 기록을 선택한다. | CUAWright 자체를 이미 운영 중인 자율 녹화기로 가정하면 비교 기준이 틀어진다. 원본 실행 가능성은 별도 검증한다. |
| 제어와 격리 | [기본 Web 분기](../../src/aiqa/worker/runtime.py#L856-L884)는 Android binding이 없고 모델 모드가 빈 값 또는 fixture일 때 선택된다. [조립 코드](../../src/aiqa/worker/web_jobs.py#L818-L880)가 fixture proof, 예제 HTML·trajectory·after를 사용한다. [로컬 guest](../../src/aiqa/worker/web_vm_transport.py#L513-L526)는 인증 후 IPC를 echo한다. | 게스트 응답 성공은 화면 변화의 증명이 아니다. 실제 VM·외부 대상 수용은 RX-22/24로 분리한다. |
| 승인 소스 | [컴파일러](../../src/aiqa/replay/compiler.py#L99-L145)는 상수 인자를 받는 `qa_runtime.click/fill/scroll/select`로 제한한다. [IPC](../../src/aiqa/replay/ipc.py#L10-L51)는 브라우저·CDP 핸들을 거부한다. | CUAWright Python, CLI가 출력한 JavaScript, 녹화 스크립트를 그대로 실행할 수 없다. 빠진 동작을 무시하고 일부만 승인해서도 안 된다. |
| 패키지 선택 | [재생 처리](../../src/aiqa/worker/web_jobs.py#L422-L435)는 `package_root`가 있을 때 저장본을 읽는다. 기본 [재생 컨텍스트](../../src/aiqa/worker/web_jobs.py#L897-L916)는 이 경로 없이 trajectory를 넘긴다. 해시만 있을 때 승인 객체에 그 값을 넣는 분기가 있다. | 해시 문자열 일치만으로 실행 본문이 증명되지는 않는다. 워커 재시작 후 서버 원본을 다시 가져와 본문·단계·버전 일치를 검증하는 시험이 필요하다. |
| 실제 입력 | [TrustedWebDriver](../../src/aiqa/replay/driver.py#L138-L195)가 origin·revision·digest·격리 증명·허용 동작을 확인하고 runner를 부른다. [기본 세션](../../src/aiqa/environments/web_browser.py#L475-L511)은 Fake CDP다. `open_chrome`이 실제 Chrome에서 지정 HTML을 구동할 수 있다. | CLI는 게스트 안의 한정된 runner 후보로만 비교한다. 기본 세션 결과와 실브라우저 결과를 섞지 않는다. |
| 단계별 보장 | [녹화](../../src/aiqa/worker/web_jobs.py#L230-L274)와 [재생](../../src/aiqa/worker/web_jobs.py#L500-L582)에서 한 action ID·저널 범위에 여러 요약이 들어갈 수 있다. [반복문](../../src/aiqa/adapters/cuawright_web.py#L238-L256)은 같은 before를 넘긴다. [원격 권한·단계 ACK 연결](../../src/aiqa/worker/android_jobs.py#L1071-L1098)은 Android 타입에 한정된다. | Web은 개별 실행 호출과 전체 시도의 증거 경계가 다르다. 두 번째 단계 전 단절 때 첫 단계를 다시 보내지 않는다는 입증이 선행돼야 한다. |

원본 CUAWright의 [Python 실행](https://github.com/microsoft/CUAWright/blob/35dbcf389ce2d9a77eb22f539c79a1274ea53559/src/cuawright/webwright/environments/local_browser.py#L422-L445), [세션 단계 실행](https://github.com/microsoft/CUAWright/blob/35dbcf389ce2d9a77eb22f539c79a1274ea53559/src/cuawright/webwright/tools/browser_session.py#L712-L734), [셸 실행](https://github.com/microsoft/CUAWright/blob/35dbcf389ce2d9a77eb22f539c79a1274ea53559/src/cuawright/webwright/environments/local_workspace.py#L218-L237)은 더 넓은 권한을 사용한다. [로컬 패치 기록](../../patches/cuawright/README.md)과 일치하게 관리 서버·일반 워커에서 이 경로를 활성화하지 않는다.

## 3. 후보별로 얻는 기능과 부담

### Callstack Agent Device

[공식 개요](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/README.md)와 [Node API](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/website/docs/docs/client-api.md)에서 CLI, MCP, 타입이 있는 Node 클라이언트를 제공한다. Python 워커의 첫 실험에는 **고정 바이너리의 단일 명령과 JSON**이 가장 작은 연결 단위다. Node 클라이언트로 장기 프로세스를 운영하는 대안은 반복 시작 비용이 실제 병목일 때 비교한다. MCP를 통해 모델에 실행 권한을 직접 주면 기존 호출 한도·저널과 분리되므로 제외한다.

- **관찰**　[Android 관찰 전용 모드](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/website/docs/docs/snapshots.md#L45-L58)인 `snapshot --platform android --serial <serial> --observe-only --json`은 기존 앱의 전경·세션 기준을 보존하고 뷰포트와 요소 경계를 제공한다. 동작용 참조와 세대 번호는 발급하지 않는다. 일반 snapshot과 달리 참조를 저장할 필요가 없다. Appium 대상과 diff 조합은 지원되지 않는다.
- **부작용 확인**　일반 Android snapshot은 [별도 helper APK](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/website/docs/docs/snapshots.md#L367-L376)에 의존한다. [소스](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/packages/platform-android/src/snapshot.ts#L397-L413)에서 helper 소유권과 일시적 읽기 여부에 따라 설치 정책이 다르다. [current-only 거절](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/packages/platform-android/src/snapshot-helper-install.ts#L218-L233)과 [테스트](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/packages/platform-android/src/__tests__/snapshot-transient-capture.test.ts#L198-L217)도 있다. 옵션 이름만 보고 설치·프로세스 변화가 없다고 단정하지 않는다. 별도 AVD에서 helper 없음·불일치·정상 상태를 검사한다.
- **탐색과 동작**　[selector](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/website/docs/docs/selectors.md)와 [참조 유효성 검사](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/packages/daemon/src/execution/interaction/internal/interaction-ref-policy.ts#L30-L66)는 후보 탐색에 유용하다. 현재 화면의 `@e12-s4` 같은 값은 저장 대상이 아니다. 일반 `find`는 클릭할 수 있다. `open`과 `close`에도 앱·에뮬레이터 생명주기 효과가 있다. 관찰 경로의 명령 허용 목록에서 모두 뺀다.
- **입력의 동일성**　[탭 구현](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/packages/platform-android/src/input-actions.ts#L41-L64)은 helper 또는 ADB 셸을 쓸 수 있다. [ADB 오류 분류](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/packages/platform-android/src/adb-failure.ts#L339-L351)는 일부 오류에 `no`와 `unknown`을 구분한다. [원격 재전송](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/packages/daemon-client/src/daemon-client-remote-resend.ts#L1-L35)은 실행되지 않았음을 확인한 일부 경로를 다룬다. 개별 경로의 신호를 전체 CLI의 단일 전송 보장으로 확대하지 않는다.
- **녹화와 재생**　[.ad 기록과 replay 플러그인](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/website/docs/docs/replay-e2e.md#L43-L86), [불일치 후보 순위](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/packages/replay-port/docs/replay-divergence.md), [수정 기록](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/packages/daemon/docs/replay-repair-transaction.md)을 제공한다. 이 버전의 [--update](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/website/docs/docs/replay-e2e.md#L453-L463)는 자동 재작성하지 않는다. `--from`·`--plan-digest` 재개나 전체 스크립트 재실행을 플랫폼 복구에 연결하지 않는다. 유용한 후보는 사람이 확인할 진단으로만 남긴다.
- **실무 제약**　[명명한 세션](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/website/docs/docs/sessions.md#L15-L39)은 작업 디렉터리를 넘어 공유될 수 있다. 데몬·기기 점유·helper와 워커 임대가 충돌하지 않도록 정리까지 자원 사용으로 계산한다. [도구의 민감 데이터 지침](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/website/docs/docs/security-trust.md#L63-L84)을 적용해 앱 로그, 네트워크 덤프, 외부 URL과 스크린샷 원본은 자동 전송하지 않는다.

### Microsoft Playwright CLI

[진입 스크립트](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/playwright-cli.js#L20-L64)는 파싱과 업데이트 확인 후 실제 동작을 `playwright-core`에 위임한다. [lock 파일](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/package-lock.json)과 공개 배포 메타데이터의 gitHead로 core까지 추적했다. CLI 버전 하나만 고정하면 브라우저와 동작 의미의 호환성을 충분히 설명할 수 없다.

- **관찰**　[snapshot --json](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/README.md#L510-L537)과 [공식 테스트](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/tests/mcp/cli-json.spec.ts#L154-L196)에서 접근성 트리, 역할·이름·자식·상태·참조를 확인했다. 파일을 지정하면 파일 참조가 반환된다. [대상 해석](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/backend/tab.ts#L656-L685)은 화면 참조 또는 selector를 받는다. 현재 `e12`는 수명이 짧다. 검토할 대상은 origin·프레임·고유성·검증할 속성과 함께 저장할 수 있는 안정된 식별자다.
- **실행**　[세션 클라이언트](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/cli-client/session.ts#L42-L53)가 소켓으로 명령을 넘기고 [데몬](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/cli-daemon/daemon.ts#L111-L129)이 도구를 호출한다. [클릭](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/backend/snapshot.ts#L73-L99)은 locator를 사용한다. [하위 재시도와 준비 확인](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/server/dom.ts#L340-L409) 및 [입력 후 처리](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/server/dom.ts#L494-L518)가 있어 CLI 한 번과 물리 이벤트 한 번의 등가는 별도로 측정해야 한다. 시간이 초과돼도 이미 클릭됐을 수 있다.
- **기록**　[recording-start/stop](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/backend/recorder.ts#L21-L64)은 브라우저에서 사용자가 한 행동을 코드로 내보낸다. 이 기능은 최초 자연어 판단을 담당하지 않는다. [일반 JSON 응답](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/backend/response.ts#L176-L205)은 선택한 필드만 남겨 [생성 코드 섹션](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/backend/response.ts#L287-L328)을 제외한다. `recording-stop`의 결과 텍스트 속 코드와도 구분해야 한다. 같은 클릭을 다른 출력 형식으로 재실행하지 않는다. 최초 허용한 타입·값과 실제 결과를 기록 원본으로 유지한다.
- **증거와 격리**　[trace·스크린샷](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/README.md#L319-L354)은 보조 진단이다. [출력 용량 정리](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/backend/response.ts#L245-L269)로 파일이 삭제될 수 있어 지정 디렉터리에서 즉시 정제·해시·수신 확인한다. [분리된 프로세스](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/cli-client/session.ts#L149-L161)가 남을 수 있다. CLI 프로세스 종료만으로 브라우저 정리를 판단하지 않는다. [run-code](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/backend/runCode.ts#L63-L94), eval, 임의 attach, 외부 프로필·쿠키·저장 상태·라우트 변경은 실험에서 거절한다.
- **언어 차이**　현재 허용된 `scroll`과 CLI의 `mousewheel`은 좌표·스크롤 컨테이너가 다를 수 있다. [명령 정의](https://github.com/microsoft/playwright/blob/d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0/packages/playwright-core/src/tools/cli-daemon/commands.ts#L229-L252)를 근거로 첫 동작 실험은 부작용을 셀 수 있는 합성 페이지의 단일 click부터 시작한다. `fill`·`select`는 포커스와 발생 이벤트의 일치가 입증된 뒤 추가한다.

### 유지·부분 도입·병행·대체 비교

| 선택 | Android | Web | 유지비와 결정 |
|---|---|---|---|
| 유지 | 정밀한 좌표·입력 재현과 기존 승인본 보호. 레이아웃 변화에 취약 | 허용 코드와 origin 검사를 재사용. 운영 VM·실제 녹화 연결은 남음 | 추가 배포 부담이 가장 낮다. 비교 기준으로 유지 |
| 부분 도입 | XML과 독립된 트리 정보로 누락·모호성 진단 | 접근성 트리로 locator 후보와 장애 근거 보강 | helper·브라우저·비식별화 비용이 추가된다. **우선 평가** |
| 병행 | 새 케이스에만 Agent Device 단일 동작 실행을 선택 | 별도 게스트에서 CLI가 소유한 브라우저로 실행 | 버전 조합·장애·취소·증거 시험이 늘어난다. **시도별 한 실행자** 조건으로 보류 |
| 실행부 대체 | 물리 좌표·문자·키·제스처와 ACK 의미가 같아야 한다 | DOM 이벤트와 실제 입력의 차이 및 패키지 호환이 해결돼야 한다 | 기존 승인본은 구 경로로 유지한다. 신규 버전에서만 동일 기준으로 재심사 |
| 녹화 판단까지 전면 대체 | 별도 화면 판단·행동 정책·모델 연동이 필요 | CLI만으로 자연어 최초 녹화가 완성되지 않는다 | 이미 있는 모델·승인·증거 체계와 중복이 크다. **현 단계 채택 근거 부족** |

## 4. 권장 하이브리드 구조

다음은 향후 설계안이다. 현재 코드에 새로운 서비스나 데이터 구조를 추가하지 않았다.

```text
관리 브라우저 → 관리 서버  ── 프로젝트·버전·승인·작업 큐·모델 권한·비용·증거 ACK
                   ↑  ↓  등록 워커가 시작하는 인증 HTTPS
               등록 워커  ── claim·물리 자원 임대·취소·전송 저널·정리
                   ├─ Android 한 시도
                   │   녹화  Mobile-Agent → 검증한 동작 → 기존 ADB
                   │   재생  승인된 native trace → 기존 ADB
                   │   관찰  기존 XML, 필요 시 Agent Device 결과를 별도 비교
                   └─ Web 한 시도
                       기록  허용한 trajectory → 제한된 단계로 컴파일
                       재생  승인된 단계 → 격리 증명 → 신뢰 실행 포트 1개
                       후보  별도 게스트의 Playwright CLI 전용 브라우저
                   ↓
               전후 PNG·정제 로그 → 기존 증거 저장 → 필수 검증 → 검토·승인
```

**두 가지 병행 방식을 구별한다.** 관찰 비교에서는 한 실행자만 화면을 바꾸고 두 관찰값을 같은 단계에 연결한다. Web에서 공유 가능한 안전한 읽기 경로가 없으면 동일한 초기 상태의 별도 페이지에서 비교한다. 실행 비교에서는 각각 초기화한 환경에 독립된 시도와 임대를 발급한다. 운영 대상에 동일한 주문·저장·입력을 두 번 보내지 않는다.

### 기존 기능을 그대로 쓸 부분

| 책임 | 재사용할 구현 | 후보가 받을 수 있는 권한 |
|---|---|---|
| 실행 자원 | [물리 키·동일 native ID 임대](../../src/aiqa/store/queue.py#L1016-L1045), [제어 확인](../../src/aiqa/domain/worker_checkpoints.py#L20-L69), [완료·정리 영수증](../../src/aiqa/worker/runtime.py#L358-L497) | 해당 시도·기기 또는 격리 브라우저에 한정한다. 데몬 세션은 임대를 대체할 수 없다. |
| 행동 이력 | [기존 저널](../../src/aiqa/worker/dispatch_journal.py#L34-L103)과 [서버 성공 거부 조건](../../src/aiqa/store/queue.py#L1865-L1892) | 전송 전 단일 동작만 받고 응답과 오류를 반환한다. 자체 단계 재개 권한은 없다. |
| 증거 | [단계별 커밋](../../src/aiqa/worker/step_evidence.py#L39-L116), [서버 저장](../../src/aiqa/store/evidence_io.py#L15-L109), [실패 증거](../../src/aiqa/worker/mobile_agent_recording.py#L208-L248) | 정제 대상만 시도별 임시 영역에 남긴다. 원본 trace·영상으로 필수 전후 PNG를 대체하지 않는다. |
| 검증 | [경계·대상·판정](../../src/aiqa/worker/bound_check_evaluation.py#L8-L101), [시각 검증 요청](../../src/aiqa/models/replay_verification.py#L222-L269), [서버 집계](../../src/aiqa/store/replay_check_results.py#L161-L216) | 검증 입력과 관찰 시각만 제공한다. `PASS`나 기대값을 후보가 결정하지 않는다. |
| 모델과 원가 | [요청 예약·재확인·정산](../../src/aiqa/models/recording_requests.py#L41-L165), [역할·통화별 집계](../../src/aiqa/domain/costs.py#L22-L54) | 기기·브라우저 도구에는 모델 키가 없다. 녹화, 검증, 치유 호출과 도구 실행을 구분한다. |
| 승인 | [원본·패키지·시범·검토·증거 보호](../../src/aiqa/domain/approvals.py#L290-L337), [치유 OFF 시범 확인](../../src/aiqa/domain/approvals.py#L643-L693) | 변경은 제안으로만 남긴다. 새 전체 녹화·시범·사람 승인 전에는 현재 승인 포인터를 바꾸지 않는다. |

### 추가가 필요한 최소 경계

1. **선택을 접수 시 고정한다.** 기존 claim과 패키지의 compiler·lock·hash를 활용한다. 관찰 전용 실험은 실행 본문을 변경하지 않고 도구 버전·설정·대상·관찰시각을 별도 진단에 둔다. 실행 의미가 달라지면 새 후보에 실행기·런타임·브라우저 또는 helper 버전·동작 변환 버전을 함께 고정한다. 기존 Mobile-Agent 식별자에 새 CLI를 끼워 넣지 않는다.
2. **상태를 바꾸는 명령은 한 번만 허가한다.** 전송 직전 현재 generation·취소·임대·허용 대상·시간을 확인한다. 저널을 영속화한 뒤에만 입력한다. 프로세스 종료, HTTP 200, CLI 종료 코드 0, 모델의 성공 선언은 각각 물리 실행·검증 성공을 보증하지 않는다.
3. **Web에 남은 연결 공백을 먼저 검증한다.** 기존 제한 컴파일러와 신뢰 드라이버를 재사용한다. 서버 패키지의 본문을 확인한 뒤 동작별로 현시점 proof·권한·별도 ID·새 before/after·저널과 서버 ACK를 연결한다. [현재 정규화된 결과 로더](../../src/aiqa/store/replay_check_results.py#L32-L46)는 native compiler에 한정된다. Web이 동일한 경계와 필수 검사 귀속을 증명하기 전에는 실험 결과로 승인하지 않는다.
4. **명시적 호환 실패로 종료한다.** 등록되지 않은 버전, 알 수 없는 명령, 이전 세션의 참조, 매핑 누락·중복, proof 만료는 입력 전 중단한다. 읽기 전용 후보가 고장 나면 그 관찰의 누락만 표시한다. 실행 경로 전환은 다음에 명시적으로 접수한 호환 버전에서만 한다.

### Assertion과 Self-healing의 경계

- **기본 재생**은 actor 0회다. 결정적 검증과 치유 OFF를 조합한 경우 전체 모델 호출도 0이어야 한다. 명시된 `ai_visual` 또는 허용된 `deterministic_then_ai_unknown`의 unknown 보완은 별도 검증 호출이다. 실제 text/state 위반은 보완하지 않는다.
- **판정**은 승인된 논리 단계와 실제 action ID, 검증 대상 및 ACK 증거를 기준으로 삼는다. 필수 위반은 FAIL, 판정 불가·필수 누락은 INCONCLUSIVE, 필수 검사 충족과 동작·증거 완결이 모두 확인될 때 PASS다. 앱 로딩 완료는 Assertion 충족과 별개다. [검증·준비 조건 설계](../../docs/history/2026-12-26/superpowers/specs/2026-11-19-assertion-readiness-design.md)와 [ITEM 결과 처리](../../src/aiqa/store/queue.py#L1703-L1719)를 함께 적용한다.
- **치유**는 [정책](../../src/aiqa/healing/policy.py#L24-L66)상 기본 및 trial OFF다. 허용한 회귀 실행에서도 ITEM당 1 episode, 모델 2회, 30초의 상한과 더 엄격한 승인·요청·전역·잔여 한도를 적용한다. [복구 판단](../../src/aiqa/healing/recovery.py#L8-L39)은 `target_not_found` 또는 `layout_shift`, 미전송, 동일 대상 입증과 유효한 예약을 요구한다. [Android](../../src/aiqa/worker/android_jobs.py#L1382-L1389) 및 [Web](../../src/aiqa/worker/web_jobs.py#L609-L644)은 이 판단을 통과한 뒤 원래 동작을 허용하는 형태다. 새 selector를 자동으로 승인하지 않는다.
- **실행 여부가 불명확할 때**는 후속 입력·다른 엔진 재시도·치유를 모두 중단한다. 물리 ACK 뒤 증거 ACK만 잃었다면 동일한 증거 요청만 재확인한다. 두 상황을 같은 재시도 규칙으로 처리하지 않는다. 기존 실패와 변경 제안을 분리하고, 사용한 치유는 통계에도 표시한다.

<a id="tests"></a>
## 5. 실제 근거와 이번 회귀 재검증

| 근거 | 직접 확인한 범위 | 해석 |
|---|---|---|
| [AI-LIVE-03](../../docs/history/2026-12-26/validation/tasks/AI-LIVE-03.md) · [녹화 JSON](../../docs/validation/evidence/AI-LIVE-03/recording-run/recording/report.json) · [재생 JSON](../../docs/validation/evidence/AI-LIVE-03/replay-run/replay/report.json) | 실제 Mobile-Agent main 1회, 성공 녹화 시 모델 5회·동작 4개, 별도 재생 모델 0회. 두 보고서의 source SHA-256과 4개 argv가 각각 일치했다. | 저장된 물리 동작 재현의 근거다. product_approval은 false다. 성공 시도 5회와 개발 과정 전체 유료 14회를 혼동하지 않는다. |
| [Android 데모 증거](../../docs/media/android-no-code-demo-evidence.json) · [설명](../../docs/media/README.md) | 녹화 모델 3회·탭 1회. trial 모델 0회·탭 1회. healing OFF, 승인 없음. 결과는 `INCONCLUSIVE`, 사유는 `deterministic_subject_missing`이다. | 대상 연결이 없는 자연어 기대는 트리를 바꿔도 자동 해결되지 않는다. 이 사례는 관찰 도구의 한계를 평가하는 대조군이다. |
| [RX-61](../../docs/history/2026-12-26/validation/tasks/RX-61.md) · [RX-76](../../docs/history/2026-12-26/validation/tasks/RX-76.md) · [RX-88](../../docs/history/2026-12-26/validation/tasks/RX-88.md) | 임시 DB, 로컬 guest, Web 패키지·허용 동작·정책 거절 검사. | 실제 외부 VM과 유료 모델을 사용한 전체 Web 녹화·승인의 근거로 쓰지 않는다. |
| [MA05B2 과거 인계](../../docs/history/2026-12-26/validation/tasks/AI-LIVE-04-MA05B2.md) | 당시 fixture에서 승인 후 5동작 AI 0회 재생 1건 통과. | 이번 동일 테스트는 승인에서 중단됐다. 아래에 시점 차이를 기록했다. |

### 이번 실행 결과

프로젝트 가상환경에서 기존 모의 테스트만 실행했다. 아래 세 묶음은 겹치지 않는다. 총 **308 통과, 1 실패, 실브라우저 1건 선택 제외**다. 실패 단독 재실행은 총계에 더하지 않았다. [이전 전체 회귀](../../docs/history/2026-12-26/validation/tasks/REGRESSION_BASELINE_2026-11-09.md)와 범위가 다르다.

| 묶음 | 검사 범위 | 결과 |
|---|---|---|
| A | 원본·엔진 고정, 계층·검증·대기, trace, 제어, 양쪽 치유, 증거, 모델 계측 | 221 통과 · 94.03초 |
| B | Web CDP 모의 세션, 동일 패키지 승인·재생, 결과 귀속·binding·claim | 56 통과, 1 실패, 1 선택 제외 · 62.12초 |
| C | Web 패키지, 워커 자원 임대, keepalive, 치유 예약, checkpoint | 31 통과 · 64.80초 |

**재현한 예외**　[테스트 데이터](../../tests/integration/test_ma05b2_same_package.py#L13-L25)는 증거를 `2026-11-19T00:00:00Z`에 저장한 것으로 만든다. [pin_approval](../../src/aiqa/store/artifacts.py#L164-L175)은 실제 현재 시각과 [30일 보관 기간](../../src/aiqa/store/retention.py#L12)을 사용한다. [expired_at](../../src/aiqa/store/artifacts.py#L404-L410)에 해당 값과 검토 시각을 넣으면 참, 저장 당시는 거짓이었다. 12월 19일 00시 UTC부터 만료 조건을 충족한다. 12월 21일 단독 재검사도 [승인 호출](../../tests/integration/test_ma05b2_same_package.py#L64)에서 `ApprovalRejected: artifact is not ready`로 실패했다. 이 실행에서 이후 재생은 검증되지 않았다. 승인 만료 검사를 유지하고, 후속 작업에서 유효한 시각의 정상 사례와 만료 경계 사례를 분리하는 것이 적절하다.

<details>
<summary>로컬 재현 명령 4개</summary>

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short tests/unit/test_mobile_agent_upstream.py tests/unit/test_mobile_agent_engine_pin.py tests/unit/test_android_hierarchy.py tests/unit/test_bound_check_evaluation.py tests/unit/test_replay_readiness.py tests/unit/test_healing_recovery.py tests/unit/test_model_measurements.py tests/integration/test_rx87_native_trace.py tests/integration/test_rx87_replay_control.py tests/integration/test_rx87_bound_check_evaluation.py tests/integration/test_rx87_healing_recovery.py tests/integration/test_rx88_web_policy.py tests/integration/test_rx87_evidence_io.py tests/integration/test_rx87_step_evidence_guards.py

.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_rx_76.py tests/integration/test_ma05b2_same_package.py tests/integration/test_replay_check_results.py tests/integration/test_rx87_check_binding_pin.py tests/integration/test_rx87_claim_reuse.py -k "not live_headless_browser"

.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_rx_61.py tests/integration/test_rx_62.py tests/integration/test_rx87_keepalive_runtime.py tests/integration/test_rx87_healing_episode.py tests/integration/test_rx87_worker_checkpoints.py

.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short tests/integration/test_ma05b2_same_package.py
```

</details>

<a id="sources"></a>
## 6. 버전·출처·조사 범위

최신은 **조회일의 GitHub 정식 릴리스 및 npm latest** 기준이다. 별도 릴리스가 없는 두 기존 엔진은 프로젝트가 선택한 소스와 조회한 기본 브랜치를 구분했다. 본문의 외부 파일 링크는 분석 SHA에 고정했다.

| 프로젝트 | 버전과 분석 기준 Commit SHA | 확인 사항 |
|---|---|---|
| [Callstack Agent Device v0.22.7](https://github.com/callstack/agent-device/releases/tag/v0.22.7) | `4c550c60ce7b0e85246c2bfa13a1cd566022ac19` · 2026-12-18 UTC | [npm 0.22.7](https://www.npmjs.com/package/agent-device/v/0.22.7) · MIT · Node ≥22.12. [태그 내 버전](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/package.json)은 `0.22.7-dev`다. [릴리스 처리](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/scripts/release-version.mjs)와 [배포 스크립트](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/scripts/release-publish.mjs)를 확인했다. npm gitHead는 비어 있어 태그의 SHA를 기준으로 했다. 조회 당시 main `47229b56a1f1746c5a3a29f462f2d549e6f81fa0`은 분석에서 제외했다. |
| [Microsoft Playwright CLI v0.1.27](https://github.com/microsoft/playwright-cli/releases/tag/v0.1.27) | `d699ce8a1bab86b75e25caf3c465b821b1ca24a1` · 2026-12-17 UTC | [npm @playwright/cli 0.1.27](https://www.npmjs.com/package/@playwright/cli/v/0.1.27) gitHead와 태그 일치. [Apache-2.0 · Node ≥20](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/package.json). |
| [Playwright core 배포 메타데이터](https://registry.npmjs.org/playwright-core/1.67.0-alpha-2026-12-17) | `1.67.0-alpha-2026-12-17` · `d4b2d94168e1ccf49a2e1105cef3f2fec7f342a0` | 위 CLI가 고정한 실제 의존 버전이다. npm integrity와 [lock](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/package-lock.json)이 일치한다. 별도 최신 stable로 대체해 해석하지 않았다. |
| [Alibaba Mobile-Agent](https://github.com/X-PLUG/MobileAgent) | v3.5 mobile_use · [로컬 고정](../../third_party/mobile_agent/manifest.json) `81fa28b564ef7a695521500bc15a0e1324b2b394` | GitHub Releases 없음. [기본 브랜치](https://github.com/X-PLUG/MobileAgent/blob/89f32f36745ec3cb2d5b9ad85d617060d4343c41/README.md) `89f32f36745ec3cb2d5b9ad85d617060d4343c41`. [새 출력 파싱 재요청](https://github.com/X-PLUG/MobileAgent/blob/89f32f36745ec3cb2d5b9ad85d617060d4343c41/Mobile-Agent-v3.5/mobile_use/run_gui_owl_1_5_for_mobile.py#L233-L251)이 있어 업데이트 시 호출 예산 재검토가 필요하다. [로컬 MIT·수정 내역](../../third_party/mobile_agent/README.md)을 따랐다. |
| [Microsoft CUAWright](https://github.com/microsoft/CUAWright) | [0.2.0](https://github.com/microsoft/CUAWright/blob/35dbcf389ce2d9a77eb22f539c79a1274ea53559/pyproject.toml) · `35dbcf389ce2d9a77eb22f539c79a1274ea53559` | GitHub Releases 없음. 기본 브랜치와 [프로젝트 고정 SHA](../../third_party/cuawright/SOURCE.json) 일치. 저장소에 수록한 범위의 표기는 MIT AND Apache-2.0이다. |

### SKILL.md와 관련 스크립트

| 자료 | 설계에 반영한 내용 |
|---|---|
| [agent-device](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/skills/agent-device/SKILL.md), [android-emulator](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/skills/android-emulator/SKILL.md), [ios-simulator](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/skills/ios-simulator/SKILL.md), [dogfood](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/skills/dogfood/SKILL.md) | 탐색·참조 갱신·증거 확보 절차를 확인했다. 일반 대화형 지침의 자동 시작·수정 재시도·종료를 관리 워커에 복사하지 않는다. iOS는 이번 검증 범위 밖이다. |
| [실행 진입점](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/bin/agent-device.mjs), [Android 벤치마크](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/scripts/bench-android-automation.mjs), [재생 호환성 검사](https://github.com/callstack/agent-device/blob/4c550c60ce7b0e85246c2bfa13a1cd566022ac19/scripts/check-replay-compat-provenance.ts) | 반복 측정과 버전 추적 방법을 참고한다. 상류 fixture 수치를 플랫폼 실측으로 사용하지 않는다. |
| [Playwright CLI](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/skills/playwright-cli/SKILL.md), [세션](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/skills/playwright-cli/references/session-management.md), [테스트 생성](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/skills/playwright-cli/references/test-generation.md), [코드 실행](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/skills/playwright-cli/references/running-code.md), [추적](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/skills/playwright-cli/references/tracing.md) | 탐색·코드 생성·수정은 외부 에이전트의 작업 절차다. 생성 코드는 검토 자료로 분리한다. |
| [개발 지침](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/.claude/skills/dev/SKILL.md), [스킬 갱신](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/scripts/update.js), [버전 검사](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/skillCheck.js), [통합 테스트](https://github.com/microsoft/playwright-cli/blob/d699ce8a1bab86b75e25caf3c465b821b1ca24a1/tests/integration.spec.ts) | 갱신 스크립트는 설치된 스킬 파일을 복사한다. 실행 PC의 갱신 절차로 사용하지 않는다. 출력을 파싱할 때 오류 JSON과 종료 상태를 함께 확인한다. |
| [CUAWright Web](https://github.com/microsoft/CUAWright/blob/35dbcf389ce2d9a77eb22f539c79a1274ea53559/skills/cuawright-web/SKILL.md), [run](https://github.com/microsoft/CUAWright/blob/35dbcf389ce2d9a77eb22f539c79a1274ea53559/skills/cuawright-web/commands/run.md), [craft](https://github.com/microsoft/CUAWright/blob/35dbcf389ce2d9a77eb22f539c79a1274ea53559/skills/cuawright-web/commands/craft.md), [CLI 모드](https://github.com/microsoft/CUAWright/blob/35dbcf389ce2d9a77eb22f539c79a1274ea53559/skills/cuawright-web/reference/cli_tool_mode.md), [Mobile-Agent 설명](https://github.com/X-PLUG/MobileAgent/blob/89f32f36745ec3cb2d5b9ad85d617060d4343c41/Mobile-Agent-v3.5/README.md) | CUAWright의 workspace·생성 스크립트 계약을 확인했다. MobileAgent의 조회 트리에서는 SKILL.md를 찾지 못해 원본 Python과 로컬 어댑터를 대조했다. |

**범위**　요청 마지막 문장이 ‘기존 서버 및’에서 끝나 관리 서버·등록 워커·접속 브라우저의 기존 책임을 유지한다고 가정했다. 이 문서는 코드 검토와 기존 테스트 재검증, 후속 실험 설계에 한정된다. 후보 설치·실행, 기기 조작, 유료 모델 요청, 서버 배포, 기존 코드·작업표·승인 데이터 변경은 하지 않았다.
