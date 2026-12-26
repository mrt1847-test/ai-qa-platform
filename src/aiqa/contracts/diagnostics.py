"""Allowlisted diagnostic codes only. They never authorize retry or alter QA."""
STOP_CODES = {
    'target_not_found', 'layout_shift', 'target_missing', 'target_ambiguous', 'target_changed',
    'target_unavailable', 'loading_timeout', 'after_loading_timeout', 'network_error',
    'build_unverified', 'build_mismatch',
    'device_error', 'hierarchy_unavailable', 'row_reset_failed', 'row_isolation_unavailable',
    'model_error', 'provider_response_invalid', 'verifier_not_connected', 'case_context_invalid',
    'dataset_input_mismatch', 'precondition_failed', 'check_failed', 'ambiguous_dispatch',
    'after_evidence_missing', 'cancelled', 'time_budget', 'remote_checkpoint_blocked',
    'replay_rejected', 'target_mismatch', 'viewport_mismatch', 'target_not_ready'
}
HEAL_CODES = {'same_target','not_a_locator_failure','already_sent','episode_exhausted',
              'control_blocked','proposal_missing','target_not_proven','recovery_unavailable'}


def validate_diagnostics(value):
    if type(value) is not dict or set(value) - {'stop', 'locator', 'recovery'}:
        raise ValueError('invalid attempt diagnostics')
    for key, allowed in [('stop', STOP_CODES), ('locator', {'target_not_found','layout_shift'}),
                         ('recovery', HEAL_CODES)]:
        if key in value and (type(value[key]) is not str or value[key] not in allowed):
            raise ValueError('invalid attempt diagnostic code')
    return value


def diagnostics(handler):
    output = {}
    stop = handler.stopped_reason
    if stop in {'', 'replay_rejected'} and handler.original_failure in STOP_CODES:
        stop = handler.original_failure
    if stop in STOP_CODES:
        output['stop'] = stop
    if handler.recovery_reason in HEAL_CODES:
        output['recovery'] = handler.recovery_reason
        if handler.original_failure in {'target_not_found', 'layout_shift'}:
            output['locator'] = handler.original_failure
    return output


def read_diagnostics(raw):
    import json
    try:
        doc = json.loads(raw or '{}')
        return validate_diagnostics(doc.get('diagnostics', {})) if type(doc) is dict else {}
    except (ValueError, RecursionError, TypeError):
        return {}
