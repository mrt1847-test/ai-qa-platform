"""TC catalog scopes and read-only evidence drawers."""
import asyncio
import sqlite3
from uuid import uuid4

import httpx
from ux_support import session, ux_app
from aiqa.web.step_detail import describe_input
from aiqa.recording.action_evidence_display import ActionEvidenceDetail


def test_sections_compose_with_suite_and_preserve_metadata(ux_app):
    app, project, path = ux_app
    async def journey():
        api = f"/api/v1/projects/{project}"
        ui = f"/ui/projects/{project}/cases"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
            headers = await session(client, project)

            async def post(route, data, status=201):
                response = await client.post(api+route, json=data, headers={**headers, 'Idempotency-Key':str(uuid4())})
                assert response.status_code == status, response.text
                return response.json()

            parent = (await post("/folders", {"name":"구매"}))["folder_id"]
            child = (await post("/folders", {"name":"카트","parent_folder_id":parent}))["folder_id"]
            a = (await post("/cases", {"name":"Mouse","folder_id":child}))["case_id"]
            b = (await post("/cases", {"name":"Keyboard"}))["case_id"]
            await post("/cases", {"name":"Invalid","folder_id":str(uuid4())},404)
            response = await client.get(ui+'?section='+parent, headers=headers)
            assert response.status_code == 200
            assert 'data-branch="'+parent+'"' in response.text
            assert 'data-parents="'+parent+'"' in response.text
            assert 'data-name="Mouse"' in response.text and 'data-name="Keyboard"' not in response.text
            assert f'wizard?case={a}' in response.text and 'data-panel="steps"' in response.text
            assert 'id="project-search"' not in response.text
            assert 'id="selection-bar" hidden' in response.text
            assert f'popovertarget="actions-{a}"' in response.text
            assert f'/cases/{a}/review' not in response.text
            assert response.text.count('data-panel="steps"') == 2
            assert '<span>전체 TC</span><small>2</small>' in response.text
            assert '<span>구매</span><small>1</small>' in response.text
            assert '<span>미분류</span><small>1</small>' in response.text
            assert f'href="/ui/projects" aria-label="' in response.text
            assert 'value="recent" selected' in response.text
            first = await client.get(ui+'?limit=1',headers=headers)
            assert '<span>전체 TC</span><small>2</small>' in first.text
            assert first.text.count('data-name=') == 1
            second = await client.get(ui+'?limit=1&sort=recent&cursor='+min(a,b),headers=headers)
            assert f'name="selected" value="{max(a,b)}"' in second.text
            filtered = await client.get(ui+'?q=Key',headers=headers)
            assert '<span>구매</span><small>0</small>' in filtered.text
            assert '<span>미분류</span><small>1</small>' in filtered.text
            empty = await client.get(ui+f'/{a}/recordings?panel=steps',headers=headers)
            assert '아직 녹화한 기록이 없습니다' in empty.text and 'Mouse' in empty.text
            wrong = await client.get(ui+f'/{a}/recordings?panel=steps&recording={uuid4()}',headers=headers)
            assert wrong.status_code == 404
            with sqlite3.connect(path) as db:
                db.execute("UPDATE automation_cases SET priority='P1' WHERE case_id=?", (a,))
            items = [dict(case_id=a,expected_revision=0),dict(case_id=b,expected_revision=7)]
            await post('/case-sections/move',dict(folder_id=parent,items=items),409)
            with sqlite3.connect(path) as db:
                assert db.execute("SELECT folder_id,lock_version FROM automation_cases WHERE case_id=?", (a,)).fetchone()==(child,0)
            items[1]['expected_revision']=0
            await post('/case-sections/move',dict(folder_id=parent,items=items),200)
            suite, version = str(uuid4()), str(uuid4())
            with sqlite3.connect(path) as db:
                assert db.execute("SELECT folder_id,priority,lock_version FROM automation_cases WHERE case_id=?", (a,)).fetchone()==(parent,'P1',1)
                db.execute("""INSERT INTO suites(project_id,suite_id,name,description,target_kind,owner_name,classification,
                    head_version_id,created_at,updated_at) VALUES(?,?,'Shop','','web','','',?,'now','now')""",(project,suite,version))
                db.execute("INSERT INTO suite_versions(project_id,suite_id,suite_version_id,content_hash) VALUES(?,?,?,'hash')",(project,suite,version))
                for pos in (1,2):
                    db.execute("""INSERT INTO suite_entries(project_id,suite_version_id,entry_id,position,case_id,
                        case_version_id,approval_id,data_name,environment_revision_id,reset_policy,failure_policy,resource_id,target_kind)
                        VALUES(?,?,?,?,?,'version','approval','data','env','none','stop_on_non_pass','resource','web')""",
                        (project,version,str(uuid4()),pos,a))
            listing = await client.get(ui+f'?section={parent}&suite={suite}', headers=headers)
            assert listing.text.count('data-name="Mouse"')==1 and 'data-name="Keyboard"' not in listing.text
            assert f'value="{suite}" selected' in listing.text
            assert '<span>전체 TC</span><small>1</small>' in listing.text
            assert '<span>구매</span><small>1</small>' in listing.text
            assert '<span>미분류</span><small>0</small>' in listing.text
            assert f'name="section" value="{parent}"' in listing.text
            await post('/case-sections/move',dict(folder_id=None,items=[dict(case_id=a,expected_revision=1)]),200)
            unfiled = await client.get(ui+'?section=unfiled', headers=headers)
            assert 'data-name="Mouse"' in unfiled.text and 'data-name="Keyboard"' not in unfiled.text
    asyncio.run(journey())


