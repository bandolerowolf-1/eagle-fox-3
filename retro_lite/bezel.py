import json
from pathlib import Path
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
    QPolygonF, QRadialGradient,
)

THEMES_DIR = Path(__file__).parent / "themes"
BEZELS_DIR = Path.home() / ".eaglefox/bezels"


class EmulatorBezel:
    """Marco fino tuneado estilo armadura cyber-carbono con garras y luces LED."""

    def __init__(self, theme_name: str = "batocera_hyper", core_name: str = "") -> None:
        self.theme_name = theme_name.replace("[ES] ", "")
        self.core_name = core_name
        self.mode = 0  # 0 = tuneo completo, 1 = hilo neon minimal, 2 = limpio
        self.accent = QColor("#ff9f1c")
        self.accent2 = QColor("#00f5d4")
        self.custom_png: QPixmap | None = None
        self._carbon = self._make_carbon_tile()
        self._load_style()

    def _make_carbon_tile(self) -> QPixmap:
        pm = QPixmap(6, 6)
        pm.fill(QColor(13, 16, 20))
        p = QPainter(pm)
        p.fillRect(0, 0, 3, 3, QColor(28, 33, 41))
        p.fillRect(3, 3, 3, 3, QColor(28, 33, 41))
        p.fillRect(0, 3, 3, 1, QColor(8, 10, 13))
        p.end()
        return pm

    def _load_style(self) -> None:
        cfg = THEMES_DIR / f"{self.theme_name}.json"
        if cfg.is_file():
            try:
                data = json.loads(cfg.read_text(encoding="utf-8"))
                self.accent = QColor(data.get("accent", "#ff9f1c"))
                self.accent2 = QColor(data.get("accent2", "#00f5d4"))
            except Exception:
                pass
        BEZELS_DIR.mkdir(parents=True, exist_ok=True)
        for cand in (f"{self.theme_name}.png", f"{self.core_name.lower()}.png", "default.png"):
            p = BEZELS_DIR / cand
            if p.is_file():
                pm = QPixmap(str(p))
                if not pm.isNull():
                    self.custom_png = pm
                    break

    def cycle_mode(self) -> None:
        self.mode = (self.mode + 1) % 3

    def paint_background(self, p: QPainter, W: int, H: int, _game_rect: QRectF) -> None:
        p.fillRect(0, 0, W, H, QColor("#000000"))

    def _draw_claw_corner(self, p: QPainter, cx: float, cy: float, sx: int, sy: int) -> None:
        """Dibuja una esquinera afilada tipo armadura/garra con nucleo neon."""
        p.save()
        p.translate(cx, cy)
        p.scale(sx, sy)

        # Placa blindada angular
        armor = QPolygonF([
            QPointF(0, 0), QPointF(54, 0), QPointF(42, 11),
            QPointF(18, 11), QPointF(11, 18), QPointF(11, 42), QPointF(0, 54),
        ])
        g = QLinearGradient(0, 0, 48, 48)
        g.setColorAt(0.0, QColor(72, 82, 98))
        g.setColorAt(0.5, QColor(24, 28, 36))
        g.setColorAt(1.0, QColor(50, 58, 70))
        p.setPen(QPen(QColor(135, 150, 170), 1.3))
        p.setBrush(g)
        p.drawPolygon(armor)

        # Colmillos interiores luminosos
        fang1 = QPolygonF([QPointF(13, 13), QPointF(29, 13), QPointF(18, 19)])
        fang2 = QPolygonF([QPointF(13, 13), QPointF(13, 29), QPointF(19, 18)])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.accent2)
        p.drawPolygon(fang1)
        p.drawPolygon(fang2)

        # Nucleo energetico en el vertice
        rg = QRadialGradient(QPointF(12, 12), 11)
        rg.setColorAt(0.0, QColor("#ffffff"))
        rg.setColorAt(0.4, self.accent2)
        rg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(rg)
        p.drawEllipse(QPointF(12, 12), 9, 9)
        p.restore()

    def _draw_center_emblem(self, p: QPainter, cx: float, cy: float, flip_y: int) -> None:
        """Emblema central estilo mascara/reactor con ojos neon."""
        p.save()
        p.translate(cx, cy)
        p.scale(1, flip_y)

        crest = QPolygonF([
            QPointF(-34, 0), QPointF(34, 0), QPointF(24, 15),
            QPointF(9, 21), QPointF(0, 25), QPointF(-9, 21), QPointF(-24, 15),
        ])
        cg = QLinearGradient(-30, 0, 30, 24)
        cg.setColorAt(0.0, QColor(30, 35, 44))
        cg.setColorAt(0.5, QColor(68, 78, 94))
        cg.setColorAt(1.0, QColor(24, 28, 36))
        p.setPen(QPen(self.accent2, 1.4))
        p.setBrush(cg)
        p.drawPolygon(crest)

        # Ojos afilados luminosos
        eye_l = QPolygonF([QPointF(-15, 9), QPointF(-4, 12), QPointF(-11, 15)])
        eye_r = QPolygonF([QPointF(15, 9), QPointF(4, 12), QPointF(11, 15)])
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.accent2)
        p.drawPolygon(eye_l)
        p.drawPolygon(eye_r)

        # Nucleo central
        p.setBrush(self.accent)
        p.drawEllipse(QPointF(0, 17), 3.0, 3.0)
        p.restore()

    def _draw_led_strip(self, p: QPainter, rect: QRectF, col: QColor, horiz: bool) -> None:
        # Halo exterior
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(col.red(), col.green(), col.blue(), 65))
        p.drawRoundedRect(rect.adjusted(-3, -3, 3, 3), 4, 4)

        # Segmentos tipo difusor LED
        p.setBrush(col)
        steps = 7
        if horiz:
            sw = (rect.width() - (steps - 1) * 3) / steps
            for i in range(steps):
                p.drawRoundedRect(QRectF(rect.x() + i * (sw + 3), rect.y(), sw, rect.height()), 1.5, 1.5)
        else:
            sh = (rect.height() - (steps - 1) * 3) / steps
            for i in range(steps):
                p.drawRoundedRect(QRectF(rect.x(), rect.y() + i * (sh + 3), rect.width(), sh), 1.5, 1.5)

    def paint_overlay(self, p: QPainter, W: int, H: int) -> None:
        if self.mode == 2:
            return
        if self.custom_png is not None:
            p.drawPixmap(0, 0, W, H, self.custom_png)
            return

        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self.mode == 1:
            # Modo minimal: doble hilo laser delgado
            p.setPen(QPen(self.accent2, 2.0))
            p.drawRoundedRect(QRectF(3, 3, W - 6, H - 6), 10, 10)
            p.setPen(QPen(QColor(self.accent.red(), self.accent.green(), self.accent.blue(), 140), 1.0))
            p.drawRoundedRect(QRectF(7, 7, W - 14, H - 14), 8, 8)
            p.restore()
            return

        b = 11.0  # marco super delgado (11 px) para no robar pantalla
        outer = QPainterPath()
        outer.addRect(QRectF(0, 0, W, H))
        inner = QPainterPath()
        inner.addRoundedRect(QRectF(b, b, W - b * 2, H - b * 2), 12, 12)
        ring = outer.subtracted(inner)

        # Base de fibra de carbono + brillo metalico
        p.fillPath(ring, QBrush(self._carbon))
        shine = QLinearGradient(0, 0, W, H)
        shine.setColorAt(0.0, QColor(110, 125, 145, 95))
        shine.setColorAt(0.5, QColor(15, 18, 24, 150))
        shine.setColorAt(1.0, QColor(110, 125, 145, 95))
        p.fillPath(ring, shine)

        # Filete interior cromado y laser neon
        p.setPen(QPen(QColor(150, 165, 185, 200), 1.2))
        p.drawRoundedRect(QRectF(b, b, W - b * 2, H - b * 2), 12, 12)
        p.setPen(QPen(self.accent2, 1.1))
        p.drawRoundedRect(QRectF(b - 2.5, b - 2.5, W - (b - 2.5) * 2, H - (b - 2.5) * 2), 14, 14)

        # Tiras LED segmentadas (arriba, abajo y lados)
        self._draw_led_strip(p, QRectF(W * 0.16, 3.5, W * 0.22, 3.5), self.accent2, True)
        self._draw_led_strip(p, QRectF(W * 0.62, 3.5, W * 0.22, 3.5), self.accent, True)
        self._draw_led_strip(p, QRectF(W * 0.16, H - 7.0, W * 0.22, 3.5), self.accent2, True)
        self._draw_led_strip(p, QRectF(W * 0.62, H - 7.0, W * 0.22, 3.5), self.accent, True)

        self._draw_led_strip(p, QRectF(3.5, H * 0.20, 3.5, H * 0.22), self.accent2, False)
        self._draw_led_strip(p, QRectF(3.5, H * 0.58, 3.5, H * 0.22), self.accent, False)
        self._draw_led_strip(p, QRectF(W - 7.0, H * 0.20, 3.5, H * 0.22), self.accent2, False)
        self._draw_led_strip(p, QRectF(W - 7.0, H * 0.58, 3.5, H * 0.22), self.accent, False)

        # Rejillas de ventilacion laterales (vents)
        p.setPen(QPen(QColor(160, 175, 195, 180), 1.3))
        for vy in range(int(H * 0.46), int(H * 0.54), 5):
            p.drawLine(2, vy, 9, vy + 3)
            p.drawLine(W - 2, vy, W - 9, vy + 3)

        # 4 esquineras tipo garra + 2 emblemas centrales
        self._draw_claw_corner(p, 0, 0, 1, 1)
        self._draw_claw_corner(p, W, 0, -1, 1)
        self._draw_claw_corner(p, 0, H, 1, -1)
        self._draw_claw_corner(p, W, H, -1, -1)
        self._draw_center_emblem(p, W * 0.5, 0, 1)
        self._draw_center_emblem(p, W * 0.5, H, -1)

        p.restore()
