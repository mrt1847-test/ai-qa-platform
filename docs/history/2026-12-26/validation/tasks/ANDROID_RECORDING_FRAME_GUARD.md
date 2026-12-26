# Android 녹화에서 탭 대상이 유지되는지 확인

2026-12-21 · 변경 전 기준 `3525226c859f5a23d724ea97e75186f9ae92acaf`

## 달라진 동작

검증 스크립트와 플랫폼은 이미 같은 `require_guarded_frame` 함수를 불렀다. 플랫폼은 PNG만 전달해서 리소스 ID 비교에 진입할 수 없었다. 이제 앱 준비가 끝나면 `OriginalAndroidRecordingHandler`가 해당 케이스의 Android 패키지에 녹화용 캡처를 연결한다. 두 경로 모두 `AndroidHierarchyReader.capture_once`로 UI 트리와 화면을 읽는다.

| 모델이 본 좌표와 탭 직전의 상태 | 결과 |
|---|---|
| 처음에 고유한 ID가 있는 클릭 가능한 활성 요소를 찾았고 패키지, ID, 클래스, 영역, 텍스트, 접근성 설명이 유지됨 | 화면 색상이 변해도 원래 좌표로 탭한다. |
| 처음에 찾은 요소가 바뀌거나 사라짐 | 이미지가 같아도 탭하지 않는다. 워커는 `screen_drift`, 서버 증적은 `not_sent`와 전송 0회를 기록한다. |
| 처음부터 유효한 트리에서 대상을 특정할 수 없음 | 기존 좌표 주변의 픽셀 비교를 적용한다. |
| 일시적인 UI 전환 | 취소 여부와 남은 시간을 확인하며 읽기만 최대 10회 시도한다. 모델 호출과 탭은 반복하지 않는다. |
| 대상 앱 이탈, 잘못된 XML, 읽기 한도 소진 | 입력을 중단한다. |

화면과 트리는 순차 수집하므로 두 시점 사이의 모든 변화를 감지할 수는 없다. 처음 고른 버튼이 사용자 지시와 일치하는지 판단하거나 다른 위치로 탭을 옮기지는 않는다. UI 트리 수집에 드는 기기 대기 시간은 측정하지 않았다.

플랫폼은 원본 XML을 기기 드라이버의 파일 로그, 모델 요청, 서버 증적에 추가하지 않는다. 검증 스크립트에는 G마켓 전용 입력 제한, 권한 창에서 뒤로 가기만 허용하는 규칙, 진단용 로컬 XML 저장이 남아 있다. 플랫폼은 지정 앱을 벗어나면 중단한다. 앱 실행 준비, 승인본, 재생, 기대값 검사에는 변경이 없다.

## 검증 방법

- 새 통합 테스트 [test_mobile_recording_hierarchy.py](../../../../../tests/integration/test_mobile_recording_hierarchy.py)는 플랫폼의 녹화 요청부터 워커, Mobile-Agent 원본 프로세스, 서버 증적까지 실행한다. 모델 응답, 앱 시작과 ADB는 모의 처리했다. 유료 API와 실제 기기는 사용하지 않았다.
- 수정 전에는 동일한 화면에서 검색 버튼의 ID를 구매 버튼으로 바꿔도 탭이 전송됐다. 같은 버튼의 색만 바꾸면 탭이 차단됐다. 다른 앱이 전면에 있거나 XML이 손상된 경우에도 탭이 전송됐다. 수정 후에는 네 경우 모두 의도한 대로 동작했다.
- [AI-LIVE-03 녹화 기록](../../../../validation/evidence/AI-LIVE-03/recording-run/recording/report.json)의 1, 2, 4단계 PNG와 XML을 워커의 모의 ADB에 두 번씩 제공했다. 원래 좌표에서 `clSearch`, `searchEditText`, `goSearchBtn`의 비교 결과가 각각 저장된 `frame_guard`와 일치했다. 같은 PNG에서 ID, 패키지, 클래스, 영역, 텍스트, 접근성 설명, 클릭 가능 여부, 활성 여부를 한 번에 하나씩 바꾼 24건은 모두 차단됐다. 고정된 입력의 판정 일치만 확인했다.

## 회귀 검사

