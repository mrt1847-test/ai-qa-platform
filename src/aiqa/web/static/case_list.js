(function(){
  var all=document.getElementById('select-page');if(!all)return;
  var boxes=Array.from(document.querySelectorAll('input[name="selected"][type="checkbox"]'));
  var clear=document.getElementById('clear-selection'),count=document.getElementById('selection-count'),trial=document.getElementById('selected-trial');
  function update(){
    var chosen=boxes.filter(function(box){return box.checked;});
    document.getElementById('selection-bar').hidden = chosen.length === 0;
    count.textContent=chosen.length+'개 선택 · 현재 페이지';clear.disabled=chosen.length===0;all.checked=chosen.length>0&&chosen.length===boxes.length;all.indeterminate=chosen.length>0&&chosen.length<boxes.length;
    document.querySelectorAll('#bulk-clone input[type="submit"],#bulk-archive input[type="submit"]').forEach(function(button){button.disabled=chosen.length===0;});
    var regression=document.getElementById('selected-regression');
    if(regression){var allowed=chosen.length>=1&&chosen.length<=100;regression.setAttribute('aria-disabled',allowed?'false':'true');if(allowed){var query=new URLSearchParams();chosen.forEach(function(box){query.append('case_id',box.value);});regression.href=location.pathname.replace(/\/cases$/, '/execution-setup')+'?'+query.toString();}else regression.removeAttribute('href');}
    trial.setAttribute('aria-disabled',chosen.length!==1?'true':'false');
    var record=document.getElementById('selected-record');
    if(record){
      record.setAttribute('aria-disabled',chosen.length===1?'false':'true');
      if(chosen.length===1)record.href=location.pathname.replace(/\/cases$/, '/recordings/wizard')+'?case='+encodeURIComponent(chosen[0].value);
      else record.removeAttribute('href');
    }
    if(chosen.length===1){var base=location.pathname;trial.href=base+'/'+encodeURIComponent(chosen[0].value)+'/execution-setup';}else trial.removeAttribute('href');
  }
  boxes.forEach(function(box){box.checked=false;box.addEventListener('change',update);});
  all.addEventListener('change',function(){boxes.forEach(function(box){box.checked=all.checked;});update();});
  clear.addEventListener('click',function(){boxes.forEach(function(box){box.checked=false;});update();});
  window.addEventListener('pageshow',function(){boxes.forEach(function(box){box.checked=false;});update();});
  document.querySelectorAll('[data-copy]').forEach(button => button.addEventListener('click',async () => {
    const notice = document.getElementById('copy-notice');
    button.closest('[popover]').hidePopover();
    try {
      await navigator.clipboard.writeText(button.dataset.copy);
      notice.textContent = '전체 ID를 복사했습니다.';
    } catch (_) {
      notice.textContent = '복사하지 못했습니다. 전체 ID ' + button.dataset.copy;
    }
  }));
  update();
})();
