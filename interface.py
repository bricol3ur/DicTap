"""
interface.py - interface graphique de DicTap (PySide6 / QtWidgets).

  - La dictée démarre automatiquement (modèle préchargé).
  - Bouton Pause / Reprendre (Alt+P), focus initial sur ce bouton.
  - Historique des dernières dictées (en mémoire seulement).
  - Réglages mémorisés dans %LOCALAPPDATA%\\dictap\\config.json, appliqués
    immédiatement avec une confirmation « Enregistré ». Exception : le modèle
    (confirmation, téléchargement avec progression et annulation).
  - Statistiques (nombres seulement) dans %LOCALAPPDATA%\\dictap\\stats.json.

Accessibilité :
  - Qt expose rôles et noms à UI Automation ; chaque commande a un nom
    accessible explicite ; les textes dynamiques n'en ont pas (Qt expose
    alors leur contenu réel, vérifié par lecture UI Automation).
  - Annonces aux lecteurs d'écran (QAccessibleAnnouncementEvent), statut
    recopié dans le titre de la fenêtre et dans la description du bouton Pause.
  - Tout au clavier (Tab, Entrée, Espace, flèches), focus visible ; la zone
    défile pour montrer l'élément focalisé ; la molette ne modifie jamais une
    liste ou un champ qui n'a pas le focus (elle fait défiler la fenêtre).
  - Erreurs bloquantes et confirmations : boîtes de dialogue natives.

Palette et QSS : PROVISOIRES (contrastes WCAG AA), en attendant la direction
artistique.

Lancer :  lancer.bat   (ou .venv\\Scripts\\python.exe interface.py)
"""

import html
import logging
import os
import queue
import random
import sys
import time

import numpy as np
from PySide6.QtCore import QEvent, QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import (QAccessible, QAction, QColor, QFont, QIcon, QKeySequence,
                           QLinearGradient, QPainter, QPalette, QPixmap, QShortcut)
from PySide6.QtWidgets import (QAbstractItemView, QAbstractSpinBox, QApplication, QCheckBox,
                               QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGroupBox, QHBoxLayout,
                               QHeaderView, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QTableWidget,
                               QSystemTrayIcon, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget)
from PySide6.QtWidgets import QMenu

try:
    from PySide6.QtGui import QAccessibleAnnouncementEvent
except ImportError:          # Qt < 6.8
    QAccessibleAnnouncementEvent = None

import audio
import keycap
from dictap import DictapEngine, MODEL_SIZE_MB
from hotkey import is_risky_key
from logsetup import setup_logging
from settings import MODEL_SIZES, Settings, app_data_dir

log = logging.getLogger("dictap.ui")


def resource_path(relative):
    """Chemin d'une ressource, compatible PyInstaller (sys._MEIPASS)."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, relative)


# ======================================================================
#  Palette provisoire (contrastes vérifiés : texte >= 4.5:1, bordures et
#  focus >= 3:1 sur leurs fonds)
# ======================================================================
BG = "#1B1B1B"
SURFACE = "#262626"
FIELD = "#1B1B1B"
TEXT = "#F0F0F0"
MUTED = "#C4C4C4"
BORDER = "#8C8C8C"
BUTTON = "#333333"
BUTTON_HOVER = "#404040"
PRIMARY = "#2A63A0"
PRIMARY_HOVER = "#3473B5"
FOCUS = "#FFF59D"
GREEN = "#6FDC8C"
RED = "#FF8080"
ORANGE = "#FFB454"
YELLOW = "#FFD54F"

QSS = f"""
QWidget {{ font-family: "Segoe UI"; font-size: 11pt; color: {TEXT}; }}
QMainWindow, QScrollArea, QWidget#content {{ background: {BG}; }}
QScrollArea {{ border: none; }}
QGroupBox {{
    background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 8px;
    margin-top: 16px; padding: 14px 12px 12px 12px; font-weight: 600;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {MUTED}; }}
