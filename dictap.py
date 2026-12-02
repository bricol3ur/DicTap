"""
dictap.py - moteur de dictée push-to-talk 100 % locale (Windows).

Architecture :
  - Dictap(config, on_status, on_transcript)
  - .start()    -> charge le modèle en arrière-plan puis installe les hooks
                  clavier. Non bloquant.
  - .stop()     -> désinstalle les hooks. Le modèle reste en mémoire pour un
                  redémarrage rapide.
  - .update_config(key, value)  -> met à jour un réglage à chaud. Pour
                                   "model_size", recharge le modèle en arrière-plan.
  - .run()      -> mode CLI bloquant (compatible avec l'ancien usage).

Aucune donnée ne quitte la machine : Whisper tourne en local.
"""

import sys
import time
import threading
import numpy as np
import sounddevice as sd
import keyboard               # blocage système de Verr Maj + simulation Ctrl+V
from faster_whisper import WhisperModel
import pyperclip

# ============================================================
#  Configuration par défaut
# ============================================================
DEFAULT_CONFIG = {
    "hotkey":          "caps lock",   # Verr Maj
    "hold_threshold":  0.15,           # s d'armement (Verr Maj n'est pas un modificateur)
    "suppress_hotkey": True,           # neutralise la bascule majuscules
    "model_size":      "small",        # tiny | base | small | medium | large-v3
    "device":          "cpu",          # "cpu" ou "cuda"
    "compute_type":    "int8",         # "int8" (CPU) | "float16" (GPU)
    "language":        "fr",           # None pour auto
    "beam_size":       5,
    "vad_filter":      True,
    "min_duration_s":  0.10,
    "beep_on_record":  True,
    "paste_delay_s":   0.05,
    "sample_rate":     16000,
}
# ============================================================


