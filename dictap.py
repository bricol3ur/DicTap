"""
dictap.py - moteur de dictée 100 % locale (Windows). Aucune dépendance graphique.

Utilisation par une interface (Tk, Qt, widget flottant...) :

    engine = DictapEngine(settings)
    engine.start()                 # charge le modèle puis active la touche
    ...
    ev = engine.events.get_nowait()   # dict {"type": ..., ...} à afficher
    engine.pause() / engine.resume()
    engine.set_config(model_size="medium")    # ValueError si invalide
    engine.test_mic() / engine.capture_hotkey()
    engine.shutdown()

Événements émis dans engine.events (queue.Queue, à lire depuis le thread UI) :
    loading       model, size_mb, downloading
    ready         hotkey_label
    paused
    recording     mode ("ptt" | "handsfree")
    level         value (0..1)
    transcribing  duration
    transcript    time ("HH:MM:SS"), text
    cancelled
    hotkey        scan_code, label          (nouvelle touche capturée)
    mic_test      peak, rms, ok
    warning       message
    error         message, fatal (bool)

Threads :
    hook clavier  -> file de l'automate (hotkey.py), rend la main tout de suite
    hotkey-fsm    -> engine._jobs
    engine-worker -> micro, bips, chargement du modèle, réglages (séquentiel)
    transcriber   -> transcription + collage (séquentiel, n'empêche pas
                     de recommencer à enregistrer pendant ce temps)

Confidentialité : le texte dicté n'est jamais écrit dans le journal.

Mode console (débogage) :  .venv\\Scripts\\python.exe dictap.py
"""

import ctypes
import logging
import queue
import threading
import time

import audio
from hotkey import Action, HotkeyFSM, HotkeyListener, capture_next_key
from settings import Settings

log = logging.getLogger("dictap.engine")

# Taille approximative des modèles faster-whisper (dépôts Systran, int8/float16).
# Seule la taille de « small » a été mesurée sur ce PC (484 Mo).
MODEL_SIZE_MB = {"tiny": 75, "base": 145, "small": 484, "medium": 1530, "large-v3": 3090}

HOTKEY_KEYS = {"hotkey_scan_code", "suppress_hotkey", "hold_threshold_s",
               "double_tap_window_s", "handsfree_max_s"}

MIN_DURATION_S = 0.25        # en dessous : appui trop court, rien à transcrire
PASTE_DELAY_S = 0.05         # laisse le presse-papiers se mettre à jour
RESTORE_DELAY_S = 0.40       # laisse l'application cible lire le presse-papiers

_CF_UNICODETEXT = 13


def _clipboard_has_non_text():
    """True si le presse-papiers contient quelque chose qui n'est pas du texte."""
    try:
        user32 = ctypes.windll.user32
        return (user32.CountClipboardFormats() > 0
                and not user32.IsClipboardFormatAvailable(_CF_UNICODETEXT))
    except Exception:
        return False


def _beep(freq, dur_ms):
    """Bip asynchrone (winsound.Beep est bloquant)."""
    def play():
        try:
            import winsound
            winsound.Beep(int(freq), int(dur_ms))
        except Exception:
            log.debug("Bip impossible", exc_info=True)
    threading.Thread(target=play, name="beep", daemon=True).start()


def _mic_error_message(exc):
    return ("Micro inaccessible. Vérifie qu'il est branché et autorisé "
            "(Paramètres Windows > Confidentialité > Microphone). "
            f"Détail : {exc}")


