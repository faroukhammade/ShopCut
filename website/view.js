// Umschalter PC-Ansicht / Handy-Ansicht
(function(){
  var p=location.pathname.split('/').pop()||'index.html';
  var pair={'desktop.html':'mobile.html','mobile.html':'desktop.html','marken.html':'marken-mobile.html','marken-mobile.html':'marken.html'};
  var to=pair[p]; if(!to) return;
  var isPC=(p==='desktop.html'||p==='marken.html');
  function add(){
    var b=document.createElement('a');
    b.href=to; b.textContent=isPC?'📱 Handy-Ansicht':'💻 PC-Ansicht';
    b.style.cssText='position:fixed;left:16px;bottom:16px;z-index:99999;background:rgba(23,23,26,.92);color:#F4F4F5;border:1px solid #2A2A2F;border-radius:22px;padding:10px 16px;font:700 14px "DM Sans",system-ui,sans-serif;text-decoration:none;backdrop-filter:blur(8px);box-shadow:0 6px 20px rgba(0,0,0,.4)';
    b.onclick=function(){try{localStorage.setItem('sc_view',isPC?'handy':'pc');}catch(e){}};
    document.body.appendChild(b);
  }
  if(document.body) add(); else document.addEventListener('DOMContentLoaded',add);
})();
