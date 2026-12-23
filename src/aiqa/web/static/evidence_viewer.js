(function () {
  var root = document.getElementById("evidence-viewer");
  if (!root) {
    return;
  }
  var params = new URLSearchParams(window.location.search);
  var actions = Array.prototype.slice.call(root.querySelectorAll("[data-action]"));
  var fullscreenActive=false;
  function fullscreenState(open){fullscreenActive=open;root.setAttribute('data-fullscreen',String(open));root.querySelectorAll('[data-view-mode="full"]').forEach(function(link){link.textContent=open?'전체보기 닫기':'전체보기';link.setAttribute('aria-expanded',String(open));});}

  function show(actionId) {
    actions.forEach(function (node) {
      node.hidden = node.getAttribute("data-action") !== actionId;
    });
    root.setAttribute("data-action-id", actionId);
    root.querySelectorAll('[data-jump]').forEach(function (button) {
      if (button.dataset.jump === actionId) button.setAttribute('aria-current', 'step');
      else button.removeAttribute('aria-current');
    });
    if(!params.has('entry')){params.set("action_id", actionId);window.history.replaceState(null, "", window.location.pathname + "?" + params.toString());}
    document.querySelectorAll("[data-timeline-action]").forEach(function (link) {
      if (link.getAttribute("data-timeline-action") === actionId) {
        link.setAttribute("aria-current", "step");
      } else {
        link.removeAttribute("aria-current");
      }
    });
    var timelineRoot = document.getElementById("recording-timeline-root");
    if (timelineRoot) {
      timelineRoot.setAttribute("data-action-id", actionId);
    }
  }

  root.querySelectorAll('[data-jump]').forEach(function (button) {
    button.addEventListener('click', function () { show(button.dataset.jump); });
  });
  root.querySelectorAll('[data-annotations]').forEach(function (input) {
    input.addEventListener('change', function () { root.dataset.marks = input.checked ? 'on' : 'off'; });
  });
  root.addEventListener("keydown", function (event) {
    if(event.key==='Escape'&&fullscreenActive&&document.fullscreenElement!==root){fullscreenState(false);return;}
    if(event.target.closest('input,textarea,select,[contenteditable="true"]'))return;
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") {
      return;
    }
    var current = root.getAttribute("data-action-id");
    var index = -1;
    actions.forEach(function (node, position) {
      if (node.getAttribute("data-action") === current) {
        index = position;
      }
    });
    var next = event.key === "ArrowRight" ? index + 1 : index - 1;
    if (next < 0 || next >= actions.length) {
      return;
    }
    event.preventDefault();
    show(actions[next].getAttribute("data-action"));
  });

  function resizeImage(img, mode) {
    if (mode === 'fit') {
      img.style.width = '';
      img.style.maxWidth = img.style.maxHeight = '100%';
    } else if (img.naturalWidth) {
      img.style.maxWidth = img.style.maxHeight = 'none';
      img.style.width = Math.round(img.naturalWidth * (mode === 'zoom' ? 1.5 : 1)) + 'px';
    }
  }

  root.querySelectorAll("[data-view-mode]").forEach(function (link) {
    link.addEventListener("click", function (event) {
      event.preventDefault();
      var mode=link.getAttribute('data-view-mode');
      var note=root.querySelector('[data-view-note]');
      // Fullscreen changes the available space, not the selected image scale.
      if(mode==='full'){
        if(fullscreenActive||document.fullscreenElement===root){
          fullscreenState(false);
          if(document.fullscreenElement===root&&document.exitFullscreen)Promise.resolve(document.exitFullscreen()).catch(function(){fullscreenState(document.fullscreenElement===root);if(note)note.textContent='전체보기 상태를 다시 확인하세요.';});
          else if(note)note.textContent='';
        }else{
          fullscreenState(true);
          if(root.requestFullscreen)Promise.resolve(root.requestFullscreen()).catch(function(){if(note)note.textContent='브라우저 안에서 전체보기 중 · Esc로 닫기';});
          else if(note)note.textContent='브라우저 안에서 전체보기 중 · Esc로 닫기';
        }
        return;
      }
      root.setAttribute("data-view", mode);
      root.querySelectorAll('[data-view-mode]').forEach(function(item){if(item===link)item.setAttribute('aria-current','true');else item.removeAttribute('aria-current');});
      root.querySelectorAll('img').forEach(function(img){
        resizeImage(img,mode);
      });
      if(note)note.textContent=mode==='pan'?'이미지 영역을 끌거나 스크롤해 이동하세요.':mode==='hundred'?'원본 크기 100%':mode==='zoom'?'원본 크기 150%':mode==='fit'?'영역에 맞춘 크기':'';
    });
  });
  root.addEventListener('fullscreenchange',function(){fullscreenState(document.fullscreenElement===root);});
  if(document.addEventListener)document.addEventListener('fullscreenchange',function(){fullscreenState(document.fullscreenElement===root);});
  var steps = { previous: -1, next: 1 };
  root.querySelectorAll("[data-step]").forEach(function (link) {
    link.addEventListener("click", function (event) {
      var name = link.getAttribute("data-step");
      if (name === "first-failure") {
        event.preventDefault();
        var failure = root.getAttribute("data-first-failure");
        if (failure) {
          show(failure);
        }
        return;
      }
      if (!(name in steps)) {
        return;
      }
      event.preventDefault();
      var current = root.getAttribute("data-action-id");
      var index = -1;
      actions.forEach(function (node, position) {
        if (node.getAttribute("data-action") === current) {
          index = position;
        }
      });
      var next = index + steps[name];
      if (next < 0 || next >= actions.length) {
        return;
      }
      show(actions[next].getAttribute("data-action"));
    });
  });
  function annotate(viewport, img) {
    const layer = viewport.querySelector('canvas[data-marks]');
    if (!layer) return;
    const figure = viewport.closest('figure');
    const save = figure.querySelector('[data-save-marked]');
    const marks = JSON.parse(layer.dataset.marks);
    function paint(ctx, w, h) {
      const unit = Math.max(1, Math.min(w,h) / 320);
      let drawn = 0;
      ctx.lineCap = ctx.lineJoin = 'round';
      for (const mark of marks) {
        if (!mark.normalized && (mark.size[0] !== w || mark.size[1] !== h)) continue;
        const box = mark.kind === 'box';
        const color = box ? '#007562' : mark.confirmed ? '#df3321' : '#82530b';
        ctx.setLineDash(!box && !mark.confirmed ? [5*unit,4*unit] : []);
        ctx.beginPath();
        let label;
        if (box) {
          const [l,t,r,b] = mark.bounds.map((n,i) => n*(i%2 ? h : w)/mark.size[i%2]);
          ctx.rect(l,t,r-l,b-t);
          label = [Math.min(w-10*unit, Math.max(10*unit,l)), Math.max(10*unit,t)];
        } else {
          const {x,y,x2,y2} = mark;
          ctx.arc(x,y,10*unit,0,2*Math.PI);
          if (mark.kind === 'swipe') {
            const theta = Math.atan2(y2-y,x2-x);
            const length = Math.min(17*unit, Math.hypot(x2-x,y2-y)*0.45);
            ctx.moveTo(x,y);
            ctx.lineTo(x2,y2);
            for (const angle of [theta-.55,theta+.55]) {
              ctx.moveTo(x2,y2);
              ctx.lineTo(x2-length*Math.cos(angle),y2-length*Math.sin(angle));
            }
          }
        }
        ctx.lineWidth = 5*unit;
        ctx.strokeStyle = 'white';
        ctx.stroke();
        ctx.lineWidth = 2.7*unit;
        ctx.strokeStyle = color;
        ctx.stroke();
        ctx.fillStyle = color;
        ctx.beginPath();
        if (label) {
          ctx.arc(...label,10*unit,0,2*Math.PI);
          ctx.fill();
          ctx.fillStyle = 'white';
          ctx.font = 'bold '+12*unit+'px sans-serif';
          ctx.textAlign = 'center';
          ctx.textBaseline = 'middle';
          ctx.fillText(String(mark.index), ...label);
        } else {
          ctx.arc(mark.x,mark.y,2.5*unit,0,2*Math.PI);
          ctx.fill();
        }
        drawn++;
      }
      return drawn;
    }
    function render() {
      const w = img.naturalWidth, h = img.naturalHeight;
      if (!w || !h || w*h > 16000000) return;
      layer.width = w;
      layer.height = h;
      const count = paint(layer.getContext('2d'),w,h);
      save.hidden = !count;
      if (count !== marks.length) {
        const note = document.createElement('span');
        note.textContent = '화면 크기가 달라 일부 표시를 생략했습니다.';
        figure.querySelector('figcaption').appendChild(note);
      }
    }
    img.addEventListener('load',render);
    if (img.complete) render();
    save.addEventListener('click',function () {
      const output = document.createElement('canvas');
      output.width = layer.width;
      output.height = layer.height;
      const ctx = output.getContext('2d');
      ctx.drawImage(img,0,0);
      ctx.drawImage(layer,0,0);
      output.toBlob(function (blob) {
        if (!blob) return;
        const link = document.createElement('a');
        link.download = figure.dataset.artifact + '-' + figure.dataset.role + '-marked.png';
        link.href = URL.createObjectURL(blob);
        link.click();
        setTimeout(function () { URL.revokeObjectURL(link.href); },30000);
      });
    });
  }
  root.querySelectorAll('.capture-viewport').forEach(function(viewport){
    var drag=null;
    viewport.addEventListener('pointerdown',function(event){if(root.dataset.view!=='pan')return;drag={x:event.clientX,y:event.clientY,left:viewport.scrollLeft,top:viewport.scrollTop};viewport.setPointerCapture(event.pointerId);event.preventDefault();});
    viewport.addEventListener('pointermove',function(event){if(!drag)return;viewport.scrollLeft=drag.left+drag.x-event.clientX;viewport.scrollTop=drag.top+drag.y-event.clientY;});
    ['pointerup','pointercancel','lostpointercapture'].forEach(function(name){viewport.addEventListener(name,function(){drag=null;});});
    var img=viewport.querySelector('img');
    if (!img) return;
    img.addEventListener('error',function(){var reason=document.createElement('p');reason.textContent='이 캡처를 불러오지 못했습니다. 보관 상태와 연결을 확인하세요.';viewport.replaceChildren(reason);});
    img.addEventListener('load',function(){resizeImage(img,root.dataset.view);});
    annotate(viewport,img);
  });
})();
