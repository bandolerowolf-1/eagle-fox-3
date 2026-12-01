import sys
from PySide6.QtWidgets import QApplication, QMainWindow
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEngineUrlRequestInterceptor, QWebEnginePage
from PySide6.QtCore import QUrl

AD_DOMAINS = {
    "doubleclick.net", "googlesyndication.com", "googleadservices.com",
    "adservice.google.com", "amazon-adsystem.com", "outbrain.com",
    "taboola.com", "adnxs.com", "rubiconproject.com", "criteo.com",
    "moatads.com", "scorecardresearch.com", "quantserve.com",
    "facebook.net", "connect.facebook.net", "googletagmanager.com",
    "google-analytics.com", "ads.yahoo.com", "advertising.com",
    "popads.net", "propellerads.com", "mgid.com",
}

JS_INJECT = r"""
(function() {
    if (window.__eaglefox) return;
    window.__eaglefox = true;
    // Remove YouTube popups
    const removeDialogs = () => {
        document.querySelectorAll('tp-yt-paper-dialog[role="dialog"]').forEach(d => {
            const s = d.getAttribute('style') || '';
            if (s.includes('position: fixed') || s.includes('position:fixed')) d.remove();
            if (d.querySelector('ytd-enforcement-message-view-model, [id*="enforcement"]')) d.remove();
        });
        document.querySelectorAll('tp-yt-iron-overlay-backdrop').forEach(e => e.style.display='none');
    };
    // Cosmetic ad blocking
    const selectors = [
        'iframe', 'ins.adsbygoogle', '[id*="ad"]', '[class*="ad"]',
        '[class*="sponsor"]', '[data-ad]', '.ad-container', '.ad-banner',
        '.ad-slot', '.adsbygoogle', 'div[id^="google_ads"]',
    ];
    const hide = () => {
        selectors.forEach(s => {
            document.querySelectorAll(s).forEach(e => {
                const tag = e.tagName.toLowerCase();
                if (tag === 'iframe' && !e.src.includes('youtube.com') && !e.src.includes('vimeo')) {
                    e.remove();
                } else if (tag !== 'iframe') {
                    e.style.display='none'; e.remove();
                }
            });
        });
        document.querySelectorAll('script[src*="ads"]').forEach(s => s.remove());
    };
    const clickPlay = () => {
        const btn = document.querySelector('button.ytp-play-button, .ytp-play-button');
        if (btn) {
            const label = btn.getAttribute('aria-label') || '';
            if (/play|reproducir/i.test(label)) btn.click();
        }
    };
    const run = () => { removeDialogs(); hide(); clickPlay(); };
    const obs = new MutationObserver(run);
    if (document.body) obs.observe(document.body, { childList:true, subtree:true });
    setInterval(run, 1000);
    run();
})();
"""


class AdBlocker(QWebEngineUrlRequestInterceptor):
    def interceptRequest(self, info):
        host = info.requestUrl().host()
        if any(d in host for d in AD_DOMAINS):
            info.block(True)


class Page(QWebEnginePage):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.profile().setUrlRequestInterceptor(AdBlocker())

    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceId):
        pass


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("EagleFox")
        self.resize(1280, 720)
        self.view = QWebEngineView()
        self.setCentralWidget(self.view)
        self.view.setPage(Page(self.view))
        self.view.load(QUrl("https://www.youtube.com"))
        self.view.loadFinished.connect(self._inject)

    def _inject(self, ok):
        if ok:
            self.view.page().runJavaScript(JS_INJECT)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = Window()
    w.show()
    sys.exit(app.exec())
""", filePath="/home/wolf/Escritorio/eagle-fox/eaglefox.py")