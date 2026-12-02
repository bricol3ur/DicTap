"""
interface.py - interface graphique pour dictap.

Ultra simple, joli, sombre. Pilote le moteur Dictap :
  - Statut en temps réel (Au repos / Chargement / Prêt / Enregistrement / Transcription)
  - Bouton Démarrer / Arrêter
  - Dernière transcription affichée + bouton Copier
  - Réglages rapides : modèle, langue, bip
  - Fermeture propre de l'app (croix rouge)

Lancer avec :  python interface.py
                ou double-clic sur lancer.bat
"""

import sys
import os
import traceback
import customtkinter as ctk
from tkinter import messagebox

from dictap import Dictap


def resource_path(relative):
    """Chemin ressource compatible PyInstaller --onefile (sys._MEIPASS)."""
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative)
    return os.path.join(os.path.abspath(os.path.dirname(__file__)), relative)

# ---------- Thème ----------
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

BG          = "#1A1A1A"
CARD        = "#242424"
ACCENT      = "#3B8ED0"
ACCENT_HOV  = "#2D6FA5"
GREEN       = "#2ECC71"
RED         = "#E74C3C"
ORANGE      = "#F39C12"
YELLOW      = "#F1C40F"
GRAY        = "#7F8C8D"
TEXT        = "#FFFFFF"
TEXT_MUTED  = "#888888"

# ---------- Mapping langues ----------
LANG_LABELS = {
    "Français":  "fr",
    "Anglais":   "en",
    "Espagnol":  "es",
    "Allemand":  "de",
    "Italien":   "it",
    "Portugais": "pt",
    "Auto":      None,
}

MODEL_LABELS = ["tiny", "base", "small", "medium", "large-v3"]


