const API = globalThis.browser ?? globalThis.chrome;
const APP = "http://127.0.0.1:47831";

(async () => {
  const estado = document.getElementById("estado");
  const g = await API.storage.local.get(["bloqueos", "dominios"]);
  document.getElementById("bloqueos").textContent = g.bloqueos || 0;
  document.getElementById("dominios").textContent = (g.dominios || []).length;
  try {
    const r = await fetch(APP + "/estado", { signal: AbortSignal.timeout(2500) });
    if (!r.ok) throw new Error();
    estado.textContent = "● Conectado a Eagle Claw";
    estado.className = "ok";
  } catch {
    estado.textContent = "● App cerrada (usando la ultima lista)";
    estado.className = "mal";
  }
})();
