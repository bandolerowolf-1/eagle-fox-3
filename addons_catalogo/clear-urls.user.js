// ==UserScript==
// @name        Clear URLs
// @description Quita parametros de rastreo (utm_*, fbclid, gclid...) de la barra de direcciones y de los enlaces.
// @run-at      document-start
// ==/UserScript==

var TRACKING = /^(utm_[a-z_]+|fbclid|gclid|dclid|gbraid|wbraid|msclkid|yclid|mc_eid|mc_cid|igshid|_hsenc|_hsmi|mkt_tok|vero_id|spm)$/i;

function clean(href) {
  try {
    var u = new URL(href, location.href);
    var changed = false;
    Array.from(u.searchParams.keys()).forEach(function (k) {
      if (TRACKING.test(k)) { u.searchParams.delete(k); changed = true; }
    });
    return changed ? u.toString() : null;
  } catch (e) { return null; }
}

// 1) la pagina actual
var now = clean(location.href);
if (now) {
  try { history.replaceState(history.state, "", now); } catch (e) { /* pagina especial: se ignora */ }
}

// 2) los enlaces, justo antes de hacer clic (sin tocar la pagina hasta ese momento)
document.addEventListener("mousedown", function (ev) {
  var a = ev.target && ev.target.closest ? ev.target.closest("a[href]") : null;
  if (!a) { return; }
  var c = clean(a.href);
  if (c) { a.href = c; }
}, true);