QGroupBox#tips::title {{ color: {GREEN}; font-weight: 700; }}
QLabel {{ background: transparent; }}
QLabel#appTitle {{ font-size: 22pt; font-weight: 700; }}
QLabel#muted {{ color: {MUTED}; }}
QLabel#status {{ font-size: 18pt; font-weight: 700; }}
QLabel#mainHint {{ font-size: 13pt; font-weight: 600; }}
QLabel#notice {{ color: {ORANGE}; }}
QLabel#saved {{ color: {GREEN}; font-weight: 600; }}
QLabel#statValue {{ font-size: 13pt; font-weight: 600; }}
QPushButton {{
    background: {BUTTON}; border: 2px solid {BORDER}; border-radius: 6px;
    padding: 6px 14px; min-height: 22px;
}}
QPushButton:hover {{ background: {BUTTON_HOVER}; }}
QPushButton:disabled {{ color: #9A9A9A; }}
QPushButton#primary {{
    background: {PRIMARY}; color: #FFFFFF; font-size: 13pt; font-weight: 700;
    padding: 10px; border: 2px solid {PRIMARY};
}}
QPushButton#primary:hover {{ background: {PRIMARY_HOVER}; }}
QPushButton#summary {{
    background: transparent; color: {MUTED}; text-align: left; font-size: 12pt;
    border: 2px solid transparent; padding: 4px 8px; min-height: 24px;
}}
QPushButton#summary:hover {{ background: {BUTTON_HOVER}; color: {TEXT}; }}
QComboBox, QDoubleSpinBox, QSpinBox, QPlainTextEdit, QTableWidget {{
    background: {FIELD}; border: 2px solid {BORDER}; border-radius: 4px; padding: 3px 6px;
}}
QComboBox:disabled {{ color: #9A9A9A; }}
QComboBox QAbstractItemView {{
    background: {FIELD}; color: {TEXT}; selection-background-color: {PRIMARY};
    selection-color: #FFFFFF;
}}
QTableWidget {{ gridline-color: {BORDER}; selection-background-color: {PRIMARY};
               selection-color: #FFFFFF; }}
QHeaderView::section {{ background: {SURFACE}; color: {MUTED}; border: none; padding: 4px; }}
QProgressBar {{ background: {FIELD}; border: 2px solid {BORDER}; border-radius: 4px;
               max-height: 16px; text-align: center; color: {TEXT}; }}
QProgressBar::chunk {{ background: {GREEN}; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 6px; top: -1px; }}
QTabBar::tab {{
    background: {BUTTON}; border: 2px solid {BORDER}; border-bottom: none;
    border-top-left-radius: 6px; border-top-right-radius: 6px;
    padding: 8px 18px; margin-right: 4px; min-height: 22px;
}}
QTabBar::tab:selected {{ background: {PRIMARY}; color: #FFFFFF; font-weight: 700; }}
QTabBar::tab:hover:!selected {{ background: {BUTTON_HOVER}; }}
QTabBar:focus {{ border: 2px solid {FOCUS}; }}
QCheckBox {{ spacing: 8px; padding: 3px; border: 2px solid transparent; border-radius: 4px; }}

QPushButton:focus, QPushButton#primary:focus, QPushButton#summary:focus, QComboBox:focus, QDoubleSpinBox:focus,
QSpinBox:focus, QPlainTextEdit:focus, QTableWidget:focus, QCheckBox:focus {{
    border: 2px solid {FOCUS};
}}
"""

LANGUAGES = [("Français", "fr"), ("Anglais", "en"), ("Espagnol", "es"),
             ("Allemand", "de"), ("Italien", "it"), ("Portugais", "pt"),
             ("Détection automatique", None)]

DEVICES = [("Automatique (carte graphique si possible)", "auto"),
           ("Carte graphique (GPU)", "cuda"),
           ("Processeur (CPU)", "cpu")]

MODEL_HELP = {
    "tiny": "Très rapide, précision faible. Pour essayer ou pour un PC lent.",
    "base": "Rapide, correct pour des phrases simples.",
    "small": "Bon compromis vitesse / précision sur processeur (environ 1,9 s mesuré).",
    "medium": "Meilleur en français ; lent sur processeur (environ 5 s mesuré).",
    "large-v3-turbo": "Très précis. Rapide sur carte graphique (environ 1,2 s mesuré), "
                      "lent sur processeur (environ 6,5 s).",
    "large-v3": "Le plus précis, le plus lent.",
}


def _size_text(mb):
    if mb is None:
        return "?"
    return f"{mb / 1000:.1f} Go".replace(".", ",") if mb >= 1000 else f"{mb} Mo"


def _num(value, decimals=0):
    if value is None:
        return "—"
    text = f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",")
    return text


# ======================================================================
#  Molette : jamais de changement sans focus
# ======================================================================
class WheelGuard(QObject):
    """
    Piège Qt connu : QComboBox et QSpinBox changent de valeur à la molette même
    sans focus. Ce filtre renvoie alors l'événement à la zone défilante.
    """

    def __init__(self, scroll_area, parent=None):
        super().__init__(parent)
        self.scroll_area = scroll_area

    def guard(self, widget):
        widget.setFocusPolicy(Qt.StrongFocus)          # pas de focus « à la molette »
        widget.installEventFilter(self)
        if isinstance(widget, QAbstractSpinBox):
            widget.lineEdit().installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel:
            target = obj if isinstance(obj, (QComboBox, QAbstractSpinBox)) else obj.parentWidget()
            focus = QApplication.focusWidget()
            focused = focus is not None and (focus is target or target.isAncestorOf(focus))
            if target is not None and not focused:
                QApplication.sendEvent(self.scroll_area.viewport(), event)
                return True
        return False


# ======================================================================
#  Tableaux en lecture seule
# ======================================================================
class ReadOnlyTable(QTableWidget):
    """Tableau accessible : flèches pour parcourir, Tab pour en sortir."""

    copy_requested = Signal()
    preferred_height = None          # hauteur souhaitée par la mise en page (sinon celle de Qt)

    def sizeHint(self):
        hint = super().sizeHint()
        if self.preferred_height:
            hint.setHeight(self.preferred_height)
        return hint

    def __init__(self, headers, parent=None, stretch_col=None):
        super().__init__(0, len(headers), parent)
        self.setHorizontalHeaderLabels(headers)
        self.verticalHeader().setVisible(False)
        for col in range(len(headers)):
            self.horizontalHeader().setSectionResizeMode(
                col, QHeaderView.Stretch if col == stretch_col else QHeaderView.ResizeToContents)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.setTabKeyNavigation(False)
        self.setWordWrap(False)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) or event.matches(QKeySequence.Copy):
            self.copy_requested.emit()
            return
        super().keyPressEvent(event)

    def fill(self, rows):
        self.setRowCount(0)
        for r, values in enumerate(rows):
            self.insertRow(r)
            for c, v in enumerate(values):
                item = QTableWidgetItem(str(v))
                if c > 0:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.setItem(r, c, item)


class SummaryButton(QPushButton):
    """
    Ligne de rappel cliquable (langue · modèle · micro) : texte raccourci avec « … » si la
    fenêtre est étroite, jamais plus large que la page ; le nom accessible garde le texte
    complet.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("summary")
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._full = ""

    def set_full_text(self, text):
        self._full = text
        self.setAccessibleName(f"Réglages actuels : {text}")
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        avail = max(40, self.width() - 24)
        self.setText(self.fontMetrics().elidedText(self._full, Qt.ElideRight, avail))


class DownloadRow(QWidget):
    """
    Suivi d'un téléchargement : texte (« 35 % — 26 sur 75 Mo »), pourcentage en gros à côté
    de la barre, bouton Annuler. Deux exemplaires (page principale et onglet Réglages) pour
    que le suivi reste visible même fenêtre Paramètres fermée.
    Fin du téléchargement : succès = message annoncé puis masqué après 10 s (l'information
    survit dans la ligne de rappel et le statut) ; annulation ou erreur = message conservé
    avec un bouton « Masquer » (la disparition dépend de l'utilisateur).
    """

    dismissed = Signal(object)         # émis par « Masquer » : la fenêtre rend le focus
    SUCCESS_VISIBLE_MS = 10_000

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.text = QLabel("")
        self.text.setWordWrap(True)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName("Progression du téléchargement du modèle")
        self.pct = QLabel("0 %")
        self.pct.setObjectName("statValue")
        self.pct.setMinimumWidth(64)
        self.pct.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.pct.setAccessibleName("Pourcentage du téléchargement")
        bar_row = QHBoxLayout()
        bar_row.addWidget(self.bar, 1)
        bar_row.addWidget(self.pct)
        self.cancel = QPushButton("Annuler le téléchargement")
        self.cancel.setAccessibleName("Annuler le téléchargement du modèle")
        self.dismiss = QPushButton("Masquer")
        self.dismiss.setAccessibleName("Masquer le message de téléchargement")
        self.dismiss.clicked.connect(lambda: self.dismissed.emit(self))
        self.dismiss.hide()
        btn_row = QHBoxLayout()
        btn_row.addWidget(self.cancel)
        btn_row.addWidget(self.dismiss)
        btn_row.addStretch(1)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(self.SUCCESS_VISIBLE_MS)
        self._hide_timer.timeout.connect(self.hide)
        layout.addWidget(self.text)
        layout.addLayout(bar_row)
        layout.addLayout(btn_row)
        self.hide()

    def begin(self, name):
        self._hide_timer.stop()
        self.dismiss.hide()
        self.bar.setValue(0)
        self.pct.setText("0 %")
        self.text.setText(f"Téléchargement de {name}…")
        self.cancel.setEnabled(True)
        self.cancel.show()
        self.show()

    def progress(self, name, done_mb, total_mb, pct):
        self.bar.setValue(pct)
        self.pct.setText(f"{pct} %")
        self.text.setText(f"Téléchargement de {name} : {done_mb:.0f} sur {total_mb:.0f} Mo")

    def finish(self, text, pct=None, success=False):
        """Succès : masqué après 10 s. Sinon : conservé, avec « Masquer »."""
        if pct is not None:
            self.bar.setValue(pct)
            self.pct.setText(f"{pct} %")
        self.text.setText(text)
        self.cancel.hide()
        if success:
            self._hide_timer.start()
        else:
            self.dismiss.show()


# ======================================================================
#  Égaliseur du micro
# ======================================================================
class LevelMeter(QWidget):
    """
    Égaliseur de studio : fines barres arrondies (dégradé vert -> jaune -> orange),
    marques de pic qui retombent doucement. Monte vite, descend en douceur.

    Économe : un seul minuteur (30 images/s) qui ne tourne que tant qu'il y a quelque
    chose à animer ; au repos, aucun calcul. Décoratif pour les lecteurs d'écran
    (nom accessible « Niveau du micro », jamais de focus). API compatible QProgressBar :
    setValue(0..100) et value().
    """

    BARS = 24
    FRAME_MS = 33
    HOLD_FRAMES = 8              # le pic reste un instant avant de retomber
    STALE_S = 0.25               # sans nouvelle donnée, les barres retombent

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.NoFocus)
        self.setFixedHeight(48)
        self.setMinimumWidth(200)
        self._target = np.zeros(self.BARS)
        self._shown = np.zeros(self.BARS)
        self._peak = np.zeros(self.BARS)
        self._hold = np.zeros(self.BARS, dtype=int)
        self._value = 0
        self._last_data = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self._tick)
        # profil en cloche : repli quand seul un niveau global est connu
        x = np.linspace(-1.0, 1.0, self.BARS)
        self._bell = 0.45 + 0.55 * np.exp(-3.0 * x * x)

    # --- données
    def value(self):
        return self._value

    def setValue(self, value):
        self._value = int(value)
        if value <= 0:
            self._target[:] = 0.0
        elif time.monotonic() - self._last_data > 0.15:     # pas de spectre : niveau seul
            self._target[:] = np.clip(value / 100.0 * self._bell, 0.0, 1.0)
        self._wake()

    def setBands(self, bands):
        arr = np.asarray(bands, dtype=float)
        if arr.size != self.BARS:
            return
        self._target[:] = np.clip(arr, 0.0, 1.0)
        self._last_data = time.monotonic()
        self._wake()

    def reset(self):
        self._value = 0
        self._target[:] = 0.0
        self._wake()

    def _wake(self):
        if not self._timer.isActive() and self.isVisible():
            self._timer.start()

    # --- animation
    def _tick(self):
        if self._last_data and time.monotonic() - self._last_data > self.STALE_S \
                and self._value <= 0:
            self._target[:] = 0.0
        up = self._target > self._shown
        self._shown[up] += (self._target[up] - self._shown[up]) * 0.7
        down = ~up
        self._shown[down] = np.maximum(self._target[down], self._shown[down] * 0.86 - 0.004)
        higher = self._shown >= self._peak
        self._peak[higher] = self._shown[higher]
        self._hold[higher] = self.HOLD_FRAMES
        lower = ~higher
        holding = lower & (self._hold > 0)
        self._hold[holding] -= 1
        falling = lower & ~holding
        self._peak[falling] = np.maximum(self._shown[falling], self._peak[falling] - 0.018)
        self.update()
        if (not self._target.any() and self._shown.max() < 0.01 and self._peak.max() < 0.01):
            self._shown[:] = 0.0
            self._peak[:] = 0.0
            self._timer.stop()
            self.update()

    # --- dessin
    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = self.width(), self.height()
        p.setPen(QColor(BORDER))
        p.setBrush(QColor(FIELD))
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 6, 6)
        pad_x, pad_y, gap = 10.0, 7.0, 3.0
        inner_w, inner_h = w - 2 * pad_x, h - 2 * pad_y
        bw = max(2.0, (inner_w - gap * (self.BARS - 1)) / self.BARS)
        grad = QLinearGradient(0, h - pad_y, 0, pad_y)
        grad.setColorAt(0.0, QColor(GREEN))
        grad.setColorAt(0.6, QColor(YELLOW))
        grad.setColorAt(1.0, QColor(ORANGE))
        p.setPen(Qt.NoPen)
        base = h - pad_y
        idle = QColor(BORDER)
        for i in range(self.BARS):
            x = pad_x + i * (bw + gap)
            level = float(self._shown[i])
            bar_h = max(2.0, level * inner_h)
            if level < 0.02:                         # repos : petits points discrets
                p.setBrush(idle)
                p.drawRoundedRect(QRectF(x, base - 2.0, bw, 2.0), bw / 2, 1)
                continue
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(x, base - bar_h, bw, bar_h), min(bw / 2, 3.0), min(bw / 2, 3.0))
            peak = float(self._peak[i])
            if peak > level + 0.03:
                p.setBrush(QColor(TEXT))
                p.drawRoundedRect(QRectF(x, base - peak * inner_h - 2.0, bw, 2.0), 1, 1)
        p.end()


# ======================================================================
#  Fenêtre « Paramètres »
# ======================================================================
def shortcut_rows(hotkey_label):
    """(raccourci, action) : la source unique de la liste des raccourcis affichée."""
    return [
        (f"{hotkey_label} maintenue", "Dicter : parle, puis relâche pour transcrire"),
        (f"{hotkey_label} deux fois", "Dicter mains libres : parle, puis un appui pour terminer"),
        (f"Maj + {hotkey_label}", "Fonction normale de la touche (ex. verrouiller les majuscules)"),
        ("Échap", "Annuler l'enregistrement en cours (rien n'est collé)"),
        ("Alt+P", "Mettre en pause ou reprendre la dictée"),
        ("Ctrl+virgule", "Ouvrir les paramètres"),
        ("Ctrl+Q", "Quitter DicTap (fermer la fenêtre le garde actif près de l'horloge)"),
        ("Entrée ou Ctrl+C", "Dans l'historique : copier la dictée sélectionnée"),
        ("Échap", "Dans les paramètres : fermer la fenêtre"),
    ]


class SettingsDialog(QDialog):
    """
    Fenêtre modale « Paramètres — DicTap », créée une fois (elle se souvient du dernier
    onglet) : Réglages, Statistiques, Raccourcis. Un seul bouton « Fermer » + Échap.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Paramètres — DicTap")
        self.setModal(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)
        self.tabs = QTabWidget()
        self.tabs.setAccessibleName("Paramètres")
        self.tabs.setDocumentMode(False)
        layout.addWidget(self.tabs, 1)
        self.scrolls = []

        row = QHBoxLayout()
        row.addStretch(1)
        self.close_btn = QPushButton("Fermer")
        self.close_btn.setAccessibleName("Fermer les paramètres")
        self.close_btn.setToolTip("Échap")
        self.close_btn.setMinimumHeight(44)
        self.close_btn.clicked.connect(self.accept)
        row.addWidget(self.close_btn)
        layout.addLayout(row)

        self.shortcuts = None
        self._shortcuts_holder = None
        self.escape_blocked = lambda: False      # vrai pendant la capture d'une touche

    def reject(self):
        if self.escape_blocked():                # Échap sert alors à annuler la capture
            return
        super().reject()

    def add_tab(self, title, widget):
        """Ajoute `widget` dans un onglet défilant ; retourne la zone défilante."""
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setFocusPolicy(Qt.NoFocus)
        page = QWidget()
        page.setObjectName("content")
        pl = QVBoxLayout(page)
        pl.setContentsMargins(10, 8, 10, 10)
        pl.addWidget(widget)
        pl.addStretch(1)
        scroll.setWidget(page)
        self.tabs.addTab(scroll, title)
        self.scrolls.append(scroll)
        return scroll

    def set_shortcuts(self, hotkey_label):
        """(Re)construit la liste des raccourcis avec le nom actuel de la touche."""
        box = QGroupBox("Raccourcis clavier")
        bl = QVBoxLayout(box)
        intro = QLabel("Tout se fait au clavier. Flèches haut et bas pour parcourir la liste.")
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        bl.addWidget(intro)
        rows = shortcut_rows(hotkey_label)
        table = ReadOnlyTable(["Raccourci", "Action"], stretch_col=1)
        table.setAccessibleName("Raccourcis clavier")
        table.setAccessibleDescription(
            "Liste des raccourcis : chaque ligne donne la touche, puis ce qu'elle fait.")
        table.fill(rows)
        bold = QFont(table.font())
        bold.setBold(True)
        for r in range(len(rows)):
            table.item(r, 0).setFont(bold)
            table.item(r, 1).setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        table.setWordWrap(True)
        table.resizeRowsToContents()
        table.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        table.setFixedHeight(table.horizontalHeader().height()
                             + sum(table.rowHeight(r) for r in range(len(rows))) + 8)
        bl.addWidget(table)
        if self._shortcuts_holder is None:
            self.add_tab("Raccourcis", box)
            self._shortcuts_holder = box
        else:                                   # remplace le contenu de l'onglet existant
            layout = self._shortcuts_holder.parentWidget().layout()
            layout.replaceWidget(self._shortcuts_holder, box)
            self._shortcuts_holder.deleteLater()
            self._shortcuts_holder = box
        self.shortcuts = table

    @staticmethod
    def _focusable_in_layout(layout):
        """Widgets qui prennent le focus, dans l'ordre de lecture (celui de la mise en page)."""
        found = []
        for i in range(layout.count()):
            item = layout.itemAt(i)
            widget = item.widget()
            if widget is not None:
                if widget.focusPolicy() != Qt.NoFocus:
                    found.append(widget)
                elif widget.layout() is not None:
                    found.extend(SettingsDialog._focusable_in_layout(widget.layout()))
                if widget.focusPolicy() != Qt.NoFocus and widget.layout() is not None:
                    found.extend(SettingsDialog._focusable_in_layout(widget.layout()))
            elif item.layout() is not None:
                found.extend(SettingsDialog._focusable_in_layout(item.layout()))
        return found

    def update_tab_order(self):
        """
        Ordre de tabulation dans le sens de la lecture (WCAG 2.4.3, RGAA 12.8) : barre
        d'onglets, puis le contenu de l'onglet (Réglages, Statistiques, Raccourcis), puis
        « Fermer ». Les onglets non affichés sont sautés par Qt.
        """
        chain = [self.tabs.tabBar()]
        for scroll in self.scrolls:
            page = scroll.widget()
            if page is not None and page.layout() is not None:
                chain.extend(self._focusable_in_layout(page.layout()))
        chain.append(self.close_btn)
        for a, b in zip(chain, chain[1:]):
            QWidget.setTabOrder(a, b)
        return chain

    def fit_to(self, screen_avail):
        width = min(720, screen_avail.width() - 40)
        height = int(screen_avail.height() * 0.85)
        self.resize(width, height)

    def focus_tabs(self):
        self.tabs.tabBar().setFocus(Qt.OtherFocusReason)


# ======================================================================
#  Fenêtre principale
# ======================================================================
class MainWindow(QMainWindow):

    def __init__(self, engine, settings, log_path, config_problems=()):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.log_path = log_path
        self._hotkey_label = settings["hotkey_label"]
        self._recording = False
        self._testing_mic = False
        self._capturing_key = False
        self._paused = False
        self._last_status_text = ""
        self._status_text = ""
        self._hint_tpl = ""             # consigne avec « {key} » pour la touche dessinée
        self._download = None          # {"model", "key", "announced": set()}
        self._really_quit = False
        self._tray = None
        self._tray_pause = None
        self._tray_hint_shown = False
        self._instance_server = None

        self.setWindowTitle("DicTap")
        try:
            self.setWindowIcon(QIcon(resource_path("assets/dictap.ico")))
        except Exception:
            log.debug("Icône introuvable", exc_info=True)

        self._build_ui()
        self._load_values()
        self._connect_signals()
        self._refresh_stats()
        self._fit_to_screen()

        if config_problems:
            self._notice("Certains réglages enregistrés étaient invalides et ont été "
                         "remis par défaut (détails dans le journal).")

        self._poll_timer = QTimer(self)
        self._poll_timer.timeout.connect(self._poll_events)
        self._poll_timer.start(50)

        self._timing_timer = QTimer(self)
        self._timing_timer.setSingleShot(True)
        self._timing_timer.setInterval(700)
        self._timing_timer.timeout.connect(self._apply_timings)

        self._saved_timer = QTimer(self)
        self._saved_timer.setSingleShot(True)
        self._saved_timer.setInterval(3000)
        self._saved_timer.timeout.connect(self.saved_label.hide)

        self._pause_shortcut = QShortcut(QKeySequence("Alt+P"), self)
        self._pause_shortcut.activated.connect(self._on_pause_clicked)
        self._settings_shortcut = QShortcut(QKeySequence("Ctrl+,"), self)
        self._settings_shortcut.activated.connect(self._open_settings)
        self._quit_shortcut = QShortcut(QKeySequence("Ctrl+Q"), self)
        self._quit_shortcut.activated.connect(self._quit_app)
        QApplication.instance().focusChanged.connect(self._on_focus_changed)
        self._build_tray()

        self._set_status("loading", "Démarrage…", "Préparation du moteur de dictée.")

    # ------------------------------------------------------------------
    #  Construction
    # ------------------------------------------------------------------
    LOGO_HEIGHT = 40          # px logiques ; net à 125 / 150 % (image source : 303 px de haut)

    def _make_logo_label(self):
        """Logo « DicTap » à la place du titre texte ; repli sur le texte si l'image manque."""
        label = QLabel()
        label.setFocusPolicy(Qt.NoFocus)
        label.setAccessibleName("DicTap")           # l'image contient du texte
        pix = QPixmap(resource_path("assets/logo_rect.png"))
        if pix.isNull():
            log.warning("Logo introuvable : titre texte à la place")
            label.setText("DicTap")
            label.setObjectName("appTitle")
            return label
        ratio = self.devicePixelRatioF()
        scaled = pix.scaledToHeight(round(self.LOGO_HEIGHT * ratio), Qt.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        label.setPixmap(scaled)
        label.setFixedHeight(self.LOGO_HEIGHT)
        label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        return label

    def _build_ui(self):
        self.download_row = DownloadRow()          # onglet Réglages
        self.download_main_row = DownloadRow()     # page principale
        self.download_rows = (self.download_row, self.download_main_row)
        self.scroll = QScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setFocusPolicy(Qt.NoFocus)   # pas d'arrêt Tab anonyme
        self.setCentralWidget(self.scroll)
        self.wheel_guard = WheelGuard(self.scroll, self)

        content = QWidget()
        content.setObjectName("content")
        self.content = content
        self.scroll.setWidget(content)
        root = QVBoxLayout(content)
        root.setContentsMargins(18, 10, 18, 12)
        root.setSpacing(8)

        # --- En-tête
        title = self._make_logo_label()
        subtitle = QLabel("Dictée locale · rien ne quitte ton PC")
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)     # sinon sa largeur minimale force un défilement horizontal
        head_row = QHBoxLayout()
        head_text = QVBoxLayout()
        head_text.setSpacing(2)
        head_text.addWidget(title)
        head_text.addWidget(subtitle)
        head_row.addLayout(head_text, 1)
        self.settings_btn = QPushButton("⚙  Paramètres")
        self.settings_btn.setAccessibleName("Paramètres")
        self.settings_btn.setAccessibleDescription(
            "Ouvre la fenêtre des paramètres et des raccourcis clavier.")
        self.settings_btn.setToolTip("Paramètres : Ctrl+virgule")
        self.settings_btn.setMinimumSize(150, 44)
        head_row.addWidget(self.settings_btn, 0, Qt.AlignTop | Qt.AlignRight)
        root.addLayout(head_row)

        # --- Statut
        status_box = QGroupBox("Statut")
        sl = QVBoxLayout(status_box)
        sl.setSpacing(6)
        self.status_label = QLabel()
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)     # un statut long passe à la ligne, il n'élargit pas la page
        self.status_label.setFocusPolicy(Qt.NoFocus)   # texte, pas une commande
        # Touche dessinée (décor) : s'enfonce pendant l'écoute, se relâche ensuite.
        self.keycap = keycap.KeycapWidget(self._hotkey_label)
        self.summary_btn = SummaryButton()
        self.summary_btn.setAccessibleDescription(
            "Active pour ouvrir l'onglet Réglages : langue, modèle et micro.")
        self.summary_btn.setToolTip("Ouvrir les réglages")
        self.hint_label = QLabel()
        self.hint_label.setObjectName("mainHint")
        self.hint_label.setWordWrap(True)
        # Pas de setAccessibleName sur les textes dynamiques : Qt expose alors
        # le texte lui-même (vérifié par lecture UI Automation).
        self.notice_label = QLabel()
        self.notice_label.setObjectName("notice")
        self.notice_label.setWordWrap(True)
        self.notice_label.hide()

        level_row = QHBoxLayout()
        level_caption = QLabel("Niveau du micro")
        level_caption.setObjectName("muted")
        self.level_bar = LevelMeter()
        self.level_bar.setAccessibleName("Niveau du micro")
        level_caption.setBuddy(self.level_bar)
        level_row.addWidget(level_caption)
        level_row.addWidget(self.level_bar, 1)

        self.pause_btn = QPushButton("Pause")
        self.pause_btn.setObjectName("primary")
        self.pause_btn.setAccessibleName("Pause")
        self.pause_btn.setToolTip("Alt+P")

        status_row = QHBoxLayout()
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.keycap, 0, Qt.AlignVCenter | Qt.AlignRight)
        sl.addLayout(status_row)
        sl.addWidget(self.summary_btn)
        sl.addWidget(self.hint_label)
        sl.addWidget(self.download_main_row)
        sl.addWidget(self.notice_label)
        sl.addLayout(level_row)
        sl.addWidget(self.pause_btn)
        root.addWidget(status_box)

        # --- Historique
        hist_box = QGroupBox("Dernières dictées")
        hl = QVBoxLayout(hist_box)
        self.history = ReadOnlyTable(["Heure", "Texte"], stretch_col=1)
        self.history.setMinimumHeight(104)
        self.history.preferred_height = 112
        self.history.setAccessibleName("Historique des dictées")
        self.history.setAccessibleDescription(
            "Flèches pour parcourir, Entrée ou Ctrl+C pour copier la dictée sélectionnée.")
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setTabChangesFocus(True)
        self.detail.setMaximumHeight(66)
        self.detail.setPlaceholderText("Le texte complet de la dictée sélectionnée s'affiche ici.")
        self.detail.setAccessibleName("Texte complet de la dictée sélectionnée")
        # Créé avant « Copier » : l'ordre de tabulation suit l'ordre visuel (WCAG 2.4.3).
        self.clear_btn = QPushButton("Vider l'historique")
        self.clear_btn.setAccessibleName("Vider l'historique des dictées")
        self.clear_btn.setEnabled(False)               # rien à vider au départ
        self.copy_btn = QPushButton("Copier")
        self.copy_btn.setAccessibleName("Copier la dictée sélectionnée")
        hl.addWidget(self.history)
        hl.addWidget(self.detail)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.clear_btn)
        row.addWidget(self.copy_btn)
        hl.addLayout(row)
        root.addWidget(hist_box)

        # --- Réglages
        cfg_box = QGroupBox("Réglages")
        cfg_outer = QVBoxLayout(cfg_box)
        self.saved_label = QLabel("✓ Enregistré")
        self.saved_label.setObjectName("saved")
        self.saved_label.hide()
        cfg_outer.addWidget(self.saved_label)
        form = QFormLayout()
        cfg_outer.addLayout(form)
        form.setLabelAlignment(Qt.AlignLeft)
        form.setRowWrapPolicy(QFormLayout.WrapLongRows)
        form.setVerticalSpacing(10)

        # Micro
        self.mic_combo = QComboBox()
        self.mic_combo.setAccessibleName("Micro")
        self.mic_refresh_btn = QPushButton("Actualiser la liste")
        self.mic_refresh_btn.setAccessibleName("Actualiser la liste des micros")
        self.mic_test_btn = QPushButton("Tester le micro (3 s)")
        self.mic_test_btn.setAccessibleName("Tester le micro pendant 3 secondes")
        self.mic_test_bar = QProgressBar()
        self.mic_test_bar.setRange(0, 100)
        self.mic_test_bar.setTextVisible(False)
        self.mic_test_bar.setAccessibleName("Niveau du test micro")
        self.mic_test_result = QLabel("")
        self.mic_test_result.setWordWrap(True)
        self.mic_test_result.hide()   # vide : masqué (sinon exposé sous le nom du groupe)
        mic_box = QVBoxLayout()
        mic_box.addWidget(self.mic_combo)
        mic_btns = QHBoxLayout()
        mic_btns.addWidget(self.mic_refresh_btn)
        mic_btns.addWidget(self.mic_test_btn)
        mic_btns.addStretch(1)
        mic_box.addLayout(mic_btns)
        mic_box.addWidget(self.mic_test_bar)
        mic_box.addWidget(self.mic_test_result)
        mic_label = QLabel("&Micro")
        mic_label.setBuddy(self.mic_combo)
        form.addRow(mic_label, mic_box)

        # Touche
        self.key_value = QLabel()
        self.key_change_btn = QPushButton("Changer la touche…")
        self.key_change_btn.setAccessibleName("Changer la touche de dictée")
        self.key_change_btn.setAccessibleDescription(
            "Après activation, appuie sur la nouvelle touche. Échap pour annuler.")
        self.key_warning = QLabel("")
        self.key_warning.setObjectName("notice")
        self.key_warning.setWordWrap(True)
        self.key_warning.hide()
        self.suppress_check = QCheckBox("Neutraliser la fonction normale de la touche")
        self.suppress_check.setAccessibleName("Neutraliser la fonction normale de la touche")
        key_box = QVBoxLayout()
        key_row = QHBoxLayout()
        key_row.addWidget(self.key_value, 1)
        key_row.addWidget(self.key_change_btn)
        key_box.addLayout(key_row)
        key_box.addWidget(self.key_warning)
        key_box.addWidget(self.suppress_check)
        key_label = QLabel("Touche de dictée")
        key_label.setBuddy(self.key_change_btn)
        form.addRow(key_label, key_box)

        # Calcul (CPU / GPU)
        self.device_combo = QComboBox()
        self.device_combo.setAccessibleName("Calcul : carte graphique ou processeur")
        for label, code in DEVICES:
            self.device_combo.addItem(label, code)
        self.device_info = QLabel("")
        self.device_info.setWordWrap(True)
        self.device_info.setObjectName("muted")
        self.device_info.hide()
        dev_box = QVBoxLayout()
        dev_box.addWidget(self.device_combo)
        dev_box.addWidget(self.device_info)
        dev_label = QLabel("&Calcul")
        dev_label.setBuddy(self.device_combo)
        form.addRow(dev_label, dev_box)

        # Modèle
        self.model_combo = QComboBox()
        self.model_combo.setAccessibleName("Modèle de transcription")
        self.model_combo.setAccessibleDescription(
            "Choisis puis valide avec Entrée : une confirmation est demandée avant le "
            "chargement ou le téléchargement.")
        for name in MODEL_SIZES:
            self.model_combo.addItem(f"{name}  ({_size_text(MODEL_SIZE_MB.get(name))})", name)
        self.model_help = QLabel()
        self.model_help.setWordWrap(True)
        self.model_help.setObjectName("muted")
        model_box = QVBoxLayout()
        model_box.addWidget(self.model_combo)
        model_box.addWidget(self.model_help)
        model_box.addWidget(self.download_row)
        self.model_label = QLabel("Mo&dèle")
        self.model_label.setBuddy(self.model_combo)
        form.addRow(self.model_label, model_box)

        # Langue
        self.lang_combo = QComboBox()
        self.lang_combo.setAccessibleName("Langue parlée")
        for label, code in LANGUAGES:
            self.lang_combo.addItem(label, code)
        lang_label = QLabel("&Langue")
        lang_label.setBuddy(self.lang_combo)
        form.addRow(lang_label, self.lang_combo)

        # Options
        self.beep_check = QCheckBox("Bip au début et à la fin")
        self.beep_check.setAccessibleName("Bip au début et à la fin de l'enregistrement")
        self.clip_check = QCheckBox("Restaurer le presse-papiers après le collage")
        self.clip_check.setAccessibleName("Restaurer le presse-papiers après le collage")
        self.space_check = QCheckBox("Ajouter un espace entre deux dictées")
        self.space_check.setAccessibleName("Ajouter un espace entre deux dictées")
        self.space_check.setAccessibleDescription(
            "Seulement si la dictée suit la précédente au même endroit, "
            "sans touche ni clic entre les deux")
        self.tray_check = QCheckBox("Garder DicTap actif près de l'horloge quand je ferme la fenêtre")
        self.tray_check.setAccessibleName(
            "Garder DicTap actif près de l'horloge quand je ferme la fenêtre")
        self.tray_check.setAccessibleDescription(
            "Décoché : fermer la fenêtre quitte DicTap. Dans tous les cas, Ctrl+Q quitte.")
        opt_box = QVBoxLayout()
        opt_box.addWidget(self.beep_check)
        opt_box.addWidget(self.clip_check)
        opt_box.addWidget(self.space_check)
        opt_box.addWidget(self.tray_check)
        form.addRow(QLabel("Options"), opt_box)

        # Délais
        self.hold_spin = QDoubleSpinBox()
        self.hold_spin.setRange(0.05, 2.0)
        self.hold_spin.setSingleStep(0.05)
        self.hold_spin.setDecimals(2)
        self.hold_spin.setSuffix(" s")
        self.hold_spin.setAccessibleName("Durée d'appui pour le mode maintien, en secondes")
        self.tap_spin = QDoubleSpinBox()
        self.tap_spin.setRange(0.10, 1.5)
        self.tap_spin.setSingleStep(0.05)
        self.tap_spin.setDecimals(2)
        self.tap_spin.setSuffix(" s")
        self.tap_spin.setAccessibleName("Délai maximal du double appui, en secondes")
        self.max_spin = QSpinBox()
        self.max_spin.setRange(1, 60)
        self.max_spin.setSuffix(" min")
        self.max_spin.setAccessibleName("Durée maximale d'un enregistrement, en minutes")
        for text, spin in (("Appui long", self.hold_spin), ("Double appui", self.tap_spin),
                           ("Enregistrement max.", self.max_spin)):
            lbl = QLabel(text)
            lbl.setBuddy(spin)
            form.addRow(lbl, spin)

        # Journal
        self.logs_btn = QPushButton("Ouvrir le dossier des journaux")
        self.logs_btn.setAccessibleName("Ouvrir le dossier des journaux")
        self.logs_btn.setAccessibleDescription(str(app_data_dir()))
        form.addRow(self.logs_btn)
        self._cfg_box = cfg_box

        # --- Statistiques
        stats_box = QGroupBox("Statistiques")
        st = QVBoxLayout(stats_box)
        st_form = QFormLayout()
        self.stat_values = {}
        for key, caption in (("words", "Mots dictés"), ("dictations", "Dictées"),
                             ("wpm", "Vitesse moyenne (mots par minute)"),
                             ("speech_min", "Temps de parole (minutes)"),
                             ("streak_current", "Série en cours (jours consécutifs)"),
                             ("streak_best", "Record de jours consécutifs")):
            value = QLabel("—")
            value.setObjectName("statValue")
            cap = QLabel(caption)
            cap.setBuddy(value)
            self.stat_values[key] = (value, caption)
            st_form.addRow(cap, value)
        st.addLayout(st_form)
        cfg_caption = QLabel("Par configuration (tes vraies dictées)")
        cfg_caption.setObjectName("muted")
        self.stats_configs = ReadOnlyTable(
            ["Configuration", "Dictées", "Transcription moy. (s)",
             "Relâchement → collage moy. (s)"], stretch_col=0)
        self.stats_configs.setMinimumHeight(110)
        self.stats_configs.setAccessibleName("Statistiques par configuration")
        cfg_caption.setBuddy(self.stats_configs)
        days_caption = QLabel("14 derniers jours d'activité")
        days_caption.setObjectName("muted")
        self.stats_days = ReadOnlyTable(["Date", "Mots", "Dictées", "Parole (min)"],
                                        stretch_col=0)
        self.stats_days.setMinimumHeight(130)
        self.stats_days.setAccessibleName("Statistiques des derniers jours")
        days_caption.setBuddy(self.stats_days)
        self.stats_reset_btn = QPushButton("Remettre à zéro les statistiques…")
        self.stats_reset_btn.setAccessibleName("Remettre à zéro les statistiques")
        st.addWidget(cfg_caption)
        st.addWidget(self.stats_configs)
        st.addWidget(days_caption)
        st.addWidget(self.stats_days)
        st_row = QHBoxLayout()
        st_row.addWidget(self.stats_reset_btn)
        st_row.addStretch(1)
        st.addLayout(st_row)
        note = QLabel("Uniquement des nombres : aucun texte dicté n'est enregistré.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        st.addWidget(note)
        self._stats_box = stats_box

        # --- Trucs et astuces : une astuce à la fois, diaporama accessible
        tips_box = QGroupBox("Trucs et astuces")
        tips_box.setObjectName("tips")
        self.tips_box = tips_box
        tl = QVBoxLayout(tips_box)
        self.tip_label = QLabel()
        self.tip_label.setWordWrap(True)
        self.tip_label.setTextFormat(Qt.PlainText)
        self.tip_label.setFocusPolicy(Qt.NoFocus)
        self.tip_counter = QLabel()
        self.tip_counter.setObjectName("muted")
        self.tip_prev = QPushButton("◀ Précédente")
        self.tip_prev.setAccessibleName("Astuce précédente")
        self.tip_play = QPushButton("Pause")
        self.tip_next = QPushButton("Suivante ▶")
        self.tip_next.setAccessibleName("Astuce suivante")
        tip_row = QHBoxLayout()
        tip_row.addWidget(self.tip_counter, 1)
        for btn in (self.tip_prev, self.tip_play, self.tip_next):
            tip_row.addWidget(btn)
        tl.addWidget(self.tip_label)
        tl.addLayout(tip_row)
        root.addWidget(tips_box)
        self._tip_index = random.randrange(len(self.TIPS))   # départ variable d'un lancement à l'autre
        self._tips_playing = True
        self._tips_timer = QTimer(self)
        self._tips_timer.setInterval(self.TIP_INTERVAL_MS)
        self._tips_timer.timeout.connect(self._tips_tick)
        self.tip_prev.clicked.connect(lambda: self._step_tip(-1))
        self.tip_next.clicked.connect(lambda: self._step_tip(+1))
        self.tip_play.clicked.connect(self._toggle_tips_playing)
        self._set_tips_playing(True, announce=False)
        self._show_tip(announce=False)
        root.addStretch(1)

        # --- Fenêtre Paramètres : Réglages, Statistiques, Raccourcis
        self.settings_dialog = SettingsDialog(self)
        self.settings_dialog.escape_blocked = lambda: self._capturing_key
        cfg_scroll = self.settings_dialog.add_tab("Réglages", self._cfg_box)
        self.settings_dialog.add_tab("Statistiques", self._stats_box)
        self.settings_dialog.set_shortcuts(self._hotkey_label)
        screen = self.screen() or QApplication.primaryScreen()
        self.settings_dialog.fit_to(screen.availableGeometry())
        self.dialog_wheel_guard = WheelGuard(cfg_scroll, self)
        for w in (self.mic_combo, self.device_combo, self.model_combo, self.lang_combo,
                  self.hold_spin, self.tap_spin, self.max_spin):
            self.dialog_wheel_guard.guard(w)

    def _load_values(self):
        s = self.settings
        self._fill_mic_combo()
        self._update_key_display(s["hotkey_scan_code"], s["hotkey_label"])
        self.suppress_check.setChecked(s["suppress_hotkey"])
        self.device_combo.setCurrentIndex(max(0, self.device_combo.findData(s["device"])))
        self._sync_model_combo()
        idx = next((i for i, (_, c) in enumerate(LANGUAGES) if c == s["language"]), 0)
        self.lang_combo.setCurrentIndex(idx)
        self.beep_check.setChecked(s["beep"])
        self.clip_check.setChecked(s["restore_clipboard"])
        self.space_check.setChecked(s["space_between_dictations"])
        self.tray_check.setChecked(s["close_to_tray"])
        self.hold_spin.setValue(s["hold_threshold_s"])
        self.tap_spin.setValue(s["double_tap_window_s"])
        self.max_spin.setValue(max(1, round(s["max_recording_s"] / 60)))
        self._refresh_summary()

    def _connect_signals(self):
        self.pause_btn.clicked.connect(self._on_pause_clicked)
        self.settings_btn.clicked.connect(lambda: self._open_settings())
        self.summary_btn.clicked.connect(lambda: self._open_settings(tab=0))   # Réglages
        self.copy_btn.clicked.connect(self._copy_selected)
        self.clear_btn.clicked.connect(self._clear_history)
        self.history.copy_requested.connect(self._copy_selected)
        self.history.itemSelectionChanged.connect(self._on_history_selection)
        self.mic_combo.currentIndexChanged.connect(self._on_mic_changed)
        self.mic_refresh_btn.clicked.connect(self._on_mic_refresh)
        self.mic_test_btn.clicked.connect(self._on_mic_test)
        self.key_change_btn.clicked.connect(self._on_change_key)
        self.suppress_check.toggled.connect(lambda v: self._apply(suppress_hotkey=v))
        self.device_combo.activated.connect(self._on_device_activated)
        self.model_combo.activated.connect(self._on_model_activated)       # validation seulement
        self.model_combo.currentIndexChanged.connect(lambda _i: self._update_model_help())
        for row in self.download_rows:
            row.cancel.clicked.connect(self._on_cancel_download)
            row.dismissed.connect(self._on_download_dismissed)
        self.lang_combo.currentIndexChanged.connect(
            lambda i: self._apply(language=self.lang_combo.itemData(i)))
        self.beep_check.toggled.connect(lambda v: self._apply(beep=v))
        self.clip_check.toggled.connect(lambda v: self._apply(restore_clipboard=v))
        self.space_check.toggled.connect(lambda v: self._apply(space_between_dictations=v))
        self.tray_check.toggled.connect(lambda v: self._apply(close_to_tray=v))
        for spin in (self.hold_spin, self.tap_spin, self.max_spin):
            spin.valueChanged.connect(lambda _v: self._timing_timer.start())
        self.logs_btn.clicked.connect(self._open_logs)
        self.stats_reset_btn.clicked.connect(self._on_stats_reset)

    def _reserve_status_space(self):
        """
        Réserve la place des textes qui changent (statut, consigne) pour le pire cas, afin
        que la fenêtre ne se redimensionne ni ne fasse apparaître de barre de défilement
        quand le texte change (téléchargement du modèle, enregistrement...).
        """
        self.summary_btn.setFixedHeight(36)
        for label, lines in ((self.status_label, 2), (self.hint_label, 2), (self.tip_label, 2)):
            label.ensurePolished()
            label.setMinimumHeight(label.fontMetrics().lineSpacing() * lines + 6)

    def _fit_to_screen(self):
        """Hauteur adaptée au contenu, sans dépasser la zone utile de l'écran."""
        self._reserve_status_space()
        self.download_main_row.show()          # place réservée : la ligne de suivi apparaîtra
        self.content.adjustSize()              # sans redimensionner la fenêtre
        hint = self.content.sizeHint()
        self.download_main_row.hide()
        screen = self.screen() or QApplication.primaryScreen()
        avail = screen.availableGeometry()
        width = min(max(hint.width() + 30, 520), avail.width() - 40)
        height = min(hint.height() + 6, avail.height() - 48)      # 48 px : barre de titre et bordures
        self.resize(width, height)
        self.setMinimumSize(min(400, avail.width()), min(320, avail.height()))

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_initial_focus_done", False):
            self._initial_focus_done = True
            QTimer.singleShot(0, lambda: self.pause_btn.setFocus(Qt.OtherFocusReason))

    # ------------------------------------------------------------------
    #  Statut
    # ------------------------------------------------------------------
    STATUS_STYLE = {
        "loading": ("◌", YELLOW),
        "ready": ("●", GREEN),
        "recording": ("◉", RED),
        "transcribing": ("◐", ORANGE),
        "paused": ("‖", MUTED),
        "error": ("⚠", RED),
    }

    def _set_status(self, kind, text, hint, announce=True):
        symbol, color = self.STATUS_STYLE[kind]
        self._status_text = text
        self.status_label.setText(f"{symbol} {text}")
        self.status_label.setStyleSheet(f"color: {color};")
        self.status_label.setAccessibleName(f"Statut : {text}")
        self._hint_tpl = hint                       # gabarit : « {key} » = nom de la touche
        self._render_hint()
        self.keycap.set_pressed(kind == "recording")
        self.setWindowTitle(f"DicTap — {text}")
        if self._tray is not None:
            self._tray.setToolTip(f"DicTap — {text}")
        # Lu par NVDA quand le focus arrive sur Pause (premier élément)
        self.pause_btn.setAccessibleDescription(
            f"Statut : {text}. {self._hint_plain()} Raccourci Alt+P.")
        if announce and text != self._last_status_text:
            self._announce(text)
        self._last_status_text = text

    def _main_hint(self):
        return ("Maintiens {key} pour parler · "
                "Double appui pour le mode mains libres")

    TIP_INTERVAL_MS = 12000          # de quoi lire 2 à 3 lignes sans se presser
    TIPS = (
        "Double appui sur {key} : dictée mains libres. Parle, puis un appui pour terminer.",
        "Maj + {key} : ta vraie touche {key}, pour taper en majuscules.",
        "Échap pendant l'écoute : annule, rien n'est collé. Alt+P met DicTap en pause ou le reprend.",
        "Traduction express : dans Paramètres, choisis une autre langue (par exemple Allemand) "
        "puis dicte en français. Effet observé de Whisper, sans garantie : relis le résultat.",
        "Une autre application utilise déjà {key} ? Change la touche dans Paramètres "
        "(Ctrl+virgule).",
        "Fermer la fenêtre garde DicTap actif près de l'horloge. Ctrl+Q le quitte vraiment.",
        "Accessibilité : tout se pilote au clavier et les états sont annoncés aux lecteurs "
        "d'écran. Testé avec NVDA ; retours JAWS et Narrateur bienvenus.",
    )

    def _tip_text(self):
        return self.TIPS[self._tip_index].replace("{key}", self._hotkey_label)

    def _show_tip(self, announce=False):
        """Affiche l'astuce courante. Annoncée seulement si l'utilisateur a navigué lui-même :
        un texte qui change tout seul ne doit jamais interrompre un lecteur d'écran."""
        text = self._tip_text()
        self.tip_label.setText(text)
        self.tip_counter.setText(f"Astuce {self._tip_index + 1} sur {len(self.TIPS)}")
        if announce:
            self._announce(text)

    def _step_tip(self, delta):
        self._tip_index = (self._tip_index + delta) % len(self.TIPS)
        self._show_tip(announce=True)
        if self._tips_playing:
            self._tips_timer.start()          # repart de zéro : on laisse le temps de lire

    def _set_tips_playing(self, playing, announce=True):
        self._tips_playing = playing
        if playing:
            self._tips_timer.start()
            self.tip_play.setText("Pause")
            self.tip_play.setAccessibleName("Mettre en pause le défilement des astuces")
        else:
            self._tips_timer.stop()
            self.tip_play.setText("Reprendre")
            self.tip_play.setAccessibleName("Reprendre le défilement des astuces")
        if announce:
            self._announce("Défilement des astuces repris" if playing
                           else "Défilement des astuces en pause")

    def _toggle_tips_playing(self):
        self._set_tips_playing(not self._tips_playing)

    def _tips_tick(self):
        """Astuce suivante, sauf si l'utilisateur est en train de la lire (souris ou focus
        sur le bloc) ou si la fenêtre n'est pas affichée. Pause possible à tout moment
        (WCAG 2.2.2)."""
        if not self._tips_playing or not self.isVisible():
            return
        if self.tips_box.underMouse() or any(
                b.hasFocus() for b in (self.tip_prev, self.tip_play, self.tip_next)):
            return
        self._tip_index = (self._tip_index + 1) % len(self.TIPS)
        self._show_tip(announce=False)

    def _hint_plain(self):
        return self._hint_tpl.replace("{key}", self._hotkey_label)

    def _render_hint(self):
        """
        Affiche la consigne. Si elle cite la touche, celle-ci est dessinée (petite touche de
        clavier). Le nom accessible reste la phrase complète en texte : le dessin n'est jamais
        la seule information. Nom très long : phrase en texte simple, sans dessin.
        """
        plain = self._hint_plain()
        label = self._hotkey_label
        if "{key}" in self._hint_tpl and label and len(label) <= keycap.MAX_INLINE_CHARS:
            self.hint_label.ensurePolished()
            img = keycap.keycap_img_html(self.hint_label.font(), label,
                                         self.hint_label.devicePixelRatioF())
            parts = [html.escape(part) for part in self._hint_tpl.split("{key}")]
            self.hint_label.setTextFormat(Qt.RichText)
            self.hint_label.setText(img.join(parts))
            self.hint_label.setAccessibleName(plain)
        else:
            self.hint_label.setTextFormat(Qt.PlainText)
            self.hint_label.setText(plain)
            self.hint_label.setAccessibleName("")      # Qt expose alors le texte lui-même

    def _announce(self, text):
        """Fait lire un message par le lecteur d'écran (Qt >= 6.8)."""
        if QAccessibleAnnouncementEvent is None:
            return
        try:
            QAccessible.updateAccessibility(
                QAccessibleAnnouncementEvent(self.status_label, text))
        except Exception:
            log.debug("Annonce accessible impossible", exc_info=True)

    def _notice(self, text):
        if text:
            self.notice_label.setText(f"⚠ {text}")
            self.notice_label.show()
            self._announce(text)
        else:
            self.notice_label.hide()

    def _show_saved(self):
        self.saved_label.show()
        self._saved_timer.start()
        self._announce("Enregistré")

    # ------------------------------------------------------------------
    #  Événements du moteur (lus sur le thread de l'interface)
    # ------------------------------------------------------------------
    def _poll_events(self):
        level = None
        bands = None
        for _ in range(200):
            try:
                ev = self.engine.events.get_nowait()
            except queue.Empty:
                break
            if ev["type"] == "level":
                level = ev["value"]
                continue
            if ev["type"] == "bands":
                bands = ev["value"]
                continue
            try:
                self._handle_event(ev)
            except Exception:
                log.exception("Erreur d'affichage de l'événement %s", ev.get("type"))
        if bands is not None and not self._testing_mic:
            self.level_bar.setBands(bands)
        if level is not None:
            bar = self.mic_test_bar if self._testing_mic else self.level_bar
            bar.setValue(int(level * 100))

    def _handle_event(self, ev):
        kind = ev["type"]
        if kind == "loading":
            self._refresh_summary()
            where = "carte graphique" if ev.get("device") == "cuda" else "processeur"
            self._set_status("loading", f"Chargement du modèle {ev['model']}…",
                             f"Sur le {where} ({_size_text(ev.get('size_mb'))}). La touche est "
                             "ignorée pendant le chargement.")
        elif kind == "ready":
            self._refresh_summary()
            self._recording = False
            self._paused = False
            self.level_bar.reset()
            self._set_pause_button(paused=False)
            self._set_status("ready", "Prêt", self._main_hint())
        elif kind == "paused":
            self._recording = False
            self._paused = True
            self.level_bar.reset()
            self._set_pause_button(paused=True)
            self._set_status("paused", "En pause",
                             "{key} a retrouvé sa fonction normale. "
                             "Active « Reprendre » (Alt+P) pour dicter.")
        elif kind == "recording":
            self._recording = True
            self._notice("")
            if ev.get("mode") == "handsfree":
                self._set_status("recording", "Écoute (mains libres)",
                                 "Parle. Appuie une fois sur {key} pour "
                                 "terminer · Échap pour annuler.")
            else:
                self._set_status("recording", "Écoute",
                                 "Parle. Relâche {key} pour transcrire · "
                                 "Échap pour annuler.")
        elif kind == "transcribing":
            self._recording = False
            self.level_bar.reset()
            self._set_status("transcribing",
                             f"Transcription de {ev['duration']:.1f} s…".replace(".", ","),
                             "Le texte sera collé dans l'application active.")
        elif kind == "copied":
            if ev.get("ok"):
                self._announce("Copié dans le presse-papiers")
            else:
                self._notice("Copie impossible : le presse-papiers est occupé.")
        elif kind == "transcript":
            self._add_history(ev["time"], ev["text"])
            if self.isActiveWindow():      # en arrière-plan : pas d'annonce parasite
                self._announce("Texte collé")
        elif kind == "stats":
            self._refresh_stats()
        elif kind == "cancelled":
            self._recording = False
            self._announce("Enregistrement annulé")
        elif kind == "device":
            self._show_device(ev)
            self._sync_model_combo()
        elif kind == "model_missing":
            self._on_model_missing(ev)
        elif kind == "download":
            self._on_download_progress(ev)
        elif kind == "download_end":
            self._on_download_end(ev)
        elif kind == "hotkey":
            self._capturing_key = False
            self.key_change_btn.setEnabled(True)
            self._update_key_display(ev["scan_code"], ev["label"])
            if self._paused:
                self._set_status("paused", "En pause", self._hint_tpl, announce=False)
            else:
                self._set_status("ready", "Prêt", self._main_hint(), announce=False)
            self._announce(f"Touche de dictée : {ev['label']}")
        elif kind == "mic_test":
            self._testing_mic = False
            self.mic_test_btn.setEnabled(True)
            self.mic_test_bar.setValue(0)
            peak_pct = round(ev["peak"] * 100)
            if ev["ok"]:
                msg = f"Signal reçu (pic {peak_pct} %). Le micro fonctionne."
            else:
                msg = (f"Signal très faible (pic {peak_pct} %). Parle pendant le test, "
                       "vérifie le micro choisi et l'autorisation Windows "
                       "(Confidentialité > Microphone).")
            self._set_mic_result(msg)
            self._announce(msg)
        elif kind == "warning":
            self._notice(ev["message"])
        elif kind == "error":
            self._recording = False
            self._testing_mic = False
            self.mic_test_btn.setEnabled(True)
            self._set_status("error", "Erreur", ev["message"])
            if ev.get("fatal"):
                QMessageBox.critical(
                    self, "DicTap — erreur",
                    f"{ev['message']}\n\nDétails dans le journal :\n{self.log_path}")

    # ------------------------------------------------------------------
    #  Actions générales
    # ------------------------------------------------------------------
    def _set_pause_button(self, paused):
        text = "Reprendre" if paused else "Pause"
        self.pause_btn.setText(text)
        self.pause_btn.setAccessibleName(text)
        if self._tray_pause is not None:
            self._tray_pause.setText("Reprendre la dictée" if paused else "Mettre en pause")

    def _on_pause_clicked(self):
        if self._paused:
            self.engine.resume()
        else:
            self.engine.pause()

    def _refresh_summary(self):
        """Ligne de rappel : « Français · large-v3-turbo · RODE NT-USB »."""
        s = self.settings
        lang = next((name for name, code in LANGUAGES if code == s["language"]), "Langue ?")
        try:
            model = s[self.engine.active_model_key()]
        except Exception:
            model = "?"
        mic = s["mic_name"] or audio.default_input_name() or "micro par défaut"
        self.summary_btn.set_full_text(f"{lang} · {model} · {mic}")

    def _apply(self, **changes):
        try:
            self.engine.set_config(**changes)
        except ValueError as exc:
            log.warning("Réglage refusé : %s", exc)
            self._notice(f"Réglage refusé : {exc}")
            return False
        except OSError as exc:
            log.exception("Enregistrement des réglages impossible")
            self._notice(f"Impossible d'enregistrer les réglages : {exc}")
            return False
        self._show_saved()
        self._refresh_summary()
        return True

    def _apply_timings(self):
        self._apply(hold_threshold_s=round(self.hold_spin.value(), 2),
                    double_tap_window_s=round(self.tap_spin.value(), 2),
                    max_recording_s=self.max_spin.value() * 60)

    def _ask(self, title, text, yes_text):
        """Confirmation native ; « Annuler » par défaut (pas d'action involontaire)."""
        box = QMessageBox(QMessageBox.Question, title, text, parent=self)
        yes = box.addButton(yes_text, QMessageBox.AcceptRole)
        no = box.addButton("Annuler", QMessageBox.RejectRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    # --- Micro
    def _set_mic_result(self, text):
        self.mic_test_result.setText(text)
        self.mic_test_result.setVisible(bool(text))

    def _fill_mic_combo(self):
        saved = self.settings["mic_name"]
        self.mic_combo.blockSignals(True)
        self.mic_combo.clear()
        default = audio.default_input_name()
        self.mic_combo.addItem(
            f"Micro par défaut de Windows ({default})" if default
            else "Micro par défaut de Windows", None)
        try:
            names = audio.list_input_devices()
        except Exception:
            log.exception("Liste des micros impossible")
            names = []
        for name in names:
            self.mic_combo.addItem(name, name)
        if saved is not None and saved not in names:
            self.mic_combo.addItem(f"{saved} (introuvable)", saved)
        idx = self.mic_combo.findData(saved)
        self.mic_combo.setCurrentIndex(max(0, idx))
        self.mic_combo.blockSignals(False)

    def _on_mic_changed(self, index):
        self._apply(mic_name=self.mic_combo.itemData(index))
        self._set_mic_result("")

    def _on_mic_refresh(self):
        if self._recording or self._testing_mic:
            self._notice("Impossible d'actualiser pendant un enregistrement.")
            return
        audio.refresh_devices()
        self._fill_mic_combo()
        self._announce(f"{self.mic_combo.count() - 1} micros trouvés")

    def _on_mic_test(self):
        if self._recording:
            self._notice("Termine d'abord l'enregistrement en cours.")
            return
        self._testing_mic = True
        self.mic_test_btn.setEnabled(False)
        self._set_mic_result("Test en cours : parle normalement pendant 3 secondes…")
        self._announce("Test du micro : parle pendant 3 secondes")
        self.engine.test_mic(3.0)

    # --- Touche
    def _update_key_display(self, scan_code, label):
        self._hotkey_label = label
        self.keycap.set_key_name(label)
        self._show_tip(announce=False)
        self.key_value.setText(f"{label}  (code {scan_code})")
        if is_risky_key(scan_code):
            self.key_warning.setText(
                "Touche déconseillée : elle sert aussi à taper ou dans des raccourcis.")
            self.key_warning.show()
        else:
            self.key_warning.hide()

    def _on_change_key(self):
        if self._capturing_key:
            return
        self._capturing_key = True
        self.key_change_btn.setEnabled(False)
        self.key_value.setText("Appuie sur la nouvelle touche… (Échap pour annuler)")
        self._announce("Appuie sur la nouvelle touche, ou Échap pour annuler")
        self.engine.capture_hotkey(10.0)

    # --- Calcul et modèle
    def _model_key(self):
        return self.engine.active_model_key()

    def _sync_model_combo(self):
        """Affiche le modèle du matériel visé (GPU ou CPU), sans déclencher d'action."""
        key = self._model_key()
        self.model_label.setText("Mo&dèle (carte graphique)" if key == "model_gpu"
                                 else "Mo&dèle (processeur)")
        self.model_combo.blockSignals(True)
        self.model_combo.setCurrentIndex(max(0, self.model_combo.findData(self.settings[key])))
        self.model_combo.blockSignals(False)
        self._update_model_help()

    def _update_model_help(self):
        name = self.model_combo.currentData()
        info = self.engine.model_info(name)
        size = _size_text(info["size_mb"])
        approx = "" if info["measured"] else " (approximative)"
        where = ("déjà sur ce PC" if info["cached"]
                 else "à télécharger (une seule fois, connexion Internet nécessaire)")
        self.model_help.setText(f"{MODEL_HELP.get(name, '')} Taille : {size}{approx}, {where}.")

    def _show_device(self, ev):
        if ev["device"] == "cuda":
            text = f"Utilisé : carte graphique ({ev.get('gpu_name') or 'NVIDIA'}), " \
                   f"modèle {ev['model']}."
        else:
            text = f"Utilisé : processeur, modèle {ev['model']}."
            if ev.get("reason"):
                text += f" Carte graphique indisponible : {ev['reason']}."
        self.device_info.setText(text)
        self.device_info.show()
        log.info("Calcul : %s", text)

    def _on_device_activated(self, index):
        code = self.device_combo.itemData(index)
        if code == self.settings["device"]:
            return
        if self._apply(device=code):
            self._sync_model_combo()

    def _on_model_activated(self, index):
        name = self.model_combo.itemData(index)
        key = self._model_key()
        if name == self.settings[key]:
            return
        if self._download is not None:
            self._notice("Un téléchargement est déjà en cours.")
            self._sync_model_combo()
            return
        info = self.engine.model_info(name)
        size = _size_text(info["size_mb"])
        if info["cached"]:
            ok = self._ask("DicTap — changer de modèle",
                           f"Charger le modèle « {name} » ({size}, déjà sur ce PC) ?\n\n"
                           "La dictée sera indisponible pendant le chargement "
                           "(quelques secondes).", "Charger")
            if ok:
                self._apply(**{key: name})
            else:
                self._sync_model_combo()
            return
        ok = self._ask("DicTap — télécharger un modèle",
                       f"Le modèle « {name} » ({size}) n'est pas sur ce PC.\n\n"
                       "Le télécharger maintenant (connexion Internet nécessaire), puis le "
                       "charger ? Tu peux continuer à dicter pendant le téléchargement.",
                       "Télécharger")
        if not ok:
            self._sync_model_combo()
            return
        self._start_download(name, key)

    def _on_model_missing(self, ev):
        name = ev["model"]
        self._set_status("error", f"Modèle {name} absent",
                         f"Ce modèle ({_size_text(ev.get('size_mb'))}) n'est pas encore "
                         "sur ce PC.")
        if self._download is not None:
            return
        key = "model_gpu" if ev.get("device") == "cuda" else "model_cpu"
        if self._ask("DicTap — modèle absent",
                     f"Le modèle « {name} » ({_size_text(ev.get('size_mb'))}) n'est pas sur "
                     "ce PC. Le télécharger maintenant (connexion Internet nécessaire) ?",
                     "Télécharger"):
            self._start_download(name, key, already_selected=True)

    def _start_download(self, name, key, already_selected=False):
        self._download = {"model": name, "key": key, "announced": set(),
                          "selected": already_selected}
        for row in self.download_rows:
            row.begin(name)
        self.model_combo.setEnabled(False)
        self.device_combo.setEnabled(False)
        self._announce(f"Téléchargement de {name} démarré")
        self.engine.download_model(name)

    def _on_download_progress(self, ev):
        if self._download is None or ev["model"] != self._download["model"]:
            return
        total = ev["total_mb"] or 0
        pct = int(100 * ev["done_mb"] / total) if total else 0
        for row in self.download_rows:
            row.progress(ev["model"], ev["done_mb"], total, pct)
        for step in (25, 50, 75):
            if pct >= step and step not in self._download["announced"]:
                self._download["announced"].add(step)
                self._announce(f"Téléchargement : {step} %")

    def _on_download_dismissed(self, row):
        """« Masquer » : les deux blocs se masquent, le focus ne se perd pas."""
        in_dialog = row is self.download_row
        for r in self.download_rows:
            r.hide()
        (self.model_combo if in_dialog else self.summary_btn).setFocus()

    def _on_cancel_download(self):
        if self._download is not None:
            for row in self.download_rows:
                row.cancel.setEnabled(False)
            self.engine.cancel_download()

    def _on_download_end(self, ev):
        dl = self._download
        if dl is None or ev["model"] != dl["model"]:
            return
        self._download = None
        self.model_combo.setEnabled(True)
        self.device_combo.setEnabled(True)
        if ev["status"] == "done":
            for row in self.download_rows:
                row.finish(f"✓ Modèle {dl['model']} téléchargé", 100, success=True)
            self._announce(f"Modèle {dl['model']} téléchargé, 100 %")
            if not dl["selected"]:
                self._apply(**{dl["key"]: dl["model"]})   # déclenche le chargement
        elif ev["status"] == "cancelled":
            for row in self.download_rows:
                row.finish(f"Téléchargement de {dl['model']} annulé.")
            self._notice(f"Téléchargement de {dl['model']} annulé.")
        else:
            msg = f"Téléchargement de {dl['model']} impossible : "                   f"{ev.get('message') or 'erreur inconnue'}"
            for row in self.download_rows:
                row.finish(msg)
            self._notice(msg)
        self._sync_model_combo()

    # --- Historique
    def _add_history(self, when, text):
        self.history.insertRow(0)
        t_item = QTableWidgetItem(when)
        x_item = QTableWidgetItem(text.replace("\n", " "))
        x_item.setData(Qt.UserRole, text)
        x_item.setToolTip(text)
        self.history.setItem(0, 0, t_item)
        self.history.setItem(0, 1, x_item)
        while self.history.rowCount() > self.settings["history_size"]:
            self.history.removeRow(self.history.rowCount() - 1)
        # La nouvelle dictée devient la ligne sélectionnée, visible et affichée.
        # Sélection seulement : jamais setFocus / activateWindow / raise_, pour
        # que le focus Windows reste dans l'application où le texte est collé.
        self.history.selectRow(0)
        self.history.scrollToTop()
        self.detail.setPlainText(text)
        self.clear_btn.setEnabled(True)

    def _clear_history(self):
        """Vide le tableau et le détail (mémoire seulement : rien n'est écrit sur le disque).

        Le presse-papiers n'est pas touché. Le bouton se grise une fois vide : si c'est
        lui qui avait le focus, celui-ci passe au tableau (vide, annoncé comme tel) pour
        ne pas être perdu. Message annoncé aux lecteurs d'écran (WCAG 4.1.3).
        """
        had_focus = self.clear_btn.hasFocus()
        self.history.clearSelection()
        self.history.setRowCount(0)
        self.detail.clear()
        self.clear_btn.setEnabled(False)
        if had_focus:
            self.history.setFocus(Qt.OtherFocusReason)
        self._announce("Historique vidé")

    def _selected_text(self):
        rows = self.history.selectionModel().selectedRows()
        row = rows[0].row() if rows else (0 if self.history.rowCount() else None)
        if row is None:
            return None
        item = self.history.item(row, 1)
        return item.data(Qt.UserRole) if item else None

    def _on_history_selection(self):
        self.detail.setPlainText(self._selected_text() or "")

    def _copy_selected(self):
        text = self._selected_text()
        if not text:
            self._announce("Aucune dictée à copier")
            return
        # Pas de QApplication.clipboard() : bloqué plusieurs secondes une fois que la
        # fenêtre de collage de DicTap possède le presse-papiers (mesuré : 5 à 12 s).
        self.engine.copy_text(text)

    # --- Statistiques
    def _refresh_stats(self):
        snap = self.engine.stats.snapshot()
        values = {"words": _num(snap["words"]), "dictations": _num(snap["dictations"]),
                  "wpm": _num(snap["wpm"]), "speech_min": _num(snap["speech_min"], 1),
                  "streak_current": _num(snap["streak_current"]),
                  "streak_best": _num(snap["streak_best"])}
        for key, (label, caption) in self.stat_values.items():
            label.setText(values[key])
            label.setAccessibleName(f"{caption} : {values[key]}")
        self.stats_configs.fill([
            (c["label"], c["dictations"], _num(c["transcribe_avg_s"], 2),
             _num(c["release_to_paste_avg_s"], 2)) for c in snap["configs"]])
        self.stats_days.fill([
            (d["date"], _num(d["words"]), d["dictations"], _num(d["speech_min"], 1))
            for d in snap["days"]])

    def _on_stats_reset(self):
        if not self._ask("DicTap — statistiques",
                         "Remettre à zéro toutes les statistiques ?\n\n"
                         "Totaux, séries, historique par jour et chiffres par configuration "
                         "seront effacés. Cette action est définitive.", "Remettre à zéro"):
            return
        try:
            self.engine.stats.reset()
        except OSError as exc:
            log.exception("Remise à zéro des statistiques impossible")
            self._notice(f"Remise à zéro impossible : {exc}")
            return
        self._refresh_stats()
        self._announce("Statistiques remises à zéro")

    # --- Journal
    def _open_logs(self):
        try:
            os.startfile(str(app_data_dir()))
        except OSError as exc:
            log.exception("Ouverture du dossier des journaux impossible")
            self._notice(f"Impossible d'ouvrir le dossier : {exc}")

    # --- Zone de notification (près de l'horloge)
    def _build_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.info("Pas de zone de notification : fermer la fenêtre quitte DicTap.")
            return
        tray = QSystemTrayIcon(self.windowIcon(), self)
        tray.setToolTip("DicTap")
        menu = QMenu(self)
        show_act = QAction("Afficher DicTap", menu)
        show_act.triggered.connect(self._show_from_tray)
        self._tray_pause = QAction("Mettre en pause", menu)
        self._tray_pause.triggered.connect(self._on_pause_clicked)
        settings_act = QAction("Paramètres", menu)
        settings_act.triggered.connect(lambda: (self._show_from_tray(), self._open_settings()))
        quit_act = QAction("Quitter DicTap", menu)
        quit_act.triggered.connect(self._quit_app)
        for act in (show_act, self._tray_pause, settings_act):
            menu.addAction(act)
        menu.addSeparator()
        menu.addAction(quit_act)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self._tray = tray
        self._tray_menu = menu                   # garder une référence

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self._show_from_tray()

    def _show_from_tray(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(0, lambda: self.pause_btn.setFocus(Qt.OtherFocusReason))

    def _quit_app(self):
        """Quitte vraiment (Ctrl+Q, menu de la zone de notification)."""
        self._really_quit = True
        self.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def _hides_to_tray(self):
        return (self._tray is not None and self.settings["close_to_tray"]
                and not self._really_quit)

    def start_instance_server(self, name):
        """Une seule instance : un second lancement nous demande de nous afficher."""
        QLocalServer.removeServer(name)
        server = QLocalServer(self)
        if server.listen(name):
            server.newConnection.connect(self._on_instance_wake)
            self._instance_server = server

    def _on_instance_wake(self):
        sock = self._instance_server.nextPendingConnection()
        if sock is not None:
            sock.close()
        self._show_from_tray()

    # --- Fenêtre Paramètres
    def _open_settings(self, tab=None):
        """tab=None : dernier onglet visité ; tab=n : onglet imposé (la cible d'un lien prime)."""
        if self.settings_dialog.isVisible():
            return
        if tab is not None:
            self.settings_dialog.tabs.setCurrentIndex(tab)
        self.settings_dialog.set_shortcuts(self._hotkey_label)   # nom de touche à jour
        self.settings_dialog.update_tab_order()
        QTimer.singleShot(0, self.settings_dialog.focus_tabs)
        self.settings_dialog.exec()
        self.settings_btn.setFocus()         # le focus revient au bouton

    # --- Focus : la zone défile pour montrer l'élément qui a le focus
    def _on_focus_changed(self, _old, new):
        if new is None:
            return
        if self.content.isAncestorOf(new):
            self.scroll.ensureWidgetVisible(new, 20, 20)
        else:
            for scroll in self.settings_dialog.scrolls:
                if scroll.widget() is not None and scroll.widget().isAncestorOf(new):
                    scroll.ensureWidgetVisible(new, 20, 20)

    # --- Fermeture
    def closeEvent(self, event):
        if self._hides_to_tray():
            event.ignore()
            self.hide()                      # DicTap reste actif près de l'horloge
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                self._tray.showMessage(
                    "DicTap reste actif",
                    "La dictée continue de fonctionner. Clic sur l'icône pour rouvrir la "
                    "fenêtre, Ctrl+Q ou le menu de l'icône pour quitter.",
                    QSystemTrayIcon.Information, 6000)
            return
        self._poll_timer.stop()
        if self._tray is not None:
            self._tray.hide()
        self.engine.shutdown()
        super().closeEvent(event)


# ======================================================================
#  Démarrage
# ======================================================================
def _set_app_user_model_id():
    """
    Identité propre à DicTap pour la barre des tâches. Sans elle, Windows regroupe la
    fenêtre sous « pythonw.exe » et affiche l'icône de Python au lieu du logo.
    """
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DicTap.Dictee")
    except Exception:
        log.debug("AppUserModelID impossible", exc_info=True)


def _dark_palette():
    p = QPalette()
    p.setColor(QPalette.Window, QColor(BG))
    p.setColor(QPalette.WindowText, QColor(TEXT))
    p.setColor(QPalette.Base, QColor(FIELD))
    p.setColor(QPalette.AlternateBase, QColor(SURFACE))
    p.setColor(QPalette.Text, QColor(TEXT))
    p.setColor(QPalette.Button, QColor(BUTTON))
    p.setColor(QPalette.ButtonText, QColor(TEXT))
    p.setColor(QPalette.Highlight, QColor(PRIMARY))
    p.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    p.setColor(QPalette.ToolTipBase, QColor(SURFACE))
    p.setColor(QPalette.ToolTipText, QColor(TEXT))
    p.setColor(QPalette.PlaceholderText, QColor(MUTED))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#9A9A9A"))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor("#9A9A9A"))
    return p


def build_app(argv=None):
    """Crée l'application Qt et la fenêtre (sans démarrer le moteur)."""
    log_path = setup_logging()
    _set_app_user_model_id()
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setStyle("Fusion")
    app.setQuitOnLastWindowClosed(False)       # la zone de notification garde l'application
    try:
        app.setWindowIcon(QIcon(resource_path("assets/dictap.ico")))
    except Exception:
        log.debug("Icône introuvable", exc_info=True)
    app.setPalette(_dark_palette())
    app.setFont(QFont("Segoe UI", 11))
    app.setStyleSheet(QSS)
    settings = Settings()
    problems = settings.load()
    engine = DictapEngine(settings)
    window = MainWindow(engine, settings, log_path, problems)
    return app, window, engine


INSTANCE_NAME = "DicTap-instance-unique"


def _wake_running_instance():
    """Si DicTap tourne déjà, lui demande de s'afficher et retourne True."""
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_NAME)
    if sock.waitForConnected(300):
        sock.disconnectFromServer()
        return True
    return False


def main():
    try:
        _set_app_user_model_id()           # avant toute fenêtre : icône du logo dans la barre des tâches
        qapp = QApplication.instance() or QApplication(sys.argv)
        if _wake_running_instance():
            log.info("DicTap tourne déjà : fenêtre existante réveillée.")
            sys.exit(0)
        app, window, engine = build_app()
        window.start_instance_server(INSTANCE_NAME)
        window.show()
        engine.start()
        sys.exit(app.exec())
    except SystemExit:
        raise
    except Exception as exc:
        log.critical("Erreur au démarrage", exc_info=True)
        try:
            app = QApplication.instance() or QApplication(sys.argv)
            QMessageBox.critical(None, "DicTap — erreur au démarrage",
                                 f"{exc}\n\nDétails dans le journal :\n"
                                 f"{app_data_dir() / 'dictap.log'}")
        except Exception:
            pass
        sys.exit(1)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()     # téléchargement en sous-processus (PyInstaller)
    main()
