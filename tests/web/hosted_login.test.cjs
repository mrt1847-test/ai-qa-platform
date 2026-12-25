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
