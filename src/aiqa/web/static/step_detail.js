(function () {
  const panel = document.createElement('dialog');
  panel.className = 'tc-drawer';
  panel.setAttribute('aria-label', '테스트 케이스 상세');
  panel.innerHTML = '<div class="tc-bar"><button type="button" data-back hidden>← 수행 TC 목록</button><span>상세 보기</span><button type="button" data-close>닫기 ×</button></div><div class="tc-content" aria-live="polite"></div>';
  const content = panel.querySelector('.tc-content');
  const back = panel.querySelector('[data-back]');
  const close = panel.querySelector('[data-close]');
  const zoom = document.createElement('dialog');
  zoom.className = 'tc-zoom';
  zoom.setAttribute('aria-label', '증거 화면 확대');
  document.body.append(panel, zoom);
  let controller, parent;
  function clear() {
    if (controller) controller.abort();
    controller = null;
    parent = null;
    content.replaceChildren();
    back.hidden = true;
  }
  panel.addEventListener('close', clear);
  close.addEventListener('click', () => panel.close());
  zoom.addEventListener('click', () => zoom.close());
  zoom.addEventListener('close', () => zoom.replaceChildren());
  panel.addEventListener('click', event => {
    if (event.target === panel) panel.close();
    const shared = event.target.closest('[data-shared-shot]');
    const shot = shared
      ? Array.from(content.querySelectorAll('[data-zoom]')).find(node => node.dataset.artifact === shared.dataset.sharedShot)
      : event.target.closest('[data-zoom]');
    if (shot) {
      const large = shot.cloneNode(true);
      // A shared step check uses the original observation, before the next input.
      if (shared) large.querySelectorAll('svg, .tc-proof-number').forEach(marker => marker.remove());
      large.setAttribute('aria-label', '확대 화면 닫기');
      large.querySelector('span').textContent += ' · 닫기 ×';
      large.querySelector('img').loading = 'eager';
      zoom.replaceChildren(large);
      zoom.showModal();
    }
  });
  back.addEventListener('click', () => {
    if (!parent) return;
    const {list, scroll, trigger} = parent;
    clear();
    content.append(list);
    content.scrollTop = scroll;
    trigger.focus({preventScroll:true});
  });
  async function open(url, type) {
    if (controller) controller.abort();
    const request = new AbortController();
    controller = request;
    url.searchParams.set('panel', type);
    back.hidden = !parent;
    content.textContent = '기록을 불러오는 중…';
    if (!panel.open) panel.showModal();
    close.focus();
    try {
      const result = await fetch(url, {credentials:'same-origin', cache:'no-store', signal:request.signal});
      if (!result.ok) throw Error();
      const template = document.createElement('template');
      template.innerHTML = await result.text();
      if (controller !== request) return;
      const detail = template.content.querySelector('[data-panel-content]');
      if (!detail) throw Error();
      content.replaceChildren(detail);
      content.scrollTop = 0;
      const failed = detail.querySelector('[data-first-failure]');
      if (failed) {
        const jump = document.createElement('button');
        jump.type = 'button';
        jump.className = 'secondary';
        jump.textContent = '첫 실패로 이동';
        jump.addEventListener('click', () => failed.scrollIntoView({block:'start'}));
        detail.querySelector('.tc-step-header').append(jump);
      }
    } catch (_) {
      if (controller === request) content.textContent = '기록을 불러올 수 없습니다. 목록을 새로고침해 주세요.';
    }
  }
  content.addEventListener('change', event => {
    if (event.target.matches('[data-history]')) open(new URL(event.target.value, location.href), 'steps');
  });
  document.addEventListener('click', event => {
    const link = event.target.closest('a[data-panel]');
    if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const url = new URL(link.href);
    if (url.origin !== location.origin || !url.pathname.startsWith('/ui/projects/')) return;
    event.preventDefault();
    if (panel.contains(link)) parent = {list:content.firstElementChild, scroll:content.scrollTop, trigger:link};
    open(url, link.dataset.panel);
  }, true);
})();
