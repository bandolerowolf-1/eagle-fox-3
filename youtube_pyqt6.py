import sys
from PySide6.QtWidgets import QApplication, QMainWindow
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage
from PySide6.QtCore import QUrl

JS_INJECT = r"""
(function() {
    if (window.__ytDialogCleaner) return;
    window.__ytDialogCleaner = true;
    const removeDialogs = () => {
        document.querySelectorAll('tp-yt-paper-dialog[role="dialog"]').forEach(d => {
            const s = d.getAttribute('style') || '';
            if (s.includes('position: fixed') || s.includes('position:fixed')) d.remove();
            if (d.querySelector('ytd-enforcement-message-view-model, [id*="enforcement"]')) d.remove();
        });
        document.querySelectorAll('tp-yt-iron-overlay-backdrop').forEach(e => e.style.display='none');
    };
    const clickPlay = () => {
        const btn = document.querySelector('button.ytp-play-button, .ytp-play-button');
        if (btn) {
            const label = btn.getAttribute('aria-label') || '';
            if (/play|reproducir/i.test(label)) btn.click();
        }
    };
    const run = () => { removeDialogs(); clickPlay(); };
    const obs = new MutationObserver(run);
    if (document.body) obs.observe(document.body, { childList: true, subtree: true });
    setInterval(run, 1500);
    run();
})();
"""


class Page(QWebEnginePage):
    def javaScriptConsoleMessage(self, level, message, lineNumber, sourceId):
        pass


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("YouTube")
        self.resize(1280, 720)
        self.view = QWebEngineView()
        self.setCentralWidget(self.view)
        self.view.setPage(Page(self.view))
        self.view.load(QUrl("https://www.youtube.com"))
        self.view.loadFinished.connect(self._on_load)

    def _on_load(self, ok):
        if ok:
            self.view.page().runJavaScript(JS_INJECT)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = Window()
    w.show()
    sys.exit(app.exec())
