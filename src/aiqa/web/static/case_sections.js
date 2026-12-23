(function () {
  const tree = document.querySelector('[data-sections]');
  if (!tree) return;
  const base = tree.dataset.sections;
  const create = document.getElementById('new-section');
  const move = document.getElementById('move-section');
  const closed = new Set();
  tree.querySelectorAll('[data-branch]').forEach(button => {
    button.addEventListener('click', () => {
      const id = button.dataset.branch;
      if (closed.has(id)) closed.delete(id); else closed.add(id);
      button.setAttribute('aria-expanded', String(!closed.has(id)));
      tree.querySelectorAll('[data-parents]').forEach(node => {
        node.hidden = node.dataset.parents.split(' ').some(key => closed.has(key));
      });
    });
  });
  const selected = () => Array.from(document.querySelectorAll('input[name="selected"][type="checkbox"]:checked'));
  let busy = false;
  function refresh() {
    move.querySelector('[type=submit]').disabled = busy || !selected().length;
    create.querySelector('[type=submit]').disabled = busy;
  }
  document.addEventListener('change', refresh);
  document.getElementById('clear-selection').addEventListener('click', () => queueMicrotask(refresh));
  window.addEventListener('pageshow', () => queueMicrotask(refresh));
  let retry;
  async function send(form, path, data) {
    if (busy) return;
    const status = form.querySelector('[role=status]');
    busy = true;
    refresh();
    status.textContent = '저장 중…';
    const body = JSON.stringify(data);
    if (!retry || retry.body !== body) retry = {body, key: crypto.randomUUID()};
    try {
      const response = await aiqaRequest(base + path, {method:'POST', body, headers:{'Idempotency-Key':retry.key}});
      if (!response.ok) {
        status.textContent = response.status === 409 ? 'TC가 변경되었습니다. 목록을 새로고침해 주세요.' : '섹션과 선택한 TC를 확인해 주세요.';
        retry = null;
        return;
      }
      const saved = await response.json();
      const url = new URL(location.href);
      url.searchParams.delete('cursor');
      url.searchParams.set('section', form === create ? saved.folder_id : data.folder_id || 'unfiled');
      location.assign(url);
    } catch (_) {
      status.textContent = '저장 결과를 받지 못했습니다. 다시 시도해 주세요.';
    } finally {
      busy = false;
      refresh();
    }
  }
  create.addEventListener('submit', event => {
    event.preventDefault();
    const name = create.elements.namedItem('title').value.trim();
    if (name) send(create, '/folders', {name, parent_folder_id:create.elements.destination.value || null});
  });
  move.addEventListener('submit', event => {
    event.preventDefault();
    const items = selected().map(box => ({case_id:box.value, expected_revision:Number(box.closest('tr').dataset.lock)}));
    if (items.length) send(move, '/case-sections/move', {items, folder_id:move.elements.destination.value || null});
  });
})();
