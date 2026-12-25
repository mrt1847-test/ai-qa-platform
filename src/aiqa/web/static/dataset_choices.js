// Only explicit saved combinations are offered. The server validates each pin again at admission.
(function () {
  const form = document.querySelector('#selection-execution, #trial-setup');
  if (!form) return;
  const trial = form.id === 'trial-setup';
  for (const group of trial ? [form] : form.querySelectorAll('[data-execution-item]')) {
    const dataset = group.querySelector('[name="dataset_version_id"]');
    const env = group.querySelector('[name="environment_revision_id"]');
    const version = group.querySelector('[name="case_version_id"]');
    const area = group.querySelector('[data-row-choices]');
    let generation = 0;
    async function refresh() {
      const current = ++generation;
      area.replaceChildren();
      area.hidden = !dataset.value;
      if (area.hidden) return;
      const caseVersion = trial ? version.value : group.dataset.version;
      if (!env.value || !caseVersion) {
        area.textContent = '데이터 행을 확인하려면 버전과 환경을 먼저 선택하세요.';
        return;
      }
      area.textContent = '실행 가능한 데이터 행을 확인하고 있습니다.';
      const params = new URLSearchParams({environment_revision_id: env.value, case_version_id: caseVersion});
      try {
        const path = '/api/v1/projects/' + form.dataset.project + '/datasets/' + encodeURIComponent(dataset.value);
        const response = await window.aiqaRequest(path + '/choices?' + params, {method: 'GET'});
        if (!response.ok) throw Error();
        const {rows} = await response.json();
        if (current !== generation) return;
        if (!rows.length) {
          area.textContent = '사용 가능한 행이 없습니다. 환경과 계정 유효기간을 확인하세요.';
          return;
        }
        const fieldset = document.createElement('fieldset');
        const legend = document.createElement('legend');
        legend.textContent = trial ? '시범 재생할 한 행 선택' : '실행할 행 선택 · 행마다 별도 결과 저장';
        fieldset.append(legend);
        for (const row of rows) {
          const label = document.createElement('label');
          const input = document.createElement('input');
          input.name = 'row-' + (group.dataset.entryId || 'trial');
          input.type = trial ? 'radio' : 'checkbox';
          input.dataset.rowChoice = '';
          input.value = row.id;
          input.checked = rows.length === 1;
          label.append(input, ' ' + row.label);
          fieldset.append(label);
        }
        const note = document.createElement('p');
        note.className = 'hint';
        note.textContent = '입력 변수로 지정한 단계만 선택한 행의 값을 사용합니다. 나머지 단계는 녹화된 대로 재생합니다. 격리된 세션이 없으면 변수 입력을 시작하지 않습니다.';
        area.replaceChildren(fieldset, note);
      } catch (_) {
        if (current === generation) area.textContent = '데이터와 연결된 케이스, 환경, 계정 및 열 구성을 확인한 후 다시 선택하세요.';
      }
    }
    for (const node of [dataset, env, version]) node?.addEventListener('change', refresh);
    refresh();
  }
}());
