const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
test('gesture and assertion marks align to original pixels and export separately',()=>{
  const ops=[],paint=new Proxy({}, {get:(_,op)=>(...args)=>ops.push([op,...args])});
  const marks=[
    {size:[320,640],kind:'tap',x:55,y:61,confirmed:true},
    {size:[320,640],kind:'swipe',x:44,y:380,x2:60,y2:27,confirmed:false},
    {size:[1000,1000],kind:'box',bounds:[100,250,600,500],index:1,normalized:true},
    {size:[320,640],kind:'box',bounds:[15,33,88,77],index:2},
    {size:[750,990],kind:'tap',x:12,y:14,confirmed:true}
  ];
  const layer={dataset:{marks:JSON.stringify(marks)},getContext:()=>paint};
  const img={complete:true,naturalWidth:320,naturalHeight:640,addEventListener(){}};
  const save={hidden:true,addEventListener(type,fn){this[type]=fn;}};
  let mismatch='',downloaded='';
  const figure={dataset:{role:'before',artifact:'raw-id'},querySelector:s=>s==='figcaption'?
    {appendChild(node){mismatch=node.textContent;}}:save};
  const viewport={addEventListener(){},closest:()=>figure,querySelector:s=>s==='img'?img:layer};
  const toggle={checked:true,addEventListener(type,fn){this[type]=fn;}};
  const root={dataset:{view:'fit'},addEventListener(){},querySelectorAll:s=>s==='.capture-viewport'?[viewport]:s==='[data-annotations]'?[toggle]:[]};
  const document={getElementById:()=>root,createElement:tag=>tag==='canvas'?
    {getContext:()=>paint,toBlob:fn=>fn('blob')}:{click(){downloaded=this.download;}}};
  vm.runInNewContext(fs.readFileSync('src/aiqa/web/static/evidence_viewer.js','utf8'),
    {document,window:{location:{search:''}},URLSearchParams,URL:{createObjectURL:()=>'local'},setTimeout(){}});
  assert.deepEqual([layer.width,layer.height],[320,640]);
  assert.ok(ops.some(op=>op[0]==='arc'&&op[1]===55&&op[2]===61));
  assert.ok(ops.some(op=>op[0]==='lineTo'&&op[1]===60&&op[2]===27));
  assert.deepEqual(ops.filter(op=>op[0]==='rect'),[['rect',32,160,160,160],['rect',15,33,73,44]]);
  assert.match(mismatch,/크기가 달라/);
  assert.equal(save.hidden,false);
  toggle.checked=false;toggle.change();assert.equal(root.dataset.marks,'off');
  save.click();
  assert.deepEqual(ops.filter(op=>op[0]==='drawImage').map(op=>op[1]),[img,layer]);
  assert.equal(downloaded,'raw-id-before-marked.png');
});
for(const promised of [true,false])test('fullscreen provides explicit exit with promise='+promised,async()=>{
 let click,requests=0,exits=0;const listeners={};
 const full={textContent:'전체보기',getAttribute:()=> 'full',setAttribute(){},removeAttribute(){},addEventListener:(name,fn)=>{click=fn;}};
 const doc={fullscreenElement:null,getElementById:()=>root,exitFullscreen:()=>{exits++;doc.fullscreenElement=null;return promised?Promise.resolve():undefined;}};
 const root={dataset:{},setAttribute(){},getAttribute:()=>'',querySelector:()=>({textContent:''}),querySelectorAll:selector=>selector==='[data-view-mode]'||selector==='[data-view-mode="full"]'?[full]:[],addEventListener:(name,fn)=>listeners[name]=fn,requestFullscreen:()=>{requests++;doc.fullscreenElement=root;return promised?Promise.resolve():undefined;}};
 const ctx={document:doc,window:{location:{search:'',pathname:'/evidence'},history:{replaceState(){}}},URLSearchParams};
 vm.runInNewContext(fs.readFileSync('src/aiqa/web/static/evidence_viewer.js','utf8'),ctx);
 click({preventDefault(){}});await Promise.resolve();if(listeners.fullscreenchange)listeners.fullscreenchange();
 assert.equal(requests,1);assert.equal(full.textContent,'전체보기 닫기');click({preventDefault(){}});await Promise.resolve();assert.equal(exits,1);
});

