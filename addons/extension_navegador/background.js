// Eagle Claw Antivirus - proteccion del navegador (Chrome, Edge, Brave y Firefox)
//
// Privacidad: la extension NO guarda historial ni lee el contenido de las paginas.
// Solo compara el dominio de cada navegacion contra tu lista de bloqueo (en tu PC)
// y le avisa a la app de escritorio, que corre en 127.0.0.1, de tres cosas:
//   1) un sitio bloqueado (solo el dominio, sin ruta ni parametros)
//   2) una descarga ejecutable terminada (ruta del archivo, para que la app lo revise)
//   3) una extension nueva instalada en el navegador

const API = globalThis.browser ?? globalThis.chrome;
const APP = "http://127.0.0.1:47831";
const MAX_COLA = 50;
const RIESGOSAS = new Set([
  "exe", "msi", "bat", "cmd", "scr", "js", "jse", "vbs", "vbe",
  "ps1", "jar", "lnk", "hta", "dll", "com", "pif", "reg",
]);

let bloqueados = new Set();
let listo = cargarLista(); // el service worker puede dormirse: se recarga cada vez que despierta

// ---------------------------------------------------------------- comunicacion con la app
async function pedir(ruta, opciones = {}) {
  const r = await fetch(APP + ruta, { ...opciones, signal: AbortSignal.timeout(4000) });
  if (!r.ok) throw new Error("HTTP " + r.status);
  return r.json();
}

function enviar(ev) {
  return pedir("/evento", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(ev),
  });
}

// Si la app esta cerrada, el evento espera en una cola y se manda cuando vuelva.
async function reportar(ev) {
  ev.hora = new Date().toISOString();
  try {
    await enviar(ev);
  } catch {
    const { cola = [] } = await API.storage.local.get("cola");
    cola.push(ev);
    await API.storage.local.set({ cola: cola.slice(-MAX_COLA) });
  }
}

async function vaciarCola() {
  const { cola = [] } = await API.storage.local.get("cola");
  if (!cola.length) return;
  const restantes = [];
  for (const ev of cola) {
    try {
      await enviar(ev);
    } catch {
      restantes.push(ev);
    }
  }
  await API.storage.local.set({ cola: restantes });
}

async function cargarLista() {
  try {
    const d = await pedir("/dominios");
    bloqueados = new Set((d.dominios || []).map((x) => String(x).toLowerCase()));
    await API.storage.local.set({ dominios: [...bloqueados] });
    await vaciarCola();
  } catch {
    const g = await API.storage.local.get("dominios"); // app cerrada: usa la ultima lista guardada
    bloqueados = new Set(g.dominios || []);
  }
}

// ---------------------------------------------------------------- 1) sitios bloqueados
function coincide(host) {
  const partes = host.toLowerCase().split(".");
  for (let i = 0; i < partes.length - 1; i++) {
    if (bloqueados.has(partes.slice(i).join("."))) return true; // incluye subdominios
  }
  return false;
}

API.webNavigation.onBeforeNavigate.addListener(async (d) => {
  if (d.frameId !== 0) return;
  let u;
  try {
    u = new URL(d.url);
  } catch {
    return;
  }
  if (u.protocol !== "http:" && u.protocol !== "https:") return;
  await listo;
  if (!coincide(u.hostname)) return;

  const { bloqueos = 0 } = await API.storage.local.get("bloqueos");
  await API.storage.local.set({ bloqueos: bloqueos + 1 });
  API.tabs.update(d.tabId, {
    url: API.runtime.getURL("blocked.html") + "?d=" + encodeURIComponent(u.hostname),
  });
  reportar({ tipo: "bloqueo", dominio: u.hostname });
});

// ---------------------------------------------------------------- 2) descargas ejecutables
API.downloads.onChanged.addListener(async (delta) => {
  if (!delta.state || delta.state.current !== "complete") return;
  const [item] = await API.downloads.search({ id: delta.id });
  if (!item || !item.filename) return;
  const ext = (item.filename.split(".").pop() || "").toLowerCase();
  if (!RIESGOSAS.has(ext)) return;
  let origen = "";
  try {
    origen = new URL(item.finalUrl || item.url).hostname;
  } catch {}
  reportar({ tipo: "descarga", ruta: item.filename, origen });
});

// ---------------------------------------------------------------- 3) extensiones nuevas
API.management.onInstalled.addListener((info) => {
  if (info.id === API.runtime.id) return;
  reportar({
    tipo: "extension",
    nombre: info.name,
    id: info.id,
    instalacion: info.installType, // normal, sideload, development, admin...
    permisos: (info.permissions || []).slice(0, 20),
  });
});

// ---------------------------------------------------------------- mantenimiento
API.alarms.create("refrescar", { periodInMinutes: 15 });
API.alarms.onAlarm.addListener((a) => {
  if (a.name === "refrescar") listo = cargarLista();
});
API.runtime.onStartup.addListener(() => {
  listo = cargarLista();
});