def test_swipe_description_uses_real_direction():
    mark=dict(kind='swipe',size=[100,200],x=50,y=185,x2=54,y2=25,confirmed=True)
    text=describe_input(ActionEvidenceDetail('스와이프','기록',marker=mark))
    assert '하단' in text and '위 방향으로 스와이프' in text


def test_many_actions_keep_their_own_pre_input_images_in_order(ux_app):
    from aiqa.api.artifacts import _ActionView, _Shot
    from aiqa.web.routes import _jinja
    from aiqa.web.step_detail import step_detail

    _, project, path = ux_app
    actions = []
    for index in range(40):
        mark = dict(kind='swipe', size=[1080,2400], x=320, y=1800, x2=320, y2=600, confirmed=True)
        detail = ActionEvidenceDetail('스와이프', '관찰 기록', marker=mark, action_name='스와이프')
        actions.append(_ActionView(f'ma-{index}', 'same-step', _Shot('stored',f'frame-{index}','',''),
                                   _Shot('stored','unused-after','',''), 'private', '', '', detail))
    with sqlite3.connect(path) as db:
        rows = step_detail(db, project, uuid4(), None, actions)
    html = _jinja().get_template('components/step_detail.html').render(
        project_id=project, case_id='test', case_name='A < B', **rows)
    assert html.count('data-step-action=') == html.count('loading="lazy"') == 40
    assert html.count('marker-end=') == 40
    assert 'unused-after' not in html and 'private' not in html
    assert 'A &lt; B' in html
    positions = [html.index(f'data-artifact="frame-{i}"') for i in range(40)]
    assert positions == sorted(positions)


def test_shared_price_has_separate_labels_outside_ai_and_xml_boxes():
    from aiqa.api.artifacts import _Shot
    from aiqa.web.routes import _jinja

    template = _jinja().get_template('components/step_detail.html')
    shot = template.make_module(dict(project_id='p', case_id='c', steps=[])).shot
    marks = [
        dict(kind='box', size=[1000, 1000], bounds=[740, 340, 950, 370], index=1),
        dict(kind='box', size=[1080, 2400], bounds=[802, 813, 1027, 893], index=2),
    ]
    rendered = str(shot(_Shot('stored', 'price', '', ''), '판정 화면', marks))
    assert rendered.count('tc-proof-number left') == 2
    assert '--offset:0">1' in rendered and '--offset:1">2' in rendered
    assert rendered.count('<rect ') == 2 and '<text ' not in rendered
    assert rendered.count('<img ') == 1
