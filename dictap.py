"""
dictap.py - moteur de dictée 100 % locale (Windows). Aucune dépendance graphique.

Utilisation par une interface (Qt, widget flottant...) :

    engine = DictapEngine(settings)
    engine.start()                 # charge le modèle (thread dédié) + active la touche
    ev = engine.events.get_nowait()   # dict {"type": ..., ...}
    engine.pause() / engine.resume()
    engine.set_config(model_gpu="large-v3-turbo")     # ValueError si invalide
    engine.download_model(name) / engine.cancel_download()
    engine.test_mic() / engine.capture_hotkey()
    engine.shutdown()

Événements émis dans engine.events :
    loading        model, device, size_mb
    device         device, model, compute, gpu_name, reason (raison du repli CPU ou None)
    model_missing  model, device, size_mb
    ready          hotkey_label
    paused
    recording      mode ("ptt" | "handsfree")
    level          value (0..1)
    transcribing   duration
    transcript     time, text, words, audio_s, transcribe_s, release_to_paste_s, config
    cancelled
    hotkey         scan_code, label
    mic_test       peak, rms, ok
    download       model, done_mb, total_mb
    download_end   model, status ("done" | "cancelled" | "error"), message
    warning        message
    error          message, fatal

Threads :
    hook clavier   -> file de l'automate (hotkey.py), rend la main tout de suite
    hotkey-fsm     -> engine._jobs
    engine-worker  -> micro, bips, réglages, touche (séquentiel, jamais bloqué
                      par un chargement de modèle)
    model-loader   -> chargement du modèle (pendant ce temps, la touche est
                      ignorée et l'automate remis à zéro)
    transcriber    -> transcription + collage (séquentiel)
    download-*     -> sous-processus de téléchargement (models.py)

Confidentialité :
    - le texte dicté n'est jamais écrit dans le journal ;
    - l'audio reste en mémoire (tableaux numpy), jamais écrit sur disque ;
    - modèle en cache chargé sans accès réseau (local_files_only).

Mode console (débogage) :  .venv\\Scripts\\python.exe dictap.py
"""

import contextlib
import ctypes
import logging
import queue
import threading
import time
from ctypes import wintypes

import numpy as np

import av_shim
import audio
import clipboard_win
import gpu
import inputwatch
import models
from hotkey import Action, HotkeyFSM, HotkeyListener, ScreenReaderWatch, capture_next_key
from models import MODEL_SIZE_MB, MEASURED_SIZES  # noqa: F401 (ré-export pour l'interface)
from settings import Settings
from stats import Stats

av_shim.install()      # avant tout import de faster_whisper (voir av_shim.py)

log = logging.getLogger("dictap.engine")

HOTKEY_KEYS = {"hotkey_scan_code", "suppress_hotkey", "hold_threshold_s",
               "double_tap_window_s", "max_recording_s"}
COMPUTE = {"cuda": "int8_float16", "cpu": "int8"}   # mesuré : int8_float16 3-4x plus rapide
                                                    # que float16 sur GTX 1660 SUPER

MIN_DURATION_S = 0.25        # en dessous : appui trop court, rien à transcrire
PASTE_CONFIRM_TIMEOUT_S = 3.0   # sans lecture par la cible : pas de restauration
RESTORE_GRACE_S = 0.30          # marge entre la lecture par la cible et la restauration
LOAD_WAIT_TIMEOUT_S = 180


# ----------------------------------------------------------------------
#  Utilitaires Windows
# ----------------------------------------------------------------------
def _system_times():
    """(idle, kernel, user) en unités de 100 ns, ou None."""
    idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
    try:
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel),
                                                     ctypes.byref(user)):
            return None
    except Exception:
        return None
    as_int = lambda ft: (ft.dwHighDateTime << 32) | ft.dwLowDateTime   # noqa: E731
    return as_int(idle), as_int(kernel), as_int(user)


def _cpu_busy_percent(before, after):
    """Charge CPU de tout le système entre deux relevés (le noyau inclut l'inactivité)."""
    if not before or not after:
        return None
    d_idle = after[0] - before[0]
    d_total = (after[1] - before[1]) + (after[2] - before[2])
    if d_total <= 0:
        return None
    return round(100.0 * (1 - d_idle / d_total), 1)


