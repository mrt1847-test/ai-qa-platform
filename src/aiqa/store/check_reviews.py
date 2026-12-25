"""Read finalized ITEM evidence and append per-reviewer labels without changing results."""
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from uuid import uuid4

from aiqa.domain.hashing import canonical_hash
from aiqa.store.artifacts import expired_at

LABELS = ('PASS', 'FAIL', 'INCONCLUSIVE')
MACHINE = {'satisfied': 'PASS', 'violated': 'FAIL', 'unknown': 'INCONCLUSIVE', 'not_run': 'INCONCLUSIVE'}


class ReviewUnavailable(ValueError):
    pass


class ReviewConflict(ValueError):
    pass


# Only the last generation of a final job can supply the check and its frame.
_SOURCE = """
    FROM item_finalizations f
    JOIN case_runs i ON i.project_id=f.project_id AND i.case_run_id=f.case_run_id
    JOIN automation_cases c ON c.project_id=i.project_id AND c.case_id=i.case_id
    JOIN jobs j ON j.project_id=i.project_id AND j.case_run_id=i.case_run_id
    JOIN attempts t ON t.project_id=j.project_id AND t.job_id=j.job_id
    JOIN check_results k ON k.project_id=t.project_id AND k.attempt_id=t.attempt_id
    JOIN actions a ON a.project_id=t.project_id AND a.attempt_id=t.attempt_id
        AND a.action_id=k.action_id AND a.case_id=i.case_id AND a.case_version_id=i.case_version_id
    WHERE f.project_id=? AND j.status IN ('completed','error') AND j.purpose IN ('trial','regression')
      AND a.dispatch_state='observed' AND a.outcome_known=1
      AND NOT EXISTS (SELECT 1 FROM attempts newer WHERE newer.project_id=t.project_id
          AND newer.job_id=t.job_id AND newer.generation>t.generation)
"""


def comparison_reviews(connection, project, actor, baseline, candidate):
    """Summarize only this reviewer's opinions in the result-aware comparison UI."""
    from urllib.parse import urlencode
    query = """SELECT checks.case_run_id,checks.check_id,checks.status,v.label,v.origin FROM (
        SELECT i.case_run_id,k.check_id,k.status,t.attempt_id,a.action_seq """ + _SOURCE + """
        AND i.execution_id IN (?,?)) checks
        LEFT JOIN check_reviews v ON v.project_id=? AND v.attempt_id=checks.attempt_id
          AND v.check_id=checks.check_id AND v.actor_id=?
        ORDER BY checks.action_seq,checks.check_id"""
    groups = {}
    params = (str(project),str(baseline),str(candidate),str(project),str(actor.actor_id))
    for run, check, status, label, origin in connection.execute(query, params).fetchall():
        machine = MACHINE[status]
        if label is None:
            state = '검수 대기'
        elif 'INCONCLUSIVE' in (machine, label):
            state = '판단 보류'
        else:
            state = '판정 일치' if label == machine else '판정 불일치'
        qs = urlencode(dict(run_id=run, check_id=check, origin=origin or 'followup'))
        groups.setdefault(run, []).append(dict(check=check, state=state, submitted=bool(label),
            url=f'/ui/projects/{project}/check-reviews?{qs}'))
    return groups


def pending(connection, project, actor, offset):
    rows = connection.execute("""SELECT i.case_run_id,c.name,k.check_id,k.expected_snapshot,a.action_seq"""
        + _SOURCE + """
        AND NOT EXISTS (SELECT 1 FROM check_reviews v WHERE v.project_id=t.project_id
          AND v.actor_id=? AND v.attempt_id=t.attempt_id AND v.check_id=k.check_id)
        ORDER BY f.finalized_seq DESC,i.case_run_id,a.action_seq,k.check_id LIMIT 26 OFFSET ?""",
        (str(project), str(actor.actor_id), offset)).fetchall()
    return [dict(run_id=r[0], name=r[1], check_id=r[2], expected=r[3], step=r[4]) for r in rows[:25]], len(rows)>25


@dataclass(frozen=True)
class ReviewFrame:
    run_id: str
    name: str
    version: str
    attempt: str
    step: int
    check: tuple
    artifact: str
    object_key: str
    image_hash: str
    target: str
    expected_hash: str
    pin: str


