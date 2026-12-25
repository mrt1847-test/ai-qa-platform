(function () {
  var form = document.getElementById("step-edit");
  if (!form) {
    return;
  }
  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var submitter = event.submitter;
    if (!submitter) {
      return;
    }
    var body = {
      action: submitter.getAttribute("data-action"),
      step_id: submitter.getAttribute("data-step") || "",
      instruction: form.instruction.value,
      expected: form.expected.value,
      direction: submitter.getAttribute("data-direction") || "down",
      variable: form.variable.value,
      expected_head: document.getElementById("step-head").value || null
    };
    aiqaRequest(form.getAttribute("action"), {
      method: "POST",
      headers: {"content-type": "application/json", "Idempotency-Key": window.crypto.randomUUID()},
      body: JSON.stringify(body)
    }).then(function (response) {
      if (response.status === 201 || response.status === 200) {
        window.location.reload();
      }
    });
  });
})();

(function () {
  "use strict";
  const panel = document.getElementById("procedures");
  if (!panel) return;
  const field = id => document.getElementById("procedure-" + id);
  const head = document.getElementById("step-head").value;
  if (!head) return;
  const current = panel.dataset.case, root = panel.dataset.root;
  const library = root + current + "/step-templates";
  const versions = field("version"), family = field("family");
  const pending = new Map();
  let selection, loaded = false, busy = false, stale = false;
  const tag = (kind, text, style) => {
    const el = document.createElement(kind);
    el.textContent = text;
    if (style) el.className = style;
    return el;
  };
  const option = (text, value) => new Option(text, value);
  const versionKey = row => row.template_id + ":" + row.revision;
  function message(text, error) {
    field("feedback").textContent = text;
    field("feedback").dataset.error = String(Boolean(error));
  }
  function updateControls() {
    const chosen = [...field("targets").querySelectorAll("input:checked:not(:disabled)")];
    field("update").querySelector("button").disabled = !chosen.length || busy;
    field("insert").querySelector("button").disabled = !selection || busy || stale;
    if (family) field("publish").disabled = busy || stale;
    field("refresh").disabled = busy;
    versions.disabled = busy;
  }
  async function perform(action) {
    if (busy) return;
    busy = true;
    updateControls();
    message("확인 중…");
    try { await action(); }
    catch (error) {
      message(error.userMessage || "응답을 받지 못했습니다. 같은 요청으로 다시 시도하세요.", true);
    } finally { busy = false; updateControls(); }
  }
  function failure(status) {
    return {userMessage: ({
      401:"다시 로그인하세요.", 403:"공통 단계를 편집할 권한이 없습니다.",
      404:"저장된 초안이나 버전을 찾을 수 없습니다.",
      409:"초안 또는 공통 단계가 변경됐습니다. 최신 상태를 확인하세요.",
      422:"선택 범위, 변수와 기대 조건을 확인하세요. 비밀 정보, 코드와 파일 경로는 저장할 수 없습니다."
    })[status] || "요청을 처리하지 못했습니다. 같은 요청으로 다시 시도하세요."};
  }
  async function fetchJson(url) {
    const response = await aiqaRequest(url);
    if (!response.ok) throw failure(response.status);
    return response.json();
  }
  async function send(id, payload) {
    const body = JSON.stringify(payload);
    const fingerprint = id + body;
    if (!pending.has(fingerprint)) pending.set(fingerprint, window.crypto.randomUUID());
    const response = await aiqaRequest(root + id + "/step-edits", {
      method:"POST", body, headers:{"Idempotency-Key":pending.get(fingerprint)}
    });
    if (!response.ok) throw failure(response.status);
    const result = await response.json();
    pending.delete(fingerprint);
    return result;
  }
  function describe(step) {
    return [step.instruction, ...step.expected.map(check => check.kind + " · " + check.expected)].join(" / ");
  }
  function inputs(node, names, mapping) {
    node.replaceChildren();
    selection.selected.body.variables.forEach(key => {
      const label = tag("label", key + "에 사용할 변수");
      const select = document.createElement("select");
      select.required = true;
      select.dataset.key = key;
      select.append(option("이 초안의 변수 선택", ""));
      names.forEach(name => select.append(option(name, name)));
      select.value = mapping[key] || key;
      if (!select.value) select.selectedIndex = 0;
      label.append(select);
      node.append(label);
    });
    if (!names.length && selection.selected.body.variables.length) {
      node.append(tag("p", "이 초안에 사용할 변수를 먼저 추가하세요."));
    }
  }
  function mapping(node) {
    return Object.fromEntries([...node.querySelectorAll("select")].map(s => [s.dataset.key, s.value]));
  }
  function diff() {
    field("changes").replaceChildren();
    for (const [revision, old] of Object.entries(selection.previous)) {
      const changes = document.createElement("ul");
      const steps = selection.selected.body.steps;
      for (let i = 0; i < Math.max(old.steps.length, steps.length); i++) {
        const a = old.steps[i] && describe(old.steps[i]), b = steps[i] && describe(steps[i]);
        if (a !== b) changes.append(tag("li", (i+1)+"단계 · "+(!a?"추가 "+b:!b?"삭제 "+a:"변경 "+a+" → "+b)));
      }
      field("changes").append(tag("strong","v"+revision+" → v"+selection.selected.revision), changes);
      if (!changes.children.length) changes.append(tag("li","단계 내용 동일"));
    }
    if (Object.keys(selection.previous).length) {
      field("changes").append(tag("p","교체한 단계와 검증에는 새 ID가 생기며 기존 녹화 연결은 해제됩니다.","procedure-note"));
    }
  }
  function impact() {
    diff();
    const targets = field("targets");
    targets.replaceChildren();
    const used = new Set();
    for (const row of selection.uses) {
      const category = {draft:"초안",approved:"승인본",suite:"묶음 · "+row.suite}[row.kind];
      const wrap = tag("div","","procedure-row");
      const label = tag("label",row.name+" · "+category+" · v"+row.revision,"procedure-choice");
      wrap.append(label);
      if (row.can_update) {
        const choose = document.createElement("input");
        choose.type = "checkbox";
        choose.value = row.use;
        choose.dataset.case = row.case_id;
        choose.disabled = stale && row.case_id === current;
        const vars = document.createElement("div");
        vars.hidden = true;
        choose.onchange = () => {
          vars.hidden = !choose.checked;
          if (choose.checked) inputs(vars, row.variables, row.mapping);
          else vars.replaceChildren();
          for (const sibling of targets.querySelectorAll("input")) {
            if (sibling !== choose && sibling.dataset.case === row.case_id) sibling.disabled = choose.checked;
          }
          updateControls();
        };
        label.prepend(choose);
        wrap.append(vars);
        if (used.has(row.case_id)) wrap.append(tag("small","같은 초안에서는 한 번에 한 구간씩 갱신하세요."));
        used.add(row.case_id);
      } else if (row.kind === "draft" && row.revision < selection.selected.revision) {
        wrap.append(tag("small","직접 수정되었거나 다른 조건이 참조하는 구간입니다. 초안에서 확인하세요."));
      }
      const result = tag("span","");
      result.setAttribute("role","status");
      wrap.append(result);
      targets.append(wrap);
    }
    field("impact").hidden = !targets.children.length;
    field("update").querySelector("button").hidden = !used.size;
  }
  async function preview() {
    field("preview").hidden = field("impact").hidden = true;
    selection = null;
    if (!versions.value) { message(""); return; }
    const [id,revision] = versions.value.split(":");
    selection = await fetchJson(library+"?template_id="+encodeURIComponent(id)+"&revision="+revision);
    stale = stale || selection.head !== head;
    field("reload").hidden = !stale;
    field("list").replaceChildren();
    for (const step of selection.selected.body.steps) {
      const li = tag("li",step.instruction);
      step.expected.forEach(check => li.append(tag("small","기대 · "+check.expected)));
      field("list").append(li);
    }
    inputs(field("inputs"),selection.variables,{});
    impact();
    field("preview").hidden = false;
    message(stale?"이 초안이 변경됐습니다. 변경한 초안을 열어 주세요.":"");
  }
  async function refresh(key) {
    const data = await fetchJson(library);
    stale = data.head !== head;
    field("reload").hidden = !stale;
    const seen = new Set();
    versions.replaceChildren(option("버전 선택",""));
    if (family) family.replaceChildren(option("새 공통 단계",""));
    for (const row of data.versions) {
      const name = row.name+" · v"+row.revision;
      versions.append(option(name,versionKey(row)));
      if (family && !seen.has(row.template_id)) {
        const next = option(name+"의 다음 버전",versionKey(row));
        next.dataset.name = row.name;
        family.append(next);
      }
      seen.add(row.template_id);
    }
    if (family) family.onchange();
    versions.value = key || "";
    field("empty").hidden = data.versions.length > 0;
    loaded = true;
    await preview();
  }
  if (family) {
    family.onchange = () => {
      field("publish").textContent = family.value ? "새 버전 저장" : "공통 단계 저장";
      if (family.value) field("name").value = family.selectedOptions[0].dataset.name;
    };
    field("save").onsubmit = event => {
      event.preventDefault();
      const first = field("from").selectedIndex, last = field("to").selectedIndex;
      if (first > last || last-first >= 50) return message("시작부터 마지막까지 1~50단계를 선택하세요.",true);
      const [id,rev] = family.value.split(":");
      const ids = [...field("from").options].slice(first,last+1).map(o=>o.value);
      perform(async () => {
        const result = await send(current, {action:"publish_template",template_id:id || "", revision:Number(rev || 0),
          step_ids:ids, name:field("name").value, expected_head:head});
        await refresh(versionKey(result));
        message("v"+result.revision+" 저장 완료. 다른 케이스는 변경되지 않았습니다.");
      });
    };
  }
  field("insert").onsubmit = event => {
    event.preventDefault();
    perform(async () => {
      const {template_id,revision,hash} = selection.selected;
      await send(current,{action:"insert_template",template_id,revision,hash,expected_head:head,
                          mapping:mapping(field("inputs"))});
      location.reload();
    });
  };
  field("update").onsubmit = event => {
    event.preventDefault();
    const chosen = [...field("targets").querySelectorAll("input:checked:not(:disabled)")];
    const requests = chosen.map(input => {
      const row = selection.uses.find(r=>r.use===input.value && r.kind==="draft");
      const {template_id,revision,hash} = selection.selected;
      return {input,row,payload:{action:"update_template",template_id,revision,hash,use:row.use,
              expected_head:row.head,mapping:mapping(input.closest(".procedure-row"))}};
    });
    perform(async () => {
      let succeeded = 0;
      for (const {input,row,payload} of requests) {
        const wrap = input.closest(".procedure-row"), result = wrap.querySelector("span");
        try {
          await send(row.case_id,payload);
          result.textContent = "새 초안 저장 완료";
          input.checked = false;
          wrap.querySelector("div").replaceChildren();
          for (const other of field("targets").querySelectorAll("input")) {
            if (other.dataset.case === row.case_id) other.disabled = true;
          }
          if (row.case_id === current) { stale = true; field("reload").hidden = false; }
          succeeded++;
        } catch (err) {
          result.textContent = err.userMessage || "응답을 받지 못했습니다. 이 항목만 다시 시도하세요.";
        }
      }
      message(succeeded+"건 저장 · "+(requests.length-succeeded)+"건 미완료. 최신 상태 확인으로 목록을 갱신하세요.");
    });
  };
  versions.onchange = () => perform(preview);
  field("refresh").onclick = () => perform(()=>refresh(versions.value));
  panel.ontoggle = () => { if (panel.open && !loaded) perform(()=>refresh()); };
  if (location.hash === "#procedures") panel.open = true;
})();

