const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../../src/aiqa/web/static/pc_availability.js'), 'utf8');

function fixture() {
  const events = {}, timers = [], calls = [], actions = {};
  const addEventListener = (name, fn) => (events[name] ??= []).push(fn);
  const fields = {worker_id: {value: 'worker'}, purpose: {value: 'recording'}, issued_code: {}};
  const form = {
    elements: {namedItem: name => fields[name]},
    addEventListener() {},
    querySelector(selector) {
      return actions[selector] ??= {listeners: [], addEventListener(_, fn) {this.listeners.push(fn);}};
    }
  };
  const root = {dataset: {project: 'project'}, querySelector: () => form};
  const document = {hidden: false, addEventListener,
    querySelectorAll: selector => selector === '[data-pc-registration]' ? [root] : []};
  const window = {addEventListener, setInterval: fn => timers.push(fn),
    aiqaRequest: async url => {
      calls.push(url);
      return {ok: true, json: async () => ({code: 'synthetic'})};
    }};
  const context = vm.createContext({window, document, AbortSignal, fetch: async url => {
    calls.push(url);
    return {ok: true, json: async () => ({resources: [{resource_id: 'device'}]})};
  }});
  vm.runInContext(script, context);
  vm.runInContext(script, context);
  const fire = name => Promise.all((events[name] || []).map(fn => fn()));
  return {window, document, calls, timers, actions, fire};
}

test('one pending registration even on duplicate scripts and double click', async () => {
  const {actions, fire, calls} = fixture();
  await fire('DOMContentLoaded');
  const issue = actions['[data-pc-action="issue"]'];
  assert.equal(issue.listeners.length, 1);
  await Promise.all([issue.listeners[0](), issue.listeners[0]()]);
  assert.equal(calls.length, 1);
  assert.equal(issue.disabled, false);
});

test('hidden pages stop polling and refresh once on return', async () => {
  const {window, document, timers, calls, fire} = fixture();
  const sizes = [];
  document.hidden = true;
  window.aiqaPcAvailability.watch('project', rows => sizes.push(rows.size), {pauseWhenHidden: true});
  await timers[0]();
  assert.equal(calls.length, 0);
  document.hidden = false;
  await Promise.all([fire('visibilitychange'), fire('focus')]);
  assert.equal(calls.length, 1);
  assert.equal(sizes.at(-1), 1);
  document.hidden = true;
  await fire('visibilitychange');
  assert.equal(sizes.at(-1), 0);
});
