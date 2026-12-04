"""
keycap.py - touche de clavier dessinée (aide visuelle, jamais la seule information).

Deux dessins, un seul module :
  - `keycap_img_html` : un simple contour arrondi autour du nom de la touche, glissé dans une
    phrase (« Maintiens [ Verr Maj ] pour parler »). Plat, un seul trait ;
  - `KeyCapWidget` : une vraie touche de clavier vue du dessus (base sombre, dessus en dégradé,
    reflet, ombre douce, légende centrée), à droite du statut. Elle s'enfonce et rougeoie
    pendant qu'on dicte, puis remonte avec un petit rebond.

Accessibilité :
  - le nom de la touche est toujours aussi donné en texte (nom accessible de la ligne
    d'aide, interface.py) : le dessin ne porte aucune information qui n'existe ailleurs ;
  - la légende est tracée avec la police et la taille courantes de l'application (elle suit
    le zoom et la mise à l'échelle de Windows), contraste >= 4,5:1 ;
  - le widget n'a jamais le focus ;
  - animation brève (moins de 0,25 s), supprimée si Windows a désactivé les animations
    (Paramètres > Accessibilité > Effets visuels) : le changement est alors instantané.
"""

import base64
import ctypes
import html
import math

from PySide6.QtCore import (QBuffer, QEasingCurve, QIODevice, QRectF, QSize, Qt,
                            QVariantAnimation)
from PySide6.QtGui import (QBrush, QColor, QFontMetricsF, QLinearGradient, QPainter, QPen,
                           QPixmap)
from PySide6.QtWidgets import QSizePolicy, QWidget

# Mêmes valeurs que la palette de interface.py (contrastes vérifiés là-bas).
FACE = "#3A3A3A"
BORDER = "#8C8C8C"
TEXT = "#F0F0F0"
ACCENT = "#FF8080"          # touche enfoncée (même rouge que le statut « Écoute »)

MAX_TEXT_PX = 150           # au-delà, le nom est abrégé avec « … » (dans le dessin seulement)
MAX_INLINE_CHARS = 14       # nom plus long : la phrase reste en texte, sans dessin
PRESS_MS = 80
RELEASE_MS = 200


def reduce_motion():
    """True si Windows demande de ne pas animer (SPI_GETCLIENTAREAANIMATION à faux)."""
    try:
        flag = ctypes.c_int(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(flag), 0)
        return bool(ok) and flag.value == 0
    except Exception:
        return False


def _mix(a, b, t):
    ca, cb = QColor(a), QColor(b)
    t = max(0.0, min(1.0, t))
    return QColor(round(ca.red() + (cb.red() - ca.red()) * t),
                  round(ca.green() + (cb.green() - ca.green()) * t),
                  round(ca.blue() + (cb.blue() - ca.blue()) * t))


def _bold(font):
    f = type(font)(font)
    f.setBold(True)
    return f


def _vgrad(top, bottom, y0, y1):
    g = QLinearGradient(0, y0, 0, y1)
    g.setColorAt(0.0, QColor(top))
    g.setColorAt(1.0, QColor(bottom))
    return QBrush(g)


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
#  2. À droite du statut : une vraie touche de clavier
# ======================================================================
MARGIN = 5.0                # place pour l'ombre et la lueur


def key_geometry(font, text):
    """(légende, largeur, hauteur, unité) de la touche, en px logiques (hors marge)."""
    fm = QFontMetricsF(_bold(font))
    shown = fm.elidedText(text, Qt.ElideRight, MAX_TEXT_PX)
    u = fm.height()
    h = round(u * 2.3)
    w = max(h * 1.3, fm.horizontalAdvance(shown) + u * 2.0)
    return shown, w, h, u


def key_size(font, text):
    _shown, w, h, _u = key_geometry(font, text)
    return QSize(math.ceil(w + 2 * MARGIN), math.ceil(h + 2 * MARGIN + 2))