(function () {
  const panel = document.getElementById("expectations");
  if (!panel) return;
  if (location.hash === "#expectations") panel.open = true;
  const form = document.getElementById("expectation-edit");
  if (!form) return;
  const choice = form.elements.check_id;
  let field = form.elements.expected;
  if (Array.from(choice.options).some(option => /[\r\n]/.test(option.dataset.expected))) {
    const area = document.createElement("textarea");
    area.name = "expected";
    area.required = true;
    area.maxLength = 2000;
    area.rows = 3;
    area.value = choice.selectedOptions[0].dataset.expected;
    field.replaceWith(area);
    field = area;
  }
  const save = form.querySelector("button"), message = form.querySelector("[role=status]");
  const head = document.getElementById("step-head").value;
  const edits = new Map(), requests = new Map();
  function changed() {
    edits.set(choice.value,field.value);
    save.disabled = !field.value.trim() || field.value.trim() === choice.selectedOptions[0].dataset.expected;
  }
  choice.addEventListener("change", () => {
    field.value = edits.get(choice.value) ?? choice.selectedOptions[0].dataset.expected;
    message.textContent = "";
    changed();
  });
  field.addEventListener("input",changed);
  form.addEventListener("submit",async event => {
    event.preventDefault();
    if (save.disabled) return;
    const body = JSON.stringify({action:"change_expected",check_id:choice.value,
      expected:field.value.trim(),expected_head:head});
    if (!requests.has(body)) requests.set(body,window.crypto.randomUUID());
    save.disabled = choice.disabled = field.disabled = true;
    message.textContent = "저장 중…";
    try {
      const response = await aiqaRequest(form.action,{method:"POST",body,headers:{"Idempotency-Key":requests.get(body)}});
      if (response.ok) {
        const data = await response.json();
        message.textContent = "초안 v"+data.revision+"에 저장했습니다. 다시 녹화해야 합니다. ";
        const link = document.createElement("a");
        link.href = location.pathname+"?revision="+data.revision+"#expectations";
        link.textContent = "저장한 초안 확인";
        message.append(link);
        document.querySelectorAll("#step-edit input, #procedures button").forEach(el=>el.disabled=true);
        return;
      }
      message.textContent = response.status===409 ? "다른 곳에서 초안을 변경했습니다. 입력한 내용을 확인하고 새로고침하세요."
        : response.status===403 ? "수정 권한을 확인하세요." : "기대 조건과 변수 이름을 확인하세요.";
    } catch (_) {
      message.textContent = "저장 응답이 끊겼습니다. 같은 내용으로 다시 시도하세요.";
    }
    choice.disabled = field.disabled = false;
    changed();
  });
})();
