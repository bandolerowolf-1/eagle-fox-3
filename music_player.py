"""Ventana independiente tipo Mini-App con chasis Nemesis Prime v8 + YouTube AdSkip & Anti-Adblock."""
from __future__ import annotations
import math
import os
import os
import random
import subprocess
from PyQt6.QtCore import QPointF, QRect, QRectF, QTimer, QUrl, Qt
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap, QPolygonF, QRadialGradient
from PyQt6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
    QWebEngineUrlRequestInterceptor,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QMainWindow, QPushButton, QSlider, QVBoxLayout, QWidget

H = "https://"
SERVICIOS = [
    ("📺 YouTube Desktop", "https://youtube.com"),
    ("AccuRadio", "https://accuradio.com"),
    ("SomaFM", "https://somafm.com"),
    ("Jamendo Music", "https://jamendo.com"),
    ("Radiooooo", "https://radiooooo.com"),
    ("Jango", "https://jango.com"),
    ("DI.FM EuroDance", "https://www.di.fm/eurodance"),
    ("You42", "https://www.you42.com/"),
    ("TopMediai", "https://es.topmediai.com/app/creation-hub/?language=es"),
    ("Radio Garden", "https://radio.garden/"),
    ("Deezer", "https://deezer.com"),
    ("\u25b6 YouTube Music", H + "music.youtube.com"),
    ("\u25cf Spotify", H + "spotify.com"),
    ("\u2601 SoundCloud", H + "soundcloud.com"),
    ("\ud83d\udce6 Amazon Music", "https://music.amazon.com.mx/"),
    ("\u25c8 Bandcamp", H + "bandcamp.com"),
    ("\u26a1 Audiomack", H + "audiomack.com"),
    ("\u266b Last.fm", H + "www.last.fm"),
    ("\ud83d\udcfb TuneIn", H + "tunein.com"),
    ("\ud83c\uddf2\ud83c\uddfd Radio.net MX", H + "mx.radio.net"),
    ("\ud83c\udfac Odysee", H + "odysee.com"),
    ("\ud83c\udfb5 TikTok Sound Library", "https://www.tiktok.com/tiktokstudio/sound-library"),
    ("\ud83c\uddee\ud83c\uddf9 Italo.nu", "https://www.italo.nu/index.php"),
    ("\ud83d\udd0a Hearthis.at", "https://hearthis.at/"),
    ("\ud83d\udd25 Audius Trending", "https://audius.co/trending?timeRange=week"),
    ("\ud83e\udd20 Mix Grupero MX", "https://emisoras.com.mx/mix-grupero/"),
    ("\u2764 iHeartRadio MX", "https://iheartradio.mx/"),
    ("\ud83c\udfb6 SoundBliz", H + "soundbliz.com"),
    ("\ud83c\udf00 Hypnose MX", "https://hypnose.com.mx/"),
    ("\ud83c\udfa5 Dailymotion Music", "https://dailymotion.com"),
    ("Vimeo Music", "https://vimeo.com/categories/music"),
    ("📸 Instagram Web", "https://instagram.com"),
    ("📘 Facebook Watch", "https://facebook.com"),
    ("🎤 myTuner Hip-Hop", "https://mytuner-radio.com/es/emisora/genero/hip-hop-estaciones"),
    ("📻 Live365 Hip-Hop", "https://live365.com"),
    ("🔥 The Beat 181.FM (HipHop/R&B)", "https://my-radios.com"),
    ("🗽 HOT 97 Hip-Hop", "https://hot97.com"),
    ("🇫🇷 HipHopRadio.fr", "https://hiphopradio.fr"),
    ("📻 Oldschool HipHop (laut.fm)", "https://laut.fm/oldschool-hiphop"),
    ("🪩 Disco Music Radio (DMR)", "https://discomusicradio.com/"),
    ("🇫🇷 RFI en Español (En Vivo)", "https://www.rfi.fr/es/en-vivo"),
    ("📻 Chilango Radio", "https://chilangoradio.com"),
    ("🪩 La Disco Radio", "https://ladiscoradio.com/"),
    ("🌐 Internet-Radio Eurodance", "https://internet-radio.com"),
    ("🕺 Discoteca 90 (Dance 90)", "https://discoteca90.com"),
    ("EurodanceClassic", "https://radio-eurodance-classic.torontocast.stream/"),
]

