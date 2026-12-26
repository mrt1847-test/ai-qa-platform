(function () {
  const upload = document.getElementById('apk-upload');
  const install = document.getElementById('app-install-form');
  if (!upload || !install) return;

  upload.addEventListener('submit', async event => {
    event.preventDefault();
    const file = upload.elements.apk.files[0];
    const button = upload.querySelector('button');
    if (!file || button.disabled) return;
    button.disabled = true;
    const note = upload.querySelector('[role=status]');
    note.textContent = 'APK를 전송하고 서명을 확인하고 있습니다.';
    try {
      const response = await window.aiqaRequest(upload.action, {
        method: 'POST', headers: {'content-type': 'application/vnd.android.package-archive',
          'X-APK-Filename': encodeURIComponent(file.name)}, body: file
      });
      if (!response.ok) throw Error('APK 등록 실패 (HTTP ' + response.status + '). 파일 형식과 크기를 확인하세요.');
      const result = await response.json();
      const next = new URL(location.href);
      next.searchParams.set('build', result.build_id);
      location.assign(next.href);
    } catch (error) {
      note.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });

  const build = install.elements.build_id;
  const fromUpload = new URL(location.href).searchParams.get('build');
  if (Array.from(build.options).some(option => option.value === fromUpload && !option.disabled)) build.value = fromUpload;
  const note = document.getElementById('install-status');
  const submit = install.querySelector('[type=submit]');
  let previous = '', key;
  install.addEventListener('change', event => {
    if (event.target !== install.elements.confirmed) install.elements.confirmed.checked = false;
  });
  install.addEventListener('submit', async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const resource = install.elements.resource_id.value;
    const policy = install.elements.policy.value;
    const confirmed = install.elements.confirmed.checked;
    if (!resource || !build.value || (policy !== 'use_installed' && !confirmed)) {
      note.textContent = '설치할 빌드와 기기를 선택하고 요청 내용을 확인해 주세요.';
      return;
    }
    const body = JSON.stringify({provider: 'worker', policy, confirmed, build_id: build.value,
      content_hash: build.selectedOptions[0].dataset.hash});
    const identity = resource + body;
    if (previous !== identity) { key = crypto.randomUUID(); previous = identity; }
    submit.disabled = true;
    try {
      const response = await window.aiqaRequest('/api/v1/resources/' + encodeURIComponent(resource) +
        '/app-installs?project_id=' + install.dataset.project, {
          method: 'POST', headers: {'Idempotency-Key': key}, body
        });
      const result = await response.json();
      if (!response.ok) throw Error(result.error?.message || '설치 요청이 거절되었습니다.');
      note.textContent = '요청이 접수되었습니다. 선택한 실행 PC의 결과를 기다립니다.';
      const status = await window.aiqaWaitForAndroidJob(install.dataset.project, result.job_id, () => install.isConnected);
      if (status) location.reload();
      else note.textContent = '설치 결과 대기 중입니다. 선택한 PC의 앱 설치 워커(app_install) 연결을 확인한 뒤 새로고침하세요.';
    } catch (error) {
      note.textContent = error.message;
    } finally { submit.disabled = false; }
  });
})();
