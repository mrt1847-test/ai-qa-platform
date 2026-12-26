const {test} = require('node:test');
const assert = require('node:assert/strict'), fs = require('node:fs'), vm = require('node:vm');

function setup(hosted = false) {
  const nodes = new Map();
  function node(name) {
    if (!nodes.has(name)) nodes.set(name, {
      value: '', type: 'password', dataset: {}, listeners: {}, options: [],
      setAttribute(k,v) { this[k] = v; },
      addEventListener(k, f) { this.listeners[k] = f; },
      add(option) { this.options.push(option); },
      dispatchEvent(e) { this.listeners[e.type]?.(e); }
    });
    return nodes.get(name);
  }
  const field = node('field');
  field.dataset.role = 'authoring';
  field.querySelector = node;
  const form = {action: '/ui/projects/p/settings', dataset: {project:'p', openaiChecks:'1'},
    elements:{namedItem:n => hosted && n === 'key-authoring' ? null : node(n)},
    querySelectorAll: () => [field]};
  node('provider-authoring').value = 'openai';
  node('endpoint-authoring').value = 'https://api.openai.com';
  node('timeout_seconds').value = '600';
  node('key-ref-authoring').value = 'ref:2';
  let opts, sent;
  const window = {aiqaRequest: async (url, request) => {sent = {url,...request};return {ok:true};},
    aiqaForms:{register:(_,o) => {opts=o;return {markSaved(){}};}}};
  vm.runInNewContext(fs.readFileSync('src/aiqa/web/static/settings_editor.js','utf8'),
    {document:{getElementById:id=>id==='project-settings'?form:node(id)},window});
  const change = () => field.dispatchEvent({type:'change'});
  return {node, field, change, opts, sent:()=>sent};
}
const ref = {project_id:'p',ref_id:'ref',revision:2};
const binding = {role:'authoring',model:'gpt-6-luna',endpoint:'https://api.openai.com',
  binding_id:'h1',revision_id:'rev1',revision:1,key_ref:ref};

test('auto-selected key alone is not a change and a model selection submits only metadata', async () => {
  const {node,field,change,opts,sent}=setup(true);
  assert.equal(opts.disableUnchanged,true);
  assert.equal(opts.read().roles[0].mode,'keep');
  node('choice-authoring').value='gpt-6-luna';change();
  const payload=opts.read();
  await opts.persist(payload,'bind-reference');
  assert.deepEqual(JSON.parse(sent().body).roles[0], {role:'authoring',mode:'bind_ref',
    endpoint:'https://api.openai.com',model:'gpt-6-luna',key_ref:ref});
  assert.equal(sent().headers['Idempotency-Key'],'bind-reference');
  opts.onSaved({lock_version:1,bindings:[binding]},payload);
  assert.equal(field.dataset.bindingId,'h1');
  assert.equal(node('[data-binding-ref-revision]').textContent,'rev1');
  assert.equal(node('[data-check-binding]').disabled,false);
  assert.equal(opts.read().roles[0].mode,'keep');
  node('choice-authoring').value='manual';node('model-authoring').value='configured-model';change();
  assert.equal(node('[data-check-binding]').disabled,true);
  const second=opts.read();
  assert.equal(second.roles[0].model,'configured-model');
  opts.onSaved({lock_version:2,bindings:[{...binding,model:'configured-model',revision_id:'rev2',revision:2}]},second);
  assert.equal(node('[data-binding-ref-revision]').textContent,'rev2');
  assert.match(node('[data-binding-status]').textContent,/configured-model/);
});

test('switching back to the registered key clears raw input and restores the saved state', () => {
  const {node,change,opts}=setup();
  const picker=node('key-ref-authoring'), raw=node('key-authoring');
  picker.value='new';change();raw.value='synthetic-unsent-key';raw.type='text';
  assert.equal(opts.read().roles[0].mode,'replace');
  picker.value='ref:2';change();
  assert.equal(raw.value,'');assert.equal(raw.type,'password');
  assert.equal(node('[data-secret-entry]').hidden,true);
  assert.equal(JSON.stringify(opts.read()).includes('synthetic-unsent-key'),false);
  assert.equal(opts.read().roles[0].mode,'keep');
});
