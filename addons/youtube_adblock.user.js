// ==UserScript==
// @name         EAGLE FOX - YouTube AdBlock
// @match        *://*.youtube.com/*
// @match        *://youtube.com/*
// @run-at       document-start
// @description  Oculta anuncios de YouTube y bloquea peticiones publicitarias conocidas.
// ==/UserScript==

(function() {
    'use strict';

    // 1) CSS para ocultar elementos publicitarios de YouTube
    var css = `
        /* Anuncios en video */
        ytd-ad-slot-renderer,
        ytd-display-ad-renderer,
        .ytp-ad-module,
        .ytp-ad-overlay-container,
        .ytp-ad-overlay-close-container,
        .ytp-ad-player-overlay,
        .ytp-ad-text,
        .ytp-ad-image-overlay,
        .ad-showing .ytp-ad-overlay-container,
        .video-ads,
        .yt-ad-removable-containers,
        ytd-video-ad-stats-renderer,
        ytd-slot-renderer,
        ytd-horizontal-card-list-renderer[ytd-video-ad-results-renderer],
        ytd-promoted-video-renderer,
        ytd-channel-engagement-div-div-renderer,
        #masthead-ad,
        #above-the-fold-ad,
        #ad-slot,
        .ytp-ad-progress-list,
        .ytp-ad-bottom-container,
        .ytp-ad-skip-button-container,
        ytd-compact-ad-renderer,
        ytd-in-feed-ad-renderer,
        ytd-watch-next-secondary-results-renderer ytd-in-feed-ad-renderer,
        ytd-browse ytd-in-feed-ad-renderer,
        .ytd-rich-item-renderer[is-paid-promotion],
        [is-paid-promotion] {
            display: none !important;
            visibility: hidden !important;
            height: 0 !important;
            min-height: 0 !important;
            overflow: hidden !important;
        }

        /* Ocultar lugar del anuncio en el reproductor */
        .ytp-ad-overlay-container {
            display: none !important;
        }

        /* Quitar marca de video con anuncio */
        .ytp-ad-badge,
        .ytp-ad-badge-text {
            display: none !important;
        }
    `;

    var style = document.createElement('style');
    style.type = 'text/css';
    style.appendChild(document.createTextNode(css));
    (document.head || document.documentElement).appendChild(style);

    // 2) Bloquear peticiones de anuncios mediante fetch/XHR interception
    (function() {
        var AD_DOMAINS = [
            'googlevideo.com/videoplayback',
            'googlevideo.com/generate_204',
            'doubleclick.net',
            'googleadservices.com',
            'googlesyndication.com',
            'adservice.google.com',
            'ad.doubleclick.net',
            'pagead2.googlesyndication.com',
            'securepubads.g.doubleclick.net',
            'pubads.g.doubleclick.net',
            'video-ad-stats.googlesyndication.com',
            'google-analytics.com',
            'googletagmanager.com',
            'stats.g.doubleclick.net',
            'ytimg.com/vi_webp',
            'ytimg.com/vi_',
            'youtube.com/api/stats/',
            'youtube.com/get_youtube_',
        ];

        function isAdUrl(url) {
            var h = String(url).toLowerCase();
            for (var i = 0; i < AD_DOMAINS.length; i++) {
                if (h.indexOf(AD_DOMAINS[i]) !== -1) return true;
            }
            return false;
        }

        // Interceptar fetch
        var originalFetch = window.fetch;
        window.fetch = function(input, init) {
            var url = String(input);
            if (isAdUrl(url)) {
                return Promise.resolve(new Response('', {status: 204, statusText: 'No Content'}));
            }
            return originalFetch.apply(this, arguments);
        };

        // Interceptar XMLHttpRequest
        var originalOpen = XMLHttpRequest.prototype.open;
        XMLHttpRequest.prototype.open = function(method, url) {
            this._url = String(url);
            return originalOpen.apply(this, arguments);
        };

        var originalSend = XMLHttpRequest.prototype.send;
        XMLHttpRequest.prototype.send = function(body) {
            if (this._url && isAdUrl(this._url)) {
                // Simular respuesta vacia sin enviar peticion
                var self = this;
                setTimeout(function() {
                    try {
                        self.status = 204;
                        self.statusText = 'No Content';
                        var ev = new Event('readystatechange');
                        self.readyState = 4;
                        self.dispatchEvent(ev);
                        var ev2 = new Event('load');
                        self.dispatchEvent(ev2);
                        var ev3 = new Event('loadend');
                        self.dispatchEvent(ev3);
                    } catch(e) {}
                }, 0);
                return;
            }
            return originalSend.apply(this, arguments);
        };
    })();

    // 3) Eliminar elementos publicitarios dinamicamente que aparecen despues
    var observer = new MutationObserver(function(mutations) {
        var removed = false;
        mutations.forEach(function(mutation) {
            mutation.addedNodes.forEach(function(node) {
                if (node.nodeType !== 1) return;
                if (node.matches && node.matches('ytd-ad-slot-renderer, ytd-display-ad-renderer, ytd-in-feed-ad-renderer, ytd-compact-ad-renderer, .ytp-ad-overlay-container, .ytp-ad-module')) {
                    node.style.display = 'none';
                    removed = true;
                }
                if (node.querySelectorAll) {
                    node.querySelectorAll('ytd-ad-slot-renderer, ytd-display-ad-renderer, ytd-in-feed-ad-renderer, ytd-compact-ad-renderer, .ytp-ad-overlay-container, .ytp-ad-module').forEach(function(el) {
                        el.style.display = 'none';
                        removed = true;
                    });
                }
            });
        });
        if (removed) {
            try { document.body.dispatchEvent(new CustomEvent('eaglefox-adblocked')); } catch(e) {}
        }
    });

    if (document.body) {
        observer.observe(document.body, {childList: true, subtree: true});
    } else {
        document.addEventListener('DOMContentLoaded', function() {
            observer.observe(document.body, {childList: true, subtree: true});
        });
    }

})();