def ensure_final_period(text, language):
    """
    Ajoute un point si le texte finit par une lettre ou un chiffre (Whisper
    l'oublie parfois sur une phrase courte). Ponctuation, guillemet ou
    parenthèse finale : inchangé. Langues écrites sans espaces : inchangé.
    """
    if not text or language in inputwatch.NO_SPACE_LANGUAGES or not text[-1].isalnum():
        return text
    return text + "."


BEEP_LEAD_SILENCE_S = 0.25   # réveille une enceinte Bluetooth en veille (sinon le bip
                             # court est avalé : vérifié sur EDIFIER R1700BT)
BEEP_VOLUME = 0.3
BEEP_FADE_S = 0.005          # fondu d'entrée/sortie : pas de clic
_beep_fallback_logged = False


# Sons : suites de (fréquence en Hz, durée en ms) ; fréquence 0 = silence.
SOUNDS = {
    "start":  ((880, 80),),                       # début, mains libres seulement
    "pasted": ((660, 80),),                       # texte lu par l'application
    "cancel": ((330, 120),),                      # Échap
    "error":  ((250, 70), (0, 70), (250, 70)),    # double bip grave
}


def tone_samples(segments, rate, lead_s=BEEP_LEAD_SILENCE_S):
    """Silence puis suite de tons sinusoïdaux (float32, mono), chacun avec fondus."""
    parts = [np.zeros(int(rate * lead_s), dtype=np.float32)]
    for freq, dur_ms in segments:
        n = int(rate * dur_ms / 1000)
        if not freq:
            parts.append(np.zeros(n, dtype=np.float32))
            continue
        tone = BEEP_VOLUME * np.sin(2 * np.pi * freq * np.arange(n) / rate)
        fade = min(int(rate * BEEP_FADE_S), n // 2)
        if fade:
            ramp = np.linspace(0.0, 1.0, fade)
            tone[:fade] *= ramp
            tone[-fade:] *= ramp[::-1]
        parts.append(tone.astype(np.float32))
    return np.concatenate(parts)


def beep_samples(freq, dur_ms, rate, lead_s=BEEP_LEAD_SILENCE_S):
    """Silence puis un seul ton."""
    return tone_samples(((freq, dur_ms),), rate, lead_s)


# Flux de sortie gardé ouvert entre deux sons : ouvrir puis fermer un flux à chaque
# bip donnait un silence intermittent (vérifié en réel : flux ouvert = 3 bips sur 3,
# flux ouvert/fermé ou sd.play = aucun). Fermé après quelques secondes d'inactivité.
SOUND_IDLE_CLOSE_S = 30.0    # fermeture après 30 s sans son ni dictée en cours
SOUND_TAIL_S = 0.2           # silence final : vide les tampons avant la suite
SOUND_KEEPALIVE_S = 0.05     # blocs de silence écrits en continu : l'enceinte Bluetooth
                             # ne se rendort pas entre le bip de début et celui de collage
_sound_lock = threading.Lock()
_sound_stream = None
_sound_rate = 0
_sound_last = 0.0
_sound_busy = lambda: False  # remplacé par le moteur : enregistrement/transcription en cours


def _close_sound_stream_locked():
    global _sound_stream
    stream, _sound_stream = _sound_stream, None
    if stream is not None:
        try:
            stream.close()
        except Exception:
            log.debug("Fermeture du flux sonore en erreur", exc_info=True)


def close_sound_stream():
    """Ferme le flux sonore (arrêt du moteur) ; le fil de silence s'arrête seul."""
    with _sound_lock:
        _close_sound_stream_locked()


def _sound_keepalive(stream, rate):
    """Écrit du silence tant que `stream` est le flux courant ; le ferme après inactivité."""
    silence = np.zeros(int(rate * SOUND_KEEPALIVE_S), dtype=np.float32)
    while True:
        with _sound_lock:
            if _sound_stream is not stream:
                return
            if (time.monotonic() - _sound_last >= SOUND_IDLE_CLOSE_S
                    and not _sound_busy()):
                _close_sound_stream_locked()
                return
            try:
                stream.write(silence)
            except Exception:
                _close_sound_stream_locked()
                return
        time.sleep(0.005)        # laisse la main à un son en attente


def _start_sound_keepalive(stream, rate):
    threading.Thread(target=_sound_keepalive, args=(stream, rate),
                     name="sound-keepalive", daemon=True).start()


def _play_sounddevice(segments):
    """
    Joue le son sur la sortie par défaut de Windows (bloquant : appelé dans un thread).
    Réouvre le flux une fois s'il a échoué (périphérique changé) ; sinon lève l'erreur.
    """
    import sounddevice as sd
    global _sound_stream, _sound_rate, _sound_last
    with _sound_lock:
        for attempt in (0, 1):
            try:
                fresh = _sound_stream is None
                if fresh:
                    _sound_rate = int(sd.query_devices(kind="output")["default_samplerate"])
                    _sound_stream = sd.OutputStream(samplerate=_sound_rate, channels=1,
                                                    dtype="float32")
                    _sound_stream.start()
                # Silence de tête seulement à l'ouverture : ensuite le flux est alimenté.
                lead = BEEP_LEAD_SILENCE_S if fresh else 0.0
                _sound_stream.write(tone_samples(segments, _sound_rate, lead))
                _sound_stream.write(np.zeros(int(_sound_rate * SOUND_TAIL_S), dtype=np.float32))
                if fresh:
                    _start_sound_keepalive(_sound_stream, _sound_rate)
                break
            except Exception:
                _close_sound_stream_locked()
                if attempt:
                    raise
        _sound_last = time.monotonic()


def _play_winsound(segments):
    import winsound
    for freq, dur_ms in segments:
        if freq:
            winsound.Beep(int(freq), int(dur_ms))
        else:
            time.sleep(dur_ms / 1000)


def _play_sound(name):
    """Son asynchrone : sortie audio par défaut, repli sur winsound.Beep."""
    segments = SOUNDS[name]

    def play():
        global _beep_fallback_logged
        try:
            _play_sounddevice(segments)
            return
        except Exception:
            if not _beep_fallback_logged:
                log.warning("Bip par la sortie audio impossible : repli sur winsound.Beep",
                            exc_info=True)
                _beep_fallback_logged = True
        try:
            _play_winsound(segments)
        except Exception:
            log.warning("Bip impossible (winsound.Beep)", exc_info=True)
    threading.Thread(target=play, name="beep", daemon=True).start()


def _mic_error_message(exc):
    return ("Micro inaccessible. Vérifie qu'il est branché et autorisé "
            "(Paramètres Windows > Confidentialité > Microphone). "
            f"Détail : {exc}")


def _gpu_reason(exc):
    text = str(exc)
    if "cublas" in text.lower():
        return "bibliothèque cuBLAS introuvable (cublas64_12.dll)"
    if "out of memory" in text.lower():
        return "mémoire de la carte graphique insuffisante"
    return (text[:150] + "…") if len(text) > 150 else text


class DictapEngine:
    """Moteur : touche + micro + transcription + collage."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.events = queue.Queue()
        self._jobs = queue.Queue()
        self._tjobs = queue.Queue()
        self._worker = None
        self._transcriber = None

        # Modèle
        self._model = None
        self._model_desc = None            # {"device", "model", "compute"}
        self._model_lock = threading.Lock()
        self._loading = threading.Event()
        self._loader = None
        self._loader_lock = threading.Lock()
        self._reload_pending = False
        self._gpu_failed_reason = None
        self._gpu_name = None

        # Touche, micro
        self._listener = None
        self._paused = False
        self._recorder = audio.Recorder(on_level=self._on_level, on_bands=self._on_bands)
        self._rec_mode = None
        self._busy_transcribing = 0
        global _sound_busy
        _sound_busy = lambda: self._recorder.is_active or self._busy_transcribing > 0
        self._busy_lock = threading.Lock()

        # Téléchargement
        self._downloader = None

        # Presse-papiers (rendu différé), créé au premier collage
        self._clipboard = None
        self._clipboard_init_lock = threading.Lock()

        # Espace entre deux dictées : compteur d'activité (touches, clics) et
        # dernier collage confirmé (cible, compteur, finissait par un blanc)
        self._watch = None
        self._last_paste = None
        self._pasted_signaled = False

        # Lecteurs d'écran : remettre le hook de la touche en tête de chaîne
        self._sr_watch = None

        # Statistiques (nombres seulement, jamais de texte)
        # À côté de config.json (même dossier en usage normal, dossier de test en test)
        self.stats = Stats(settings.path.parent / "stats.json")
        if not self.stats.load():
            self._emit("warning", message="Statistiques illisibles : elles repartent de zéro.")

        gpu.setup_cuda_dll_paths()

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
        self._start_activity_watch()
        self._sr_watch = ScreenReaderWatch(on_due=self._bring_hotkey_hook_first)
        self._sr_watch.start()
        self._request_load()
        self._jobs.put(("install_hotkey",))

    def pause(self):
        self._jobs.put(("pause",))

    def resume(self):
        self._jobs.put(("resume",))

    @property
    def paused(self):
        return self._paused

    @property
    def loading(self):
        return self._loading.is_set()

    def set_config(self, **changes):
        """Valide et enregistre (ValueError si invalide), puis applique."""
        self.settings.update(**changes)
        self._jobs.put(("apply_config", set(changes)))

    def test_mic(self, seconds=3.0):
        self._jobs.put(("mic_test", seconds))

    def capture_hotkey(self, timeout_s=10.0):
        self._jobs.put(("capture_hotkey", timeout_s))

    def download_model(self, name):
        self._jobs.put(("download", name))

    def cancel_download(self):
        dl = self._downloader
        if dl is not None:
            dl.cancel()

    def model_info(self, name):
        return {"cached": models.is_cached(name), "size_mb": MODEL_SIZE_MB.get(name),
                "measured": name in MEASURED_SIZES}

    def target_device(self):
        """Matériel visé selon les réglages ("cuda" ou "cpu")."""
        return self._resolve_target()[0]

    def active_model_key(self):
        """Clé de réglage du modèle utilisé par le matériel visé."""
        return "model_gpu" if self.target_device() == "cuda" else "model_cpu"

    def device_info(self):
        with self._model_lock:
            desc = dict(self._model_desc) if self._model_desc else None
        return {"loaded": desc, "gpu_name": self._gpu_name,
                "reason": self._gpu_failed_reason}

    def shutdown(self, timeout=3.0):
        if self._worker is None:
            return
        self.cancel_download()
        if self._sr_watch is not None:
            self._sr_watch.stop()
            self._sr_watch = None
        self._jobs.put(("shutdown",))
        self._worker.join(timeout)
        self._tjobs.put(None)
        self._transcriber.join(timeout)
        if self._watch is not None:
            self._watch.stop()
            self._watch = None
        close_sound_stream()
        if self._clipboard is not None:
            self._clipboard.close()    # fournit à Windows une dictée promise non lue
            self._clipboard = None
        self._worker = None
        log.info("Moteur arrêté.")

    # ==================================================================
    #  Événements
    # ==================================================================
    def _emit(self, type_, **data):
        self.events.put({"type": type_, **data})

    def _on_level(self, value):
        # Appelé depuis la callback audio : uniquement une mise en file.
        self.events.put({"type": "level", "value": value})

    def _on_bands(self, bands):
        self.events.put({"type": "bands", "value": [float(b) for b in bands]})

    def _emit_idle_state(self):
        if self._model is None or self._loading.is_set():
            return
        if self._paused:
            self._emit("paused")
        elif not self._recorder.is_active:
            self._emit("ready", hotkey_label=self.settings["hotkey_label"])

    # ==================================================================
    #  Chargement du modèle (thread model-loader)
    # ==================================================================
    def _resolve_target(self):
        """(device, modèle, compute_type, raison du repli CPU ou None)."""
        s = self.settings
        if s["device"] != "cpu":
            if self._gpu_failed_reason:
                reason = self._gpu_failed_reason
            elif gpu.cuda_device_count() == 0:
                reason = "aucune carte graphique NVIDIA détectée"
            else:
                return "cuda", s["model_gpu"], COMPUTE["cuda"], None
            return "cpu", s["model_cpu"], COMPUTE["cpu"], reason
        return "cpu", s["model_cpu"], COMPUTE["cpu"], None

    def _request_load(self):
        with self._loader_lock:
            if self._loader is not None and self._loader.is_alive():
                self._reload_pending = True
                return
            self._loading.set()
            if self._listener is not None:
                self._listener.reset()
            self._loader = threading.Thread(target=self._load_loop, name="model-loader",
                                            daemon=True)
            self._loader.start()

    def _load_loop(self):
        while True:
            self._reload_pending = False
            try:
                self._load_target()
            except Exception as exc:
                log.exception("Erreur inattendue pendant le chargement")
                self._emit("error", message=f"Chargement impossible : {exc}", fatal=True)
            with self._loader_lock:
                if not self._reload_pending:
                    self._loading.clear()
                    break
        self._emit_idle_state()

    def _create_model(self, device, name, compute):
        from faster_whisper import WhisperModel
        model = WhisperModel(name, device=device, compute_type=compute, local_files_only=True)
        if device == "cuda":
            # Test réel : sans cuBLAS, le chargement réussit mais l'encodeur échoue.
            segments, _ = model.transcribe(np.zeros(16000, dtype=np.float32), language="fr",
                                           beam_size=1, vad_filter=False)
            list(segments)
        return model

    def _warm_up(self, model):
        """
        Préchauffage : une transcription factice, avec les vrais réglages (langue, beam,
        détection de voix), pour que la toute première dictée ne paie pas l'initialisation
        (allocations GPU, détecteur de voix) : environ 4,5 s mesurées sans cela. Un échec ici
        n'empêche jamais DicTap de démarrer : la vraie dictée se débrouillera seule.
        """
        t0 = time.monotonic()
        try:
            language = self.settings["language"]               # None = détection automatique
            beam = self.settings["beam_size"]
            tone = (0.05 * np.sin(2 * np.pi * 220 * np.arange(audio.SAMPLE_RATE * 2)
                                  / audio.SAMPLE_RATE)).astype(np.float32)
            self._run_model(model, tone, language, beam)          # détecteur de voix compris
            list(model.transcribe(np.zeros(audio.SAMPLE_RATE, dtype=np.float32),
                                  language=language, beam_size=beam, vad_filter=False)[0])
            log.info("Préchauffage terminé en %.1f s", time.monotonic() - t0)
        except Exception:
            log.warning("Préchauffage ignoré (sans conséquence)", exc_info=True)

    def _load_target(self):
        device, name, compute, reason = self._resolve_target()
        if device == "cuda" and self._gpu_name is None:
            self._gpu_name = gpu.gpu_name()
        if not models.is_cached(name):
            log.warning("Modèle %s absent du cache (%s)", name, device)
            self._emit("model_missing", model=name, device=device,
                       size_mb=MODEL_SIZE_MB.get(name))
            return
        self._emit("loading", model=name, device=device, size_mb=MODEL_SIZE_MB.get(name))
        log.info("Chargement du modèle %s sur %s (%s)%s", name, device, compute,
                 f" - repli CPU : {reason}" if reason else "")
        t0 = time.monotonic()
        try:
            model = self._create_model(device, name, compute)
        except Exception as exc:
            if device == "cuda":
                self._gpu_failed_reason = _gpu_reason(exc)
                log.exception("GPU inutilisable : repli sur le processeur")
                self._emit("warning", message=(
                    f"Carte graphique indisponible ({self._gpu_failed_reason}). "
                    f"Repli sur le processeur, modèle {self.settings['model_cpu']}."))
                return self._load_target()
            log.exception("Échec du chargement du modèle %s", name)
            self._emit("error", message=f"Impossible de charger le modèle « {name} » : {exc}",
                       fatal=True)
            return
        self._warm_up(model)
        with self._model_lock:
            old = self._model
            self._model = model
            self._model_desc = {"device": device, "model": name, "compute": compute}
        del old
        log.info("Modèle %s chargé sur %s en %.1f s", name, device, time.monotonic() - t0)
        self._emit("device", device=device, model=name, compute=compute,
                   gpu_name=self._gpu_name if device == "cuda" else None,
                   reason=reason if device == "cpu" else None)

    def _wait_loaded(self, timeout=LOAD_WAIT_TIMEOUT_S):
        end = time.monotonic() + timeout
        while self._loading.is_set() and time.monotonic() < end:
            time.sleep(0.05)
        return not self._loading.is_set()

    # ==================================================================
    #  Thread worker
    # ==================================================================
    def _work_loop(self):
        handlers = {
            "install_hotkey": self._do_install_hotkey,
            "action": self._do_action,
            "pause": self._do_pause,
            "resume": self._do_resume,
            "apply_config": self._do_apply_config,
            "mic_test": self._do_mic_test,
            "capture_hotkey": self._do_capture_hotkey,
            "download": self._do_download,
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

    # ---------- Touche ----------
    def _do_install_hotkey(self):
        if self._listener is not None or self._paused:
            return
        s = self.settings
        fsm = HotkeyFSM(s["hold_threshold_s"], s["double_tap_window_s"], s["max_recording_s"])
        listener = HotkeyListener(s["hotkey_scan_code"], s["suppress_hotkey"], fsm,
                                  on_action=lambda a, t: self._jobs.put(("action", a, t)))
        try:
            listener.start()
        except Exception as exc:
            log.exception("Installation du hook clavier impossible")
            self._emit("error", message=f"Impossible d'écouter le clavier : {exc}", fatal=True)
            return
        self._listener = listener
        if self._watch is not None:
            self._watch.hotkey_scan = s["hotkey_scan_code"]
        self._emit_idle_state()

    def _bring_hotkey_hook_first(self):
        """Appelé par ScreenReaderWatch (son thread) : sans effet pendant la pause."""
        listener = self._listener
        if listener is not None:
            listener.reinstall()

    def _start_activity_watch(self):
        """Sans surveillance (échec d'installation), aucun espace n'est jamais ajouté."""
        watch = inputwatch.ActivityWatch(self.settings["hotkey_scan_code"])
        try:
            watch.start()
        except Exception:
            log.exception("Surveillance clavier/souris impossible : pas d'espace automatique")
            return
        self._watch = watch

    def _remove_hotkey(self):
        if self._listener is not None:
            self._listener.stop()
            self._listener = None

    # ---------- Sons ----------
    def _signal(self, name):
        """Joue un son de SOUNDS (start, pasted, cancel, error) si la case « Bip » est cochée."""
        if self.settings["beep"]:
            _play_sound(name)

    # ---------- Actions de l'automate ----------
    def _do_action(self, action, t=None):
        t = time.monotonic() if t is None else t
        if action in (Action.START_PTT, Action.START_HANDSFREE):
            if self._loading.is_set() or self._model is None:
                msg = ("Chargement du modèle en cours : touche ignorée."
                       if self._loading.is_set() else "Aucun modèle chargé : touche ignorée.")
                log.info(msg)
                self._emit("warning", message=msg)
                self._signal("error")
                if self._listener is not None:
                    self._listener.reset()
                return
            self._start_recording("ptt" if action == Action.START_PTT else "handsfree")
        elif action == Action.STOP:
            self._stop_recording(t)
        elif action == Action.CANCEL:
            self._cancel_recording()

    def _start_recording(self, mode):
        if self._paused or self._recorder.is_active:
            return
        if mode == "handsfree":         # en maintien : aucun son (il tomberait sur la parole)
            self._signal("start")       # avant l'ouverture du micro : au plus près du geste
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
            self._signal("error")
            return
        self._rec_mode = mode
        log.info("Enregistrement démarré (%s)", mode)
        self._emit("recording", mode=mode)

    def _stop_recording(self, t_release):
        if not self._recorder.is_active:
            return
        samples = self._recorder.stop()
        t_stopped = time.monotonic()
        duration = samples.size / audio.SAMPLE_RATE
        log.info("Enregistrement terminé (%s, %.1f s, pic %.3f)",
                 self._rec_mode, duration, self._recorder.peak)
        self._rec_mode = None
        if duration < MIN_DURATION_S:
            self._emit_idle_state()
            return
        with self._model_lock:
            model = self._model
            desc = dict(self._model_desc) if self._model_desc else None
        if model is None:
            self._emit("warning", message="Aucun modèle chargé : enregistrement ignoré.")
            self._signal("error")
            return
        with self._busy_lock:
            self._busy_transcribing += 1
        self._tjobs.put((samples, model, desc, self.settings["language"],
                         self.settings["beam_size"],
                         {"release": t_release, "stopped": t_stopped}))

    def _cancel_recording(self):
        if not self._recorder.is_active:
            return
        self._recorder.abort()
        self._rec_mode = None
        self._signal("cancel")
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
        reload = False
        if "device" in keys:
            self._gpu_failed_reason = None      # choix explicite : on retente le GPU
            reload = True
        with self._model_lock:
            current = dict(self._model_desc) if self._model_desc else None
        for key in ("model_gpu", "model_cpu"):
            if key in keys:
                device = "cuda" if key == "model_gpu" else "cpu"
                if current is None or (current["device"] == device
                                       and current["model"] != self.settings[key]):
                    reload = True
        if reload:
            self._request_load()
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

    # ---------- Téléchargement ----------
    def _do_download(self, name):
        if self._downloader is not None and self._downloader.active:
            self._emit("warning", message="Un téléchargement est déjà en cours.")
            return
        if models.is_cached(name):
            self._emit("download_end", model=name, status="done", message=None)
            self._after_download(name)
            return

        def progress(done, total):
            self._emit("download", model=name, done_mb=round(done / 1e6, 1),
                       total_mb=round(total / 1e6, 1))

        def finished(status, message):
            self._emit("download_end", model=name, status=status, message=message)
            if status == "done":
                self._after_download(name)

        self._downloader = models.ModelDownloader(name, progress, finished)
        try:
            self._downloader.start()
        except Exception as exc:
            log.exception("Démarrage du téléchargement impossible")
            self._emit("download_end", model=name, status="error", message=str(exc))

    def _after_download(self, name):
        _device, target, _c, _r = self._resolve_target()
        with self._model_lock:
            loaded = self._model_desc["model"] if self._model_desc else None
        if name == target and loaded != name:
            self._request_load()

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
                self._signal("error")
            finally:
                with self._busy_lock:
                    self._busy_transcribing -= 1
                    idle = self._busy_transcribing == 0
                if idle:
                    self._emit_idle_state()

    def _run_model(self, model, samples, language, beam):
        segments, _info = model.transcribe(samples, language=language, beam_size=beam,
                                           vad_filter=True)
        return list(segments)

    def _transcribe_and_paste(self, samples, model, desc, language, beam, timings):
        duration = samples.size / audio.SAMPLE_RATE
        self._emit("transcribing", duration=duration)
        cpu0 = _system_times()
        t0 = time.monotonic()
        try:
            segments = self._run_model(model, samples, language, beam)
        except Exception as exc:
            if desc["device"] != "cuda" or not gpu.is_cuda_error(exc):
                raise
            # Échec GPU pendant la dictée : repli CPU et nouvelle transcription
            self._gpu_failed_reason = _gpu_reason(exc)
            log.exception("Erreur GPU pendant la transcription : repli sur le processeur")
            self._emit("warning", message=(
                f"Erreur de la carte graphique ({self._gpu_failed_reason}). Repli sur le "
                "processeur : la dictée est retranscrite."))
            self._request_load()
            if not self._wait_loaded():
                raise RuntimeError("Le modèle de repli n'a pas pu être chargé à temps.")
            with self._model_lock:
                model, desc = self._model, dict(self._model_desc or {})
            if model is None or desc.get("device") != "cpu":
                raise RuntimeError("Aucun modèle processeur disponible pour le repli.")
            t0 = time.monotonic()
            segments = self._run_model(model, samples, language, beam)
        t_done = time.monotonic()
        cpu_busy = _cpu_busy_percent(cpu0, _system_times())
        text = " ".join(s.text.strip() for s in segments).strip()

        # Journal détaillé, SANS le texte
        log.info(
            "Transcription %s/%s/%s beam %d | audio %.1f s | relâchement->fin enregistrement "
            "%.0f ms | transcription %.2f s | CPU système %s %% | %d segment(s) | "
            "température max %s | logprob min %s | compression max %s | no_speech max %s | "
            "%d caractères",
            desc["model"], desc["device"], desc["compute"], beam, duration,
            (timings["stopped"] - timings["release"]) * 1000, t_done - t0,
            cpu_busy if cpu_busy is not None else "?", len(segments),
            max((round(s.temperature, 1) for s in segments), default="-"),
            min((round(s.avg_logprob, 2) for s in segments), default="-"),
            max((round(s.compression_ratio, 2) for s in segments), default="-"),
            max((round(s.no_speech_prob, 2) for s in segments), default="-"),
            len(text))

        if not text:
            self._emit("warning", message="Rien n'a été compris (silence ?).")
            self._signal("error")
            return
        finished = ensure_final_period(text, language)
        if finished != text:
            log.info("Point final ajouté (absent de la transcription)")
            text = finished
        self._pasted_signaled = False
        t_pasted = self._paste_dictation(text, language)
        # Confirmation quand l'application a LU le texte (_paste l'a déjà jouée dès
        # la lecture, avant la marge de restauration) ; sinon (non confirmé ou
        # collage impossible : _paste a déjà prévenu) son d'erreur.
        if not t_pasted:
            self._signal("error")
        elif not self._pasted_signaled:
            self._signal("pasted")
        release_to_paste = (t_pasted - timings["release"]) if t_pasted else None
        if release_to_paste is not None:
            log.info("Relâchement -> collage : %.2f s", release_to_paste)
        config = {"model": desc["model"], "device": desc["device"],
                  "compute": desc["compute"], "beam": beam}
        words = len(text.split())
        self._emit("transcript", time=time.strftime("%H:%M:%S"), text=text,
                   words=words, audio_s=round(duration, 2),
                   transcribe_s=round(t_done - t0, 3),
                   release_to_paste_s=(round(release_to_paste, 3)
                                       if release_to_paste is not None else None),
                   config=config)
        try:
            self.stats.record(words, duration, t_done - t0, release_to_paste, config)
            self._emit("stats")
        except Exception:
            log.exception("Enregistrement des statistiques impossible")

    def _paste_dictation(self, text, language):
        """
        Colle `text`, précédé d'un espace s'il suit directement la dictée
        précédente (même cible, aucune touche ni clic depuis). L'historique et les
        statistiques gardent le texte sans cet espace.
        """
        watch = self._watch
        target = inputwatch.focus_target() if watch is not None else None
        activity = watch.count if watch is not None else None
        space = inputwatch.needs_leading_space(
            self.settings["space_between_dictations"], language, self._last_paste,
            target, activity)
        if space:
            log.info("Espace ajouté devant la dictée (suite de la précédente)")
        with watch.own_input() if watch is not None else contextlib.nullcontext():
            t_pasted = self._paste(" " + text if space else text)
        # Seul un collage confirmé (lu par l'application) sert de référence.
        self._last_paste = ((target, activity, text[-1].isspace())
                            if t_pasted and target is not None and activity is not None
                            else None)
        return t_pasted

    def copy_text(self, text):
        """
        Copie `text` dans le presse-papiers sans bloquer l'appelant (thread court) ;
        l'événement « copied » donne le résultat.
        """
        def work():
            try:
                with self._clipboard_init_lock:
                    if self._clipboard is None:
                        self._clipboard = clipboard_win.DelayedClipboard()
                self._clipboard.copy_text(text)
                self._emit("copied", ok=True)
            except Exception:
                log.exception("Copie dans le presse-papiers impossible")
                self._emit("copied", ok=False)
        threading.Thread(target=work, name="copy", daemon=True).start()

    def _signal_pasted(self):
        """Bip de confirmation, joué dès que la cible a lu le texte."""
        self._pasted_signaled = True
        self._signal("pasted")

    def _paste(self, text):
        """
        Colle le texte par rendu différé (clipboard_win). Retourne l'instant
        (monotone) où l'application cible a LU le texte, ou None.
        """
        import keyboard

        with self._clipboard_init_lock:
            if self._clipboard is None:
                self._clipboard = clipboard_win.DelayedClipboard()
        try:
            res = self._clipboard.paste(
                text, lambda: keyboard.send("ctrl+v"),
                restore=self.settings["restore_clipboard"],
                timeout=PASTE_CONFIRM_TIMEOUT_S, grace=RESTORE_GRACE_S,
                on_rendered=self._signal_pasted)
        except Exception:
            log.exception("Collage impossible")
            self._emit("warning", message="Collage automatique impossible. "
                                          "Utilise le bouton Copier de l'historique.")
            return None
        if res.previous_kind == "other" and self.settings["restore_clipboard"]:
            log.info("Ancien presse-papiers non textuel (image, fichiers...) : non restauré.")
        if res.lost:
            log.info("Une autre application a copié pendant le collage : pas de restauration.")
        if not res.rendered:
            self._emit("warning", message="Collage non confirmé : la dictée est dans le "
                                          "presse-papiers, Ctrl+V pour la coller.")
            return None
        return res.t_render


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
