"""
settings.py - réglages persistants de dictap.

Les réglages sont stockés dans %LOCALAPPDATA%\\dictap\\config.json.
  - Écriture atomique (fichier temporaire puis os.replace) : une coupure
    pendant l'écriture ne peut pas laisser un fichier à moitié écrit.
  - Lecture tolérante : une valeur invalide est remplacée par sa valeur par
    défaut et signalée dans le journal ; un fichier illisible est ignoré.
  - Migration des anciennes clés (schéma 1 -> 2).

Ce module ne dépend ni de l'interface ni du moteur.
"""

import json
import logging
import os
import tempfile
import threading
from pathlib import Path

log = logging.getLogger(__name__)

APP_NAME = "dictap"
CONFIG_FILENAME = "config.json"
SCHEMA_VERSION = 2

MODEL_SIZES = ("tiny", "base", "small", "medium", "large-v3-turbo", "large-v3")
LANGUAGES = (None, "fr", "en", "es", "de", "it", "pt")   # None = détection auto
DEVICES = ("auto", "cuda", "cpu")

DEFAULTS = {
    "hotkey_scan_code":    58,          # Verr Maj
    "hotkey_label":        "Verr Maj",
    "suppress_hotkey":     True,        # neutralise la fonction normale de la touche
    "hold_threshold_s":    0.20,        # appui maintenu -> push-to-talk
    "double_tap_window_s": 0.35,        # délai max entre deux appuis -> mains libres
    "max_recording_s":     600,         # arrêt auto d'un enregistrement (10 min)
    "mic_name":            None,        # None = micro par défaut de Windows
    "device":              "auto",      # auto | cuda | cpu
    "model_gpu":           "large-v3-turbo",
    "model_cpu":           "small",
    "beam_size":           5,
    "language":            "fr",
    "beep":                True,
    "restore_clipboard":   True,
    "space_between_dictations": True,   # espace devant une dictée qui suit la précédente
    "history_size":        20,
    "close_to_tray":       True,        # fermer la fenêtre garde DicTap actif (zone de notification)
}


def app_data_dir() -> Path:
    """Dossier de données de l'app (%LOCALAPPDATA%\\dictap), créé si besoin."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def atomic_write_json(path, payload):
    """Écrit `payload` en JSON : fichier temporaire du même dossier, fsync, os.replace."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix="." + path.stem + "-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _is_bool(v):
    return isinstance(v, bool)


def _is_int_in(lo, hi):
    return lambda v: isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def _is_num_in(lo, hi):
    return lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


VALIDATORS = {
    "hotkey_scan_code":    _is_int_in(2, 0xFFFF),     # 1 = Échap, réservé à l'annulation
    "hotkey_label":        lambda v: isinstance(v, str) and 0 < len(v) <= 40,
    "suppress_hotkey":     _is_bool,
    "hold_threshold_s":    _is_num_in(0.05, 2.0),
    "double_tap_window_s": _is_num_in(0.10, 1.5),
    "max_recording_s":     _is_num_in(10, 3600),
    "mic_name":            lambda v: v is None or (isinstance(v, str) and 0 < len(v) <= 200),
    "device":              lambda v: v in DEVICES,
    "model_gpu":           lambda v: v in MODEL_SIZES,
    "model_cpu":           lambda v: v in MODEL_SIZES,
    "beam_size":           _is_int_in(1, 10),
    "language":            lambda v: v in LANGUAGES,
    "beep":                _is_bool,
    "restore_clipboard":   _is_bool,
    "space_between_dictations": _is_bool,
    "history_size":        _is_int_in(1, 200),
    "close_to_tray":       _is_bool,
}
assert set(VALIDATORS) == set(DEFAULTS)

# Anciennes clés : renommées (valeur conservée) ou abandonnées.
RENAMED_KEYS = {"handsfree_max_s": "max_recording_s"}
DROPPED_KEYS = {"model_size"}   # remplacé par model_gpu / model_cpu (défauts validés)


def validate(data):
    """
    Fusionne `data` avec les valeurs par défaut (après migration).
    Retourne (réglages_valides, liste_des_clés_rejetées).
    """
    values = dict(DEFAULTS)
    rejected = []
    if not isinstance(data, dict):
        return values, ["<racine>"]
    data = dict(data)
    for old, new in RENAMED_KEYS.items():
        if old in data:
            value = data.pop(old)
            data.setdefault(new, value)
            log.info("Réglage migré : %s -> %s", old, new)
    for old in DROPPED_KEYS & set(data):
        data.pop(old)
        log.info("Ancien réglage ignoré : %s", old)
    for key, value in data.items():
        if key == "schema_version":
            continue
        check = VALIDATORS.get(key)
        if check is None or not check(value):
            rejected.append(key)
            continue
        values[key] = value
    return values, rejected


class Settings:
    """Réglages en mémoire + sauvegarde dans config.json. Thread-safe."""

    def __init__(self, path=None):
        self.path = Path(path) if path else app_data_dir() / CONFIG_FILENAME
        self._values = dict(DEFAULTS)
        self._lock = threading.Lock()

    # ---------- Lecture ----------
    def load(self):
        """Charge le fichier. Retourne la liste des problèmes rencontrés."""
        if not self.path.exists():
            log.info("Pas de config existante (%s) : valeurs par défaut.", self.path)
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("Config illisible (%s) : valeurs par défaut. Détail : %s",
                        self.path, exc)
            return ["<fichier illisible>"]
        values, rejected = validate(data)
        if rejected:
            log.warning("Réglages invalides ignorés : %s", ", ".join(rejected))
        with self._lock:
            self._values = values
        log.info("Config chargée : %s", self.path)
        return rejected

    def get(self, key):
        with self._lock:
            return self._values[key]

    def __getitem__(self, key):
        return self.get(key)

    def as_dict(self):
        with self._lock:
            return dict(self._values)

    # ---------- Écriture ----------
    def update(self, **changes):
        """Valide puis applique et enregistre. ValueError si une valeur est invalide."""
        for key, value in changes.items():
            check = VALIDATORS.get(key)
            if check is None:
                raise ValueError(f"Réglage inconnu : {key}")
            if not check(value):
                raise ValueError(f"Valeur invalide pour {key} : {value!r}")
        with self._lock:
            self._values.update(changes)
        self.save()

    def save(self):
        with self._lock:
            payload = {"schema_version": SCHEMA_VERSION, **self._values}
        atomic_write_json(self.path, payload)
