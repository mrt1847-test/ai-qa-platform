(function () {
  const active = new Set(['queued', 'preparing', 'running', 'finalizing', 'cancel_requested']);
  window.aiqaWaitForAndroidJob = async function (project, job, current) {
    const url = '/api/v1/projects/' + encodeURIComponent(project) + '/jobs/' + encodeURIComponent(job);
    for (let attempt = 0; attempt < 90 && current(); attempt++) {
      const response = await window.aiqaRequest(url);
      if (!current()) return null;
      if (!response.ok) throw Error('작업 상태를 확인할 수 없습니다.');
      const result = await response.json();
      if (!active.has(result.status)) return result.status;
      await new Promise(resolve => setTimeout(resolve, 2000));
    }
    return null;
  };
})();
