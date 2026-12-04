"""
keycap.py - touche de clavier dessinée (aide visuelle, jamais la seule information).

Deux dessins, un seul module :
  - `keycap_img_html` : un simple contour arrondi autour du nom de la touche, glissé dans une
    phrase (« Maintiens [ Verr Maj ] pour parler »). Plat, un seul trait ;
  - `KeycapWidget` : une touche de clavier mécanique rétro (flancs biseautés, fenêtre LED blanche, halo), à
    droite du statut. Elle s'enfonce et la LED s'allume pendant qu'on dicte, puis la touche
    remonte (modèle fourni par l'auteur du projet).

Accessibilité :
  - le nom de la touche est toujours aussi donné en texte (nom accessible de la ligne
    d'aide, interface.py) : le dessin ne porte aucune information qui n'existe ailleurs ;
  - la légende est tracée avec la police et la taille courantes de l'application (elle suit
    le zoom et la mise à l'échelle de Windows), contraste >= 4,5:1 ;
  - le widget n'a jamais le focus ;
  - animation brève (65 ms), supprimée si Windows a désactivé les animations
    (Paramètres > Accessibilité > Effets visuels) : le changement est alors instantané.
"""

import base64
import ctypes
import html
import math

from PySide6.QtCore import (Property, QBuffer, QEasingCurve, QIODevice, QPointF,
                            QPropertyAnimation, QRectF, QSize, Qt)
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QFontMetricsF, QLinearGradient,
                           QPainter, QPen, QPixmap, QPolygonF)
from PySide6.QtWidgets import QSizePolicy, QWidget

# Mêmes valeurs que la palette de interface.py (contrastes vérifiés là-bas).
FACE = "#3A3A3A"
BORDER = "#8C8C8C"
TEXT = "#F0F0F0"

MAX_TEXT_PX = 150           # au-delà, le nom est abrégé avec « … » (dans le dessin seulement)
MAX_INLINE_CHARS = 14       # nom plus long : la phrase reste en texte, sans dessin
PRESS_MS = 65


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

        # Animation fluide (65 ms)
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
    def _font(self):
        return QFont("Consolas", 10, QFont.Bold)

    def _shown_name(self, font):
        """Nom en capitales (légende gravée), abrégé avec « … » s'il est très long."""
        return QFontMetricsF(font).elidedText(self._key_name.upper(), Qt.ElideRight, MAX_TEXT_PX)

    def sizeHint(self) -> QSize:
        font = self._font()
        text_width = QFontMetrics(font).horizontalAdvance(self._shown_name(font))
        return QSize(max(84, text_width + 58), 64)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        w, h = float(self.width()), float(self.height())
        p = self._press_progress
        travel = p * 5.5                      # course mécanique de la touche

        # Base de la touche (descend à l'appui)
        bx1, by1 = 6.0, 5.0 + travel
        bx2, by2 = w - 6.0, h - 12.0 + travel

        # 1. Halo blanc sous la touche (underglow quand elle est enfoncée)
        if p > 0.05:
            glow_rect = QRectF(bx1 - 3.0, by1 - 2.0, (bx2 - bx1) + 6.0, (by2 - by1) + 7.0)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, int(65 * p)))
            painter.drawRoundedRect(glow_rect, 11, 11)

        # 2. Épaisseur inférieure (socle qui s'écrase à l'appui)
        skirt_height = 6.0 * (1.0 - p * 0.85)
        if skirt_height > 0.5:
            skirt_rect = QRectF(bx1, by1 + 2.0, bx2 - bx1, (by2 - by1) + skirt_height)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#141418"))
            painter.drawRoundedRect(skirt_rect, 9, 9)

        # Plateau supérieur (biseau 3D doux)
        tx1, ty1 = bx1 + 5.0, by1 + 3.5
        tx2, ty2 = bx2 - 5.0, by2 - 7.5

        # 3. Flancs biseautés
        painter.setPen(Qt.NoPen)
        for color, pts in (
                ("#1e1e25", ((tx1, ty2), (tx2, ty2), (bx2, by2), (bx1, by2))),     # bas
                ("#43434f", ((bx1, by1), (tx1, ty1), (tx1, ty2), (bx1, by2))),     # gauche
                ("#26262e", ((tx2, ty1), (bx2, by1), (bx2, by2), (tx2, ty2))),     # droite
                ("#4e4e5b", ((bx1, by1), (bx2, by1), (tx2, ty1), (tx1, ty1)))):    # haut
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))

        # 4. Plateau supérieur, galbe léger
        top_rect = QRectF(tx1, ty1, tx2 - tx1, ty2 - ty1)
        top_grad = QLinearGradient(top_rect.topLeft(), top_rect.bottomLeft())
        top_grad.setColorAt(0.0, QColor("#2d2d35"))
        top_grad.setColorAt(1.0, QColor("#34343e"))
        painter.setBrush(top_grad)
        painter.setPen(QPen(QColor(255, 255, 255, 26), 1))
        painter.drawRoundedRect(top_rect, 5, 5)

        # 5. Fenêtre LED rectangulaire (blanche quand enfoncée)
        led_w, led_h = 10.0, 5.0
        led_rect = QRectF(top_rect.left() + 10.0, top_rect.center().y() - led_h / 2, led_w, led_h)
        painter.setPen(Qt.NoPen)
        if p > 0.15:
            painter.setBrush(QColor(255, 255, 255, int(85 * p)))
            painter.drawRoundedRect(led_rect.adjusted(-3, -3, 3, 3), 3, 3)
            painter.setBrush(QColor("#ffffff"))
        else:
            painter.setBrush(QColor("#1a1a20"))
        painter.drawRoundedRect(led_rect, 1.5, 1.5)

        # 6. Gravure du texte
        text_rect = QRectF(led_rect.right() + 9.0, top_rect.top(), top_rect.width() - 28.0,
                           top_rect.height())
        font = self._font()
        painter.setFont(font)
        painter.setPen(QColor("#ffffff") if p > 0.5 else QColor("#d4d4d8"))
        painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, self._shown_name(font))
