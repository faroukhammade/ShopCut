(function(){
  var css = "";
  [400,500,600,700].forEach(function(w){
    css += "@font-face{font-family:'DM Sans';font-weight:"+w+";src:url(dm-sans-latin-"+w+"-normal.woff2) format('woff2');}";
    css += "@font-face{font-family:'DM Sans';font-weight:"+w+";src:url(dm-sans-latin-ext-"+w+"-normal.woff2) format('woff2');unicode-range:U+0100-024F,U+1E00-1EFF;}";
  });
  var st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
  window.DCLogic = function(props){ this.props = props || {}; this.state = {}; };
  DCLogic.prototype.setState = function(o){ Object.assign(this.state, o); };
  function lookup(scope, path){
    path = path.trim();
    if (path === 'true') return true; if (path === 'false') return false;
    if (/^-?\d+(\.\d+)?$/.test(path)) return Number(path);
    var parts = path.split('.'), v = scope;
    for (var i=0;i<parts.length;i++){ if (v == null) return undefined; v = v[parts[i]]; }
    return v;
  }
  function interp(str, scope){
    return str.replace(/\{\{([^}]+)\}\}/g, function(_, p){ var v = lookup(scope, p); return v == null ? '' : String(v); });
  }
  function render(node, scope, out){
    if (node.nodeType === 3){ out.appendChild(document.createTextNode(interp(node.nodeValue, scope))); return; }
    if (node.nodeType !== 1) return;
    var tag = node.tagName.toLowerCase();
    if (tag === 'helmet'){ Array.from(node.childNodes).forEach(function(c){ if (c.nodeType===1) document.head.appendChild(c.cloneNode(true)); }); return; }
    if (tag === 'sc-for'){
      var m = (node.getAttribute('list')||'').match(/\{\{([^}]+)\}\}/);
      var list = m ? lookup(scope, m[1]) : [];
      var as = node.getAttribute('as') || 'item';
      (list||[]).forEach(function(item, i){
        var s = Object.assign({}, scope); s[as] = item; s.$index = i;
        Array.from(node.childNodes).forEach(function(c){ render(c, s, out); });
      });
      return;
    }
    if (tag === 'sc-if'){
      var m2 = (node.getAttribute('value')||'').match(/\{\{([^}]+)\}\}/);
      if (m2 && lookup(scope, m2[1])) Array.from(node.childNodes).forEach(function(c){ render(c, scope, out); });
      return;
    }
    var el = document.createElementNS(node.namespaceURI, node.localName);
    Array.from(node.attributes).forEach(function(a){
      if (/^on/i.test(a.name)) return;
      if (/^hint-/.test(a.name)) return;
      el.setAttribute(a.name, interp(a.value, scope));
    });
    Array.from(node.childNodes).forEach(function(c){ render(c, scope, el); });
    out.appendChild(el);
  }
  document.addEventListener('DOMContentLoaded', function(){
    var sc = document.querySelector('script[data-dc-script]');
    (0, eval)(sc.textContent + "\nwindow.__Comp = Component;");
    var inst = new window.__Comp({});
    var vals = inst.renderVals();
    var x = document.querySelector('x-dc');
    var frag = document.createElement('div');
    Array.from(x.childNodes).forEach(function(c){ render(c, vals, frag); });
    x.replaceWith.apply(x, Array.from(frag.childNodes));
    document.fonts.ready.then(function(){ window.__ready = true; });
  });
})();
