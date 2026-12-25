import asyncio
from uuid import uuid4
from test_check_reviews import review, visual_job, recorded, ux_app, client, session
from aiqa.domain.analytics import summarize_quality


def test_quality_groups_and_model_attribution():
    rows = [('i1','c','v','regression','PASS','{}','a1',1,None,None),
            ('i1','c','v','regression','PASS','{}','a2',2,'override',None),
            ('i2','c','v','regression','FAIL','{}','a3',1,None,None),
            ('i3','c','v2','regression','PASS','{}','a4',1,None,None)]
    checks = [('a1','p','violated','text_mismatch'),('a2','p','satisfied','exact_text_match'),
              ('a3','p','violated','text_mismatch'),('a4','p','satisfied','exact_text_match')]
    def call(run, attempt, model):
        return (run,attempt,'verification',200,'2026-01-01T00:00:00Z','2026-01-01T00:00:01Z',
                '{"actual_model":"'+model+'"}')
    calls = [call('i1','a1','m1'),call('i1','a2','m1'),call('i2','a3','m2'),call('i3','a4','m1')]
    costs = [('i1','verification','measured','0.011','USD'),('i3','verification','estimated','10','KRW')]
    result = summarize_quality(rows, checks, calls, costs)
    assert (result['initial'],result['retry'],result['unstable'], result['comparable']) == (3,1,1,1)
    assert result['models'][0]['known'] == {'USD':'0.011','KRW':'10'}
    assert result['models'][0]['ms'] == 1000
    assert result['models'][1]['missing']==1 and result['models'][1]['known']=={}
    assert result['groups'][0]['reason']=='ASSERTION_FAILED'
    calls.append(call('i1','a2','m2'))
    mixed = summarize_quality(rows, checks, calls, costs)
    assert mixed['models'][0]['known']=={'KRW':'10'} and mixed['models'][1]['known']=={}


def test_report_scopes_trial_and_model_without_credentials(review):
    async def run():
        async with client(review) as c:
            project=str(review['project'])
            await session(c,project)
            path=f'/ui/projects/{project}/reports'
            default=await c.get(path)
            trial=await c.get(path+'?include_trial=1')
            assert trial.status_code==200 and '첫 시도 1' in trial.text
            assert '첫 시도 0' in default.text and 'synthetic-verification-secret' not in trial.text
            assert (await c.get(f'/ui/projects/{uuid4()}/reports?include_trial=1')).status_code in (403,404)
    asyncio.run(run())


def test_recovered_item_needs_evidence_for_every_required_check():
    rows=[('r','c','v','regression','PASS','{}','a',1,'override',None)]
    defs={'v': {'final_expected':[{'id':'one'},{'id':'two'}]}}
    first=[('a','one','satisfied','exact_text_match')]
    assert summarize_quality(rows,first,[],[],defs)['verified']==0
    assert summarize_quality(rows,first+[('a','two','satisfied','exact_text_match')],[],[],defs)['verified']==1
