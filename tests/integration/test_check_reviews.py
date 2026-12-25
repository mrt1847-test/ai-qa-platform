"""Independent opinions on an existing, finalized frame. No worker needed after finish."""
import asyncio
from uuid import uuid4

import httpx
import pytest

from test_assertion_replay_journey import finish_replay, visual_job, recorded, ux_app
from ux_support import session


@pytest.fixture
def review(visual_job, tmp_path):
    finish_replay(visual_job, tmp_path)
    f = visual_job
    f['run'] = f['job']['snapshot']['case_context']['owner_id']
    f['url'] = f"/api/v1/projects/{f['project']}/check-reviews"
    f['query'] = {'run_id': f['run'], 'check_id': 'final'}
    return f


def client(f):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=f['app']), base_url='http://127.0.0.1')


def test_review_reads_only_the_selected_frame_then_records_one_opinion(review):
    f = review
    async def run():
        async with client(f) as browser:
            url, q = f['url'], f['query']
            assert (await browser.get(url, params=q)).status_code == 401
            headers = await session(browser, str(f['project']))
            assert (await browser.get(url.replace(str(f['project']), str(uuid4())), params=q)).status_code in {401, 404}
            assert (await browser.get(url, params={**q, 'run_id': str(uuid4())})).status_code == 404
            page = url.replace('/api/v1/', '/ui/')
            assert '독립 검수' in (await browser.get(page)).text
            first = await browser.get(url, params=q)
            assert first.status_code == 200, first.text
            assert 'no-store' in first.headers['cache-control']
            task = first.json()
            assert task['expected'] == 'visible' and task['check_id'] == 'final'
            for text in (first.text, (await browser.get(page, params=q)).text):
                for hidden in ['ai_visual_satisfied', 'satisfied', 'findings', 'markers', 'matches', 'sanitized_observed']:
                    assert hidden not in text
            image = await browser.get(task['image_url'])
            assert image.content.startswith(b'\x89PNG') and image.headers['content-type'] == 'image/png'
            assert (await browser.get(task['image_url'].replace(task['pin'], 'other'))).status_code == 409
            payload = {**q, 'pin': task['pin'], 'label': 'FAIL'}
            assert (await browser.post(url, json=payload)).status_code == 403
            async def send(**changes):
                return await browser.post(url, headers=headers, json={**payload, **changes})
            assert (await send(pin='stale')).status_code == 409
            assert (await send(label='')).status_code == 422
            assert (await send(actor_id=str(uuid4()))).status_code == 422
            saved = await send()
            assert saved.status_code == 201, saved.text
            assert saved.json()['comparison']['agreement'] == 'different'
            assert saved.json()['comparison']['machine'] == 'PASS'
            assert saved.json()['comparison']['human'] == 'FAIL'
            assert saved.json()['comparison']['markers']
            assert (await send()).json()['receipt_id'] == saved.json()['receipt_id']
            assert (await send(label='PASS')).status_code == 409
            headers['Idempotency-Key'] = 'other'
            assert (await send()).status_code == 409
            assert '판정 불일치' in (await browser.get(page, params=q)).text
    asyncio.run(run())
    with f['store'].transaction() as c:
        assert c.execute('SELECT COUNT(*) FROM check_reviews').fetchone()[0] == 1
        assert c.execute('SELECT core_result FROM item_finalizations WHERE case_run_id=?',(f['run'],)).fetchone()[0]=='PASS'
        assert c.execute("SELECT status FROM check_results WHERE check_id='final'").fetchone()[0]=='satisfied'
    assert f['provider'].call_count == 2


def test_changed_bytes_prevent_read_and_submission(review):
    f = review
    async def run():
        async with client(f) as browser:
            headers = await session(browser, str(f['project']))
            task = (await browser.get(f['url'], params=f['query'])).json()
            with f['store'].transaction() as c:
                key = c.execute('SELECT object_key FROM artifact_objects WHERE artifact_id=?',
                                (task['artifact_id'],)).fetchone()[0]
            (f['store'].config.artifacts_dir / key).write_bytes(b'damaged fixture')
            assert (await browser.get(task['image_url'])).status_code == 409
            response = await browser.post(f['url'], headers=headers, json={
                **f['query'], 'pin':task['pin'], 'label':'PASS'})
            assert response.status_code == 409
            with f['store'].transaction() as c:
                assert not c.execute('SELECT 1 FROM check_reviews').fetchone()
    asyncio.run(run())


def test_review_permissions_and_comparison_are_per_reviewer(review, monkeypatch):
    from aiqa.api import check_reviews
    from aiqa.store.check_reviews import comparison_reviews
    from aiqa.store.models import Actor

    f = review
    project = f['project']
    first, second = (Actor(uuid4(), project, False) for _ in range(2))
    with f['store'].transaction() as c:
        execution = c.execute("SELECT execution_id FROM case_runs WHERE case_run_id=?",
                              (f['run'],)).fetchone()[0]
        for actor, role in [(first, 'operator'), (second, 'admin')]:
            c.execute("""INSERT INTO project_memberships(project_id,actor_id,role,created_at)
                         VALUES(?,?,?,CURRENT_TIMESTAMP)""", (str(project), str(actor.actor_id), role))

    def summary(actor):
        with f['store'].read_transaction() as c:
            groups = comparison_reviews(c, project, actor, execution, execution)
        return next(row for row in groups[f['run']] if row['check'] == 'final')

    async def run():
        async with client(f) as browser:
            headers = await session(browser, str(project))
            monkeypatch.setattr(check_reviews, 'authorize_page', lambda *_: current)
            monkeypatch.setattr(check_reviews, 'authorize_browser', lambda *_: current)
            for current, origin, label in [(first, 'blind', 'FAIL'), (second, 'followup', 'PASS')]:
                assert summary(current)['state'] == '검수 대기'
                q = {**f['query'], 'origin': origin}
                task = (await browser.get(f['url'], params=q)).json()
                assert 'comparison' not in task
                payload = {**q, 'pin': task['pin'], 'label': label}
                assert (await browser.post(f['url'], headers=headers, json=payload)).status_code == 201
            assert summary(first)['state'] == '판정 불일치'
            assert summary(second)['state'] == '판정 일치'
            assert 'origin=followup' in summary(second)['url']
            with f['store'].transaction() as c:
                c.execute("UPDATE project_memberships SET revoked_at=CURRENT_TIMESTAMP WHERE actor_id=?",
                          (str(second.actor_id),))
            assert (await browser.get(task['image_url'])).status_code == 404
            assert (await browser.post(f['url'], headers=headers, json=payload)).status_code == 404
    asyncio.run(run())
