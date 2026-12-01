let RC_ON = false, RC_SEQ = 0, RC_TIMER = null, PREV_CH = null;
function openRcModal(){ document.getElementById('rcModalBg').style.display = 'flex'; }
function closeRcModal(){ document.getElementById('rcModalBg').style.display = 'none'; }
async function toggleRc(){
  const info = document.getElementById('rcInfo'), btn = document.getElementById('btnRcToggle'), topBtn = document.getElementById('btnRc');
  if(!RC_ON){
    const r = await fetch('/api/rc/start'); const d = await r.json();
    if(d.ok){
      RC_ON = true; btn.textContent = 'Apagar Control Remoto'; btn.className = 'btn-danger';
      topBtn.style.borderColor = '#22c55e'; topBtn.style.color = '#4ade80';
      info.innerHTML = '<b>Activo (Puerto ' + d.port + ')</b><br>IP: ' + (d.ips||[]).join(' / ') + '<br>Usuario: ' + d.user + ' | Pass: ' + d.pass;
      syncRcState(); RC_TIMER = setInterval(pollRc, 500);
    } else info.textContent = 'Error: ' + (d.error || '');
  } else {
    await fetch('/api/rc/stop'); RC_ON = false; clearInterval(RC_TIMER);
    btn.textContent = 'Activar Control Remoto'; btn.className = 'btn-primary';
    topBtn.style.borderColor = ''; topBtn.style.color = ''; info.textContent = 'Control remoto apagado.';
  }
}
async function syncRcState(){
  if(!RC_ON) return;
  const v = document.getElementById('video');
  await fetch('/api/rc/state', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({
    title: CURRENT ? CURRENT.name : 'EAGLE FOX IPTV', channel_no: CURRENT ? CURRENT.chno : 1,
    volume: Math.round(v.volume*100), muted: v.muted, paused: v.paused, playing: !!CURRENT
  })}).catch(()=>{});
}
async function pollRc(){
  if(!RC_ON) return;
  try{
    const r = await fetch('/api/rc/poll?after=' + RC_SEQ); const d = await r.json();
    if(typeof d.last === 'number') RC_SEQ = d.last;
    for(const c of (d.cmds || [])) execRcCmd(c);
  }catch(e){}
}
function execRcCmd(c){
  const v = document.getElementById('video'), idx = CURRENT ? STATE.channels.findIndex(x => x.url === CURRENT.url) : -1;
  if(c.act === 'chup' && STATE.channels.length) playChannel(STATE.channels[(idx + 1) % STATE.channels.length]);
  else if(c.act === 'chdn' && STATE.channels.length) playChannel(STATE.channels[(idx - 1 + STATE.channels.length) % STATE.channels.length]);
  else if(c.act === 'goto' && STATE.channels.length){ const n = parseInt(c.val, 10), t = STATE.channels.find(x => x.chno === n) || STATE.channels[n - 1]; if(t) playChannel(t); }
  else if(c.act === 'last' && PREV_CH) playChannel(PREV_CH);
  else if(c.act === 'volup'){ v.muted = false; v.volume = Math.min(1, +(v.volume + 0.1).toFixed(2)); }
  else if(c.act === 'voldn'){ v.volume = Math.max(0, +(v.volume - 0.1).toFixed(2)); }
  else if(c.act === 'vol'){ const val = parseFloat(c.val); if(!isNaN(val)){ v.muted = false; v.volume = Math.max(0, Math.min(1, val/100)); } }
  else if(c.act === 'mute') v.muted = !v.muted;
  else if(c.act === 'pp'){ if(v.paused) v.play().catch(()=>{}); else v.pause(); }
  else if(c.act === 'stop'){ if(hls){ hls.destroy(); hls = null; } v.pause(); v.removeAttribute('src'); v.load(); CURRENT = null; }
  else if(c.act === 'fs') toggleFull();
  syncRcState();
}
const _basePlayChannel = playChannel;
playChannel = function(ch){ if(CURRENT && CURRENT.url !== ch.url) PREV_CH = CURRENT; _basePlayChannel(ch); syncRcState(); };
