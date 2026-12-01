// ==UserScript==
// @name         Google Result Tabs (IA, Videos, Imágenes, Maps, Libros)
// @match        *://www.google.com/search*
// @match        *://google.com/search*
// @grant        none
// @run-at       document-idle
// ==/UserScript==

(function() {
    'use strict';

    const TABS = [
        { label: 'Todo',   tbm: '',       udm: '' },
        { label: 'IA',     tbm: '',       udm: '50' },
        { label: 'Videos', tbm: 'vid',    udm: '' },
        { label: 'Imágenes', tbm: 'isch', udm: '' },
        { label: 'Maps',   tbm: 'lcl',    udm: '' },
        { label: 'Noticias', tbm: 'nws',  udm: '' },
        { label: 'Libros', tbm: 'bks',    udm: '' },
    ];

    function currentUrl() {
        return window.location.href;
    }

    function buildUrl(tbm, udm) {
        const u = new URL(currentUrl());
        u.searchParams.set('udm', udm || '');
        if (tbm) {
            u.searchParams.set('tbm', tbm);
        } else {
            u.searchParams.delete('tbm');
        }
        // limpiar udm vacio
        if (!udm) u.searchParams.delete('udm');
        return u.toString();
    }

    function inject() {
        // Buscar la barra de pestañas existente de Google
        const nav = document.querySelector('div[role="navigation"]') ||
                    document.querySelector('.Gz865c') ||
                    document.querySelector('.ymf5Vb') ||
                    document.querySelector('.vQ08U');
        if (!nav) return;

        // Evitar duplicados
        if (document.getElementById('eaglefox-google-tabs')) return;

        const bar = document.createElement('div');
        bar.id = 'eaglefox-google-tabs';
        bar.style.display = 'flex';
        bar.style.gap = '6px';
        bar.style.margin = '8px 0';
        bar.style.padding = '0 12px';
        bar.style.flexWrap = 'wrap';

        TABS.forEach(function(t) {
            const a = document.createElement('a');
            a.textContent = t.label;
            a.href = buildUrl(t.tbm, t.udm);
            a.style.padding = '6px 12px';
            a.style.borderRadius = '20px';
            a.style.border = '1px solid #ccc';
            a.style.background = '#fff';
            a.style.color = '#1a0dab';
            a.style.textDecoration = 'none';
            a.style.fontSize = '13px';
            a.style.fontFamily = 'Arial, sans-serif';
            a.style.whiteSpace = 'nowrap';
            a.style.display = 'inline-block';
            a.style.boxShadow = '0 1px 2px rgba(0,0,0,0.1)';
            a.onmouseover = function() { a.style.borderColor = '#1a73e8'; a.style.background = '#f8f9fa'; };
            a.onmouseout = function() { a.style.borderColor = '#ccc'; a.style.background = '#fff'; };
            bar.appendChild(a);
        });

        // Insertar antes o despues de la barra existente
        nav.parentNode.insertBefore(bar, nav.nextSibling);
    }

    // Intentar inyectar varias veces por si Google carga dinamicamente
    let attempts = 0;
    const timer = setInterval(function() {
        inject();
        attempts++;
        if (document.getElementById('eaglefox-google-tabs') || attempts > 20) {
            clearInterval(timer);
        }
    }, 400);

    // Re-inyectar en navegacion historica (back/forward) sin recargar pagina
    window.addEventListener('popstate', function() {
        setTimeout(inject, 500);
    });
})();
