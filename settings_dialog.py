"""Ventana de configuracion de EAGLE FOX."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMessageBox, QPushButton, QRadioButton, QSpinBox, QStackedWidget,
    QVBoxLayout, QWidget,
)

from addons import addons_folder
from theme import C
from util import APP_NAME, APP_VERSION, SEARCH_ENGINES, data_dir

# Componentes internos de Chromium que Qt lista como "extensiones". No son del usuario:
# quitarlos (p. ej. el visor de PDF) rompe funciones del navegador.
_BUILTIN_EXTENSIONS = {"chromium-pdf", "chrome pdf viewer", "google hangouts"}


def _is_builtin(entry: dict) -> bool:
    return str(entry.get("name", "")).strip().lower() in _BUILTIN_EXTENSIONS


def _open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))


def _page(title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout]:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(26, 22, 26, 18)
    lay.setSpacing(12)
    h = QLabel(title)
    h.setObjectName("h1")
    lay.addWidget(h)
    if subtitle:
        s = QLabel(subtitle)
        s.setObjectName("muted")
        s.setWordWrap(True)
        lay.addWidget(s)
    return w, lay


class SettingsDialog(QDialog):
    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.store = ctx.store
        self.setWindowTitle(f"Configuración · {APP_NAME}")
        self.resize(860, 600)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.nav = QListWidget()
        self.nav.setObjectName("settingsnav")
        self.nav.setFixedWidth(210)
        self.stack = QStackedWidget()
        root.addWidget(self.nav)
        root.addWidget(self.stack, 1)

        for name, builder in (
            ("General", self._general),
            ("Escudos y Eagle Claw", self._shields),
            ("Privacidad y conexión", self._connection),
            ("Complementos", self._addons),
            ("Descargas", self._downloads),
            ("Acerca de", self._about),
        ):
            self.nav.addItem(name)
            self.stack.addWidget(builder())
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(1000)

    # ------------------------------------------------------------ helpers
    def _check(self, text: str, key: str, after=None) -> QCheckBox:
        c = QCheckBox(text)
        c.setChecked(bool(self.store.get(key)))

        def changed(v: bool) -> None:
            self.store.set(key, v)
            self.store.flush()
            if after:
                after()

        c.toggled.connect(changed)
        return c

    # ------------------------------------------------------------ paginas
    def _general(self) -> QWidget:
        w, lay = _page("General")
        form = QFormLayout()
        form.setVerticalSpacing(12)

        engine = QComboBox()
        engine.addItems(list(SEARCH_ENGINES))
        engine.setCurrentText(self.store.get("search_engine"))
        engine.currentTextChanged.connect(lambda t: (self.store.set("search_engine", t), self.store.flush()))
        form.addRow("Buscador", engine)

        startup = QComboBox()
        opts = [("Página de nueva pestaña", "newtab"), ("Página de inicio", "home"), ("Continuar donde lo dejé", "restore")]
        for label, key in opts:
            startup.addItem(label, key)
        startup.setCurrentIndex(max(0, [k for _, k in opts].index(self.store.get("startup"))))
        startup.currentIndexChanged.connect(lambda i: (self.store.set("startup", startup.itemData(i)), self.store.flush()))
        form.addRow("Al iniciar", startup)

        home = QLineEdit(self.store.get("homepage"))
        home.editingFinished.connect(lambda: (self.store.set("homepage", home.text().strip()), self.store.flush()))
        form.addRow("Página de inicio", home)

        zoom = QSpinBox()
        zoom.setRange(25, 300)
        zoom.setSuffix(" %")
        zoom.setValue(int(self.store.get("default_zoom")))
        zoom.valueChanged.connect(lambda v: (self.store.set("default_zoom", v), self.store.flush()))
        form.addRow("Zoom por defecto", zoom)
        lay.addLayout(form)

        lay.addWidget(self._check("Usar HTTPS primero al escribir direcciones sin protocolo", "https_first"))
        lay.addSpacing(8)
        row = QHBoxLayout()
        b1 = QPushButton("Borrar historial")
        b2 = QPushButton("Borrar cookies y caché")
        b1.clicked.connect(lambda: (self.ctx.store.clear_history(), self.ctx.store.flush()))
        b2.clicked.connect(self.ctx.clear_browsing_data)
        row.addWidget(b1)
        row.addWidget(b2)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        return w

    def _shields(self) -> QWidget:
        w, lay = _page("Escudos y Eagle Claw", "Protección contra sitios maliciosos, rastreadores y descargas riesgosas.")
        lay.addWidget(self._check("Activar protección de Eagle Claw", "eagleclaw_enabled", self.ctx.refresh_shields))
        lay.addWidget(self._check("Bloquear dominios de la lista en todas las peticiones (anuncios y rastreadores)", "block_trackers_subrequests"))
        lay.addWidget(self._check("Consultar al servicio local de Eagle Claw Antivirus", "eagleclaw_service"))
        lay.addWidget(self._check("Enviar señal Global Privacy Control / No rastrear", "send_gpc"))
        form = QFormLayout()
        url = QLineEdit(self.store.get("eagleclaw_url"))
        url.editingFinished.connect(lambda: (self.store.set("eagleclaw_url", url.text().strip()), self.store.flush(), self.ctx.eagle.reload_lists()))
        form.addRow("Dirección del servicio", url)
        lay.addLayout(form)

        self.svc_badge = QLabel("")
        lay.addWidget(self.svc_badge)
        self._set_service_badge()
        self.eagle_status = QLabel("")
        self.eagle_status.setObjectName("muted")
        lay.addWidget(self.eagle_status)
        QTimer.singleShot(150, self._probe_service_quietly)  # tras mostrar el dialogo, sin congelarlo
        row = QHBoxLayout()
        test = QPushButton("Probar conexión")
        test.clicked.connect(self._test_eagle)
        reload_b = QPushButton("Recargar lista de dominios")
        reload_b.clicked.connect(lambda: self.eagle_status.setText(f"{self.ctx.eagle.reload_lists()} dominios cargados"))
        openb = QPushButton("Abrir carpeta de datos")
        openb.clicked.connect(lambda: _open_folder(data_dir()))
        for b in (test, reload_b, openb):
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        info = QLabel(
            f"Amenazas bloqueadas desde siempre: {self.store.get('stats_blocked_total', 0)}.\n"
            "Puedes añadir tu propia lista en dominios_bloqueados.txt dentro de la carpeta de datos."
        )
        info.setObjectName("muted")
        lay.addWidget(info)
        lay.addStretch(1)
        return w

    def _set_service_badge(self) -> None:
        """Punto de color + estado del servicio Eagle Claw (verde, ambar o gris)."""
        eagle = self.ctx.eagle
        state = eagle.service_state()
        if state == "local":
            color, text = C["muted"], "Servicio desactivado (solo lista local)"
        elif eagle.client.up is None:
            color, text = C["muted"], "Servicio sin comprobar"
        elif state == "down":
            color, text = C.get("warn", "#FFB020"), "Servicio sin respuesta (solo lista local)"
        else:
            color, text = C["ok"], "Servicio conectado"
        self.svc_badge.setText(f'<span style="color:{color}; font-size:15px;">●</span>&nbsp; {text}')

    def _refresh_shields_everywhere(self) -> None:
        for w in self.ctx.windows:
            w.update_shield()

    def _probe_service_quietly(self) -> None:
        if self.store.get("eagleclaw_service", True):
            self.ctx.eagle.client.online()
        self._set_service_badge()
        self._refresh_shields_everywhere()

    def _test_eagle(self) -> None:
        ok = self.ctx.eagle.client.online()
        self.eagle_status.setText("Eagle Claw responde correctamente." if ok else "No hay respuesta del servicio (se usa solo la lista local).")
        self._set_service_badge()
        self._refresh_shields_everywhere()

    def _connection(self) -> QWidget:
        w, lay = _page(
            "Privacidad y conexión",
            "Elige cómo quieres navegar. Si no estás seguro, deja la opción Normal.",
        )

        def option(rb: QRadioButton, text: str, desc: str, into: QVBoxLayout) -> None:
            rb.setText(text)
            into.addWidget(rb)
            d = QLabel(desc)
            d.setObjectName("muted")
            d.setWordWrap(True)
            d.setContentsMargins(26, 0, 0, 6)
            into.addWidget(d)

        self.rb_direct = QRadioButton()
        self.rb_doh = QRadioButton()
        self.rb_tor = QRadioButton()
        self.rb_custom = QRadioButton()
        self.rb_warp = QRadioButton()
        option(self.rb_direct, "Normal",
               "Navegas como siempre, sin ningún cambio.", lay)
        option(self.rb_doh, "DNS de Cloudflare (Privada)",
               "Tu proveedor de internet ya no puede ver qué sitios visitas. Casi no se nota la diferencia. "
               "En opciones avanzadas puedes cambiar a AdGuard.", lay)
        option(self.rb_tor, "Anónima (Tor)",
               "Oculta quién eres y desde dónde navegas. Es más lenta, y el video puede tardar en cargar.", lay)

        from netproxy import WarpClient
        warp_ok = bool(WarpClient.binary())
        warp_desc = "Cambia tu dirección IP por la de Cloudflare. Gratis. No elige país."
        if warp_ok:  # instalado: se muestra a la vista
            option(self.rb_warp, "VPN gratis (Cloudflare WARP)", warp_desc, lay)

        # ---- Opciones avanzadas (ocultas salvo que ya uses una) ----
        mode = self.store.get("proxy_mode")
        self.adv_btn = QPushButton("Opciones avanzadas ▸")
        self.adv_btn.setCheckable(True)
        self.adv_btn.setFlat(True)
        lay.addWidget(self.adv_btn, 0, Qt.AlignmentFlag.AlignLeft)
        adv = QWidget()
        al = QVBoxLayout(adv)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(6)

        if not warp_ok:
            option(self.rb_warp, "VPN gratis (Cloudflare WARP)", warp_desc, al)
            self.rb_warp.setEnabled(False)
            warp_hint = QLabel(
                'Requiere instalar <a href="https://one.one.one.one">Cloudflare WARP</a> '
                "(gratis). Después reabre esta ventana."
            )
            warp_hint.setObjectName("muted")
            warp_hint.setOpenExternalLinks(True)
            warp_hint.setWordWrap(True)
            warp_hint.setContentsMargins(26, 0, 0, 6)
            al.addWidget(warp_hint)
        option(self.rb_custom, "Proxy personalizado",
               "Para usuarios avanzados (por ejemplo Psiphon): escribe los datos del proxy.", al)

        form = QFormLayout()
        self.doh_server = QComboBox()
        for key, label in (
            ("cloudflare", "Cloudflare (privado, sin filtros)"),
            ("cloudflare-malware", "Cloudflare (bloquea sitios peligrosos)"),
            ("adguard", "AdGuard (bloquea anuncios y rastreadores)"),
        ):
            self.doh_server.addItem(label, key)
        i = self.doh_server.findData(self.store.get("doh_server", "cloudflare"))
        self.doh_server.setCurrentIndex(max(0, i))
        form.addRow("Servidor DNS", self.doh_server)
        self.tor_path = QLineEdit(self.store.get("tor_path"))
        self.tor_path.setPlaceholderText("Vacío = automático")
        browse = QPushButton("Examinar…")
        browse.clicked.connect(self._browse_tor)
        trow = QHBoxLayout()
        trow.addWidget(self.tor_path, 1)
        trow.addWidget(browse)
        form.addRow("Programa Tor", trow)
        self.tor_port = QSpinBox()
        self.tor_port.setRange(1, 65535)
        self.tor_port.setValue(int(self.store.get("tor_port")))
        form.addRow("Puerto de Tor", self.tor_port)
        self.ptype = QComboBox()
        self.ptype.addItems(["socks5", "http"])
        self.ptype.setCurrentText(self.store.get("proxy_type"))
        self.phost = QLineEdit(self.store.get("proxy_host"))
        self.pport = QSpinBox()
        self.pport.setRange(1, 65535)
        self.pport.setValue(int(self.store.get("proxy_port")))
        form.addRow("Tipo de proxy", self.ptype)
        form.addRow("Servidor", self.phost)
        form.addRow("Puerto", self.pport)
        al.addLayout(form)
        lay.addWidget(adv)

        adv.setVisible(mode == "custom")
        self.adv_btn.setChecked(adv.isVisible())
        self.adv_btn.setText("Opciones avanzadas ▾" if adv.isVisible() else "Opciones avanzadas ▸")

        def toggle(on: bool) -> None:
            adv.setVisible(on)
            self.adv_btn.setText("Opciones avanzadas ▾" if on else "Opciones avanzadas ▸")

        self.adv_btn.toggled.connect(toggle)

        {"direct": self.rb_direct, "tor": self.rb_tor, "custom": self.rb_custom,
         "doh": self.rb_doh, "warp": self.rb_warp}.get(mode, self.rb_direct).setChecked(True)

        self.conn_status = QLabel("")
        self.conn_status.setObjectName("muted")
        self.conn_status.setWordWrap(True)
        lay.addWidget(self.conn_status)
        apply_b = QPushButton("Aplicar")
        apply_b.setObjectName("primary")
        apply_b.clicked.connect(self._apply_connection)
        lay.addWidget(apply_b, 0, Qt.AlignmentFlag.AlignLeft)
        note = QLabel(
            "Nota: la opción Anónima protege tu IP, pero no sustituye al Tor Browser. "
            "Si el cambio no se nota de inmediato, reinicia EAGLE FOX."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _browse_tor(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Selecciona el programa tor")
        if path:
            self.tor_path.setText(path)

    def _apply_connection(self) -> None:
        mode = (
            "tor" if self.rb_tor.isChecked() else "custom" if self.rb_custom.isChecked()
            else "doh" if self.rb_doh.isChecked() else "warp" if self.rb_warp.isChecked() else "direct"
        )
        s = self.store
        s.set("proxy_mode", mode)
        s.set("doh_server", self.doh_server.currentData())
        s.set("tor_path", self.tor_path.text().strip())
        s.set("tor_port", self.tor_port.value())
        s.set("proxy_type", self.ptype.currentText())
        s.set("proxy_host", self.phost.text().strip() or "127.0.0.1")
        s.set("proxy_port", self.pport.value())
        s.flush()
        err = self.ctx.apply_connection()
        self.conn_status.setText(err or "Conexión aplicada.")

    def _addons(self) -> QWidget:
        w, lay = _page("Complementos")
        hub = self.ctx.hub

        lay.addWidget(QLabel("Extensiones de Chromium (Manifest V3)"))
        if hub.supported:
            sub = QLabel("Compatibilidad parcial: Qt implementa solo una parte de las APIs chrome.*.")
        else:
            sub = QLabel("Tu versión de PyQt6 no incluye soporte de extensiones. Actualiza con: pip install -U PyQt6 PyQt6-WebEngine (se necesita 6.10 o superior).")
        sub.setObjectName("muted")
        sub.setWordWrap(True)
        lay.addWidget(sub)
        self.ext_list = QListWidget()
        self.ext_list.itemChanged.connect(self._ext_toggled)
        lay.addWidget(self.ext_list, 1)
        row = QHBoxLayout()
        b_folder = QPushButton("Instalar carpeta…")
        b_zip = QPushButton("Instalar .zip…")
        b_del = QPushButton("Quitar")
        b_folder.clicked.connect(self._install_folder)
        b_zip.clicked.connect(self._install_zip)
        b_del.clicked.connect(self._remove_ext)
        self.b_del_ext = b_del
        for b in (b_folder, b_zip, b_del):
            b.setEnabled(hub.supported)
            row.addWidget(b)
        b_store = QPushButton("Tienda de complementos…")
        b_store.setObjectName("primary")
        b_store.clicked.connect(self._open_store)
        row.addWidget(b_store)
        self.ext_list.currentRowChanged.connect(self._ext_selection_changed)
        row.addStretch(1)
        lay.addLayout(row)

        lay.addSpacing(8)
        lay.addWidget(QLabel("Addons propios (.js, .user.js y .css)"))
        self.addon_list = QListWidget()
        self.addon_list.itemChanged.connect(self._addon_toggled)
        lay.addWidget(self.addon_list, 1)
        row2 = QHBoxLayout()
        b_open = QPushButton("Abrir carpeta de addons")
        b_open.clicked.connect(lambda: _open_folder(addons_folder()))
        b_re = QPushButton("Recargar")
        b_re.clicked.connect(lambda: (self.ctx.reload_addons(), self._refresh_addons()))
        row2.addWidget(b_open)
        row2.addWidget(b_re)
        row2.addStretch(1)
        lay.addLayout(row2)
        hub.changed.connect(self._refresh_ext)
        self._refresh_ext()
        self._refresh_addons()
        return w

    def _refresh_ext(self) -> None:
        if not hasattr(self, "ext_list"):
            return
        self.ext_list.blockSignals(True)
        self.ext_list.clear()
        self._ext_entries = self.ctx.hub.entries()
        for e in self._ext_entries:
            if _is_builtin(e):
                it = QListWidgetItem(f'{e["name"]}  ·  componente de Chromium')
                it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                it.setToolTip("Parte del motor de Chromium: no se puede quitar ni desactivar desde aquí.")
                it.setForeground(QColor(C["muted"]))
            else:
                it = QListWidgetItem(e["name"])
                it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                it.setCheckState(Qt.CheckState.Checked if e["enabled"] else Qt.CheckState.Unchecked)
            self.ext_list.addItem(it)
        self.ext_list.blockSignals(False)
        self._ext_selection_changed(self.ext_list.currentRow())

    def _ext_selection_changed(self, row: int) -> None:
        entries = getattr(self, "_ext_entries", [])
        removable = 0 <= row < len(entries) and not _is_builtin(entries[row])
        self.b_del_ext.setEnabled(self.ctx.hub.supported and removable)

    def _ext_toggled(self, item: QListWidgetItem) -> None:
        row = self.ext_list.row(item)
        if 0 <= row < len(self._ext_entries) and not _is_builtin(self._ext_entries[row]):
            self.ctx.hub.set_enabled(self._ext_entries[row], item.checkState() == Qt.CheckState.Checked)

    def _remove_ext(self) -> None:
        row = self.ext_list.currentRow()
        if 0 <= row < len(self._ext_entries) and not _is_builtin(self._ext_entries[row]):
            self.ctx.hub.uninstall(self._ext_entries[row])

    def _open_store(self) -> None:
        from addon_store_dialog import AddonStoreDialog
        AddonStoreDialog(self.ctx, self).exec()
        self._refresh_ext()
        self._refresh_addons()

    def _install_folder(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Carpeta de la extensión (con manifest.json)")
        if path:
            self.ctx.hub.install(path)

    def _install_zip(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Extensión comprimida", "", "Extensiones (*.zip)")
        if path:
            self.ctx.hub.install(path)

    def _refresh_addons(self) -> None:
        self.addon_list.blockSignals(True)
        self.addon_list.clear()
        for a in self.ctx.userscripts.addons:
            it = QListWidgetItem(f"{a.name}  ·  {a.path.name}")
            it.setData(Qt.ItemDataRole.UserRole, a.name)
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if a.enabled else Qt.CheckState.Unchecked)
            self.addon_list.addItem(it)
        self.addon_list.blockSignals(False)

    def _addon_toggled(self, item: QListWidgetItem) -> None:
        self.ctx.userscripts.set_enabled(item.data(Qt.ItemDataRole.UserRole), item.checkState() == Qt.CheckState.Checked)
        self.store.flush()
        self.ctx.reload_addons()

    def _downloads(self) -> QWidget:
        w, lay = _page("Descargas")
        form = QFormLayout()
        self.dl_dir = QLineEdit(self.store.get("download_dir") or str(self.ctx.default_download_dir()))
        b = QPushButton("Cambiar…")
        row = QHBoxLayout()
        row.addWidget(self.dl_dir, 1)
        row.addWidget(b)

        def pick() -> None:
            d = QFileDialog.getExistingDirectory(self, "Carpeta de descargas", self.dl_dir.text())
            if d:
                self.dl_dir.setText(d)
                self.store.set("download_dir", d)
                self.store.flush()

        b.clicked.connect(pick)
        form.addRow("Guardar en", row)
        lay.addLayout(form)
        lay.addWidget(self._check("Preguntar dónde guardar cada archivo", "ask_download_location"))
        lay.addStretch(1)
        return w

    def _about(self) -> QWidget:
        w, lay = _page(f"{APP_NAME} {APP_VERSION}", "Navegador en Python (PyQt6 + Chromium) protegido por Eagle Claw Antivirus.")
        try:
            from PyQt6.QtCore import PYQT_VERSION_STR, qVersion
            from PyQt6.QtWebEngineCore import qWebEngineChromiumVersion
            lines = f"PyQt6 {PYQT_VERSION_STR} · Qt {qVersion()} · Chromium {qWebEngineChromiumVersion()}"
        except Exception:  # noqa: BLE001
            lines = ""
        lab = QLabel(lines + f"\nDatos del usuario: {data_dir()}")
        lab.setObjectName("muted")
        lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(lab)
        lay.addStretch(1)
        return w

    # ------------------------------------------------------------ estado periodico
    def _tick(self) -> None:
        tor = self.ctx.tor
        if hasattr(self, "conn_status") and self.store.get("proxy_mode") == "tor" and tor.running:
            self.conn_status.setText(f"Tor: iniciando… {tor.progress}%" if tor.progress < 100 else "Tor: conectado.")