AD_DOMAINS = (
    "doubleclick.net",
    "googlesyndication.com",
    "googleadservices.com",
    "adservice.google.",
    "pagead2.googlesyndication.com",
    "tpc.googlesyndication.com",
    "adnxs.com",
    "adsrvr.org",
    "taboola.com",
    "outbrain.com",
    "criteo.com",
    "criteo.net",
    "rubiconproject.com",
    "pubmatic.com",
    "openx.net",
    "casalemedia.com",
    "advertising.com",
    "amazon-adsystem.com",
    "moatads.com",
    "scorecardresearch.com",
    "quantserve.com",
    "adroll.com",
    "bidswitch.net",
    "smartadserver.com",
    "yieldmo.com",
    "sharethrough.com",
    "33across.com",
    "triplelift.com",
    "gumgum.com",
    "mediavine.com",
    "adthrive.com",
    "popads.net",
    "popcash.net",
    "propellerads.com",
    "exoclick.com",
    "juicyads.com",
    "trafficjunky.com",
    "revcontent.com",
    "mgid.com",
    "zedo.com",
    "adform.net",
    "ads-twitter.com",
    "analytics.tiktok.com",
    
)

YT_AD_PATTERNS = (
    "/pagead/",
    "/ptracking",
    "/api/stats/ads",
    "/get_midroll_",
    "googleads.g.doubleclick.net",
    "youtube.com/api/stats/qoe?adformat=",
    "youtube.com/pagead/",
    "youtube.com/get_video_info?html5=1&adformat=",
)


class EagleShieldInterceptor(QWebEngineUrlRequestInterceptor):
    def __init__(self, on_block_callback=None, parent=None) -> None:
        super().__init__(parent)
        self.blocked_count = 0
        self.on_block = on_block_callback

    def interceptRequest(self, info) -> None:
        url = info.requestUrl().toString().lower()
        host = info.requestUrl().host().lower()

        if any(ad == host or host.endswith("." + ad) or ad in host for ad in AD_DOMAINS):
            info.block(True)
            self.blocked_count += 1
            if self.on_block:
                self.on_block(self.blocked_count)
            return

        if any(pat in url for pat in YT_AD_PATTERNS):
            info.block(True)
            self.blocked_count += 1
            if self.on_block:
                self.on_block(self.blocked_count)


class SafeAudioWebPage(QWebEnginePage):
    def __init__(self, profile, parent=None, on_popup_blocked=None) -> None:
        super().__init__(profile, parent)
        self.on_popup_blocked = on_popup_blocked

    def createWindow(self, _type):
        tmp = QWebEnginePage(self.profile(), self)

        def _go(url):
            host = url.host()
            if not host:
                return
            if host.endswith("somafm.com") or host.endswith("jamendo.com"):
                self.setUrl(url)
            elif self.on_popup_blocked:
                self.on_popup_blocked()
            tmp.deleteLater()

        tmp.urlChanged.connect(_go)
        return tmp


def _build_circular_cone(pix: QPixmap, cx_ratio: float, cy_ratio: float, r_ratio: float) -> QPixmap:
    if pix.isNull():
        return QPixmap()
    sw, sh = pix.width(), pix.height()
    radius = int(min(sw, sh) * r_ratio)
    cx = int(sw * cx_ratio)
    cy = int(sh * cy_ratio)
    crop = pix.copy(QRect(cx - radius, cy - radius, radius * 2, radius * 2))
    out = QPixmap(radius * 2, radius * 2)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    from PyQt6.QtGui import QPainterPath
    path = QPainterPath()
    path.addEllipse(QRectF(0, 0, radius * 2, radius * 2))
    p.setClipPath(path)
    p.drawPixmap(0, 0, crop)
    p.end()
    return out


