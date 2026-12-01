import os, sys
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu")
from PyQt6.QtCore import Qt, QCoreApplication, qVersion, PYQT_VERSION_STR
QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_SockOpenGLContexts)
from PyQt6.QtWidgets import QApplication
from PyQt6.QtWebEngineCore import QWebEnginePage, qWebEngineChromiumVersion

app = QApplication(sys.argv)
page = QWebEnginePage()
JS = 'document.createElement("video").canPlayType("video/mp4; codecs=\\"avc1.42E01E\\"")'

def after_load(ok):
    page.runJavaScript(JS, lambda r: (
        print("PyQt6:", PYQT_VERSION_STR, "| Qt:", qVersion(), "| Chromium:", qWebEngineChromiumVersion()),
        print("H264 canPlayType:", repr(r), "->", "SI HAY H.264" if r else "NO HAY H.264"),
        app.quit()
    ))

page.loadFinished.connect(after_load)
page.setHtml("<html><body>test</body></html>")
sys.exit(app.exec())
