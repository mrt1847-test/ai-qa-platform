"""Evaluate source-owned checks at their explicit native boundary, never by ordinal guess."""
import hashlib
import json
import re
import time
from aiqa.contracts.checks import CheckResult
from aiqa.worker.replay_check_coverage import RequiredCheckCoverage,validate_observed_at


def scheduled_checks(pin,binding,native_source,*,action_index,total_actions):
    if type(action_index) is not int or not 1<=action_index<=total_actions<=50:
        raise ValueError('invalid check phase')
    boundaries=dict(binding.boundaries) if binding else {}
    current=native_source.steps[action_index-1].action_id if native_source else None
    final=action_index==total_actions
    rows=[]
    for step in pin.steps:
        boundary=boundaries.get(step.id)
        if boundary is not None and boundary==current:
            rows.extend((check,'step',step.id,'') for check in step.expected)
        elif boundary is None and final:
            rows.extend((check,'step',step.id,'logical_step_mapping_missing') for check in step.expected)
    if final:rows.extend((check,'final',None,'') for check in pin.final_expected)
    return tuple(rows)


def _compare(check,target):
    if target is None:return 'unknown','target_missing'
    if target.status!='available':return 'unknown','target_'+target.status
    if check.kind=='text':
        if target.text is None:return 'unknown','target_unavailable'
        return ('satisfied','exact_text_match') if target.text==check.expected else ('violated','text_mismatch')
    if check.kind=='state':
        match=re.fullmatch(r'(enabled|checked|selected|focused|visible)=(true|false)',check.expected)
        if not match:return 'unknown','unsupported_state_expression'
        actual=getattr(target,match[1],None)
        if actual is None:return 'unknown','state_field_unavailable'
        return ('satisfied','state_match') if actual==(match[2]=='true') else ('violated','state_mismatch')
    return 'unknown','unsupported_check_kind'


def prepare_bound_observation(pin,binding,native_source,*,action_index,total_actions,observed_at,
                              hierarchy_observer,checkpoint,timeout,clock=time.monotonic,pause=time.sleep):
    """Finish read-only polling before committing the exact after PNG for this step."""
    validate_observed_at(observed_at)
    scheduled=scheduled_checks(pin,binding,native_source,action_index=action_index,total_actions=total_actions)
    if not scheduled:return {},'',observed_at,None
    policies=pin.to_document()['verification']
    policy=policies[0] if len(policies)==1 else {}
    method=policy.get('method','deterministic')
    if method not in {'deterministic','ai_visual','deterministic_then_ai_unknown'}:method='deterministic'
    # A saved target is not permission to read. Only one approved deterministic policy may.
    approved=len(policies)==1 and method in {'deterministic','deterministic_then_ai_unknown'}
    targets=dict(binding.targets) if binding else {}
    resources=tuple(sorted({targets[c.id] for c,_,_,reason in scheduled
        if approved and not reason and c.id in targets}))
    scopes = tuple((key, scope) for key,scope in getattr(binding,'product_scopes',()) if key in resources)
    previous_absent = set()
    snapshot={};read_reason='';stamp=observed_at;frame=None
    def gate():
        if checkpoint() is False:raise RuntimeError('verification_cancelled')
        return True
    if resources and hierarchy_observer:
        deadline=clock()+min(30,max(.001,timeout))
        for _ in range(121):
            gate()
            remaining=deadline-clock()
            if remaining<=0:read_reason='loading_timeout';break
            try:
                result=hierarchy_observer(package=pin.target.android_package,resource_ids=resources,
                    checkpoint=gate,timeout=remaining, **({'product_scopes':scopes} if scopes else {}))
                gate()
                if clock()>=deadline:read_reason='loading_timeout';break
                validate_observed_at(result.captured_at);stamp=result.captured_at
                frame=getattr(result,'observation',None)
                targets_read = result.snapshot.targets
                snapshot = {t.resource_id: t for t in targets_read}
                if (getattr(result.snapshot, 'complete', True) is not True
                        or getattr(result.snapshot,'product_scopes',()) != scopes
                        or len(snapshot) != len(targets_read)):
                    snapshot = {}
                    read_reason = 'hierarchy_incomplete'
                    break
                absent = {r for r,_ in scopes if r in snapshot and snapshot[r].status == 'absent'}
                if (absent <= previous_absent and all(r in snapshot and snapshot[r].status not in
                        {'missing','loading'} for r in resources)):
                    break
                previous_absent = absent
            except (ValueError,OSError,TimeoutError) as exc:
                previous_absent = set()
                if clock()>=deadline:read_reason='loading_timeout';break
                if not getattr(exc, 'transient', False):read_reason='hierarchy_unavailable';break
            pause(min(.25,max(0,deadline-clock())))
        else:read_reason='loading_timeout'
    elif resources:read_reason='hierarchy_unavailable'
    return snapshot, read_reason, stamp, frame


