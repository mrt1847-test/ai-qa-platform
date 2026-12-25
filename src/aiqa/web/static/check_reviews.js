(function () {
  const image = document.getElementById('review-frame');
  const form = document.getElementById('check-review-form');
  const status = document.getElementById('review-status');
  const regions = document.querySelector('[data-regions]');
  function ready() {
    if (!image.naturalWidth) {
      status.textContent = '검증 화면을 불러오지 못했습니다. 새로고침 후 다시 확인하세요.';
      return;
    }
    if (form) {
      form.querySelector('fieldset').disabled = false;
      form.querySelector('button').disabled = false;
    }
    if (regions) {
      for (const mark of JSON.parse(regions.dataset.regions)) {
        const [w,h] = mark.size, [x,y,r,b] = mark.bounds;
        if (!mark.normalized && (w !== image.naturalWidth || h !== image.naturalHeight)) continue;
        const box = document.createElement('span');
        box.className = 'region';
        Object.assign(box.style, {left: x*100/w+'%', top: y*100/h+'%',
          width: (r-x)*100/w+'%', height: (b-y)*100/h+'%'});
        regions.appendChild(box);
      }
    }
  }
  if (image.complete) ready();
  else {
    image.addEventListener('load', ready, {once:true});
    image.addEventListener('error', ready, {once:true});
  }
  if (!form) {
    document.getElementById('review-result').focus();
    return;
  }
  let key, body;
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('button');
    if (button.disabled || !image.naturalWidth) return;
    body = body || JSON.stringify(Object.fromEntries(new FormData(form)));
    key = key || (crypto.randomUUID ? crypto.randomUUID() : crypto.getRandomValues(new Uint32Array(4)).join('-'));
    button.disabled = true;
    form.querySelector('fieldset').disabled = true;
    status.textContent = '저장 중…';
    try {
      const response = await window.aiqaRequest(form.action, {
        method: 'POST', headers: {'Idempotency-Key':key}, body
      });
      if (response.ok) { window.location.reload(); return; }
      const reply = await response.json();
      status.textContent = reply.error.message;
      if (response.status < 500) return;
    } catch (_) {
      status.textContent = '저장 여부를 확인하지 못했습니다. 같은 판정으로 다시 시도하세요.';
    }
    button.disabled = false;
    button.textContent = '다시 시도';
    button.focus();
  });
})();
