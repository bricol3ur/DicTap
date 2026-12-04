"""
keycap.py - touche de clavier dessinée (aide visuelle, jamais la seule information).

Deux dessins, un seul module :
  - `keycap_img_html` : un simple contour arrondi autour du nom de la touche, glissé dans une
    phrase (« Maintiens [ Verr Maj ] pour parler »). Plat, un seul trait ;
  - `KeycapWidget` : une touche de clavier mécanique 3D avec une LED blanche et son halo, à
    droite du statut. Elle s'enfonce et la LED s'allume pendant qu'on dicte, puis la touche
    remonte (modèle fourni par l'auteur du projet).

Accessibilité :
  - le nom de la touche est toujours aussi donné en texte (nom accessible de la ligne
    d'aide, interface.py) : le dessin ne porte aucune information qui n'existe ailleurs ;
  - la légende est tracée avec la police et la taille courantes de l'application (elle suit
    le zoom et la mise à l'échelle de Windows), contraste >= 4,5:1 ;
  - le widget n'a jamais le focus ;
  - animation brève (70 ms), supprimée si Windows a désactivé les animations
    (Paramètres > Accessibilité > Effets visuels) : le changement est alors instantané.
"""

import base64
import ctypes
import html
import math

from PySide6.QtCore import (Property, QBuffer, QEasingCurve, QIODevice, QPropertyAnimation,
                            QRectF, QSize, Qt)
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QFontMetricsF, QLinearGradient,
                           QPainter, QPen, QPixmap)
from PySide6.QtWidgets import QSizePolicy, QWidget

# Mêmes valeurs que la palette de interface.py (contrastes vérifiés là-bas).
FACE = "#3A3A3A"
BORDER = "#8C8C8C"
TEXT = "#F0F0F0"

MAX_TEXT_PX = 150           # au-delà, le nom est abrégé avec « … » (dans le dessin seulement)
MAX_INLINE_CHARS = 14       # nom plus long : la phrase reste en texte, sans dessin
PRESS_MS = 70


def reduce_motion():
    """True si Windows demande de ne pas animer (SPI_GETCLIENTAREAANIMATION à faux)."""
    try:
        flag = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(flag), 0)
        return bool(ok) and flag.value == 0
    except Exception:
        return False


def _bold(font):
    f = type(font)(font)
    f.setBold(True)
    return f


# ======================================================================
#  1. Dans la phrase : un contour, rien d'autre
# ======================================================================
def inline_geometry(font, text):
    """(texte affiché, largeur, hauteur) en px logiques."""
    fm = QFontMetricsF(_bold(font))
    shown = fm.elidedText(text, Qt.ElideRight, MAX_TEXT_PX)
    h = fm.height() + 4.0
    w = max(h * 1.1, fm.horizontalAdvance(shown) + h * 0.8)
    return shown, w, h


def inline_size(font, text):
    _shown, w, h = inline_geometry(font, text)
    return QSize(math.ceil(w + 3), math.ceil(h + 3))


def paint_inline(painter, font, text):
    shown, w, h = inline_geometry(font, text)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setPen(QPen(QColor(BORDER), 1.5))
    painter.setBrush(QColor(FACE))
    rect = QRectF(1.5, 1.5, w, h)
    painter.drawRoundedRect(rect, h * 0.28, h * 0.28)
    painter.setPen(QColor(TEXT))
    painter.setFont(_bold(font))
    painter.drawText(rect, Qt.AlignCenter, shown)


