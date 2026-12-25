"""Blind review of a saved check. Never dispatch an action or contact a model."""
import json
from types import SimpleNamespace
from urllib.parse import urlencode
from uuid import UUID

from fastapi import Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from aiqa.api.auth import (AuthRequired, CsrfRejected, OriginRejected, ProjectHidden,
                           authorize_browser, authorize_page, bound_auth_store)
from aiqa.api.oidc_login import assert_route_capability
from aiqa.api.step_comparison import check_view
from aiqa.domain.projects import MembershipDenied
from aiqa.store import check_reviews as reviews
from aiqa.store.artifacts import ArtifactRejected, open_durable
from aiqa.store.database import migrate_store
from aiqa.web.routes import render_template

HEADERS = {'Cache-Control': 'private, no-store', 'X-Content-Type-Options':'nosniff'}
PATH = '/projects/{project_id}/check-reviews'


def _response(request, project, data, status=200):
    if request.url.path.startswith('/ui/'):
        page = render_template(request, 'check_reviews.html',
            {'project_id': str(project), 'shell': True, 'review':data, 'crumbs':[('독립 검수','')]})
        page.headers.update(HEADERS)
        page.status_code = status
        return page
    return JSONResponse(data, status_code=status, headers=HEADERS)


def _error(request, project, status, message):
    if status in (401,403,404):
        return JSONResponse({'error':{'message':message}}, status_code=status, headers=HEADERS)
    return _response(request, project, {'error':{'message':message}}, status)


def _display(item, project, origin, saved):
    params = dict(run_id=item.run_id, check_id=item.check[3], pin=item.pin, origin=origin)
    data = dict(**params, name=item.name, step=item.step, expected=item.check[5], target=item.target,
                artifact_id=item.artifact, image_hash=item.image_hash,
                image_url='/api/v1'+PATH.format(project_id=project)+'/frame?'+urlencode(params, safe=":"))
    if saved:
        if saved[3] != item.pin:
            raise reviews.ReviewConflict
        shot = SimpleNamespace(artifact_id=item.artifact, state='stored')
        detail = check_view(item.check, 1, item.target, shot, item.image_hash)
        machine = reviews.MACHINE[item.check[1]]
        agreement = ('uncertain' if 'INCONCLUSIVE' in (machine, saved[1])
                     else 'same' if machine == saved[1] else 'different')
        data['receipt_id'] = saved[0]
        data['comparison'] = dict(machine=machine, human=saved[1], agreement=agreement,
                                  reason=detail['reason'], method=detail['method'],
                                  findings=detail['findings'], markers=detail['markers'])
    return data


def _read(store, request, project, query, *, payload=None, image=False):
    actor = (authorize_browser(request, project, 'check_review') if payload is not None
             else authorize_page(request, project))
    with store.read_transaction() as c:
        assert_route_capability(c, actor, project, 'check_review')
        if not image and payload is None and not ('run_id' in query or 'check_id' in query):
            offset = int(query.get('offset','0'))
            if not 0 <= offset <= 1000000:
                raise ValueError
            entries, more = reviews.pending(c,project,actor,offset)
            for row in entries:
                row['url'] = '?' + urlencode({'run_id':row['run_id'], 'check_id':row['check_id']})
            return dict(entries=entries, offset=offset, more=more), 200
        origin = query.get('origin','blind')
        if origin not in ('blind','followup'):
            raise ValueError
        run, check = str(UUID(query.get('run_id',''))), query.get('check_id','')
        if not check:
            raise ValueError
        item = reviews.frame(c, project, run, check, origin)
        if (image or payload is not None) and query.get('pin') != item.pin:
            raise reviews.ReviewConflict
    # In particular, don't keep the project writer lock while reading Storage.
    body = open_durable(store.config.artifacts_dir, item.object_key, item.image_hash)
    if not body.startswith(b'\x89PNG\r\n\x1a\n'):
        raise reviews.ReviewUnavailable('저장 화면을 불러올 수 없습니다.')
    with (store.transaction() if payload is not None else store.read_transaction()) as c:
        assert_route_capability(c, actor, project, 'check_review')
        if reviews.frame(c, project, run, check, origin) != item:
            raise reviews.ReviewConflict
        if image:
            return body, 200
        if payload is None:
            saved = reviews.opinion(c, project, actor, item)
            if saved and saved[2] != origin:
                # Reload the original review type. Never reclassify a follow-up as blind.
                origin = saved[2]
                item = reviews.frame(c, project, run, check, origin)
            return _display(item, project, origin, saved), 200
        key = request.headers.get('idempotency-key','').strip()
        if (set(payload) - {'run_id','check_id','pin','label','origin'} or not key or len(key)>128
                or payload.get('label') not in reviews.LABELS):
            raise ValueError
        saved, replay = reviews.submit(c,project,actor,item,origin,payload['label'],key)
        return _display(item,project,origin,saved), 200 if replay else 201


def _serve(project_id, request, *, payload=None, image=False):
    try:
        project = UUID(project_id)
    except ValueError:
        return _error(request, None, 404, '검수 항목을 찾을 수 없습니다.')
    store = request.app.state.open_store()
    try:
        migrate_store(store)
        with bound_auth_store(store):
            data, status = _read(store, request, project, request.query_params if payload is None else payload,
                                 payload=payload, image=image)
    except AuthRequired:
        return _error(request, project, 401, '로그인이 필요합니다.')
    except (CsrfRejected, OriginRejected):
        return _error(request, project, 403, '요청 권한을 확인하세요.')
    except (ProjectHidden, MembershipDenied, LookupError):
        return _error(request, project, 404, '검수 항목을 찾을 수 없습니다.')
    except reviews.ReviewConflict:
        return _error(request, project, 409, '검수 자료 또는 제출 기록이 변경되었습니다. 화면을 새로고침하세요.')
    except reviews.ReviewUnavailable as exc:
        return _error(request, project, 409, str(exc))
    except (ArtifactRejected, OSError):
        return _error(request, project, 409, '화면이 누락되었거나 저장된 해시와 다릅니다.')
    except (ValueError, TypeError):
        return _error(request, project, 422, '검수 항목과 판정을 확인하세요.')
    finally:
        store.close()
    if image:
        return Response(data, media_type='image/png', headers=HEADERS)
    return _response(request, project, data, status)


def install_check_reviews(app):
    def read(project_id: str, request: Request):
        return _serve(project_id, request)

    def image(project_id: str, request: Request):
        return _serve(project_id, request, image=True)

    async def submit(project_id: str, request: Request):
        body = bytearray()
        async for chunk in request.stream():
            if len(body)+len(chunk)>4096:
                return _error(request, None, 413, '입력이 너무 큽니다.')
            body.extend(chunk)
        try:
            payload = json.loads(body)
            if type(payload) is not dict or not all(type(value) is str for value in payload.values()):
                raise ValueError
        except (ValueError, RecursionError):
            return _error(request, None, 422, '검수 입력을 확인하세요.')
        return await run_in_threadpool(_serve, project_id, request, payload=payload)

    app.add_api_route('/ui'+PATH, read, methods=['GET'], include_in_schema=False)
    app.add_api_route('/api/v1'+PATH, read, methods=['GET'])
    app.add_api_route('/api/v1'+PATH+'/frame', image, methods=['GET'])
    app.add_api_route('/api/v1'+PATH, submit, methods=['POST'])