class NemesisChassisWidget(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.audio_active = False
        self.bass_level = 0.0
        self.mid_level = 0.0
        self.phase = 0.0

        skin_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nemesis_skin.png")
        self.skin_pix = QPixmap(skin_path) if os.path.exists(skin_path) else QPixmap()
        self.cone_l = _build_circular_cone(self.skin_pix, 0.256, 0.892, 0.068)
        self.cone_r = _build_circular_cone(self.skin_pix, 0.744, 0.892, 0.068)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick_audio)
        self._timer.start()

    def stop_timer(self) -> None:
        if self._timer.isActive():
            self._timer.stop()

    def set_audio_active(self, active: bool) -> None:
        self.audio_active = active
        if not active:
            self.bass_level = 0.0
            self.mid_level = 0.0
            self.update()

    def _tick_audio(self) -> None:
        if self.audio_active:
            self.phase += 0.34
            beat = abs(math.sin(self.phase)) ** 2
            target_b = min(1.0, beat * 0.80 + random.uniform(0.0, 0.32))
            target_m = min(1.0, abs(math.cos(self.phase * 1.45)) * 0.72 + random.uniform(0.0, 0.34))
            self.bass_level = self.bass_level * 0.40 + target_b * 0.60
            self.mid_level = self.mid_level * 0.46 + target_m * 0.54
            self.update()
        elif self.bass_level > 0.01 or self.mid_level > 0.01:
            self.bass_level *= 0.78
            self.mid_level *= 0.78
            self.update()

    def _draw_screw(self, p: QPainter, x: float, y: float, r: float = 4.2) -> None:
        p.setPen(QPen(QColor("#090C10"), 1.2))
        p.setBrush(QColor("#1A202B"))
        p.drawEllipse(QPointF(x, y), r + 1.2, r + 1.2)
        grad = QRadialGradient(x - r * 0.3, y - r * 0.3, r * 1.3)
        grad.setColorAt(0.0, QColor("#A6B6CC"))
        grad.setColorAt(0.6, QColor("#536175"))
        grad.setColorAt(1.0, QColor("#1F2633"))
        p.setPen(QPen(QColor("#7889A3"), 0.8))
        p.setBrush(grad)
        p.drawEllipse(QPointF(x, y), r, r)
        p.setPen(QPen(QColor("#0E1218"), 1.1))
        p.drawLine(QPointF(x - r * 0.55, y - r * 0.55), QPointF(x + r * 0.55, y + r * 0.55))
        p.drawLine(QPointF(x + r * 0.55, y - r * 0.55), QPointF(x - r * 0.55, y + r * 0.55))

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w, h = self.width(), self.height()
        pulse = self.bass_level
        mid = self.mid_level

        p.fillRect(self.rect(), QColor("#06080B"))

        top_h = 66
        bot_h = 98
        side_w = 20
        mid_h = max(10, h - top_h - bot_h)

        if not self.skin_pix.isNull():
            sw, sh = self.skin_pix.width(), self.skin_pix.height()
            src_top = QRect(0, int(sh * 0.048), sw, int(sh * 0.088))
            p.drawPixmap(QRect(0, 0, w, top_h), self.skin_pix, src_top)

            src_left = QRect(0, int(sh * 0.16), int(sw * 0.024), int(sh * 0.64))
            src_right = QRect(int(sw * 0.976), int(sh * 0.16), int(sw * 0.024), int(sh * 0.64))
            p.drawPixmap(QRect(0, top_h, side_w, mid_h), self.skin_pix, src_left)
            p.drawPixmap(QRect(w - side_w, top_h, side_w, mid_h), self.skin_pix, src_right)

            src_bot_l = QRect(0, int(sh * 0.818), int(sw * 0.365), int(sh * 0.182))
            src_bot_r = QRect(int(sw * 0.635), int(sh * 0.818), int(sw * 0.365), int(sh * 0.182))
            bot_side_w = int(w * 0.355)
            p.drawPixmap(QRect(0, h - bot_h, bot_side_w, bot_h), self.skin_pix, src_bot_l)
            p.drawPixmap(QRect(w - bot_side_w, h - bot_h, bot_side_w, bot_h), self.skin_pix, src_bot_r)
        else:
            p.setPen(QPen(QColor("#3E4A5E"), 2))
            p.setBrush(QColor("#141922"))
            p.drawRect(0, 0, w, top_h)
            p.drawRect(0, h - bot_h, w, bot_h)

        cx = w / 2.0
        console_w = max(310, int(w * 0.31))
        console_x = int(cx - console_w / 2)
        console_y = h - bot_h

        g_deck = QLinearGradient(0, console_y, 0, h)
        g_deck.setColorAt(0.0, QColor("#293240"))
        g_deck.setColorAt(0.25, QColor("#161B24"))
        g_deck.setColorAt(0.85, QColor("#0C0F14"))
        g_deck.setColorAt(1.0, QColor("#1D2430"))
        p.setPen(QPen(QColor("#526178"), 1.6))
        p.setBrush(g_deck)
        p.drawRoundedRect(QRectF(console_x, console_y + 2, console_w, bot_h - 4), 8, 8)

        p.setPen(QPen(QColor("#00E5FF"), 1.6))
        p.drawLine(QPointF(console_x + 12, console_y + 2), QPointF(console_x + console_w - 12, console_y + 2))

        vu_x = console_x + 18
        vu_y = console_y + 8
        vu_w = console_w - 36
        vu_h = 11
        p.setPen(QPen(QColor("#3D4A5E"), 1.0))
        p.setBrush(QColor("#05080C"))
        p.drawRoundedRect(QRectF(vu_x, vu_y, vu_w, vu_h), 3, 3)

        segs = 24
        seg_gap = 2.0
        seg_w = (vu_w - 6 - seg_gap * (segs - 1)) / segs
        active_segs = int(round(max(pulse, mid) * segs))
        for s in range(segs):
            sx = vu_x + 3 + s * (seg_w + seg_gap)
            if s < active_segs:
                col = QColor("#FF1E38") if s >= 19 else QColor("#00E5FF")
            else:
                col = QColor("#11232B")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(sx, vu_y + 2, seg_w, vu_h - 4), 1.0, 1.0)

        scy = h - 49.0
        for idx_s, (scx, cone_pix) in enumerate(((w * 0.256, self.cone_l), (w * 0.744, self.cone_r))):
            val = pulse if idx_s == 0 else mid
            base_r = 37.0
            dyn_r = base_r + val * 6.5

            if val > 0.03:
                halo = QRadialGradient(scx, scy, dyn_r + 16.0)
                halo.setColorAt(0.35, QColor(0, 229, 255, int(155 * val)))
                halo.setColorAt(0.75, QColor(0, 229, 255, int(65 * val)))
                halo.setColorAt(1.0, QColor(0, 229, 255, 0))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(halo)
                p.drawEllipse(QPointF(scx, scy), dyn_r + 16.0, dyn_r + 16.0)

            if not cone_pix.isNull():
                target = QRect(int(scx - dyn_r), int(scy - dyn_r), int(dyn_r * 2), int(dyn_r * 2))
                p.drawPixmap(target, cone_pix)

            ring_col = QColor("#FF1E38") if val > 0.82 else QColor(0, 229, 255, int(140 + val * 115))
            p.setPen(QPen(ring_col, 2.2 + val * 1.4))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(scx, scy), dyn_r - 1.0, dyn_r - 1.0)

        if pulse > 0.04 and not self.skin_pix.isNull():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(255, 30, 56, int(135 * pulse)))
            p.drawEllipse(QPointF(cx - 14, 29), 12 + pulse * 4, 5 + pulse * 2)
            p.drawEllipse(QPointF(cx + 14, 29), 12 + pulse * 4, 5 + pulse * 2)

        for side in (-1, 1):
            vent_x = 5.0 if side == -1 else w - 11.0
            vent_top = top_h + 24.0
            vent_h = max(20.0, mid_h - 48.0)
            p.setPen(QPen(QColor("#2A3342"), 1.0))
            p.setBrush(QColor("#090C10"))
            p.drawRoundedRect(QRectF(vent_x, vent_top, 6.0, vent_h), 2.5, 2.5)
            glow_h = vent_h * (0.25 + pulse * 0.75)
            glow_y = vent_top + (vent_h - glow_h) * 0.5
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 229, 255, int(110 + pulse * 145)))
            p.drawRoundedRect(QRectF(vent_x + 1.5, glow_y, 3.0, glow_h), 1.5, 1.5)

        visor_rect = QRectF(side_w - 1, top_h - 1, w - side_w * 2 + 2, mid_h + 2)
        p.setPen(QPen(QColor("#040608"), 4.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(visor_rect, 6, 6)
        p.setPen(QPen(QColor("#5C6E8A"), 1.3))
        p.drawRoundedRect(visor_rect.adjusted(-2, -2, 2, 2), 7, 7)

        corners = [
            QPolygonF([QPointF(0, 0), QPointF(34, 0), QPointF(22, 14), QPointF(14, 22), QPointF(0, 34)]),
            QPolygonF([QPointF(w, 0), QPointF(w - 34, 0), QPointF(w - 22, 14), QPointF(w - 14, 22), QPointF(w, 34)]),
            QPolygonF([QPointF(0, h), QPointF(34, h), QPointF(22, h - 14), QPointF(14, h - 22), QPointF(0, h - 34)]),
            QPolygonF([QPointF(w, h), QPointF(w - 34, h), QPointF(w - 22, h - 14), QPointF(w - 14, h - 22), QPointF(w, h - 34)]),
        ]
        g_plate = QLinearGradient(0, 0, 36, 36)
        g_plate.setColorAt(0.0, QColor("#3D495C"))
        g_plate.setColorAt(0.5, QColor("#1E2530"))
        g_plate.setColorAt(1.0, QColor("#0E1218"))
        for poly in corners:
            p.setPen(QPen(QColor("#6E809C"), 1.4))
            p.setBrush(g_plate)
            p.drawPolygon(poly)

        for sx, sy in (
            (11.0, 11.0), (w - 11.0, 11.0),
            (11.0, h - 11.0), (w - 11.0, h - 11.0),
            (10.0, top_h + 10.0), (w - 10.0, top_h + 10.0),
            (10.0, h - bot_h - 10.0), (w - 10.0, h - bot_h - 10.0),
            (console_x + 9.0, console_y + 12.0), (console_x + console_w - 9.0, console_y + 12.0),
        ):
            self._draw_screw(p, sx, sy, 3.8)

        p.setPen(QPen(QColor("#788AA6"), 2.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(1, 1, w - 2, h - 2))
        p.setPen(QPen(QColor("#090C10"), 2.0))
        p.drawRect(QRectF(3, 3, w - 6, h - 6))


class MusicPlayerWindow(QMainWindow):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("EAGLE FOX // NEMESIS PRIME AUDIO DECK")
        self.resize(1120, 780)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self.chassis = NemesisChassisWidget(self)
        self.chassis.setObjectName("nemesisChassis")
        outer = QVBoxLayout(self.chassis)
        outer.setContentsMargins(20, 66, 20, 98)
        outer.setSpacing(0)

        screen_frame = QFrame(self.chassis)
        screen_frame.setObjectName("nemesisScreenFrame")
        lay = QVBoxLayout(screen_frame)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(0)

        bar = QWidget(screen_frame)
        bar.setObjectName("musicHudBar")
        blay = QHBoxLayout(bar)
        blay.setContentsMargins(10, 5, 10, 5)
        blay.setSpacing(6)

        badge = QLabel("AUDIO DECK", bar)
        badge.setObjectName("hudBadge")
        blay.addWidget(badge)

        self.view = QWebEngineView(screen_frame)
        profile = QWebEngineProfile.defaultProfile()
        profile.setHttpUserAgent(
            "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)

        self.shield = EagleShieldInterceptor(on_block_callback=self._on_ad_blocked, parent=self)
        profile.setUrlRequestInterceptor(self.shield)
        self._install_adblock_script(profile)

        page = SafeAudioWebPage(profile, self.view, on_popup_blocked=self._on_popup_blocked)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode, True)
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
        page.recentlyAudibleChanged.connect(self._on_audio_state_changed)
        self.view.setPage(page)
        self.view.loadFinished.connect(lambda _ok: self._set_volume(self.vol_slider.value()))

        self._btns: list[QPushButton] = []
        for idx, (nombre, url) in enumerate(SERVICIOS[:4]):
            btn = QPushButton(nombre, bar)
            btn.setObjectName("hudTab")
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _c, u=url, i=idx: self._seleccionar(i))
            blay.addWidget(btn)
            self._btns.append(btn)

        self.combo = QComboBox(bar)
        self.combo.setObjectName("hudCombo")
        self.combo.setMinimumWidth(185)
        for nombre, _url in SERVICIOS:
            self.combo.addItem(nombre)
        self.combo.currentIndexChanged.connect(self._seleccionar)
        blay.addWidget(self.combo)
        blay.addStretch(1)

        self.shield_badge = QLabel("SHIELD + YT-SKIP: ON", bar)
        self.shield_badge.setObjectName("shieldBadge")
        blay.addWidget(self.shield_badge)

        self.btn_mute = QPushButton("\U0001f50a", bar)
        self.btn_mute.setObjectName("hudNav")
        self.btn_mute.setToolTip("Silenciar / Activar audio")
        self.btn_mute.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mute.clicked.connect(self._toggle_mute)

        self.vol_slider = QSlider(Qt.Orientation.Horizontal, bar)
        self.vol_slider.setObjectName("hudVolume")
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(100)
        self.vol_slider.setFixedWidth(95)
        self.vol_slider.setToolTip("Volumen maestro de la radio (100%)")
        self.vol_slider.valueChanged.connect(self._set_volume)

        blay.addWidget(self.btn_mute)
        blay.addWidget(self.vol_slider)

        btn_back = QPushButton("\u2190", bar)
        btn_back.setObjectName("hudNav")
        btn_back.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_back.clicked.connect(self.view.back)

        btn_rel = QPushButton("\u21bb", bar)
        btn_rel.setObjectName("hudNav")
        btn_rel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rel.clicked.connect(self.view.reload)

        blay.addWidget(btn_back)
        blay.addWidget(btn_rel)

        lay.addWidget(bar)
        lay.addWidget(self.view, 1)
        outer.addWidget(screen_frame, 1)

        self._mech_keys: list[QPushButton] = []
        keys_spec = [
            ("PREV", "\u25c0\u25c0", "Atr\u00e1s", self.view.back, False),
            ("REV", "\u21bb", "Recargar", self.view.reload, False),
            ("PRIME", "\u25c8", "Alternar Play / Pausa", self._toggle_media_play, True),
            ("STOP", "\u25a0", "Detener", self.view.stop, False),
            ("NEXT", "\u25b6\u25b6", "Adelante", self.view.forward, False),
        ]
        for tag, sym, tip, fn, is_core in keys_spec:
            kb = QPushButton(f"{tag}\n{sym}", self.chassis)
            kb.setToolTip(tip)
            kb.setCursor(Qt.CursorShape.PointingHandCursor)
            kb.setObjectName("mechCoreKey" if is_core else "mechKey")
            kb.clicked.connect(fn)
            self._mech_keys.append(kb)

        css = (
            "QFrame#nemesisScreenFrame { background: #07090C; border: 1px solid #3D4756; border-radius: 4px; }"
            "QWidget#musicHudBar { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #1D232E, stop:1 #0E1117); border-bottom: 2px solid #FF1E38; }"
            "QLabel#hudBadge { background: #1A080C; color: #FF2E46; border: 1px solid #FF2E46; border-radius: 4px; padding: 3px 8px; font-weight: 900; font-size: 11px; letter-spacing: 1.4px; }"
            "QLabel#shieldBadge { background: #062129; color: #00E5FF; border: 1px solid #00B8D4; border-radius: 4px; padding: 3px 8px; font-weight: 800; font-size: 10px; letter-spacing: 1px; }"
            "QPushButton#hudTab { background: #141821; color: #E2E8F0; border: 1px solid #3D4756; border-radius: 6px; padding: 4px 10px; font-weight: 700; }"
            "QPushButton#hudTab:hover { border: 1px solid #00E5FF; color: #FFFFFF; }"
            "QPushButton#hudTab:checked { background: #241218; color: #FF334B; border: 1px solid #FF334B; border-bottom: 3px solid #00E5FF; font-weight: 800; }"
            "QComboBox#hudCombo { background: #141821; color: #00E5FF; border: 1px solid #00A8BD; border-radius: 6px; padding: 4px 9px; font-weight: 700; }"
            "QComboBox#hudCombo:hover { border: 1px solid #FF243E; }"
            "QComboBox#hudCombo QAbstractItemView { background: #141820; color: #E6EDF5; selection-background-color: #FF1E38; selection-color: #FFFFFF; border: 1px solid #FF1E38; }"
            "QPushButton#hudNav { background: #161B24; color: #00E5FF; border: 1px solid #3D4756; border-radius: 6px; padding: 4px 8px; font-weight: 800; }"
            "QPushButton#hudNav:hover { border: 1px solid #FF243E; color: #FF243E; }"
            "QPushButton#mechKey { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #384457, stop:0.15 #222936, stop:0.85 #131720, stop:1 #0A0C10); color: #B8C7DC; border: 1px solid #596982; border-top: 2px solid #00E5FF; border-bottom: 4px solid #07090C; border-radius: 5px; font-weight: 900; font-size: 9px; }"
            "QPushButton#mechKey:hover { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #46556E, stop:1 #1B222E); color: #00E5FF; border: 1px solid #00E5FF; border-top: 2px solid #7DF3FF; border-bottom: 4px solid #07090C; }"
            "QPushButton#mechKey:pressed { background: #0C0F14; color: #FF243E; border: 1px solid #FF243E; border-top: 2px solid #FF243E; border-bottom: 1px solid #FF243E; padding-top: 4px; }"
            "QPushButton#mechCoreKey { background: qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #4A1922, stop:0.2 #2B1016, stop:1 #12070A); color: #FF334B; border: 1px solid #FF243E; border-top: 2px solid #FF6B7D; border-bottom: 4px solid #07090C; border-radius: 6px; font-weight: 900; font-size: 10px; }"
            "QPushButton#mechCoreKey:hover { background: #5E1E2A; color: #FFFFFF; border: 1px solid #00E5FF; }"
            "QPushButton#mechCoreKey:pressed { background: #14070A; border-bottom: 1px solid #00E5FF; padding-top: 4px; }"
        )
        self.setStyleSheet(css)

        self.setCentralWidget(self.chassis)
        self.view.setUrl(QUrl(dict(SERVICIOS).get(self.combo.currentText())))

    def _install_adblock_script(self, profile: QWebEngineProfile) -> None:
        scripts = profile.scripts()
        for existing in scripts.find("EagleShieldCosmetic"):
            scripts.remove(existing)

        js_filter = """
        (function() {
            const css = `
                ins.adsbygoogle, [id^="google_ads_iframe"], [id^="div-gpt-ad"],
                .ad-container, .ad-banner, .advertisement, .sponsored-ad,
                ytd-ad-slot-renderer, ytd-banner-promo-renderer, ytd-promoted-sparkles-web-renderer,
                ytd-display-ad-renderer, ytd-statement-banner-renderer, ytd-in-feed-ad-layout-renderer,
                ytmusic-mealbar-promo-renderer, ytmusic-statement-banner-renderer,
                #player-ads, #masthead-ad, .ytp-ad-overlay-container, .ytp-ad-message-container {
                    display: none !important;
                    visibility: hidden !important;
                    height: 0 !important;
                    max-height: 0 !important;
                }
            `;
            const injectStyle = () => {
                if (document.head && !document.getElementById('eagle-shield-css')) {
                    const st = document.createElement('style');
                    st.id = 'eagle-shield-css';
                    st.textContent = css;
                    document.head.appendChild(st);
                }
            };

            const nukeYouTubeAds = () => {
                if (!location.hostname.includes('youtube.com')) return;

                // 1. Cerrar modal anti-adblock si aparece
                const enforcement = document.querySelector('ytd-enforcement-message-view-model, tp-yt-paper-dialog:has(ytd-enforcement-message-view-model)');
                if (enforcement) {
                    enforcement.remove();
                    const v = document.querySelector('video');
                    if (v && v.paused) v.play().catch(() => {});
                }

                // 2. Detectar si hay anuncio reproduciéndose en el player
                const player = document.querySelector('.html5-video-player');
                const adShowing = player && (player.classList.contains('ad-showing') || player.classList.contains('ad-interrupting'));
                const video = document.querySelector('video');

                if (adShowing && video) {
                    video.muted = true;
                    if (isFinite(video.duration) && video.duration > 0) {
                        video.currentTime = video.duration;
                    }
                    video.playbackRate = 16.0;
                } else if (video && video.playbackRate > 2.0) {
                    video.playbackRate = 1.0;
                    video.muted = false;
                }

                // 3. Hacer clic automático en todos los botones de Saltar Anuncio
                const skipSelectors = [
                    '.ytp-ad-skip-button',
                    '.ytp-ad-skip-button-modern',
                    '.ytp-skip-ad-button',
                    'button[id^="skip-button"]',
                    '.ytp-ad-overlay-close-button'
                ];
                for (const sel of skipSelectors) {
                    document.querySelectorAll(sel).forEach(btn => {
                        try { btn.click(); } catch (e) {}
                    });
                }
            };

            injectStyle();
            window.addEventListener('DOMContentLoaded', injectStyle);
            setInterval(nukeYouTubeAds, 250);
        })();
        """
        script = QWebEngineScript()
        script.setName("EagleShieldCosmetic")
        script.setSourceCode(js_filter)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(True)
        scripts.insert(script)

    def _on_ad_blocked(self, total: int) -> None:
        QTimer.singleShot(0, lambda: self.shield_badge.setText(f"SHIELD + YT: {total} BLOCKED"))

    def _on_popup_blocked(self) -> None:
        self.shield.blocked_count += 1
        self._on_ad_blocked(self.shield.blocked_count)

    def _toggle_media_play(self) -> None:
        self.view.page().runJavaScript(
            "(() => { const m = document.querySelector('video, audio'); if (m) { m.paused ? m.play() : m.pause(); } })();"
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        w, h = self.chassis.width(), self.chassis.height()
        cx = w // 2
        console_w = max(310, int(w * 0.31))
        inner_w = console_w - 28
        gap = 5
        key_w = (inner_w - gap * 4) // 5
        key_h = 54
        start_x = cx - (key_w * 5 + gap * 4) // 2
        y = h - 72
        for i, kb in enumerate(self._mech_keys):
            kb.setGeometry(start_x + i * (key_w + gap), y, key_w, key_h)

    def _toggle_mute(self) -> None:
        muted = not self.view.page().isAudioMuted()
        self.view.page().setAudioMuted(muted)
        self.btn_mute.setText("\U0001f507" if muted else "\U0001f50a")

    def _set_volume(self, val: int) -> None:
        self.vol_slider.setToolTip(f"Volumen maestro de la radio ({val}%)")
        if val == 0:
            self.btn_mute.setText("\U0001f507")
            self.view.page().setAudioMuted(True)
        else:
            if self.view.page().isAudioMuted():
                self.view.page().setAudioMuted(False)
            self.btn_mute.setText("\U0001f50a")

        # Control directo sobre el/los Sink Inputs activos en PulseAudio / PipeWire
        try:
            out = subprocess.check_output(["pactl", "list", "short", "sink-inputs"], text=True, timeout=0.4)
            for line in out.splitlines():
                parts = line.split()
                if parts and parts[0].isdigit():
                    subprocess.run(["pactl", "set-sink-input-volume", parts[0], f"{val}%"], check=False, timeout=0.3)
        except Exception:
            pass

    def _on_audio_state_changed(self, audible: bool) -> None:
        self.chassis.set_audio_active(audible)

    def _seleccionar(self, idx: int) -> None:
        if idx < 0 or idx >= len(SERVICIOS):
            return
        for i, b in enumerate(self._btns):
            b.setChecked(i == idx)
        if self.combo.currentIndex() != idx:
            self.combo.blockSignals(True)
            self.combo.setCurrentIndex(idx)
            self.combo.blockSignals(False)
        self.view.setUrl(QUrl(list(dict(SERVICIOS).values())[idx]))

    def closeEvent(self, event) -> None:
        self.chassis.stop_timer()
        self.view.stop()
        super().closeEvent(event)