Windows의 긴 임시 경로에서는 기존 테스트가 Mobile-Agent 프로세스를 만들 때 `WinError 267`로 실패했다. 일반 Windows 임시 경로에서 다음 묶음을 실행해 **236개 모두 통과**했다. 새 테스트 8개를 포함한다.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q -p no:cacheprovider --tb=short `
  tests/integration/test_mobile_recording_hierarchy.py tests/integration/test_android_hierarchy_reader.py `
  tests/unit/test_mobile_agent_session.py tests/integration/test_android_observation.py `
  tests/unit/test_android_hierarchy.py tests/integration/test_ma04_mobile_runtime_handler.py `
  tests/integration/test_ma04_mobile_recording_session.py tests/integration/test_ma05_failure_evidence.py `
  tests/integration/test_mobile_agent_process.py
```

별도 녹화 API·승인·화면 테스트 138개 중 136개가 통과했다. 아래 두 테스트가 실패했다.

- `test_unknown_native_log_disables_cached_action_without_a_second_send`에서 서버가 기존 테스트의 증적 요청을 HTTP 422로 거절했다.
- `test_saved_source_is_approved_then_the_same_package_replays_without_actor_ai`에서 2026-11-19로 고정된 증적이 검증일 기준 보존 기간을 넘어 승인 단계에서 거절됐다.

## 전체 실행과 변경 전 비교

2026-12-21 Windows에서 `pytest -q -p no:cacheprovider --tb=short --disable-warnings --durations=10`을 실행했다. 임시 DB는 OneDrive 밖에 두었다. 처음에 저장소 아래에 임시 DB를 둔 시도는 저장소 경로 제한에 걸려 집계에서 제외했다.

전체 실행은 **1,692개 통과, 138개 실패, 1개 건너뜀**이었다. 실행을 시작한 뒤 추가한 테스트 3개는 위의 236개 묶음에만 포함했다. 전체 결과와 별도 실행의 수를 합산하지 않았다.

수정 전 커밋을 `git archive`로 별도 디렉터리에 풀고 전체 실행에서 실패한 138개를 6개 묶음으로 다시 실행했다. 테스트 이름과 매개변수까지 대조해 138개 모두 수정 전에도 실패함을 확인했다. 수정 전의 전체 테스트를 전부 실행한 것은 아니다.

| 전체 실행에서 실패한 항목 | 개수 | 후속 확인 |
|---|---:|---|
| 녹화 프로세스가 포함된 테스트 | 86 | 일반 Windows 임시 경로에서 통과 |
| 위에 명시한 증적 요청과 승인 테스트 | 2 | 일반 Windows 임시 경로에서도 실패 |
| 그 외 화면, 기존 통합 테스트 등 | 50 | 수정 전 실패 재현. 개별 원인은 조사 범위에서 제외 |

<details>
<summary>전체 실행에서 실패한 테스트 이름과 매개변수</summary>

일반 Windows 임시 경로에서 통과한 86건

