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

COSMETIC_JS = r"""
(function() {
    if (window.__adCosmetic) return;
    window.__adCosmetic = true;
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
    const obs = new MutationObserver(hide);
    if (document.body) obs.observe(document.body, { childList:true, subtree:true });
    setInterval(hide, 1000);
    hide();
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
        self.setWindowTitle("AdBlock - PySide6")
        self.resize(1280, 720)
        self.view = QWebEngineView()
        self.setCentralWidget(self.view)
        self.view.setPage(Page(self.view))
        self.view.load(QUrl("https://www.google.com"))
        self.view.loadFinished.connect(self._inject)

    def _inject(self, ok):
        if ok:
            self.view.page().runJavaScript(COSMETIC_JS)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = Window()
    w.show()
    sys.exit(app.exec())
""", filePath="/home/wolf/Escritorio/eagle-fox/adblock_pyside6.py")