def _xml_basis(target, frame):
    if frame is None or target is None or target.status != 'available' or not target.bounds:
        return ''
    x1,y1,x2,y2 = target.bounds
    width,height = frame.geometry.physical_width,frame.geometry.physical_height
    if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
        return ''
    return json.dumps({'source':'xml','bounds':[x1,y1,x2,y2],'size':[width,height],
        'image_hash':'sha256:'+hashlib.sha256(frame.png).hexdigest()},separators=(',',':'))


def evaluate_bound_checks(pin,binding,native_source,*,action_index,total_actions,observed_at,
                          hierarchy_observer=None,checkpoint,timeout=30,visual=None,
                          clock=time.monotonic,pause=time.sleep,prepared=None):
    validate_observed_at(observed_at)
    scheduled=scheduled_checks(pin,binding,native_source,action_index=action_index,total_actions=total_actions)
    if not scheduled:return ()
    policies=pin.to_document()['verification']
    policy=policies[0] if len(policies)==1 else {}
    method=policy.get('method','deterministic')
    if method not in {'deterministic','ai_visual','deterministic_then_ai_unknown'}:method='deterministic'
    targets=dict(binding.targets) if binding else {}
    if prepared is None:
        prepared=prepare_bound_observation(pin,binding,native_source,action_index=action_index,
            total_actions=total_actions,observed_at=observed_at,hierarchy_observer=hierarchy_observer,
            checkpoint=checkpoint,timeout=timeout,clock=clock,pause=pause)
    snapshot,read_reason,xml_stamp,frame=prepared
    def gate():
        if checkpoint() is False:raise RuntimeError('verification_cancelled')
    rows=[]
    for check,phase,step_id,unmapped in scheduled:
        gate();status='unknown';reason=unmapped;stamp=xml_stamp;basis=''
        resource = targets.get(check.id)
        scoped = resource in dict(getattr(binding, 'product_scopes', ()))
        if not reason:
            if len(policies)!=1:reason='verifier_policy_missing' if not policies else 'verifier_policy_ambiguous'
            elif scoped and method == 'ai_visual':
                reason = 'product_scope_requires_structure'
            elif method!='ai_visual':
                if check.kind=='visual':reason='visual_policy_missing'
                else:
                    if not resource:reason='deterministic_subject_missing'
                    elif read_reason:reason=read_reason
                    else:
                        target=snapshot.get(resource)
                        if scoped and target and target.status == 'absent':
                            status,reason = 'violated','required_product_field_absent'
                        else:
                            status,reason=_compare(check,target)
                        if status in {'satisfied','violated'}:basis=_xml_basis(target,frame)
            if not scoped and read_reason != 'loading_timeout' and (method=='ai_visual' or method=='deterministic_then_ai_unknown' and status=='unknown'
                and policy.get('allow_unknown_supplement') is True):
                if visual is None:reason='verifier_not_connected'
                else:
                    reply=visual(check,phase,step_id);gate()
                    if type(reply) is not dict or reply.get('status') not in {'satisfied','violated','unknown'}:
                        status,reason='unknown','verifier_response_invalid'
                    else:
                        status=reply['status'];reason=str(reply.get('reason') or 'verifier_response_invalid')[:256]
                        stamp=reply.get('observed_at',observed_at);validate_observed_at(stamp)
        result=CheckResult(check.id,status,method,check.expected,basis,reason,stamp,
            'FAIL' if status=='violated' else '')
        rows.append(RequiredCheckCoverage(result,phase,step_id,pin.context_hash,pin.case_version_id,pin.content_hash,check.kind))
    return tuple(rows)
