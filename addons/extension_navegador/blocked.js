const d = new URLSearchParams(location.search).get("d") || "";
document.getElementById("dominio").textContent = d;
document.getElementById("volver").addEventListener("click", () => {
  if (history.length > 1) history.back();
  else window.close();
});
