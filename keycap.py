"""
keycap.py - touche de clavier dessinée (aide visuelle, jamais la seule information).

Deux usages, un seul dessin :
  - `keycap_img_html` : une petite touche immobile, glissée dans une phrase
    (« Maintiens [ Verr Maj ] pour parler ») ;
  - `KeyCapWidget` : une touche qui s'enfonce quand on dicte et se relâche avec une courte
    animation, à droite du statut.

Accessibilité :
  - le nom de la touche est toujours aussi donné en texte (nom accessible de la ligne
    d'aide, interface.py) : le dessin ne porte aucune information qui n'existe ailleurs ;
  - le texte de la touche est tracé avec la police et la taille courantes de l'application
    (il suit le zoom et la mise à l'échelle de Windows), contrastes >= 4,5:1 ;
  - le widget n'a jamais le focus ;
  - animation brève (moins de 0,2 s), supprimée si Windows a désactivé les animations
    (Paramètres > Accessibilité > Effets visuels) : le changement est alors instantané.
"""

import base64
import ctypes
import html
import math

from PySide6.QtCore import (QBuffer, QEasingCurve, QIODevice, QRectF, QSize, Qt,
                            QVariantAnimation)
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QSizePolicy, QWidget

# Mêmes valeurs que la palette de interface.py (contrastes vérifiés là-bas).
FACE = "#3A3A3A"
BODY = "#161616"
BORDER = "#8C8C8C"
TEXT = "#F0F0F0"
ACCENT = "#FF8080"          # touche enfoncée (même rouge que le statut « Écoute »)

MAX_TEXT_PX = 150           # au-delà, le nom est abrégé avec « … » (dans le dessin seulement)
MAX_INLINE_CHARS = 14       # nom plus long : la phrase reste en texte, sans dessin
PRESS_MS = 80
RELEASE_MS = 170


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


def geometry(font, text):
    """(texte affiché, largeur de la face, hauteur de la face, épaisseur du relief) en px logiques."""
    fm = QFontMetricsF(_bold(font))
    shown = fm.elidedText(text, Qt.ElideRight, MAX_TEXT_PX)
    face_h = fm.height() + 6.0
    depth = max(2.0, round(face_h * 0.14))
    face_w = max(face_h * 1.15, fm.horizontalAdvance(shown) + face_h * 0.9)
    return shown, face_w, face_h, depth


def total_size(font, text):
    _shown, w, h, depth = geometry(font, text)
    return QSize(math.ceil(w + 3), math.ceil(h + depth + 3))


def paint_keycap(painter, font, text, t=0.0, accent=ACCENT):
    """Dessine la touche dans un repère (0, 0) ; t = 0 relâchée (en relief), 1 enfoncée."""
    shown, w, h, depth = geometry(font, text)
    m = 1.5                                         # marge pour le trait
    offset = depth * t
    radius = h * 0.28
    painter.setRenderHint(QPainter.Antialiasing, True)
    border = _mix(BORDER, accent, t)
    pen = QPen(border, 1.5)
    # corps de la touche (visible sous la face quand elle est relevée)
    painter.setPen(pen)
    painter.setBrush(QColor(BODY))
    painter.drawRoundedRect(QRectF(m, m + depth, w, h), radius, radius)
    # face
    painter.setBrush(_mix(FACE, accent, 0.25 * t))
    face = QRectF(m, m + offset, w, h)
    painter.drawRoundedRect(face, radius, radius)
    painter.setPen(QColor(TEXT))
    painter.setFont(_bold(font))
    painter.drawText(face, Qt.AlignCenter, shown)


def keycap_pixmap(font, text, dpr=1.0, t=0.0):
    size = total_size(font, text)
    pm = QPixmap(math.ceil(size.width() * dpr), math.ceil(size.height() * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    paint_keycap(p, font, text, t)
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
        self._anim.setDuration(PRESS_MS if pressed else RELEASE_MS)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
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
        self.setFixedSize(total_size(self.font(), self._text))

    def sizeHint(self):
        return total_size(self.font(), self._text)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type().name == "FontChange":
            self._refit()

    def paintEvent(self, _event):
        p = QPainter(self)
        paint_keycap(p, self.font(), self._text, self._t)
        p.end()