class DictapEngine:
    """Moteur : touche + micro + transcription + collage."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.events = queue.Queue()
        self._jobs = queue.Queue()
        self._tjobs = queue.Queue()
        self._worker = None
        self._transcriber = None

        self._model = None
        self._model_name = None
        self._listener = None
        self._paused = False
        self._recorder = audio.Recorder(on_level=self._on_level)
        self._rec_mode = None
        self._busy_transcribing = 0
        self._busy_lock = threading.Lock()

    # ==================================================================
    #  API publique (appelable depuis n'importe quel thread)
    # ==================================================================
    def start(self):
        if self._worker is not None:
            return
        self._worker = threading.Thread(target=self._work_loop, name="engine-worker",
                                        daemon=True)
        self._transcriber = threading.Thread(target=self._transcribe_loop,
                                             name="transcriber", daemon=True)
        self._worker.start()
        self._transcriber.start()
        self._jobs.put(("load_model",))
        self._jobs.put(("install_hotkey",))

    def pause(self):
        self._jobs.put(("pause",))

    def resume(self):
        self._jobs.put(("resume",))

    @property
    def paused(self):
        return self._paused

    def set_config(self, **changes):
        """Valide et enregistre (ValueError si invalide), puis applique."""
        self.settings.update(**changes)
        self._jobs.put(("apply_config", set(changes)))

    def test_mic(self, seconds=3.0):
        self._jobs.put(("mic_test", seconds))

    def capture_hotkey(self, timeout_s=10.0):
        """Attend le prochain appui et en fait la nouvelle touche de dictée."""
        self._jobs.put(("capture_hotkey", timeout_s))

    def shutdown(self, timeout=3.0):
        if self._worker is None:
            return
        self._jobs.put(("shutdown",))
        self._worker.join(timeout)
        self._tjobs.put(None)
        self._transcriber.join(timeout)
        self._worker = None
        log.info("Moteur arrêté.")

    # ==================================================================
    #  Émission d'événements
    # ==================================================================
    def _emit(self, type_, **data):
        self.events.put({"type": type_, **data})

    def _on_level(self, value):
        # Appelé depuis la callback audio : uniquement une mise en file.
        self.events.put({"type": "level", "value": value})

    def _emit_idle_state(self):
        if self._model is None:
            return
        if self._paused:
            self._emit("paused")
        elif not self._recorder.is_active:
            self._emit("ready", hotkey_label=self.settings["hotkey_label"])

    # ==================================================================
    #  Thread worker
    # ==================================================================
    def _work_loop(self):
        handlers = {
            "load_model": self._do_load_model,
            "install_hotkey": self._do_install_hotkey,
            "action": self._do_action,
            "pause": self._do_pause,
            "resume": self._do_resume,
            "apply_config": self._do_apply_config,
            "mic_test": self._do_mic_test,
            "capture_hotkey": self._do_capture_hotkey,
        }
        while True:
            job = self._jobs.get()
            name, args = job[0], job[1:]
            if name == "shutdown":
                self._do_shutdown()
                return
            try:
                handlers[name](*args)
            except Exception as exc:
                log.exception("Erreur pendant la tâche %s", name)
                self._emit("error", message=f"Erreur interne ({name}) : {exc}", fatal=False)

    # ---------- Modèle ----------
    def _do_load_model(self):
        name = self.settings["model_size"]
        downloading = not self._model_is_cached(name)
        self._emit("loading", model=name, size_mb=MODEL_SIZE_MB.get(name),
                   downloading=downloading)
        log.info("Chargement du modèle %s (en cache : %s)", name, not downloading)
        t0 = time.monotonic()
        try:
            from faster_whisper import WhisperModel
            # Modèle en cache : aucune connexion (sinon faster-whisper interroge
            # huggingface.co à chaque lancement pour vérifier la révision).
            model = WhisperModel(name, device="cpu", compute_type="int8",
                                 local_files_only=not downloading)
        except Exception as exc:
            log.exception("Échec du chargement du modèle %s", name)
            if downloading:
                msg = (f"Impossible de télécharger le modèle « {name} ». "
                       "Une connexion Internet est nécessaire la première fois.")
            else:
                msg = f"Impossible de charger le modèle « {name} » : {exc}"
            self._emit("error", message=msg, fatal=True)
            return
        self._model, self._model_name = model, name
        log.info("Modèle %s chargé en %.1f s", name, time.monotonic() - t0)
        self._emit_idle_state()

    @staticmethod
    def _model_is_cached(name):
        try:
            from faster_whisper.utils import download_model
            download_model(name, local_files_only=True)
            return True
        except Exception:
            return False

    # ---------- Touche ----------
    def _do_install_hotkey(self):
        if self._listener is not None or self._paused:
            return
        s = self.settings
        fsm = HotkeyFSM(s["hold_threshold_s"], s["double_tap_window_s"], s["handsfree_max_s"])
        listener = HotkeyListener(s["hotkey_scan_code"], s["suppress_hotkey"], fsm,
                                  on_action=lambda a: self._jobs.put(("action", a)))
        try:
            listener.start()
        except Exception as exc:
            log.exception("Installation du hook clavier impossible")
            self._emit("error", message=f"Impossible d'écouter le clavier : {exc}", fatal=True)
            return
        self._listener = listener
        self._emit_idle_state()

    def _remove_hotkey(self):
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    # ---------- Actions de l'automate ----------
    def _do_action(self, action):
        if action in (Action.START_PTT, Action.START_HANDSFREE):
            self._start_recording("ptt" if action == Action.START_PTT else "handsfree")
        elif action == Action.STOP:
            self._stop_recording()
        elif action == Action.CANCEL:
            self._cancel_recording()

    def _start_recording(self, mode):
        if self._paused or self._recorder.is_active:
            return
        if self._model is None:
            self._emit("warning", message="Le modèle n'est pas encore prêt.")
            return
        mic_name = self.settings["mic_name"]
        try:
            device = audio.resolve_device(mic_name)
        except audio.MicNotFound:
            log.warning("Micro mémorisé introuvable, micro par défaut utilisé.")
            self._emit("warning", message=f"Micro « {mic_name} » introuvable : "
                                          "micro par défaut utilisé.")
            device = None
        try:
            self._recorder.start(device)
        except Exception as exc:
            log.exception("Ouverture du micro impossible")
            self._emit("error", message=_mic_error_message(exc), fatal=False)
            return
        self._rec_mode = mode
        if self.settings["beep"]:
            _beep(880, 80)
        log.info("Enregistrement démarré (%s)", mode)
        self._emit("recording", mode=mode)

    def _stop_recording(self):
        if not self._recorder.is_active:
            return
        samples = self._recorder.stop()
        if self.settings["beep"]:
            _beep(660, 60)
        duration = samples.size / audio.SAMPLE_RATE
        log.info("Enregistrement terminé (%s, %.1f s, pic %.3f)",
                 self._rec_mode, duration, self._recorder.peak)
        self._rec_mode = None
        if duration < MIN_DURATION_S:
            self._emit_idle_state()
            return
        with self._busy_lock:
            self._busy_transcribing += 1
        self._tjobs.put((samples, self._model, self.settings["language"]))

    def _cancel_recording(self):
        if not self._recorder.is_active:
            return
        self._recorder.abort()
        self._rec_mode = None
        if self.settings["beep"]:
            _beep(330, 120)
        log.info("Enregistrement annulé")
        self._emit("cancelled")
        self._emit_idle_state()

    # ---------- Pause ----------
    def _do_pause(self):
        if self._paused:
            return
        self._paused = True
        self._remove_hotkey()          # la touche retrouve sa fonction normale
        self._cancel_recording()
        log.info("Pause")
        self._emit("paused")

    def _do_resume(self):
        if not self._paused:
            return
        self._paused = False
        log.info("Reprise")
        self._do_install_hotkey()

    # ---------- Réglages ----------
    def _do_apply_config(self, keys):
        if keys & HOTKEY_KEYS and self._listener is not None:
            self._cancel_recording()
            self._remove_hotkey()
            self._do_install_hotkey()
        if "model_size" in keys and self.settings["model_size"] != self._model_name:
            self._do_load_model()
        if "mic_name" in keys:
            log.info("Micro sélectionné : %s", self.settings["mic_name"] or "défaut Windows")

    # ---------- Test du micro ----------
    def _do_mic_test(self, seconds):
        if self._recorder.is_active:
            self._emit("warning", message="Test impossible pendant un enregistrement.")
            return
        mic_name = self.settings["mic_name"]
        try:
            device = audio.resolve_device(mic_name)
        except audio.MicNotFound:
            self._emit("warning", message=f"Micro « {mic_name} » introuvable : "
                                          "test sur le micro par défaut.")
            device = None
        try:
            peak, rms = audio.mic_test(device, seconds, on_level=self._on_level)
        except Exception as exc:
            log.exception("Test du micro impossible")
            self._emit("error", message=_mic_error_message(exc), fatal=False)
            return
        ok = peak >= 0.02
        log.info("Test micro : pic %.3f, RMS %.4f -> %s", peak, rms, "OK" if ok else "faible")
        self._emit("mic_test", peak=peak, rms=rms, ok=ok)

    # ---------- Changement de touche ----------
    def _do_capture_hotkey(self, timeout_s):
        was_listening = self._listener is not None
        self._cancel_recording()
        self._remove_hotkey()
        try:
            result = capture_next_key(timeout_s)
        except Exception as exc:
            log.exception("Capture de touche impossible")
            self._emit("error", message=f"Capture de touche impossible : {exc}", fatal=False)
            result = None
        if result is not None:
            scan, label = result
            self.settings.update(hotkey_scan_code=scan, hotkey_label=label)
            log.info("Nouvelle touche de dictée : %s (scan code %d)", label, scan)
            self._emit("hotkey", scan_code=scan, label=label)
        else:
            self._emit("hotkey", scan_code=self.settings["hotkey_scan_code"],
                       label=self.settings["hotkey_label"])
        if was_listening and not self._paused:
            self._do_install_hotkey()

    # ---------- Arrêt ----------
    def _do_shutdown(self):
        self._remove_hotkey()
        self._recorder.abort()

    # ==================================================================
    #  Thread de transcription
    # ==================================================================
    def _transcribe_loop(self):
        while True:
            job = self._tjobs.get()
            if job is None:
                return
            try:
                self._transcribe_and_paste(*job)
            except Exception as exc:
                log.exception("Erreur de transcription")
                self._emit("error", message=f"Transcription impossible : {exc}", fatal=False)
            finally:
                with self._busy_lock:
                    self._busy_transcribing -= 1
                    idle = self._busy_transcribing == 0
                if idle:
                    self._emit_idle_state()

    def _transcribe_and_paste(self, samples, model, language):
        duration = samples.size / audio.SAMPLE_RATE
        self._emit("transcribing", duration=duration)
        t0 = time.monotonic()
        segments, _info = model.transcribe(samples, language=language,
                                           beam_size=5, vad_filter=True)
        text = " ".join(s.text.strip() for s in segments).strip()
        log.info("Transcription : %.1f s d'audio en %.1f s, %d caractères",
                 duration, time.monotonic() - t0, len(text))
        if not text:
            self._emit("warning", message="Rien n'a été compris (silence ?).")
            return
        self._emit("transcript", time=time.strftime("%H:%M:%S"), text=text)
        self._paste(text)

    def _paste(self, text):
        import keyboard
        import pyperclip

        restore = self.settings["restore_clipboard"]
        previous = None
        if restore:
            if _clipboard_has_non_text():
                log.info("Presse-papiers non textuel (image, fichiers...) : "
                         "il ne pourra pas être restauré.")
            else:
                try:
                    previous = pyperclip.paste()
                except Exception:
                    log.exception("Lecture du presse-papiers impossible")

        pyperclip.copy(text)
        time.sleep(PASTE_DELAY_S)
        try:
            keyboard.send("ctrl+v")
        except Exception:
            log.exception("Envoi de Ctrl+V impossible")
            self._emit("warning", message="Collage automatique impossible : "
                                          "le texte est dans le presse-papiers (Ctrl+V).")
            return

        if previous:
            time.sleep(RESTORE_DELAY_S)
            try:
                # On ne restaure pas si l'utilisateur a copié autre chose entre-temps.
                if pyperclip.paste() == text:
                    pyperclip.copy(previous)
            except Exception:
                log.exception("Restauration du presse-papiers impossible")


# ======================================================================
#  Mode console (débogage, sans interface)
# ======================================================================
def main():
    from logsetup import setup_logging

    log_path = setup_logging()
    settings = Settings()
    settings.load()
    engine = DictapEngine(settings)
    engine.start()
    label = settings["hotkey_label"]
    print(f"[dictap] Journal : {log_path}")
    print(f"[dictap] Maintiens {label} pour parler · double appui = mains libres · "
          "Échap = annuler · Ctrl+C = quitter", flush=True)
    try:
        while True:
            try:
                ev = engine.events.get(timeout=0.5)
            except queue.Empty:
                continue
            kind = ev["type"]
            if kind == "level":
                continue
            if kind == "transcript":
                print(f"[dictap] {ev['time']} → {ev['text']}", flush=True)
            else:
                details = {k: v for k, v in ev.items() if k != "type"}
                print(f"[dictap] {kind} {details if details else ''}", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        engine.shutdown()


if __name__ == "__main__":
    main()