```text
tests/integration/test_ma04_engine_authority.py::test_real_inventory_browser_start_and_runtime_claim_preserve_selected_pc
tests/integration/test_ma04_mobile_engine_admission.py::test_actual_worker_runtime_cycle_uses_original_main_and_stores_unapproved_version
tests/integration/test_ma04_mobile_runtime_handler.py::test_handler_to_normal_finish_saves_unapproved_source_with_all_evidence
tests/integration/test_ma04_mobile_runtime_handler.py::test_same_attempt_cannot_prepare_again_even_with_new_handler
tests/integration/test_ma04_mobile_runtime_handler.py::test_final_native_gate_denial_preserves_preparation_without_click
tests/integration/test_ma04_mobile_runtime_handler.py::test_failure_does_not_export_previous_preparation_owner_ids
tests/integration/test_ma04_mobile_runtime_handler.py::test_denied_model_boundary_retains_already_acked_before_artifact
tests/integration/test_ma04_mobile_runtime_handler.py::test_child_teardown_failure_keeps_prior_native_and_server_ack
tests/integration/test_ma04_mobile_runtime_handler.py::test_handler_second_model_uses_server_history_and_journal_ack
tests/integration/test_ma04_mobile_runtime_handler.py::test_finished_recording_stays_reviewable_after_the_worker_is_offline
tests/integration/test_ma04_mobile_runtime_handler.py::test_stored_package_replays_sealed_pixels_without_rewriting
tests/integration/test_ma05_action_detail.py::test_selected_original_action_explains_saved_command_and_coordinates [unknown, swipe, text, key]
tests/integration/test_ma05_action_detail.py::test_command_detail_requires_matching_saved_model_receipt [native_mismatch, receipt_missing, protocol_unavailable, protocol_import, invalid_plan, frame_missing, owner_item, roles_missing]
tests/integration/test_ma05_authoring_failure.py::test_pre_turn_authoring_failure_stores_bound_diagnostic_without_native [fence, provider, receipt, lost, truncated]
tests/integration/test_ma05_authoring_failure.py::test_diagnostic_consumes_cached_reply_without_reexecuting_action [lost, receipt, truncated]
tests/integration/test_ma05_authoring_failure.py::test_authoring_diagnostic_rejects_unbound_or_extra_facts [call, before_hash, count, native, stage, extra, duplicate, owner]
tests/integration/test_ma05_authoring_failure.py::test_before_model_failure_diagnostic_also_blocks_fresh_model_call
tests/integration/test_ma05_authoring_failure.py::test_authoring_diagnostic_lost_ack_reuses_frozen_packet
tests/integration/test_ma05_authoring_failure.py::test_authoring_diagnostic_is_readable_when_execution_pc_is_offline
tests/integration/test_ma05_failure_evidence.py::test_native_timeout_saves_unknown_log_without_retry_or_source
tests/integration/test_ma05_failure_evidence.py::test_native_ack_then_after_capture_failure_saves_known_fact_with_no_after
tests/integration/test_ma05_failure_evidence.py::test_frame_drift_is_known_not_sent_and_never_unknown
tests/integration/test_ma05_failure_evidence.py::test_model_before_is_only_planned_until_verified_turn_evidence
tests/integration/test_ma05_failure_evidence.py::test_server_rejects_unbound_or_malformed_failure_fact [reason_type, native_number_type, call, before_hash, native, count, extra, duplicate, events, owner]
tests/integration/test_ma05_failure_evidence.py::test_failure_log_lost_ack_recovers_only_same_packet_after_finish
tests/integration/test_ma05_failure_evidence.py::test_unknown_timeline_and_sanitized_log_readable_without_execution_pc
tests/integration/test_ma05_failure_evidence.py::test_observed_packet_requires_exact_pair_and_same_geometry [duplicate_events, wrong_action, wrong_image, wrong_phase, event_hash, after_geometry]
tests/integration/test_ma05_failure_evidence.py::test_same_call_role_cannot_change_under_new_key [before, log]
tests/integration/test_ma05_failure_evidence.py::test_unconfirmed_observed_packet_defers_finish_and_recovers_without_execution [manual, loop, external_receipt]
tests/integration/test_ma05_failure_evidence.py::test_repeated_ack_journal_failure_cannot_erase_pending_cursor_recovery
tests/integration/test_ma05_failure_evidence.py::test_visible_ack_after_uncertain_journal_rename_uses_saved_cursor
tests/integration/test_ma05_failure_state.py::test_failed_worker_finish_stops_and_saves_only_incomplete_recording [error-error, crash-error, lost-interrupted, interrupted-interrupted, cancelled-interrupted]
tests/integration/test_ma05_failure_state.py::test_failed_recording_and_acked_screenshot_remain_readable_pc_offline
tests/integration/test_ma05_failure_state.py::test_failure_finish_receipt_replay_is_immutable_and_new_key_cannot_promote
tests/integration/test_ma05_recording_review_ui.py::test_failed_recording_never_opens_another_candidate_and_rerecord_pins_own_input
tests/integration/test_ma05_recording_review_ui.py::test_missing_or_corrupt_source_file_blocks_received_summary [missing, corrupt]
tests/integration/test_ma05_timeline_display.py::test_original_timeline_uses_saved_action_and_delivery_labels [unknown-탭 요청-전달 결과 확인 불가, known-탭 전달-기기 전달 확인, not_sent-탭 준비-전달 전 중단, model-AI 동작 준비-동작 생성 중단, normal-탭 기록-화면\xb7로그 수신]
```

