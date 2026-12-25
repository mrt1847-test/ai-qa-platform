import asyncio
from uuid import uuid4

import pytest
from test_check_reviews import review, visual_job, recorded, ux_app, client, session
from aiqa.domain.analysis import classify_failure


@pytest.mark.parametrize('reason,code', [
    ('required_product_field_absent','PRODUCT_BUG'), ('text_mismatch','ASSERTION_FAILED'),
    ('target_missing','ELEMENT_NOT_FOUND'), ('layout_shift','UI_CHANGED'),
    ('network_error','NETWORK_ERROR'), ('row_reset_failed','DEVICE_ERROR'),
    ('verifier_not_connected','MODEL_ERROR'), ('dataset_input_mismatch','TEST_DATA_ERROR'),
    ('precondition_failed','PRECONDITION_FAILED'), ('private reason','INCONCLUSIVE')])
def test_classification_is_advisory(reason, code):
    record = classify_failure(reason)
    assert record['code'] == code and 'private reason' not in str(record)
    if code in ('ASSERTION_FAILED','PRODUCT_BUG'):
        assert not record['retry']


def test_correcting_failure_never_changes_original_result(review):
    f = review
    async def run():
        async with client(f) as browser:
            headers = await session(browser,str(f['project']))
            url = f"/api/v1/case-runs/{f['run']}/analysis-records?project_id={f['project']}"
            body = dict(status='in_progress',classification='automation',assignee='QA',
                        comment='Review',reason_code='UI_CHANGED', retry_policy='after_fix')
            response = await browser.post(url, json=body, headers={**headers,'Idempotency-Key':'analysis-1'})
            assert response.status_code==201, response.text
            r = (await browser.get(url, headers=headers)).json()['items'][0]
            assert r['reason_code']=='UI_CHANGED' and r['retry_policy']=='after_fix'
            correction = dict(body, record_kind='dissent',prior_record_id=r['record_id'],
                              reason_code='MODEL_ERROR',retry_policy='manual',classification='environment')
            again = await browser.post(url,json=correction,headers={**headers,'Idempotency-Key':'analysis-2'})
            assert again.status_code==201,again.text
            assert len((await browser.get(url, headers=headers)).json()['items'])==2
            page=await browser.get(f"/ui/projects/{f['project']}/case-runs/{f['run']}/analysis")
            assert page.status_code==200 and 'MODEL_ERROR' in page.text and 'PASS' in page.text
            correction['reason_code']='arbitrary'
            assert (await browser.post(url,json=correction,headers={**headers,'Idempotency-Key':'analysis-3'})).status_code==422
    asyncio.run(run())
