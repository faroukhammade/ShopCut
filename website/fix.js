(function(){
  var seen=new WeakSet();
  function stopOthers(keep){document.querySelectorAll('video').forEach(function(v){if(v!==keep&&!v.muted){v.pause();}});}
  function setup(){
    document.querySelectorAll('video').forEach(function(v){
      if(seen.has(v)||v.closest('x-dc')) return; seen.add(v);
      var lab=v.getAttribute('aria-label')||'';
      if(/^Fertiges Video \d/.test(lab)){
        v.removeAttribute('autoplay'); v.autoplay=false; v.pause(); v.muted=false; v.loop=false; v.preload='metadata';
        var box=v.parentElement; box.style.cursor='pointer';
        var b=document.createElement('div');
        b.setAttribute('role','button'); b.setAttribute('aria-label','Video abspielen');
        b.style.cssText='position:absolute;left:50%;top:50%;width:40px;height:40px;margin:-20px 0 0 -20px;border-radius:50%;background:rgba(12,12,14,.72);border:2px solid #22C97A;display:flex;align-items:center;justify-content:center;pointer-events:none';
        b.innerHTML='<svg width="16" height="16" viewBox="0 0 24 24"><path d="M7 4v16l13-8z" fill="#fff"/></svg>';
        box.appendChild(b);
        function upd(){b.style.display=v.paused?'flex':'none';}
        box.addEventListener('click',function(){ if(v.paused){stopOthers(v); v.muted=false; v.play();} else v.pause(); });
        v.addEventListener('play',upd); v.addEventListener('pause',upd); v.addEventListener('ended',upd); upd();
      } else if(v.hasAttribute('autoplay')||v.autoplay){
        v.classList.add('amb'); v.muted=true; v.defaultMuted=true; v.volume=0; v.setAttribute('muted','');
        v.addEventListener('volumechange',function(){ if(!v.muted){v.muted=true;} });
        v.addEventListener('play',function(){ v.muted=true; });
        var p=v.play(); if(p&&p.catch)p.catch(function(){});
      } else {
        v.addEventListener('play',function(){ if(!v.muted) stopOthers(v); });
      }
    });
  }
  setInterval(function(){document.querySelectorAll('video.amb').forEach(function(v){if(!v.muted)v.muted=true; if(v.paused){var p=v.play(); if(p&&p.catch)p.catch(function(){});}});},400);
  new MutationObserver(setup).observe(document.documentElement,{childList:true,subtree:true});
  document.addEventListener('DOMContentLoaded',function(){setTimeout(setup,0);});
})();