class DictapApp(ctk.CTk):
    """Fenêtre principale."""

    def __init__(self):
        super().__init__()
        self.title("dictap")
        self.geometry("440x660")
        self.minsize(380, 600)
        self.configure(fg_color=BG)

        # File d'attente thread-safe pour les callbacks
        self.dictap = None
        self.is_running = False
        self.last_transcript = ""

        self._build_ui()

        # Icône de la fenêtre (best-effort : ignore si absente)
        try:
            self.iconbitmap(resource_path("dictap.ico"))
        except Exception:
            pass

        # Fermeture propre
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------- Construction de l'UI ----------
    def _build_ui(self):
        self.grid_columnconfigure(0, weight=1)
        # Pas de redimensionnement vertical au-delà du contenu
        self.grid_propagate(False)

        # Header
        ctk.CTkLabel(
            self, text="dictap",
            font=ctk.CTkFont(size=32, weight="bold"),
            text_color=TEXT,
        ).grid(row=0, column=0, pady=(28, 0))
        ctk.CTkLabel(
            self, text="Dictée locale par Whisper",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        ).grid(row=1, column=0, pady=(2, 18))

        # Carte de statut
        status_card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        status_card.grid(row=2, column=0, padx=20, pady=(0, 10), sticky="ew")
        status_card.grid_columnconfigure(0, weight=1)

        self.status_dot = ctk.CTkLabel(
            status_card, text="●",
            font=ctk.CTkFont(size=56),
            text_color=GRAY,
        )
        self.status_dot.grid(row=0, column=0, pady=(18, 0))

        self.status_label = ctk.CTkLabel(
            status_card, text="À l'arrêt",
            font=ctk.CTkFont(size=18, weight="bold"),
            text_color=TEXT,
        )
        self.status_label.grid(row=1, column=0, pady=(2, 2))

        self.status_hint = ctk.CTkLabel(
            status_card, text="Clique sur Démarrer pour activer la dictée",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
            wraplength=380,
        )
        self.status_hint.grid(row=2, column=0, padx=20, pady=(0, 18))

        # Bouton principal
        self.toggle_btn = ctk.CTkButton(
            self, text="Démarrer la dictée",
            font=ctk.CTkFont(size=16, weight="bold"),
            height=46,
            corner_radius=10,
            fg_color=ACCENT,
            hover_color=ACCENT_HOV,
            command=self._on_toggle,
        )
        self.toggle_btn.grid(row=3, column=0, padx=20, pady=(2, 14), sticky="ew")

        # Carte transcription
        tr_card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        tr_card.grid(row=4, column=0, padx=20, pady=(0, 10), sticky="ew")
        tr_card.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            tr_card, text="DERNIÈRE TRANSCRIPTION",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=0, padx=16, pady=(14, 6), sticky="w")

        self.transcript_text = ctk.CTkTextbox(
            tr_card, height=110,
            fg_color=BG, border_width=0,
            font=ctk.CTkFont(size=13),
            text_color=TEXT, wrap="word",
        )
        self.transcript_text.grid(row=1, column=0, padx=16, pady=(0, 8), sticky="ew")
        self.transcript_text.insert("1.0", "Aucune transcription pour l'instant.")
        self.transcript_text.configure(state="disabled")

        self.copy_btn = ctk.CTkButton(
            tr_card, text="Copier",
            font=ctk.CTkFont(size=11),
            height=26, width=72,
            fg_color="transparent",
            border_width=1, border_color="#444444",
            text_color="#CCCCCC",
            command=self._on_copy,
        )
        self.copy_btn.grid(row=2, column=0, padx=16, pady=(0, 12), sticky="e")

        # Carte réglages
        cfg_card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        cfg_card.grid(row=5, column=0, padx=20, pady=(0, 20), sticky="ew")
        cfg_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            cfg_card, text="RÉGLAGES",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color=TEXT_MUTED,
        ).grid(row=0, column=0, columnspan=2, padx=16, pady=(14, 8), sticky="w")

        # Modèle
        ctk.CTkLabel(
            cfg_card, text="Modèle",
            font=ctk.CTkFont(size=13), text_color=TEXT,
        ).grid(row=1, column=0, padx=16, pady=6, sticky="w")
        self.model_menu = ctk.CTkOptionMenu(
            cfg_card, values=MODEL_LABELS,
            fg_color=BG, button_color=ACCENT, button_hover_color=ACCENT_HOV,
            height=28, command=self._on_model_change,
        )
        self.model_menu.set("small")
        self.model_menu.grid(row=1, column=1, padx=16, pady=6, sticky="ew")

        # Langue
        ctk.CTkLabel(
            cfg_card, text="Langue",
            font=ctk.CTkFont(size=13), text_color=TEXT,
        ).grid(row=2, column=0, padx=16, pady=6, sticky="w")
        self.lang_menu = ctk.CTkOptionMenu(
            cfg_card, values=list(LANG_LABELS.keys()),
            fg_color=BG, button_color=ACCENT, button_hover_color=ACCENT_HOV,
            height=28, command=self._on_lang_change,
        )
        self.lang_menu.set("Français")
        self.lang_menu.grid(row=2, column=1, padx=16, pady=6, sticky="ew")

        # Bip
        ctk.CTkLabel(
            cfg_card, text="Bip sonore",
            font=ctk.CTkFont(size=13), text_color=TEXT,
        ).grid(row=3, column=0, padx=16, pady=6, sticky="w")
        self.beep_switch = ctk.CTkSwitch(
            cfg_card, text="",
            fg_color=ACCENT, progress_color=BG,
            button_color="#FFFFFF", button_hover_color="#DDDDDD",
            command=self._on_beep_toggle,
        )
        self.beep_switch.select()
        self.beep_switch.grid(row=3, column=1, padx=16, pady=6, sticky="w")

        # Pied de page discret
        ctk.CTkLabel(
            self,
            text="Maintiens Verr Maj pour dicter · Relâche pour coller",
            font=ctk.CTkFont(size=10),
            text_color=TEXT_MUTED,
        ).grid(row=6, column=0, pady=(0, 14))

    # ---------- Actions UI ----------
    def _on_toggle(self):
        if not self.is_running:
            self._start()
        else:
            self._stop()

    def _start(self):
        config = {
            "model_size":     self.model_menu.get(),
            "language":       LANG_LABELS.get(self.lang_menu.get(), "fr"),
            "beep_on_record": bool(self.beep_switch.get()),
        }
        self.dictap = Dictap(
            config=config,
            on_status=self._on_status,
            on_transcript=self._on_transcript,
        )
        self.dictap.start()
        self.is_running = True
        self.toggle_btn.configure(
            text="Arrêter", fg_color=RED, hover_color="#A93226",
        )

    def _stop(self):
        if self.dictap:
            self.dictap.stop()
        self.is_running = False
        self.toggle_btn.configure(
            text="Démarrer la dictée", fg_color=ACCENT, hover_color=ACCENT_HOV,
        )
        self._set_status("stopped")

    def _on_copy(self):
        if self.last_transcript:
            import pyperclip
            try:
                pyperclip.copy(self.last_transcript)
            except Exception:
                pass

    def _on_model_change(self, value):
        if self.dictap and self.is_running:
            self.dictap.update_config("model_size", value)

    def _on_lang_change(self, label):
        if self.dictap and self.is_running:
            code = LANG_LABELS.get(label, "fr")
            self.dictap.update_config("language", code)

    def _on_beep_toggle(self):
        if self.dictap and self.is_running:
            self.dictap.update_config("beep_on_record", bool(self.beep_switch.get()))

    # ---------- Callbacks dictap (threads de fond) ----------
    def _on_status(self, status, info):
        # Appelé depuis un thread de fond -> replanifier sur le thread UI
        self.after(0, lambda: self._set_status(status, info))

    def _on_transcript(self, text):
        self.after(0, lambda: self._show_transcript(text))

    # ---------- Mises à jour UI ----------
    def _set_status(self, status, info=None):
        info = info or {}
        if status == "stopped":
            self.status_dot.configure(text_color=GRAY)
            self.status_label.configure(text="À l'arrêt")
            self.status_hint.configure(text="Clique sur Démarrer pour activer la dictée")
        elif status == "loading_model":
            self.status_dot.configure(text_color=YELLOW)
            self.status_label.configure(text="Chargement…")
            model = info.get("model", "")
            self.status_hint.configure(
                text=f"Téléchargement/chargement du modèle « {model} »\n"
                     f"(quelques secondes à quelques minutes la 1ʳᵉ fois)",
            )
        elif status == "ready":
            self.status_dot.configure(text_color=GREEN)
            self.status_label.configure(text="Prêt")
            self.status_hint.configure(text="Maintiens Verr Maj pour dicter · Relâche pour coller")
        elif status == "recording":
            self.status_dot.configure(text_color=RED)
            self.status_label.configure(text="● Enregistrement…")
            self.status_hint.configure(text="Parle maintenant. Relâche Verr Maj pour transcrire.")
        elif status == "transcribing":
            self.status_dot.configure(text_color=ORANGE)
            self.status_label.configure(text="Transcription…")
            dur = info.get("duration", 0)
            self.status_hint.configure(text=f"Traitement de {dur:.1f} s d'audio…")
        elif status == "error":
            self.status_dot.configure(text_color=RED)
            self.status_label.configure(text="Erreur")
            self.status_hint.configure(text=info.get("message", "Erreur inconnue"))

    def _show_transcript(self, text):
        self.last_transcript = text
        self.transcript_text.configure(state="normal")
        self.transcript_text.delete("1.0", "end")
        self.transcript_text.insert("1.0", text)
        self.transcript_text.configure(state="disabled")

    # ---------- Fermeture ----------
    def _on_close(self):
        if self.dictap:
            self.dictap.stop()
        self.destroy()


def main():
    try:
        app = DictapApp()
        app.mainloop()
    except Exception as e:
        # Pas de console en pythonw -> boîte de dialogue d'erreur
        try:
            messagebox.showerror(
                "dictap — erreur",
                f"{e}\n\nDétails :\n{traceback.format_exc()}",
            )
        except Exception:
            # En dernier recours, écrire dans un fichier log
            with open("dictap_erreur.log", "w", encoding="utf-8") as f:
                f.write(traceback.format_exc())
        sys.exit(1)


if __name__ == "__main__":
    main()
