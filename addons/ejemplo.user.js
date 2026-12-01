// ==UserScript==
// @name        Ejemplo de addon
// @match       https://example.org/*
// @match       https://example.com/*
// @run-at      document-end
// ==/UserScript==

// Este addon de ejemplo solo cambia el color del titulo en example.org / example.com.
// Copia esta carpeta de addons (o tus propios .js/.css) a:
//   Linux:   ~/.local/share/eagle-fox/addons/
//   Windows: %APPDATA%\EagleFox\addons\
// y pulsa "Recargar" en Configuracion > Complementos.
document.querySelectorAll("h1").forEach(function (h) { h.style.color = "#FF2D4F"; });
console.log("[EAGLE FOX] addon de ejemplo activo");