def frame(connection, project, run, check_id, origin):
    rows = connection.execute("""SELECT c.name,i.case_version_id,t.attempt_id,a.action_seq,t.job_id,t.generation,
        k.action_id,k.status,k.reason,k.check_id,k.method,k.expected_snapshot,k.sanitized_observed,
        k.artifact_refs,k.observed_at""" + _SOURCE + " AND i.case_run_id=? AND k.check_id=? LIMIT 2",
        (str(project), run, check_id)).fetchall()
    if len(rows) != 1:
        raise LookupError
    name, version, attempt, step, job, generation, *check = rows[0]
    try:
        refs = json.loads(check[7])
        doc = json.loads(check[6]) if check[6] else {}
        if (type(refs) is not list or not all(type(r) is str for r in refs)
                or type(doc) is not dict or not check[5].strip()):
            raise ValueError
    except (ValueError, TypeError, RecursionError):
        raise ReviewUnavailable('검증 대상 또는 이미지 참조를 확인할 수 없습니다.') from None
    images = connection.execute("""SELECT o.artifact_id,o.object_key,o.content_hash,o.stored_at
        FROM artifact_objects o JOIN artifact_refs r ON r.project_id=o.project_id AND r.artifact_id=o.artifact_id
            AND r.attempt_id=o.attempt_id AND r.action_id=o.action_id
        WHERE o.project_id=? AND o.owner_kind='ITEM' AND o.owner_id=? AND o.attempt_id=?
            AND o.action_id=? AND o.job_id=? AND o.generation=? AND o.media_type='image/png'
            AND o.role='after' AND o.status='ready' AND o.custody='stored' AND o.acked=1""",
        (str(project), run, attempt, check[0], job, generation)).fetchall()
    images = [row for row in images if row[0] in refs]
    if len(images) != 1:
        raise ReviewUnavailable('검증에 사용한 저장 화면을 하나로 확인할 수 없습니다.')
    artifact, key, digest, stored = images[0]
    if not stored or expired_at(stored, datetime.now(timezone.utc)):
        raise ReviewUnavailable('화면의 보존 기간이 지났습니다.')
    if doc and (doc.get('image_hash') != digest or doc.get('action_id', check[0]) != check[0]
                or doc.get('check_id', check_id) != check_id):
        raise ReviewUnavailable('검증 근거와 화면이 일치하지 않습니다.')
    target = doc.get('resource_id', '') if doc.get('source') == 'xml' else ''
    expected_hash = canonical_hash({'expected':check[5]}, 'canon-json-v1')
    pin = canonical_hash([str(project),run,version,attempt,check[0],check_id,artifact,digest,
                          target,expected_hash,origin], 'canon-json-v1')
    return ReviewFrame(run,name,version,attempt,step,tuple(check),artifact,key,digest,target,expected_hash,pin)


def opinion(connection, project, actor, item):
    return connection.execute("""SELECT receipt_id,label,origin,pin,request_key FROM check_reviews
        WHERE project_id=? AND actor_id=? AND attempt_id=? AND check_id=?""",
        (str(project), str(actor.actor_id), item.attempt, item.check[3])).fetchone()


def submit(connection, project, actor, item, origin, label, request_key):
    existing = opinion(connection, project, actor, item)
    if existing:
        if tuple(existing[1:]) != (label, origin, item.pin, request_key):
            raise ReviewConflict
        return existing, True
    if connection.execute("""SELECT 1 FROM check_reviews WHERE project_id=? AND actor_id=? AND request_key=?""",
                          (str(project), str(actor.actor_id), request_key)).fetchone():
        raise ReviewConflict
    receipt = str(uuid4())
    connection.execute("""INSERT INTO check_reviews(project_id,receipt_id,actor_id,request_key,
        case_run_id,case_version_id,attempt_id,action_id,check_id,artifact_id,image_hash,expected_hash,
        pin,label,origin,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (str(project), receipt, str(actor.actor_id), request_key, item.run_id, item.version,
         item.attempt, item.check[0], item.check[3], item.artifact, item.image_hash,
         item.expected_hash, item.pin, label, origin, datetime.now(timezone.utc).isoformat()))
    return (receipt, label, origin, item.pin, request_key), False
