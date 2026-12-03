"""
audio.py - capture du micro pour dictap.

  - list_input_devices() : micros disponibles (API Windows MME, sans doublons).
    MME accepte l'ouverture à 16 kHz (vérifié sur ce PC) et rééchantillonne
    lui-même ; les entrées WASAPI annoncent 48 kHz.
  - Recorder : enregistre en mémoire, publie un niveau 0..1 pour la jauge.
  - mic_test() : enregistre quelques secondes et dit s'il y a du signal.

Le micro est identifié par son NOM (les index PortAudio changent quand on
branche/débranche un périphérique). Aucune donnée audio n'est écrite sur disque.

La callback PortAudio ne fait que copier les données et calculer un niveau :
pas de journalisation ni de verrou bloquant dedans (bonne pratique temps réel).
"""

import logging
import threading
import time

import numpy as np
import sounddevice as sd

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BLOCK_SIZE = 1024
LEVEL_INTERVAL_S = 0.05          # 20 mises à jour de la jauge par seconde max
_MAPPER_MARKERS = ("mappeur de sons", "sound mapper")


class MicNotFound(Exception):
    """Le micro mémorisé n'est plus présent."""


def _mme_index():
    for i, api in enumerate(sd.query_hostapis()):
        if api["name"] == "MME":
            return i
    return None


def list_input_devices():
    """Noms des micros (MME), sans le « mappeur de sons » ni les doublons."""
    api = _mme_index()
    names = []
    for dev in sd.query_devices():
        if dev["max_input_channels"] <= 0:
            continue
        if api is not None and dev["hostapi"] != api:
            continue
        name = dev["name"]
        if any(m in name.lower() for m in _MAPPER_MARKERS):
            continue
        if name not in names:
            names.append(name)
    return names


def default_input_name():
    """Nom du micro par défaut de Windows (ou None)."""
    try:
        idx = sd.default.device[0]
        if idx is None or idx < 0:
            return None
        return sd.query_devices(idx)["name"]
    except Exception:
        log.exception("Impossible de lire le micro par défaut")
        return None


def resolve_device(mic_name):
    """Index PortAudio pour un nom de micro (None = défaut Windows)."""
    if mic_name is None:
        return None
    api = _mme_index()
    for i, dev in enumerate(sd.query_devices()):
        if (dev["max_input_channels"] > 0 and dev["name"] == mic_name
                and (api is None or dev["hostapi"] == api)):
            return i
    raise MicNotFound(mic_name)


def refresh_devices():
    """
    Relit la liste des périphériques (micro branché après le lancement).
    Utilise des fonctions internes de sounddevice : à n'appeler que lorsqu'aucun
    flux n'est ouvert. Retourne True si la relecture a réussi.
    """
    try:
        sd._terminate()
        sd._initialize()
        return True
    except Exception:
        log.exception("Échec de la relecture des périphériques audio")
        return False


def level_fraction(rms):
    """RMS (0..1) -> fraction 0..1 pour la jauge, échelle -60 dBFS .. 0 dBFS."""
    if rms <= 1e-6:
        return 0.0
    db = 20.0 * np.log10(rms)
    return float(min(1.0, max(0.0, (db + 60.0) / 60.0)))