function viewer({rejectFullscreen=false}={}) {
 const listeners={},note={textContent:''},image={naturalWidth:1080,width:1080,style:{},addEventListener(name,fn){this[name]=fn;}};
 const viewport={addEventListener(){},querySelector:s=>s==='img'?image:null};
 const buttons=['fit','hundred','zoom','pan','full'].map(mode=>({
  textContent:mode,attrs:{'data-view-mode':mode,...(mode==='fit'?{'aria-current':'true'}:{})},
  getAttribute(name){return this.attrs[name];},setAttribute(name,value){this.attrs[name]=value;},
  removeAttribute(name){delete this.attrs[name];},addEventListener(name,fn){this[name]=fn;}
 }));
 const root={dataset:{view:'fit'},getAttribute(name){return name==='data-view'?this.dataset.view:'';},
  setAttribute(name,value){if(name==='data-view')this.dataset.view=value;},querySelector:()=>note,
  querySelectorAll:selector=>selector==='[data-view-mode]'?buttons:selector==='[data-view-mode="full"]'?[buttons[4]]:selector==='img'?[image]:selector==='.capture-viewport'?[viewport]:[],
  addEventListener(name,fn){listeners[name]=fn;},requestFullscreen(){
   if(rejectFullscreen)return Promise.reject(new Error('unavailable'));
   doc.fullscreenElement=root;return Promise.resolve();
  }};
 const doc={fullscreenElement:null,getElementById:()=>root,exitFullscreen(){doc.fullscreenElement=null;return Promise.resolve();}};
 vm.runInNewContext(fs.readFileSync('src/aiqa/web/static/evidence_viewer.js','utf8'),
  {document:doc,window:{location:{search:'',pathname:'/evidence'},history:{replaceState(){}}},URLSearchParams});
 return {root,doc,image,buttons,note,listeners,async click(mode){buttons.find(b=>b.attrs['data-view-mode']===mode).click({preventDefault(){}});await new Promise(setImmediate);}};
}
test('zoom survives a step whose plain screenshot loads later',async()=>{
 const v=viewer();
 v.image.naturalWidth=0;
 await v.click('zoom');
 assert.equal(v.image.style.width,undefined);
 v.image.naturalWidth=320;
 v.image.load();
 assert.equal(v.image.style.width,'480px');
});
test('fullscreen keeps fitted portrait images and the selected image mode',async()=>{
 const v=viewer();await v.click('full');
 assert.equal(v.root.dataset.view,'fit');assert.equal(v.image.style.width,undefined);
 assert.equal(v.buttons[0].attrs['aria-current'],'true');assert.equal(v.buttons[4].attrs['aria-current'],undefined);
 assert.equal(v.buttons[4].attrs['aria-expanded'],'true');
 v.doc.fullscreenElement=null;v.listeners.fullscreenchange();
 assert.equal(v.buttons[4].attrs['aria-expanded'],'false');assert.equal(v.root.dataset.view,'fit');
 await v.click('zoom');assert.equal(v.image.style.width,'1620px');
 await v.click('full');assert.equal(v.root.dataset.view,'zoom');assert.equal(v.image.style.width,'1620px');
 await v.click('fit');assert.equal(v.image.style.maxHeight,'100%');assert.equal(v.image.style.width,'');
});
test('unsupported native fullscreen falls back to an in-page view and can close',async()=>{
 const v=viewer({rejectFullscreen:true});await v.click('full');
 assert.equal(v.root.dataset.view,'fit');assert.equal(v.buttons[4].attrs['aria-expanded'],'true');
 assert.match(v.note.textContent,/브라우저 안에서 전체보기/);
 await v.click('full');assert.equal(v.buttons[4].attrs['aria-expanded'],'false');
});