def paint_key(painter, font, text, t=0.0, accent=ACCENT):
    """Touche vue du dessus ; t = 0 relâchée, 1 enfoncée (peut dépasser un peu : rebond)."""
    shown, w, h, u = key_geometry(font, text)
    p = painter
    p.setRenderHint(QPainter.Antialiasing, True)
    tc = max(0.0, min(1.0, t))
    x0, y0 = MARGIN, MARGIN
    radius = u * 0.62

    # ombre douce sous la touche (plus serrée quand elle est enfoncée)
    spread = 4.0 - 2.0 * tc
    for i in range(4):
        grow = spread * (1 - i / 4.0)
        alpha = 22 + 10 * i
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, alpha))
        p.drawRoundedRect(QRectF(x0 - grow + 1, y0 - grow + 3, w + 2 * grow - 2, h + 2 * grow - 2),
                          radius + grow, radius + grow)

    # lueur de la touche enfoncée
    if tc > 0.0:
        for i in range(3):
            glow = QColor(accent)
            glow.setAlphaF(0.20 * tc * (1 - i / 3.0))
            p.setPen(QPen(glow, 2.0))
            p.setBrush(Qt.NoBrush)
            e = 1.0 + i * 1.6
            p.drawRoundedRect(QRectF(x0 - e, y0 - e, w + 2 * e, h + 2 * e), radius + e, radius + e)

    # base de la touche (les flancs)
    base = QRectF(x0, y0, w, h)
    p.setPen(QPen(_mix("#6E6E6E", accent, 0.55 * tc), 1.0))
    p.setBrush(_vgrad("#242424", "#0C0C0C", y0, y0 + h))
    p.drawRoundedRect(base, radius, radius)

    # dessus de la touche : glisse vers le bas quand on appuie
    travel = u * 0.28
    side = u * 0.30
    top_in = u * 0.20 + travel * t
    face_h = h - u * 0.20 - u * 0.62
    face = QRectF(x0 + side, y0 + top_in, w - 2 * side, face_h)
    fr = radius * 0.8
    top_c = _mix("#575757", accent, 0.30 * tc)
    bot_c = _mix("#383838", accent, 0.22 * tc)
    p.setPen(Qt.NoPen)
    p.setBrush(_vgrad(top_c, bot_c, face.top(), face.bottom()))
    p.drawRoundedRect(face, fr, fr)
    # reflet fin le long du bord supérieur
    hi = QColor(255, 255, 255, 70)
    p.setPen(QPen(hi, 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(face.adjusted(0.5, 0.5, -0.5, -0.5), fr, fr)

    # légende
    p.setPen(QColor(TEXT))
    p.setFont(_bold(font))
    p.drawText(face, Qt.AlignCenter, shown)


class KeyCapWidget(QWidget):
    """Touche qui s'enfonce / se relâche. Décorative : pas de focus, jamais seule source."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.NoFocus)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._text = text
        self._pressed = False
        self._t = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.valueChanged.connect(self._on_anim)
        self._refit()

    # --- état
    def text(self):
        return self._text

    def is_pressed(self):
        return self._pressed

    def progress(self):
        return self._t

    def set_text(self, text):
        if text != self._text:
            self._text = text
            self._refit()
            self.update()

    def set_pressed(self, pressed, animate=True):
        pressed = bool(pressed)
        if pressed == self._pressed:
            return
        self._pressed = pressed
        target = 1.0 if pressed else 0.0
        self._anim.stop()
        if not animate or reduce_motion() or not self.isVisible():
            self._t = target
            self.update()
            return
        curve = QEasingCurve(QEasingCurve.OutCubic if pressed else QEasingCurve.OutBack)
        if not pressed:
            curve.setOvershoot(1.4)                  # petit rebond à la remontée
        self._anim.setDuration(PRESS_MS if pressed else RELEASE_MS)
        self._anim.setEasingCurve(curve)
        self._anim.setStartValue(self._t)
        self._anim.setEndValue(target)
        self._anim.start()

    def skip_animation(self):
        """Termine l'animation en cours (utile aux tests)."""
        self._anim.stop()
        self._t = 1.0 if self._pressed else 0.0
        self.update()

    def _on_anim(self, value):
        self._t = float(value)
        self.update()

    # --- dessin
    def _refit(self):
        self.setFixedSize(key_size(self.font(), self._text))

    def sizeHint(self):
        return key_size(self.font(), self._text)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type().name == "FontChange":
            self._refit()

    def paintEvent(self, _event):
        p = QPainter(self)
        paint_key(p, self.font(), self._text, self._t)
        p.end()
