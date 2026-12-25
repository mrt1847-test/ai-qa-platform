const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

test('expired hosted session returns to login without requesting a local owner nonce', async () => {
  const paths = [], navigations = [];
  const document = new EventTarget();
  document.querySelector = selector => selector === 'meta[name="aiqa-login"]' ? {} : null;
  const window = {location: {origin: 'https://qa.test', assign: url => navigations.push(url)}};
  const fetch = async path => {
    paths.push(path);
    return {ok: false, status: 401};
  };
  vm.runInNewContext(fs.readFileSync('src/aiqa/web/static/api.js','utf8'), {window, document, fetch});
  await assert.rejects(window.aiqaOpenProject('project', '/ui/projects/project/overview'), /Login required/);
  assert.deepEqual(paths, ['/api/v1/session/csrf']);
  assert.deepEqual(navigations, ['/ui/login']);
});

test('same hosted project links load directly while edits still require a session token', async () => {
  const id = '00000000-0000-4000-8000-000000000001';
  const base = '/ui/projects/' + id;
  const paths = [], navigations = [];
  const document = new EventTarget();
  document.querySelector = selector => selector === 'meta[name="aiqa-login"]' ? {} : null;
  const window = {location: {origin: 'https://qa.test', pathname: base + '/cases', assign: url => navigations.push(url)}};
  const fetch = async (path, options) => {
    paths.push(path);
    if (path === '/api/v1/session/csrf') {
      return {ok: true, json: async () => ({project_id: id, csrf_token: 'test-token'})};
    }
    assert.equal(options.headers['X-CSRF-Token'], 'test-token');
    return {ok: true, status: 200};
  };
  vm.runInNewContext(fs.readFileSync('src/aiqa/web/static/api.js','utf8'), {window, document, fetch, URL});
  await window.aiqaOpenProject(id, base + '/overview');
  assert.deepEqual(navigations, [base + '/overview']);
  assert.deepEqual(paths, []);
  await window.aiqaRequest('/api/v1/projects/' + id + '/cases', {method: 'POST', headers: {'Idempotency-Key': 'test'}});
  assert.deepEqual(paths, ['/api/v1/session/csrf', '/api/v1/projects/' + id + '/cases']);
});

test('changing hosted projects still verifies the session scope', async () => {
  const paths = [];
  const document = new EventTarget();
  document.querySelector = selector => selector === 'meta[name="aiqa-login"]' ? {} : null;
  const window = {location: {origin: 'https://qa.test', pathname: '/ui/projects/a/cases', assign: assert.fail}};
  const fetch = async path => {
    paths.push(path);
    return {ok: true, json: async () => ({project_id: 'a', csrf_token: 'test-token'})};
  };
  vm.runInNewContext(fs.readFileSync('src/aiqa/web/static/api.js','utf8'), {window, document, fetch, URL});
  await assert.rejects(window.aiqaOpenProject('b', '/ui/projects/b/overview'), /Project session unavailable/);
  assert.deepEqual(paths, ['/api/v1/session/csrf']);
});
