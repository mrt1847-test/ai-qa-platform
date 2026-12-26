(function () {
  const root = document.getElementById('ai-safety');
  if (!root) return;
  const project = encodeURIComponent(root.dataset.project);
  let saving = false;
  let pending = null;
  async function refresh(button) {
    if (saving || (!button && pending)) return;
    if (pending) pending.abort();
    saving = Boolean(button);
    const controller = new AbortController();
    pending = controller;
    let message = '';
    try {
      if (button) {
        button.disabled = true;
        const paused = button.dataset.paused === '0';
        const response = await window.aiqaRequest('/api/v1/projects/' + project + '/ai-safety', {
          method: 'PUT', body: JSON.stringify({paused, revision: Number(button.dataset.revision)})
        });
        message = response.ok ? '변경 요청을 처리했습니다.' : response.status === 409
          ? '다른 관리자가 변경했습니다. 최신 상태를 확인하세요.' : '변경하지 못했습니다. 권한을 확인하세요.';
      }
      const response = await fetch('/ui/projects/' + project + '/settings/ai-safety', {cache: 'no-store', signal: controller.signal});
      if (response.status === 403 || response.status === 401 || response.redirected) {
        root.textContent = '관리자 세션을 확인하고 새로고침해 주세요.';
        return;
      }
      if (!response.ok) throw new Error();
      const panel = new DOMParser().parseFromString(await response.text(), 'text/html').querySelector('[data-ai-control]');
      if (!panel) throw new Error();
      const current = root.querySelector('[data-ai-control]');
      panel.querySelector('details').open = current.querySelector('details').open;
      const feedback = panel.querySelector('[data-ai-feedback]');
      feedback.textContent = message || current.querySelector('[data-ai-feedback]').textContent;
      if (!button && current.isEqualNode(panel)) return;
      const active = root.contains(document.activeElement) ? document.activeElement.tagName : '';
      current.replaceWith(panel);
      if (button || active === 'BUTTON') panel.querySelector('[data-ai-toggle]')?.focus();
      if (active === 'SUMMARY') panel.querySelector('summary').focus();
    } catch (_) {
      if (controller.signal.aborted) return;
      root.querySelector('[data-ai-feedback]').textContent = '최신 상태를 확인할 수 없습니다. 페이지를 새로고침해 주세요.';
      if (button) button.disabled = false;
    } finally {
      if (pending === controller) { pending = null; saving = false; }
    }
  }
  root.addEventListener('click', event => {
    const button = event.target.closest('[data-ai-toggle]');
    if (!button || saving) return;
    if (button.dataset.paused === '1' && !window.confirm('이 프로젝트의 AI 호출을 다시 허용할까요?')) return;
    refresh(button);
  });
  window.setInterval(() => {
    if (!document.hidden && root.querySelector('[data-ai-control]')) refresh();
  }, 30000);
})();
