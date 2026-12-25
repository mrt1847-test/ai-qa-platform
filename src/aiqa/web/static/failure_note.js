(function () {
  const form = document.getElementById('failure-note');
  let key, last;
  form.addEventListener('submit', async function (event) {
    event.preventDefault();
    const button = form.querySelector('button');
    const status = form.querySelector('[role=status]');
    const data = Object.fromEntries(new FormData(form));
    data.classification = form.elements.reason_code.selectedOptions[0].dataset.class;
    data.status = 'in_progress';
    data.record_kind = data.prior_record_id ? 'dissent' : 'analysis';
    const body = JSON.stringify(data);
    if (body !== last) key = crypto.randomUUID();
    last = body;
    button.disabled = true;
    status.textContent = '저장 중…';
    try {
      const reply = await window.aiqaRequest(form.action, {
        method: 'POST', headers: {'Idempotency-Key': key}, body
      });
      if (!reply.ok) throw new Error();
      location.reload();
    } catch (_) {
      status.textContent = '저장 결과를 확인할 수 없습니다. 입력 내용을 확인하고 다시 시도하세요.';
      button.disabled = false;
    }
  });
})();
