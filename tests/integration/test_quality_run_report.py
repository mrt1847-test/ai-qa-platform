import asyncio
import sqlite3
from uuid import uuid4

from aiqa.domain.quality_run_report import quality_run_report
from test_check_reviews import review, visual_job, recorded, ux_app, client, session


def test_selected_jobs_keep_retries_missing_samples_and_partial_costs():
    db = sqlite3.connect(':memory:')
    db.executescript("""
        CREATE TABLE jobs(project_id,job_id,purpose,status,case_run_id);
        CREATE TABLE item_finalizations(project_id,case_run_id,core_result);
        CREATE TABLE attempts(project_id,job_id,attempt_id,generation);
        CREATE TABLE claim_receipts(project_id,attempt_id,created_at);
        CREATE TABLE attempt_finish_requests(project_id,attempt_id,created_at,response_body);
        CREATE TABLE model_request_receipts(project_id,attempt_id,call_id,charged,state,response_json);
        CREATE TABLE model_call_facts(project_id,attempt_id,call_id,role,measurement_status);
        CREATE TABLE item_usage_facts(project_id,case_run_id,role,commit_seq,measurement_status,amount,currency);
        CREATE TABLE usage_adjustments AS SELECT * FROM item_usage_facts;
        INSERT INTO jobs VALUES ('p','j','regression','completed','i'),('p','t','trial','cancelled','u'),
            ('p','r','recording','completed',NULL),('q','private','recording','completed',NULL);
        INSERT INTO item_finalizations VALUES ('p','i','FAIL');
        INSERT INTO attempts VALUES ('p','j','a',1),('p','j','b',2),('p','t','c',1),('p','r','d',1);
        INSERT INTO claim_receipts VALUES ('p','a','2026-01-01T00:00:00Z'),('p','a','2026-01-01T00:00:00Z'),
                                         ('p','b','2026-01-01T00:00:03Z');
        INSERT INTO attempt_finish_requests VALUES ('p','a','2026-01-01T00:00:02Z','{}'),
                                                   ('p','b','2026-01-01T00:00:04Z','{}');
        INSERT INTO model_request_receipts VALUES ('p','a','k',1,'completed','{"result":{}}'),
            ('p','d','l',1,'completed','{"role":"authoring"}'),('p','c','m',1,'pending',NULL);
        INSERT INTO model_call_facts VALUES ('p','a','k','verification','measured'),
                                          ('p','b','n','healing','unknown');
        INSERT INTO item_usage_facts VALUES ('p','i','verification',3,'estimated','0.003','USD');
        INSERT INTO usage_adjustments VALUES ('p','i','verification',4,'measured','0.001','USD');
    """)
    report = quality_run_report(db, 'p', ['r','j','j','t','unknown','private'])
    assert report['requested'] == 5 and report['missing'] == ['unknown','private']
    record, failed, cancelled = report['items']
    assert record['roles']['authoring']['calls'] == 1 and record['roles']['authoring']['cost'] is None
    assert failed['roles']['verification']['calls'] == 1
    assert failed['roles']['verification']['cost'] == {'USD':'0.004'}
    assert failed['roles']['healing']['cost'] is None and failed['roles']['basic_action']['calls'] == 0
    assert failed['retries'] == 1 and failed['duration_ms'] == 3000
    assert cancelled['pending'] == 1 and cancelled['duration_ms'] is None
    assert cancelled['roles']['verification']['cost'] is None
    assert len(report['groups']) == 3
    roles = next(g for g in report['groups'] if g['result']=='FAIL')['roles']
    assert roles['verification']['cost'] == {'USD':'0.004'} and roles['healing']['cost'] is None
    assert next(g for g in report['groups'] if g['result']=='FAIL')['timing']['p95_ms'] == 3000


def test_quality_report_reads_real_trial_once_without_provider_data(review):
    f = review
    async def run():
        async with client(f) as browser:
            url = f"/api/v1/projects/{f['project']}/quality-runs"
            headers = await session(browser,str(f['project']))
            missing = str(uuid4())
            r = await browser.get(url, headers=headers, params={'job_id':[f['job']['job_id'],missing]})
            assert r.status_code == 200, r.text[:100]
            item = r.json()['items'][0]
            assert r.json()['missing'] == [missing] and item['case_run_id'] == f['run']
            assert item['roles']['verification']['calls'] == 2
            assert item['roles']['basic_action']['calls'] == 0
            assert 'response_json' not in r.text and 'sanitized_observed' not in r.text
            assert (await browser.get(url, headers=headers)).status_code == 422
    asyncio.run(run())
