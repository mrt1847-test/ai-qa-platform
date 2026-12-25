"""Compute a read-only sample of explicitly selected jobs. No provider calls."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
import json
from math import ceil

from aiqa.contracts.benchmarks import LedgerRow, WorkloadFacts
from aiqa.domain.costs import summarize_workload_cost
from aiqa.store.usage import ledger_total_as_of


def _latency(start, end):
    if not start or not end:
        return None
    left, right = datetime.fromisoformat(start), datetime.fromisoformat(end)
    if left.tzinfo is None or right.tzinfo is None or right < left:
        return None
    return round((right-left).total_seconds()*1000)


def _times(values):
    times = sorted(x for x in values if x is not None)
    return dict(measured=len(times), missing=len(values)-len(times),
                mean_ms=round(sum(times)/len(times), 2) if times else None,
                p95_ms=times[ceil(.95*len(times))-1] if times else None)


def _price(rows, count, uncertain):
    priced = [r for r in rows if r.amount is not None and r.currency]
    incomplete = uncertain or (count > 0 and not priced) or any(
        r.measurement_status in ('unknown','unreported') for r in rows)
    amounts = {}
    if priced:
        seq = max(r.commit_seq for r in priced)
        summary = summarize_workload_cost(WorkloadFacts(seq, (), tuple(priced), (), 1))
        for currency, total in summary.currency_totals:
            items = tuple((r.commit_seq, r.amount) for r in priced if r.currency == currency)
            if ledger_total_as_of(items, seq) != total:
                raise ValueError('inconsistent cost totals')
            # Retain sub-cent precision for model charges.
            amounts[currency] = format(sum(Decimal(amount) for _,amount in items), 'f')
    return dict(calls=count, cost=None if incomplete else amounts, known_cost=amounts,
                estimated=any(r.measurement_status=='estimated' for r in rows), incomplete=incomplete)


def _group_roles(rows):
    totals = {}
    for role in rows[0]['roles']:
        metrics = [r['roles'][role] for r in rows]
        amounts = defaultdict(Decimal)
        for metric in metrics:
            for currency, value in metric['known_cost'].items():
                amounts[currency] += Decimal(value)
        known = {k:format(v,'f') for k,v in amounts.items()}
        missing = sum(r['incomplete'] for r in metrics)
        totals[role] = dict(calls=sum(m['calls'] for m in metrics), missing_prices=missing,
                            known_cost=known, cost=None if missing else known,
                            estimated=any(m['estimated'] for m in metrics))
    return totals


def quality_run_report(connection, project, job_ids):
    """Use one transaction, five bounded queries and a single job denominator."""
    ids = tuple(dict.fromkeys(str(j) for j in job_ids))
    if not 1 <= len(ids) <= 100:
        raise ValueError('select 1 to 100 jobs')
    params = (str(project), *ids)
    selected = 'j.project_id=? AND j.job_id IN (' + ','.join('?' for _ in ids) + ')'
    jobs = {}
    for job, purpose, status, run, outcome in connection.execute("""
        SELECT j.job_id,j.purpose,j.status,j.case_run_id,f.core_result FROM jobs j
        LEFT JOIN item_finalizations f ON f.project_id=j.project_id AND f.case_run_id=j.case_run_id
        WHERE j.purpose IN ('recording','trial','regression') AND """ + selected, params).fetchall():
        result = outcome or ('RECORDED' if purpose=='recording' and status=='completed' else status.upper())
        jobs[job] = dict(job_id=job, purpose=purpose, case_run_id=run, result=result,
                         attempts=[], calls={}, pending=0)
    base = ' FROM jobs j JOIN attempts a ON a.project_id=j.project_id AND a.job_id=j.job_id '
    for job, attempt, generation, start, end in connection.execute("""
        SELECT j.job_id,a.attempt_id,a.generation,MIN(c.created_at),MIN(f.created_at)""" + base + """
        LEFT JOIN claim_receipts c ON c.project_id=a.project_id AND c.attempt_id=a.attempt_id
        LEFT JOIN attempt_finish_requests f ON f.project_id=a.project_id AND f.attempt_id=a.attempt_id
            AND f.response_body IS NOT NULL
        WHERE """ + selected + """
        GROUP BY j.job_id,a.attempt_id,a.generation ORDER BY j.job_id,a.generation""",params).fetchall():
        if job in jobs:
            jobs[job]['attempts'].append(dict(attempt_id=attempt, generation=generation,
                                              duration_ms=_latency(start,end)))
    for job, call, role in connection.execute("""SELECT j.job_id,m.call_id,m.role""" + base + """
        JOIN model_call_facts m ON m.project_id=a.project_id AND m.attempt_id=a.attempt_id
        WHERE m.measurement_status<>'not_used' AND """ + selected, params).fetchall():
        if job in jobs:
            jobs[job]['calls'][call] = role
    for job, call, state, raw in connection.execute("""SELECT j.job_id,r.call_id,r.state,r.response_json""" + base + """
        JOIN model_request_receipts r ON r.project_id=a.project_id AND r.attempt_id=a.attempt_id
        WHERE r.charged=1 AND """ + selected, params).fetchall():
        if job not in jobs:
            continue
        item = jobs[job]
        if state != 'completed':
            item['pending'] += 1
            continue
        body = json.loads(raw)
        role = body.get('role') or ('authoring' if item['purpose']=='recording' else
                                    'verification' if 'result' in body else 'unknown')
        item['calls'].setdefault(call, role)

    ledger = defaultdict(list)
    for run, role, seq, status, amount, currency in connection.execute("""
        SELECT u.case_run_id,u.role,u.commit_seq,u.measurement_status,u.amount,u.currency
        FROM (SELECT project_id,case_run_id,role,commit_seq,measurement_status,amount,currency FROM item_usage_facts
              UNION ALL SELECT project_id,case_run_id,role,commit_seq,measurement_status,amount,currency FROM usage_adjustments) u
        WHERE EXISTS(SELECT 1 FROM jobs j WHERE u.project_id=j.project_id
          AND u.case_run_id=j.case_run_id AND """ + selected + ')',params).fetchall():
        ledger[run, role].append(LedgerRow(seq,role,status,amount,currency))

    groups = defaultdict(list)
    runs = set()
    for item in jobs.values():
        run = item['case_run_id']
        if run and run in runs:
            raise ValueError('duplicate case run')
        runs.add(run)
        times = [a['duration_ms'] for a in item['attempts']]
        item['duration_ms'] = sum(times) if times and None not in times else None
        item['retries'] = max(0,len(times)-1)
        counts = tuple(item.pop('calls').values())
        item['unknown_calls'] = counts.count('unknown')
        item['roles'] = {}
        for role in ('authoring','verification','healing','maintenance'):
            label = 'basic_action' if role=='authoring' and item['purpose']!='recording' else role
            item['roles'][label] = _price(ledger[run,role], counts.count(role),
                                           bool(item['pending'] or item['unknown_calls']))
        groups[item['purpose'],item['result']].append(item)
    return dict(requested=len(ids), missing=[key for key in ids if key not in jobs],
                items=[jobs[k] for k in ids if k in jobs],
                groups=[dict(purpose=key[0],result=key[1],jobs=len(rows),roles=_group_roles(rows),
                             retries=sum(r['retries'] for r in rows),
                             timing=_times([r['duration_ms'] for r in rows]))
                        for key,rows in sorted(groups.items())])
