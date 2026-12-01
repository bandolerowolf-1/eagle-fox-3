"""JavaScript que EAGLE FOX ejecuta en la pagina para rellenar o leer formularios de acceso.

Corre en el mundo aislado de la aplicacion (ApplicationWorld): los scripts de la propia pagina
no pueden ver las variables ni interceptar las funciones de estos fragmentos.
"""
from __future__ import annotations

import json

_COMMON = r"""
function vis(e){
  var r=e.getBoundingClientRect(), s=getComputedStyle(e);
  return r.width>0 && r.height>0 && s.visibility!=='hidden' && s.display!=='none' && !e.disabled && !e.readOnly;
}
var USER='input[type=text],input[type=email],input[type=tel],input:not([type])';
function passwords(){ return [].slice.call(document.querySelectorAll('input[type=password]')).filter(vis); }
function userBefore(pw, needValue){
  var scope=pw.form||document, found=null;
  [].slice.call(scope.querySelectorAll(USER)).filter(vis).forEach(function(c){
    if((c.compareDocumentPosition(pw)&Node.DOCUMENT_POSITION_FOLLOWING) && (!needValue||c.value)) found=c;
  });
  return found;
}
"""


def _js(s: str) -> str:
    return json.dumps(s, ensure_ascii=True)  # texto seguro para incrustar en JavaScript


def fill_script(origin: str, login: str, password: str) -> str:
    """Rellena usuario/contrasena. Devuelve JSON {"user":bool,"pass":bool}; no hace nada si cambio el origen."""
    return (
        "(function(expected,user,pass){" + _COMMON + r"""
  if(location.origin!==expected) return JSON.stringify({user:false,pass:false,moved:true});
  globalThis.__efFilled=[user,pass];
  function setv(e,v){ e.focus(); e.value=v;
    e.dispatchEvent(new Event('input',{bubbles:true})); e.dispatchEvent(new Event('change',{bubbles:true})); }
  var res={user:false,pass:false}, pws=passwords();
  if(pws.length){
    var pw=pws[0], u=userBefore(pw,false);
    if(u && user){ setv(u,user); res.user=true; }
    setv(pw,pass); res.pass=true;
  } else if(user){   // login en dos pasos: primero solo se pide el usuario
    var cand=[].slice.call(document.querySelectorAll(USER)).filter(vis)[0];
    if(cand){ setv(cand,user); res.user=true; }
  }
  return JSON.stringify(res);
})(""" + _js(origin) + "," + _js(login) + "," + _js(password) + ")"
    )


def read_script() -> str:
    """Lee lo que hay escrito en el formulario. Devuelve JSON o la cadena 'null' si no hay contrasena escrita."""
    return (
        "(function(){" + _COMMON + r"""
  var pws=passwords().filter(function(p){return p.value;});
  if(!pws.length) return 'null';
  var pw=pws[0], u=userBefore(pw,true);
  return JSON.stringify({url:location.href, origin:location.origin, login:u?u.value:'', password:pw.value});
})()"""
    )


def submit_hook_script(token_prefix: str) -> str:
    """Avisa a EAGLE FOX cuando envias un formulario con usuario y contrasena escritos a mano.

    El aviso viaja por console.log con un prefijo secreto (`token_prefix`) que solo conoce el mundo
    aislado de la aplicacion; BrowserPage lo intercepta y no llega a ningun registro.
    No avisa si los datos son los que acaba de rellenar KeePassXC, ni si no hay usuario.
    """
    return (
        "(function(prefix){" + _COMMON + r"""
  if(!/^https?:$/.test(location.protocol)) return;
  if(globalThis.__efHook) return; globalThis.__efHook=true;
  var lastKey='', lastAt=0;
  function grab(){
    var pws=passwords().filter(function(p){return p.value;});
    if(!pws.length) return;
    var pw=pws[0], u=userBefore(pw,true), login=u?u.value:'';
    if(!login) return;
    var f=globalThis.__efFilled;
    if(f && f[0]===login && f[1]===pw.value) return;      // lo acaba de rellenar KeePassXC
    var key=login+'\u0000'+pw.value, now=Date.now();
    if(key===lastKey && now-lastAt<3000) return;            // click + submit = un solo aviso
    lastKey=key; lastAt=now;
    console.log(prefix+JSON.stringify({url:location.href, origin:location.origin, login:login, password:pw.value}));
  }
  function submitter(t){
    for(var i=0;t && i<4;i++,t=t.parentNode){
      if((t.tagName==='BUTTON'||t.tagName==='INPUT') && (t.type==='submit'||t.type==='image')) return true;
    }
    return false;   // el boton del "ojito" (type=button) no cuenta
  }
  document.addEventListener('submit',grab,true);
  document.addEventListener('click',function(e){ if(submitter(e.target)) grab(); },true);
  document.addEventListener('keydown',function(e){ if(e.key==='Enter' && e.target && e.target.type==='password') grab(); },true);
})(""" + _js(token_prefix) + ")"
    )
