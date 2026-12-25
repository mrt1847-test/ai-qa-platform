const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
function helpers(){const c={window:{},document:{getElementById:()=>null}};vm.runInNewContext(fs.readFileSync('src/aiqa/web/static/recording_check_bindings.js','utf8'),c);return c.window.aiqaCheckBindings;}
function context(){return {source_manifest:{id:'m1',hash:'hash1'},input_case_version_id:'v1',source_content_hash:'content',native_source_hash:'native',android_package:'com.example.app',logical_steps:[{id:'s1'},{id:'s2'}],actions:[{id:'a1',ordinal:1,kind:'tap'},{id:'a2',ordinal:2,kind:'key'},{id:'a3',ordinal:3,kind:'tap'}]};}
test('payload pins source and maps logical steps to explicit later native actions',()=>{const h=helpers();const p=h.payload(context(),[{step_id:'s1',after_action_id:'a2'},{step_id:'s2',after_action_id:'a3'}],[{check_id:'c1',resource_id:'com.example.app:id/query'}]);assert.equal(p.expected_manifest_id,'m1');assert.equal(p.step_boundaries[0].after_action_id,'a2');assert.equal(p.check_targets[0].resource_id,'com.example.app:id/query');});
test('boundary reversal and another package resource are rejected before saving',()=>{const h=helpers();assert.throws(()=>h.payload(context(),[{step_id:'s1',after_action_id:'a3'},{step_id:'s2',after_action_id:'a1'}],[]));assert.throws(()=>h.payload(context(),[],[{check_id:'c1',resource_id:'other.app:id/query'}]));});
test('conflict reapply requires identical immutable input and native bytes',()=>{const h=helpers(),a=context(),b=context();assert.equal(h.compatible(a,b),true);b.native_source_hash='different-coordinates-same-IDs';assert.equal(h.compatible(a,b),false);b.native_source_hash=a.native_source_hash;b.input_case_version_id='newversion';assert.equal(h.compatible(a,b),false);});

test('product scope survives save and cannot reference another app or a blank target',()=>{
  const h=helpers(), prefix='com.example.app:id/';
  const product={field:'price',container_id:prefix+'card',identity_id:prefix+'sku',identity:'A',ready_id:prefix+'status'};
  const target={resource_id:prefix+'price',check_id:'c1',product};
  assert.deepEqual(JSON.parse(JSON.stringify(h.payload(context(),[],[target]).check_targets)),[target]);
  assert.throws(()=>h.payload(context(),[],[{...target,resource_id:''}]));
  assert.throws(()=>h.payload(context(),[],[{...target,product:{...product,identity_id:'other:id/id'}}]));
});
