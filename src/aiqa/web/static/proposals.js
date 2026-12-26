(function () {
  function bindPanel(panel, statusId) {
    if (!panel || !window.aiqaRequest) return;
    panel.querySelectorAll("button[data-decision]").forEach(function (button) {
      button.addEventListener("click", function () {
        var proposal = button.closest("[data-proposal]").getAttribute("data-proposal");
        var accepted = button.getAttribute("data-decision") === "accept";
        var body = { proposal_id: proposal };
        if (accepted) body.expected_head = panel.getAttribute("data-head");
        var url =
          "/api/v1/projects/" +
          panel.getAttribute("data-project") +
          "/cases/" +
          panel.getAttribute("data-case") +
          (accepted ? "/proposal-acceptances" : "/proposal-rejections");
        button.disabled = true;
        window
          .aiqaRequest(url, { method: "POST", body: JSON.stringify(body) })
          .then(function (response) {
            if (response.ok) {
              window.location.reload();
              return;
            }
            return response.json().then(function (payload) {
              throw new Error(payload.error.message);
            });
          })
          .catch(function (error) {
            var status = document.getElementById(statusId);
            if (status) status.textContent = error.message;
            button.disabled = false;
          });
      });
    });
  }

  var panel = document.getElementById("tc-import");
  bindPanel(panel, "proposal-status");
  var picker = document.getElementById("import-source");
  var preview = document.getElementById("preview-source");
  if (panel && picker && preview) {
    picker.addEventListener("change", function () {preview.disabled = !picker.value;});
    preview.addEventListener("click", async function () {
      if (!picker.value) return;
      picker.disabled = preview.disabled = true;
      try {
        var url = "/api/v1/projects/" + panel.dataset.project + "/cases/" + panel.dataset.case + "/tc-import-proposals";
        var response = await window.aiqaRequest(url, {method: "POST", body: JSON.stringify({
          base_version_id: panel.dataset.head, tc_version_id: picker.value
        })});
        if (!response.ok) throw new Error();
        window.location.reload();
      } catch (_) {
        document.getElementById("proposal-status").textContent = "가져올 내용을 확인하지 못했습니다. 초안과 시나리오를 다시 확인하세요.";
        picker.disabled = preview.disabled = false;
      }
    });
  }
  bindPanel(document.getElementById("structure-proposals"), "structure-proposal-status");

  var requestPanel = document.getElementById("structure-request");
  var requestButton = document.getElementById("request-structure");
  if (requestPanel && requestButton && window.aiqaRequest) {
    requestButton.addEventListener("click", function () {
      var head = requestPanel.getAttribute("data-head");
      if (!head) return;
      requestButton.disabled = true;
      var url =
        "/api/v1/projects/" +
        requestPanel.getAttribute("data-project") +
        "/cases/" +
        requestPanel.getAttribute("data-case") +
        "/versions/" +
        head +
        "/structure";
      window
        .aiqaRequest(url, { method: "POST", body: "{}" })
        .then(function (response) {
          if (response.ok) {
            window.location.reload();
            return;
          }
          return response.json().then(function (payload) {
            throw new Error(payload.error.message);
          });
        })
        .catch(function (error) {
          var status = document.getElementById("structure-status");
          if (status) status.textContent = error.message;
          requestButton.disabled = false;
        });
    });
  }
})();
