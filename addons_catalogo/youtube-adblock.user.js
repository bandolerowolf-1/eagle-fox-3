// ==UserScript==
// @name         YouTube Adblock
// @match        *://www.youtube.com/*
// @grant        none
// @run-at       document-start
// ==/UserScript==

(function() {
    'use strict';

    const AD_SELECTORS = [
        '.ytp-ad-overlay',
        '.ytp-ad-player-overlay',
        '.ytp-ad-overlay-container',
        '.ytp-ad-module',
        '.ytp-ad-text-overlay',
        '.ytp-ad-preview-container',
        '.ytp-ad-progress-list',
        '.ytp-ad-skip-button-container',
        '.html5-ad-container',
        '.video-ads',
        '.ytp-ad-volume-anchor',
        'ytp-ad-overlay-close-button',
        'button.ytp-ad-skip-button.ytp-button',
        'button.ytp-ad-skip-button',
        '[aria-label*="Saltar anuncio"]',
        '[aria-label*="Skip ad"]',
        'ytd-ad-slot-renderer',
        'ytd-video-ad-slot-renderer',
        'ytd-horizontal-ad-renderer',
        'ytd-display-ad-renderer',
        '.ytd-display-ad',
        '.ytd-video-ad'
    ];

    function hide(el) {
        if (!el) return;
        try {
            el.style.setProperty('display', 'none', 'important');
            el.style.setProperty('visibility', 'hidden', 'important');
            el.style.setProperty('opacity', '0', 'important');
            el.style.setProperty('pointer-events', 'none', 'important');
            el.setAttribute('aria-hidden', 'true');
            el.remove();
        } catch (e) {}
    }

    function hideAll(selector) {
        try {
            document.querySelectorAll(selector).forEach(hide);
        } catch (e) {}
    }

    function skipAd() {
        const skip = document.querySelector('button.ytp-ad-skip-button.ytp-button, button.ytp-ad-skip-button, [aria-label*="Saltar anuncio"], [aria-label*="Skip ad"]');
        if (skip) {
            try { skip.click(); } catch (e) {}
            try { skip.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true })); } catch (e) {}
        }
    }

    function advanceVideo() {
        const video = document.querySelector('video');
        if (video && video.duration && video.duration > 0 && video.currentTime < video.duration - 1) {
            try { video.currentTime = video.duration; } catch (e) {}
        }
    }

    function scan() {
        AD_SELECTORS.forEach(hideAll);
        skipAd();

        const player = document.querySelector('.html5-video-container, #movie_player');
        if (player) {
            const isAd = player.classList.contains('ytp-ad-mode') ||
                         document.querySelector('.ytp-ad-overlay, .ytp-ad-player-overlay, .ytp-ad-module') ||
                         document.querySelector('ytd-ad-slot-renderer, ytd-video-ad-slot-renderer');
            if (isAd) {
                advanceVideo();
            }
        }

        const shorts = document.querySelector('ytd-reel-shelf-renderer, ytd-shorts, #shorts-container');
        if (shorts) {
            shorts.querySelectorAll('.ytd-display-ad-renderer, .ytd-video-ad, [ad-slot]').forEach(hide);
        }
    }

    const observer = new MutationObserver(scan);
    observer.observe(document.documentElement, { childList: true, subtree: true });

    setInterval(scan, 400);
    document.addEventListener('yt-navigate-finish', scan, { once: false });
    window.addEventListener('yt-page-data-updated', scan, { once: false });

    scan();
})();