class Dictap:
    """Moteur de dictée : écouteur clavier + capture audio + transcription."""

    def __init__(self, config=None, on_status=None, on_transcript=None):
        self.config = {**DEFAULT_CONFIG, **(config or {})}
        self.on_status = on_status or (lambda status, info: None)
        self.on_transcript = on_transcript or (lambda text: None)

        self.model = None
        self._model_loaded = False
        self._loading_model = False

        self._hooks = []
        self._running = False
        self.hotkey_down_since = None
        self.recording = False
        self.cancel = False
        self.audio_chunks = []
        self.stream = None
        self.lock = threading.Lock()

    # ---------- Helpers ----------
    def _emit(self, status, **info):
        try:
            self.on_status(status, info)
        except Exception:
            pass

    def _beep(self, freq, dur_ms=80):
        if not self.config.get("beep_on_record", True):
            return
        try:
            import winsound
            winsound.Beep(int(freq), int(dur_ms))
        except Exception:
            pass

    # ---------- Chargement du modèle ----------
    def _load_model(self):
        if self._loading_model:
            return
        self._loading_model = True
        self._model_loaded = False
        cfg = self.config
        self._emit("loading_model", model=cfg["model_size"])
        try:
            self.model = WhisperModel(
                cfg["model_size"],
                device=cfg["device"],
                compute_type=cfg["compute_type"],
            )
            self._model_loaded = True
            self._emit("ready")
        except Exception as e:
            self._emit("error", message=f"Modèle : {e}")
        finally:
            self._loading_model = False

    # ---------- Cycle de vie ----------
    def start(self):
        """Démarre l'écoute. Non bloquant."""
        if self._running:
            return
        self._running = True
        if not self._model_loaded:
            threading.Thread(target=self._load_and_install, daemon=True).start()
        else:
            self._install_hooks()
            self._emit("ready")

    def _load_and_install(self):
        self._load_model()
        if self._model_loaded and self._running:
            self._install_hooks()
            self._emit("ready")

    def _install_hooks(self):
        hotkey = self.config["hotkey"]
        suppress = self.config["suppress_hotkey"]
        try:
            self._hooks.append(keyboard.hook(self._on_any_key, suppress=False))
            self._hooks.append(
                keyboard.hook_key(hotkey, self._on_hotkey_event, suppress=suppress)
            )
        except Exception as e:
            self._emit("error", message=f"Hook clavier : {e}")

    def stop(self):
        """Arrête l'écoute. Garde le modèle en mémoire."""
        if not self._running:
            return
        self._running = False
        for h in self._hooks:
            try:
                keyboard.unhook(h)
            except Exception:
                pass
        self._hooks = []
        with self.lock:
            if self.recording:
                self.recording = False
                try:
                    if self.stream is not None:
                        self.stream.stop()
                        self.stream.close()
                        self.stream = None
                except Exception:
                    pass
        self._emit("stopped")

    # ---------- Événements clavier ----------
    def _on_hotkey_event(self, event):
        if event.name != self.config["hotkey"]:
            return
        if event.event_type == keyboard.KEY_DOWN:
            with self.lock:
                # Ignore les key-repeat Windows
                if self.hotkey_down_since is None and not self.recording:
                    self.hotkey_down_since = time.monotonic()
                    self.cancel = False
                    threading.Thread(target=self._arm, daemon=True).start()
        elif event.event_type == keyboard.KEY_UP:
            with self.lock:
                if self.recording:
                    self._stop_recording_and_transcribe()
                self.hotkey_down_since = None
                self.cancel = False

    def _on_any_key(self, event):
        """Hook global : annule l'armement si une autre touche est pressée."""
        if event.name == self.config["hotkey"]:
            return
        if event.event_type != keyboard.KEY_DOWN:
            return
        with self.lock:
            if self.hotkey_down_since is not None and not self.recording:
                self.cancel = True

    def _arm(self):
        threshold = self.config["hold_threshold"]
        while True:
            with self.lock:
                if self.hotkey_down_since is None or self.cancel:
                    return
                if time.monotonic() - self.hotkey_down_since >= threshold:
                    self._start_recording()
                    return
            time.sleep(0.02)

    # ---------- Audio ----------
    def _start_recording(self):
        self.recording = True
        self.audio_chunks = []
        try:
            self.stream = sd.InputStream(
                samplerate=self.config["sample_rate"],
                channels=1,
                dtype='float32',
                callback=self._audio_cb,
                blocksize=1024,
            )
            self.stream.start()
            self._beep(880, 80)
            self._emit("recording")
        except Exception as e:
            self._emit("error", message=f"Micro : {e}")
            self.recording = False

    def _audio_cb(self, indata, frames, time_info, status):
        self.audio_chunks.append(indata.copy())

    def _stop_recording_and_transcribe(self):
        self.recording = False
        try:
            if self.stream is not None:
                self.stream.stop()
                self.stream.close()
                self.stream = None
        except Exception:
            pass
        self._beep(660, 60)
        chunks = self.audio_chunks
        self.audio_chunks = []
        threading.Thread(
            target=self._transcribe_and_paste,
            args=(chunks,),
            daemon=True,
        ).start()

    def _transcribe_and_paste(self, chunks):
        if not chunks:
            self._emit("ready")
            return
        audio = np.concatenate(chunks).flatten()
        duration = len(audio) / self.config["sample_rate"]
        if duration < self.config["min_duration_s"]:
            self._emit("ready")
            return
        self._emit("transcribing", duration=duration)
        try:
            segments, _ = self.model.transcribe(
                audio,
                language=self.config["language"],
                beam_size=self.config["beam_size"],
                vad_filter=self.config["vad_filter"],
            )
            text = " ".join(s.text.strip() for s in segments).strip()
        except Exception as e:
            self._emit("error", message=f"Transcription : {e}")
            return

        if text:
            try:
                self.on_transcript(text)
            except Exception:
                pass
            try:
                pyperclip.copy(text)
            except Exception:
                pass
            time.sleep(self.config["paste_delay_s"])
            try:
                keyboard.send('ctrl+v', do_press=True, do_release=True)
            except Exception:
                pass
        self._emit("ready")

    # ---------- Mise à jour à chaud ----------
    def update_config(self, key, value):
        old = self.config.get(key)
        self.config[key] = value
        if key == "model_size" and old != value:
            self._model_loaded = False
            if self._running:
                # Désinstaller les hooks le temps du rechargement
                for h in self._hooks:
                    try:
                        keyboard.unhook(h)
                    except Exception:
                        pass
                self._hooks = []
                threading.Thread(target=self._reload_model, daemon=True).start()

    def _reload_model(self):
        self._load_model()
        if self._model_loaded and self._running:
            self._install_hooks()
            self._emit("ready")

    # ---------- Mode CLI (compatible avec l'ancien usage) ----------
    def run(self):
        self.start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            self.stop()


if __name__ == "__main__":
    def _on_status(status, info):
        if status == "loading_model":
            print(f"[dictap] Chargement du modèle '{info.get('model')}'...", flush=True)
        elif status == "ready":
            print("[dictap] Prêt. Maintiens Verr Maj pour dicter. Ctrl+C pour quitter.",
                  flush=True)
        elif status == "recording":
            print("[dictap] ● Enregistrement…", flush=True)
        elif status == "transcribing":
            print(f"[dictap] Transcription de {info.get('duration', 0):.1f}s…",
                  flush=True)
        elif status == "error":
            print(f"[dictap] Erreur : {info.get('message')}", flush=True)
        elif status == "stopped":
            print("[dictap] Arrêté.", flush=True)

    def _on_transcript(text):
        print(f"[dictap] → {text}", flush=True)

    Dictap(on_status=_on_status, on_transcript=_on_transcript).run()
