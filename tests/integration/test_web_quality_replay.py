from contextlib import closing

import pytest

from aiqa.environments.web_browser import BrowserSessionRejected, TrustedBrowserSession, chrome_available
from aiqa.replay.ipc import TypedAction
from test_rx88_web_policy import ORIGIN, _claim, _handler


def test_duplicate_or_hidden_never_mutates_the_document():
    for html in ("<button id='go'>A</button><button id='go'>B</button>",
                 "<div hidden><button id='go'>X</button></div>",
                 "<button id='go' disabled>X</button>"):
        with closing(TrustedBrowserSession.open(origin=ORIGIN, html="<body>" + html + "</body>")) as page:
            before = page.capture()
            with pytest.raises(BrowserSessionRejected):
                page.apply(TypedAction("click", "#go", ""))
            assert page.action_log == [] and page.capture().dom == before.dom


@pytest.mark.skipif(not chrome_available(), reason="requires isolated Chrome")
def test_real_cuawright_package_delayed_reorder_and_session_isolation(tmp_path):
    html = """<body><input id="name"><button id="other">X</button>
      <script>setTimeout(()=>{const b=document.createElement('button');b.id='go';b.textContent='Go';
      b.onclick=()=>{document.body.dataset.result='chosen';localStorage.setItem('previous','yes')};
      document.body.prepend(b)},600)</script></body>"""
    with closing(TrustedBrowserSession.open_chrome(origin=ORIGIN, html=html)) as page:
        handler = _handler(tmp_path)
        handler.context.before, handler.context.after = page.capture(), None
        handler.context.runner, handler.context.observe = page.as_runner(), page.capture
        result = handler.handle(_claim())
        assert result.actions == 2 and handler.actor_ai_calls == 0, handler.stopped_reason
        dom = page.capture().dom
        assert 'data-result="chosen"' in dom and 'value="ada"' in dom
        assert page.action_log == ["click:#go", "fill:#name"]
    with closing(TrustedBrowserSession.open_chrome(origin=ORIGIN,
            html="<body><script>document.body.dataset.prior=localStorage.getItem('previous')||'empty'</script></body>")) as fresh:
        assert 'data-prior="empty"' in fresh.capture().dom


@pytest.mark.skipif(not chrome_available(), reason="requires isolated Chrome")
def test_real_browser_ambiguity_overlay_frame_origin_and_shadow():
    html = """<body>
    <button id="dup">1</button><button id="dup">2</button>
    <button id="covered" style="position:relative"><span style="position:absolute;inset:0"></span>X</button>
    <div id="shell"></div><iframe id="frame" srcdoc="<button id='inside'>F</button>"></iframe>
    <a id="leave" href="https://other.invalid/">Leave</a>
    <script>
      const root=document.getElementById('shell').attachShadow({mode:'open'});
      root.innerHTML='<button id="shadow">open</button>';
      root.querySelector('button').onclick=()=>document.body.dataset.shadow='ok';
      const overlay=document.createElement('div');
      const rect=document.getElementById('covered').getBoundingClientRect();
      overlay.style.cssText='position:fixed;z-index:100;left:'+rect.left+'px;top:'+rect.top+'px;width:'+rect.width+'px;height:'+rect.height+'px';
      document.body.appendChild(overlay)
    </script></body>"""
    with closing(TrustedBrowserSession.open_chrome(origin=ORIGIN, html=html)) as page:
        for selector, message in [("#dup","ambiguous"), ("#covered","covered"), ("#frame","frame"), ("#inside","frame")]:
            with pytest.raises(BrowserSessionRejected, match=message):
                page.apply(TypedAction("click", selector, ""))
        assert page.action_log == [] and 'data-clicked' not in page.capture().dom
        page.apply(TypedAction("click", "#shadow", ""))
        assert 'data-shadow="ok"' in page.capture().dom
        with pytest.raises(BrowserSessionRejected, match="cross-origin"):
            page.apply(TypedAction("click", "#leave", ""))
        assert page.public_view()["closed"] and page.action_log == ["click:#shadow"]


@pytest.mark.skipif(not chrome_available(), reason="requires isolated Chrome")
def test_real_mobile_viewport_honors_resolution_and_can_cancel_during_wait(tmp_path):
    html = "<meta name='viewport' content='width=device-width,initial-scale=1'><button id='go'>Go</button><input id='name'>"
    size = {"width":390, "height":844}
    with closing(TrustedBrowserSession.open_chrome(origin=ORIGIN, html=html, viewport=size)) as page:
        obs = page.capture()
        assert (obs.geometry.physical_width,obs.geometry.physical_height)==(390,844)
        handler = _handler(tmp_path)
        handler.context.before, handler.context.after = obs, None
        handler.context.runner, handler.context.observe = page.as_runner(), page.capture
        assert handler.handle(_claim(limits={"web_viewport":size})).actions == 2
        assert handler.handle(_claim(limits={"web_viewport":{"width":800,"height":600}})).actions == 0
        assert handler.stopped_reason == "viewport_mismatch"
        events = []
        def checkpoint():
            events.append(True)
            return len(events)<2
        with pytest.raises(BrowserSessionRejected, match="control"):
            page.apply(TypedAction("click","#late",""), checkpoint=checkpoint, wait_seconds=1)
        assert len(events)==2 and len(page.action_log)==2


def test_environment_origin_must_match_even_when_worker_origin_is_valid(tmp_path):
    handler = _handler(tmp_path)
    job = _claim()
    job['snapshot'].setdefault('limits', {})['origin'] = 'https://other.example'
    assert handler.handle(job).actions == 0
    assert not handler.dispatch_count
