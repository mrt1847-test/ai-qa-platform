(function () {
  'use strict';
  const form = document.getElementById('project-settings');
  if (!form) return;
  const project = form.dataset.project;
  const lock = document.getElementById('settings-lock');
  const note = document.getElementById('settings-note');
  const node = name => form.elements.namedItem(name);
  const official = 'https://api.openai.com';
  const equal = (a, b) => JSON.stringify(a) === JSON.stringify(b);

  function editor(field) {
    const role = field.dataset.role;
    const input = name => node(name + '-' + role);
    const part = name => field.querySelector('[data-' + name + ']');
    const choice = input('choice'), provider = input('provider'), model = input('model');
    const ref = input('key-ref'), key = input('key'), address = input('endpoint');
    const check = part('check-binding'), status = part('check-status');
    const officialAddress = provider.value === 'openai' ? address.value : official;
    let checking = false, result = '';
    let original = selection();
    if (provider.value === 'openai') address.value = '';

    function selection() {
      const item = {
        role, endpoint: provider.value === 'openai' ? officialAddress : address.value.trim(),
        model: choice.value === 'manual' ? model.value.trim() : choice.value
      };
      if (key && ref.value === 'new') return {...item, mode: 'replace', key: key.value};
      const [id, revision] = ref.value.split(':');
      const key_ref = id ? {project_id: project, ref_id: id, revision: Number(revision)} : null;
      return {...item, mode: 'bind_ref', key_ref};
    }

    function read() {
      const values = selection();
      return equal(original, values) ? {role, mode: 'keep'} : values;
    }

    function clearSecret() {
      if (!key) return;
      key.value = '';
      key.type = 'password';
      part('show-key').textContent = '입력한 키 보기';
      part('show-key').setAttribute('aria-pressed', 'false');
    }

    function update() {
      const newKey = ref.value === 'new';
      if (key) {
        part('secret-entry').hidden = !newKey;
        key.disabled = !newKey;
        if (!newKey) clearSecret();
      }
      const custom = provider.value !== 'openai';
      part('endpoint').hidden = !custom;
      address.disabled = !custom;
      part('model-entry').hidden = choice.value !== 'manual';
      const values = selection();
      const dirty = !equal(original, values);
      const incompatible = role === 'authoring' && values.model && (custom || values.model !== 'gpt-6-luna');
      part('model-warning').textContent = incompatible ? '이 선택으로는 Android 원본 녹화를 시작할 수 없습니다.' : '';
      let reason = '';
      if (dirty) reason = '변경 사항을 저장한 뒤 검사하세요.';
      else if (!field.dataset.bindingId) reason = '모델과 키를 선택해 저장하세요.';
      else if (custom || form.dataset.openaiChecks !== '1') reason = '실제 모델 조회는 OpenAI 서버 모드에서만 지원합니다.';
      check.disabled = checking || Boolean(reason);
      status.textContent = reason || (checking ? '모델 접근 확인 중…' : result || '저장된 키로 모델 정보를 조회합니다.');
    }

    if (key) {
      part('show-key').addEventListener('click', () => {
        const show = key.type === 'password';
        key.type = show ? 'text' : 'password';
        part('show-key').textContent = show ? '키 숨기기' : '입력한 키 보기';
        part('show-key').setAttribute('aria-pressed', String(show));
      });
      part('cancel-key').addEventListener('click', () => {
        ref.value = original.key_ref ? original.key_ref.ref_id + ':' + original.key_ref.revision : '';
        ref.dispatchEvent(new Event('change', {bubbles: true}));
      });
    }
    field.addEventListener('input', update);
    field.addEventListener('change', update);
    check.addEventListener('click', async () => {
      if (check.disabled) return;
      const id = field.dataset.bindingId, revision = field.dataset.revision;
      checking = true;
      update();
      try {
        const url = '/api/v1/projects/' + project + '/model-bindings/' + id + '/access-check?revision=' + revision;
        const response = await window.aiqaRequest(url, {method: 'POST', body: '{}'});
        const body = await response.json();
        result = response.ok && body.status === 'accessible'
          ? '모델 조회 성공 · 실제 녹화와 추론은 별도 확인이 필요합니다.'
          : body.error?.message || '모델 접근을 확인할 수 없습니다.';
      } catch (_) {
        result = '서버 응답을 확인할 수 없습니다.';
      } finally {
        if (field.dataset.revision !== revision || field.dataset.bindingId !== id) result = '';
        checking = false;
        update();
      }
    });

    function saved(body, submitted) {
      const binding = body.bindings.filter(item => item.role === role).pop();
      const untouched = equal(read(), submitted);
      for (const option of body.key_options || []) {
        const value = option.ref_id + ':' + option.revision;
        if (!Array.from(ref.options).some(o => o.value === value)) {
          ref.add(new Option(option.name + ' · v' + option.revision + ' · ' + option.ref_id.slice(0, 8), value));
        }
      }
      if (!binding) {
        if (untouched && !ref.value && body.key_options?.length === 1 && body.key_options[0].model_key) {
          const single = body.key_options[0];
          ref.value = single.ref_id + ':' + single.revision;
          original = selection();
        }
        update();
        return;
      }
      if (field.dataset.revision !== String(binding.revision)) result = '';
      field.dataset.bindingId = binding.binding_id;
      field.dataset.revision = String(binding.revision);
      part('binding-status').textContent = (binding.key_available === false ? '키 확인 필요' : '설정 완료') + ' · ' + binding.model;
      part('binding-ref').hidden = false;
      part('binding-ref-id').textContent = binding.binding_id;
      part('binding-ref-revision').textContent = binding.revision_id;
      part('binding-ref-number').textContent = 'v' + binding.revision;
      part('saved-endpoint').textContent = binding.endpoint;
      original = {role, endpoint: binding.endpoint, model: binding.model, mode: 'bind_ref',
        key_ref: {project_id: project, ref_id: binding.key_ref.ref_id, revision: binding.key_ref.revision}};
      if (submitted.mode === 'replace' && key && key.value === submitted.key && ref.value === 'new') {
        clearSecret();
        ref.value = binding.key_ref.ref_id + ':' + binding.key_ref.revision;
      }
      update();
    }
    update();
    return {read, saved};
  }

  const editors = Array.from(form.querySelectorAll('[data-role]'), editor);
  function read() {
    return {expected_lock: Number(lock.value), failure_policy: node('failure_policy').value,
      retention: node('retention').value, timeout_seconds: Number(node('timeout_seconds').value),
      healing_scope: node('healing_scope').value, roles: editors.map(e => e.read())};
  }
  const handle = window.aiqaForms.register(form, {
    read, disableUnchanged: true,
    persist(payload, key) {
      return window.aiqaRequest(form.action, {method: 'POST', headers: {'Idempotency-Key': key}, body: JSON.stringify(payload)});
    },
    async onConflict() {
      try {
        const response = await window.aiqaRequest(form.action.replace('/ui/', '/api/v1/'), {method: 'GET'});
        if (!response.ok) throw new Error();
        const server = await response.json(), local = read();
        delete local.roles;
        window.aiqaCompareConflict(form, server, local, () => { lock.value = server.lock_version; });
      } catch (_) {
        note.textContent = '서버 값을 비교하지 못했습니다. 입력을 유지한 상태로 연결을 확인해 주세요.';
      }
    },
    onSaved(body, payload) {
      const unchanged = equal(read(), payload);
      lock.value = body.lock_version;
      note.textContent = '설정 버전 ' + lock.value + ' 저장됨';
      editors.forEach((e, i) => e.saved(body, payload.roles[i]));
      if (unchanged) handle.markSaved();
    },
    successMessage: () => '설정을 저장했습니다. 모델 호출은 수행하지 않았습니다.'
  });
})();