def keycap_pixmap(font, text, dpr=1.0):
    size = inline_size(font, text)
    pm = QPixmap(math.ceil(size.width() * dpr), math.ceil(size.height() * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    paint_inline(p, font, text)
    p.end()
    return pm, size


def keycap_img_html(font, text, dpr=1.0):
    """Balise <img> (PNG intégré) à glisser dans un QLabel en texte riche."""
    pm, size = keycap_pixmap(font, text, dpr)
    buf = QBuffer()
    buf.open(QIODevice.WriteOnly)
    pm.save(buf, "PNG")
    data = base64.b64encode(bytes(buf.data())).decode("ascii")
    return (f'<img src="data:image/png;base64,{data}" width="{size.width()}" '
            f'height="{size.height()}" style="vertical-align: middle;" '
            f'alt="{html.escape(text, quote=True)}">')


# ======================================================================
#  2. À droite du statut : touche mécanique 3D avec LED
# ======================================================================
class KeycapWidget(QWidget):
    """
    Touche de clavier mécanique 3D animée, avec LED blanche et halo.

    Purement visuelle (aucun focus, aucun nom accessible) : l'état et le nom de la touche sont
    toujours donnés en texte ailleurs dans la fenêtre. Dessin fourni par l'auteur du projet ;
    ajouts : respect du réglage Windows « sans animations », nom très long abrégé, accesseurs
    utilisés par la fenêtre principale et les tests.
    """

    def __init__(self, key_name: str = "Verr Maj", parent=None):
        super().__init__(parent)
        self._key_name = key_name
        self._press_progress = 0.0          # 0.0 = relâchée, 1.0 = enfoncée
        self._pressed = False

        # Accessibilité : purement visuel, ignoré par NVDA/Narrateur/JAWS
        self.setFocusPolicy(Qt.NoFocus)
        self.setAccessibleName("")
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        # Animation fluide (70 ms)
        self._anim = QPropertyAnimation(self, b"press_progress", self)
        self._anim.setDuration(PRESS_MS)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self.setFixedSize(self.sizeHint())

    def get_press_progress(self) -> float:
        return self._press_progress

    def set_press_progress(self, value: float):
        self._press_progress = value
        self.update()

    press_progress = Property(float, get_press_progress, set_press_progress)

    # --- accesseurs
    def text(self):
        return self._key_name

    def is_pressed(self):
        return self._pressed

    def progress(self):
        return self._press_progress

    def set_key_name(self, name: str):
        """Met à jour le texte de la touche et recalcule sa largeur."""
        if name == self._key_name:
            return
        self._key_name = name
        self.setFixedSize(self.sizeHint())
        self.updateGeometry()
        self.update()

    def set_pressed(self, pressed: bool, animate: bool = True):
        """À appeler quand l'écoute commence (True) et se termine (False)."""
        pressed = bool(pressed)
        if pressed == self._pressed:
            return
        self._pressed = pressed
        target = 1.0 if pressed else 0.0
        self._anim.stop()
        if not animate or reduce_motion() or not self.isVisible():
            self.set_press_progress(target)
            return
        self._anim.setStartValue(self._press_progress)
        self._anim.setEndValue(target)
        self._anim.start()

    def skip_animation(self):
        """Termine l'animation en cours (utile aux tests)."""
        self._anim.stop()
        self.set_press_progress(1.0 if self._pressed else 0.0)

    # --- dessin
    def _shown_name(self, font):
        return QFontMetricsF(font).elidedText(self._key_name, Qt.ElideRight, MAX_TEXT_PX)

    def sizeHint(self) -> QSize:
        font = QFont("Segoe UI", 10, QFont.DemiBold)
        fm = QFontMetrics(font)
        text_width = fm.horizontalAdvance(self._shown_name(font))
        width = max(56, text_width + 46)
        return QSize(width, 54)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w, h = self.width(), self.height()
        max_travel = 5.0
        offset_y = self._press_progress * max_travel

        # 1. Socle / Puits de la touche
        base_rect = QRectF(1, 1, w - 2, h - 2)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#09090b"))
        painter.drawRoundedRect(base_rect, 10, 10)

        # 2. Jupe 3D de la touche
        skirt_rect = QRectF(4, 9, w - 8, h - 13)
        painter.setBrush(QColor("#141417"))
        painter.drawRoundedRect(skirt_rect, 7, 7)

        # 3. Plateau supérieur mobile
        top_rect = QRectF(4, 4 + offset_y, w - 8, h - 14)
        grad = QLinearGradient(top_rect.topLeft(), top_rect.bottomLeft())
        if self._press_progress > 0.5:
            grad.setColorAt(0, QColor("#27272a"))
            grad.setColorAt(1, QColor("#202023"))
        else:
            grad.setColorAt(0, QColor("#36363c"))
            grad.setColorAt(1, QColor("#27272a"))

        painter.setBrush(grad)
        painter.setPen(QPen(QColor(255, 255, 255, 35), 1))
        painter.drawRoundedRect(top_rect, 7, 7)

        # 4. LED d'état blanche pure avec halo lumineux
        led_x = top_rect.left() + 14
        led_y = top_rect.center().y() - 4
        led_rect = QRectF(led_x, led_y, 8, 8)

        painter.setPen(Qt.NoPen)
        if self._press_progress > 0.2:
            # Double halo blanc doux
            painter.setBrush(QColor(255, 255, 255, int(45 * self._press_progress)))
            painter.drawEllipse(led_rect.adjusted(-4, -4, 4, 4))
            painter.setBrush(QColor(255, 255, 255, int(110 * self._press_progress)))
            painter.drawEllipse(led_rect.adjusted(-2, -2, 2, 2))
            painter.setBrush(QColor("#ffffff"))
        else:
            painter.setBrush(QColor("#3f3f46"))
        painter.drawEllipse(led_rect)

        # 5. Libellé de la touche
        text_rect = QRectF(led_rect.right() + 8, top_rect.top(), top_rect.width() - 32,
                           top_rect.height())
        painter.setPen(QColor("#f4f4f5"))
        font = QFont("Segoe UI", 10, QFont.DemiBold)
        painter.setFont(font)
        painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, self._shown_name(font))
