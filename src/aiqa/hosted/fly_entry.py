"""GitHub launch on Fly. Only an empty installation can show the setup page."""
from __future__ import annotations

from ipaddress import ip_address
import os
import secrets

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response
from starlette.routing import Route

_HEADERS = {
    'Cache-Control': 'no-store',
    'Referrer-Policy': 'no-referrer',
    'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
}


def _page(content: str) -> HTMLResponse:
    return HTMLResponse(f"""<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>AIQA · 서버 연결 확인</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#f6f7fb;color:#202330;display:grid;place-items:center;
min-height:100vh;padding:18px;font:16px/1.65 "Segoe UI","Malgun Gothic",sans-serif;word-break:keep-all}}
main{{background:white;border:1px solid #e4e6ee;border-radius:16px;padding:clamp(22px,6vw,40px);width:min(100%,490px)}}
strong{{color:#6146c9;font-size:22px}}h1{{font-size:24px;margin:24px 0 8px}}p{{color:#475064;margin:0 0 20px}}
a{{display:inline-block;color:white;background:#6146c9;text-decoration:none;padding:10px 18px;border-radius:8px}}
code{{display:block;margin:12px 0 20px;padding:14px;background:#f0ecff;border-radius:8px;font:600 24px monospace;letter-spacing:2px}}
</style><main><strong>AIQA</strong>{content}</main></html>""", headers=_HEADERS)


async def _setup(request: Request) -> Response:
    return _page("""<h1>AIQA 초기 설정</h1>
<p>서버가 시작되었습니다. 관리자가 연결 설정을 마치면 로그인할 수 있습니다.</p>
<a href="/setup/peer">프록시 확인 번호 받기</a>""")


async def _peer(request: Request) -> Response:
    if request.method != 'GET' or request.client is None:
        return Response(status_code=503, headers=_HEADERS)
    # Uvicorn proxy_headers=False preserves the socket peer. Never trust it automatically.
    peer = ip_address(request.client.host)
    code = secrets.token_hex(6)
    print(f'AIQA_PROXY_CHECK code={code} peer={peer}/{peer.max_prefixlen}', flush=True)
    return _page(f"""<h1>프록시 확인 번호</h1><code>{code}</code>
<p>Fly.io의 Logs &amp; Errors에서 이 번호를 검색하세요. 같은 줄의 peer 값을 확인한 뒤 한 번 더 비교하세요.</p>
<a href="/setup/peer">새 번호 받기</a>""")


async def _unavailable(request: Request, exc: Exception) -> Response:
    # The setup page must never signal API readiness.
    return Response(status_code=503, headers=_HEADERS)


setup_app = Starlette(routes=[Route('/', _setup), Route('/setup/peer', _peer)],
                      exception_handlers={404: _unavailable, 405: _unavailable})


def _empty_installation(env) -> bool:
    app = env.get('FLY_APP_NAME')
    if (not app or env.get('AIQA_PUBLIC_ORIGIN') != f'https://{app}.fly.dev'
            or env.get('AIQA_PROFILE') != 'hosted' or env.get('AIQA_PORT') != '8000'):
        return False
    # No silent fallback to setup on partial or invalid configuration, even empty keys.
    return not any(
        name in {'AIQA_TRUSTED_PROXIES', 'OPENAI_API_KEY', 'AIQA_API_KEY'}
        or (name.startswith(('AIQA_DATABASE_', 'AIQA_SUPABASE_', 'AIQA_HOSTED_SECRETS_',
                             'AIQA_OIDC_', 'AIQA_RECEIPT_'))
            and name not in {'AIQA_DATABASE_BACKEND', 'AIQA_SUPABASE_BUCKET'})
        for name in env
    )


def main() -> int:
    if not _empty_installation(os.environ):
        from aiqa.hosted import entry
        return entry.main()
    print('AIQA setup only. Open /setup/peer to match the code in Fly logs.', flush=True)
    uvicorn.run(setup_app, host='0.0.0.0', port=8000, proxy_headers=False, access_log=False,
                workers=1, ws='none')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
