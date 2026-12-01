import subprocess
from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QPushButton, QDialog, QVBoxLayout, QListWidget, QLabel
)


class NetworkSnifferWorker(QThread):
    domain_detected = pyqtSignal(str)
    error = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.running = True
        self.process = None

    def run(self):
        cmd = [
            "tshark", "-l", "-i", "any",
            "-Y", "tls.handshake.extensions_server_name",
            "-T", "fields",
            "-e", "tls.handshake.extensions_server_name",
        ]
        try:
            self.process = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, bufsize=1,
            )
            for line in self.process.stdout:
                if not self.running:
                    break
                for domain in line.strip().split(","):
                    if domain:
                        self.domain_detected.emit(domain)
            if self.running:
                err = self.process.stderr.read().strip()
                if err:
                    self.error.emit(err[:200])
        except FileNotFoundError:
            self.error.emit("tshark no está instalado")
        except Exception as e:
            self.error.emit(str(e))

    def stop(self):
        self.running = False
        if self.process:
            self.process.terminate()
        self.wait(2000)


class SnifferWindow(QDialog):
    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Dominios detectados")
        self.resize(420, 500)
        self.status = QLabel("Detenido")
        self.list = QListWidget()
        lay = QVBoxLayout(self)
        lay.addWidget(self.status)
        lay.addWidget(self.list)
        self.counts = {}
        self.items = {}

    def add_domain(self, domain):
        self.counts[domain] = self.counts.get(domain, 0) + 1
        if domain in self.items:
            self.items[domain].setText(f"{domain}  ({self.counts[domain]})")
        else:
            self.list.addItem(f"{domain}  (1)")
            self.items[domain] = self.list.item(self.list.count() - 1)
        self.status.setText(f"Capturando... {len(self.counts)} dominios")

    def closeEvent(self, e):
        self.closed.emit()
        super().closeEvent(e)


class SnifferButton(QPushButton):
    def __init__(self, parent=None):
        super().__init__("Sniffer", parent)
        self.setCheckable(True)
        self.setToolTip("Ver los dominios a los que se conecta el equipo")
        self.worker = None
        self.win = SnifferWindow(parent)
        self.toggled.connect(self._toggle)
        self.win.closed.connect(lambda: self.setChecked(False))

    def _toggle(self, on):
        if on:
            self.worker = NetworkSnifferWorker()
            self.worker.domain_detected.connect(self.win.add_domain)
            self.worker.error.connect(self._on_error)
            self.worker.start()
            self.win.setWindowFlags(Qt.WindowType.Window)
            self.win.status.setText("Capturando...")
            self.win.show()
        else:
            self.shutdown()
            self.win.hide()

    def _on_error(self, msg):
        self.win.status.setText(f"Error: {msg}")
        self.setChecked(False)

    def shutdown(self):
        if self.worker:
            self.worker.stop()
            self.worker = None
        self.win.status.setText("Detenido")