일반 Windows 임시 경로에서도 실패한 2건

```text
tests/integration/test_ma03b_recording_endpoint.py::test_unknown_native_log_disables_cached_action_without_a_second_send
tests/integration/test_ma05b2_same_package.py::test_saved_source_is_approved_then_the_same_package_replays_without_actor_ai
```

그 외 수정 전 커밋에서도 실패한 50건

```text
tests/acceptance/test_bootstrap_page.py::test_w00_03
tests/acceptance/test_bootstrap_startup.py::test_w00_04
tests/acceptance/test_managed_pc_availability_ui.py::test_resource_response_and_environment_show_server_connection_state
tests/acceptance/test_managed_pc_review.py::test_review_and_approval_without_execution_pc [True]
tests/acceptance/test_rx_49.py::test_rx_49_timeline_order_selection_offline_and_cross_project
tests/acceptance/test_rx_52.py::test_rx_52_trial_review_approve_offline_and_rejects
tests/acceptance/test_rx_53.py::test_rx_53_suite_regression_pins_and_schedule
tests/acceptance/test_rx_55.py::test_rx_55_structure_propose_compare_accept
tests/acceptance/test_rx_56.py::test_rx_56_installed_apps_probe_and_wizard
tests/acceptance/test_rx_57.py::test_rx_57_app_install_api_and_ui
tests/acceptance/test_rx_58.py::test_rx_58_model_check_modes_and_settings
tests/acceptance/test_rx_59.py::test_rx_59_browser_oidc_roundtrip_and_rejects
tests/acceptance/test_rx_67.py::test_rx_67_step_ack_timeline_retransmit_and_prefix
tests/acceptance/test_rx_71.py::test_rx_71_browser_recording_trial_approve_suite_regression
tests/acceptance/test_rx_77.py::test_rx_77_browser_contract_journey_results_and_resource_reuse
tests/acceptance/test_rx_78.py::test_rx_78_launcher_worker_connects_with_enrolled_token
tests/acceptance/test_rx_78.py::test_rx_78_launcher_without_enrollment_reports_unregistered
tests/acceptance/test_w10.py::test_w10_09
tests/acceptance/test_w11.py::test_w11_03
tests/acceptance/test_w11.py::test_w11_01
tests/acceptance/test_w12.py::test_w12_01
tests/acceptance/test_w18.py::test_w18_02
tests/acceptance/test_w20.py::test_w20_01
tests/acceptance/test_w20.py::test_w20_03
tests/acceptance/test_w31.py::test_w31_06
tests/integration/test_managed_pc_admission.py::test_completed_rerun_receipt_is_readable_after_resource_goes_offline
tests/integration/test_rx94_healing_claim.py::test_same_configuration_rerun_keeps_on_pins_and_stored_receipt
tests/integration/test_rx_18.py::test_download_requires_project_capability_without_worker
tests/integration/test_rx_19.py::test_windows_credential_backend_roundtrip
tests/integration/test_rx_45.py::test_rx_45_wrong_address_and_wrong_ca
tests/integration/test_rx_46.py::test_rx_46_operational_mock_https_authoring_and_approved_replay
tests/integration/test_rx_54.py::test_rx_54_android_handler_off_and_actor_zero
tests/integration/test_rx_54.py::test_rx_54_web_handler_off_budget_on_timeout
tests/integration/test_rx_72.py::test_rx_72_finish_writes_item_results_and_advances
tests/integration/test_w01.py::test_w01_02
tests/integration/test_w04.py::test_w04_04
tests/integration/test_w05.py::test_w05_05
tests/integration/test_w07.py::test_w07_01
tests/integration/test_w08.py::test_w08_03
tests/integration/test_w09.py::test_w09_03
tests/integration/test_w14.py::test_w14_03
tests/integration/test_w14.py::test_w14_04
tests/integration/test_w16.py::test_w16_08
tests/integration/test_w16.py::test_w16_06
tests/integration/test_w16.py::test_w16_05
tests/integration/test_w16.py::test_w16_03
tests/integration/test_w16.py::test_w16_01
tests/integration/test_w19.py::test_w19_01
tests/integration/test_w25.py::test_w25_01
tests/integration/test_w30.py::test_w30_02
```

</details>