BAND_COUNT = 24
BAND_LOW_HZ, BAND_HIGH_HZ = 80.0, 7500.0       # la voix : du grave aux sifflantes
BAND_FLOOR_DB, BAND_CEIL_DB = -72.0, -20.0     # échelle d'affichage (dBFS)
BAND_TILT_DB_PER_OCTAVE = 3.0                  # le spectre de la voix décroît : on le redresse
_band_window = np.hanning(BLOCK_SIZE).astype(np.float32)
_band_edges = np.geomspace(BAND_LOW_HZ, BAND_HIGH_HZ, BAND_COUNT + 1)
_band_bins = np.clip(np.round(_band_edges * BLOCK_SIZE / SAMPLE_RATE).astype(int),
                     1, BLOCK_SIZE // 2)
_band_centers = np.sqrt(_band_edges[:-1] * _band_edges[1:])
_band_tilt = BAND_TILT_DB_PER_OCTAVE * np.log2(_band_centers / 500.0)


def band_levels(block):
    """
    Spectre simplifié d'un bloc audio : BAND_COUNT niveaux 0..1 (float32), bandes
    espacées en échelle logarithmique de 80 Hz à 7,5 kHz. Une FFT de 1024 points : quelques
    dizaines de microsecondes, sans danger dans la callback audio.
    """
    if block.size < BLOCK_SIZE:
        block = np.pad(block, (0, BLOCK_SIZE - block.size))
    elif block.size > BLOCK_SIZE:
        block = block[:BLOCK_SIZE]
    spec = np.abs(np.fft.rfft(block * _band_window)) / (BLOCK_SIZE / 4.0)   # ~ amplitude
    power = spec * spec
    out = np.empty(BAND_COUNT, dtype=np.float32)
    for i in range(BAND_COUNT):
        lo = _band_bins[i]
        hi = max(lo + 1, _band_bins[i + 1])
        out[i] = np.sqrt(power[lo:hi].mean())
    db = 20.0 * np.log10(out + 1e-9) + _band_tilt
    return np.clip((db - BAND_FLOOR_DB) / (BAND_CEIL_DB - BAND_FLOOR_DB), 0.0, 1.0).astype(
        np.float32)


class Recorder:
    """Enregistrement mono 16 kHz en mémoire. Un seul flux à la fois."""

    def __init__(self, on_level=None, on_bands=None):
        self.on_level = on_level
        self.on_bands = on_bands          # spectre simplifié (band_levels), même cadence
        self._stream = None
        self._chunks = []
        self._status_flags = set()
        self._last_level_at = 0.0
        self.peak = 0.0
        self._lock = threading.Lock()

    @property
    def is_active(self):
        return self._stream is not None

    def start(self, device=None):
        """Ouvre le micro (index PortAudio ou None). Lève une exception en cas d'échec."""
        with self._lock:
            if self._stream is not None:
                raise RuntimeError("Un enregistrement est déjà en cours")
            self._chunks = []
            self._status_flags = set()
            self.peak = 0.0
            stream = sd.InputStream(
                samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                device=device, blocksize=BLOCK_SIZE, callback=self._callback)
            stream.start()
            self._stream = stream

    def _callback(self, indata, frames, time_info, status):
        if status:
            self._status_flags.add(str(status))
        block = indata[:, 0].copy()
        self._chunks.append(block)
        peak = float(np.abs(block).max()) if block.size else 0.0
        if peak > self.peak:
            self.peak = peak
        if self.on_level is not None:
            now = time.monotonic()
            if now - self._last_level_at >= LEVEL_INTERVAL_S:
                self._last_level_at = now
                rms = float(np.sqrt(np.mean(block * block))) if block.size else 0.0
                try:
                    self.on_level(level_fraction(rms))
                    if self.on_bands is not None and block.size:
                        self.on_bands(band_levels(block))
                except Exception:
                    pass   # jamais d'exception dans la callback audio

    def _close(self):
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
            finally:
                stream.close()
        if self._status_flags:
            log.warning("Flux audio : %s", ", ".join(sorted(self._status_flags)))

    def stop(self):
        """Ferme le micro et retourne l'audio (np.float32, 16 kHz)."""
        with self._lock:
            self._close()
            chunks, self._chunks = self._chunks, []
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks)

    def abort(self):
        """Ferme le micro et jette l'audio."""
        with self._lock:
            self._close()
            self._chunks = []


def mic_test(device=None, seconds=3.0, on_level=None):
    """
    Enregistre `seconds` secondes. Retourne (peak, rms) sur 0..1.
    Bloquant : à appeler hors du thread de l'interface.
    """
    rec = Recorder(on_level=on_level)
    rec.start(device)
    try:
        time.sleep(seconds)
    finally:
        audio = rec.stop()
    if audio.size == 0:
        return 0.0, 0.0
    return float(np.abs(audio).max()), float(np.sqrt(np.mean(audio * audio)))
