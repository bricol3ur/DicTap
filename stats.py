"""
stats.py - statistiques d'utilisation de dictap (%LOCALAPPDATA%\\dictap\\stats.json).

UNIQUEMENT des nombres et des dates : jamais de texte dicté. La méthode
record() ne reçoit d'ailleurs que des compteurs et des durées.

Contenu :
  - totaux : mots, dictées, temps de parole (durée des enregistrements) ;
  - historique par jour : date -> mots, dictées, temps de parole ;
  - série de jours consécutifs (en cours et record) ;
  - par configuration (modèle / matériel / précision / beam) : nombre de
    dictées, temps moyen de transcription, délai moyen relâchement -> lecture
    du texte par l'application cible.

Écriture atomique (settings.atomic_write_json). Thread-safe.
"""

import datetime as dt
import json
import logging
import threading
from pathlib import Path

from settings import app_data_dir, atomic_write_json

log = logging.getLogger(__name__)

STATS_FILENAME = "stats.json"
SCHEMA_VERSION = 1


def _empty():
    return {"schema_version": SCHEMA_VERSION,
            "totals": {"words": 0, "dictations": 0, "speech_s": 0.0},
            "days": {},
            "streak": {"current": 0, "best": 0, "last_day": None},
            "configs": {}}


def config_key(config):
    return f"{config['model']}|{config['device']}|{config['compute']}|beam{config['beam']}"


def config_label(config):
    device = "GPU" if config["device"] == "cuda" else "CPU"
    return f"{config['model']} · {device} {config['compute']} · beam {config['beam']}"


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0


def _valid(data):
    try:
        t = data["totals"]
        ok = (all(_num(t[k]) for k in ("words", "dictations", "speech_s"))
              and isinstance(data["days"], dict) and isinstance(data["configs"], dict))
        for day, d in data["days"].items():
            dt.date.fromisoformat(day)
            ok = ok and all(_num(d[k]) for k in ("words", "dictations", "speech_s"))
        s = data["streak"]
        ok = ok and _num(s["current"]) and _num(s["best"])
        if s["last_day"] is not None:
            dt.date.fromisoformat(s["last_day"])
        for c in data["configs"].values():
            ok = ok and all(_num(c[k]) for k in ("dictations", "transcribe_s_sum",
                                                   "release_to_paste_s_sum",
                                                   "release_to_paste_n", "beam"))
            ok = ok and all(isinstance(c[k], str) for k in ("model", "device", "compute"))
        return ok
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


class Stats:

    def __init__(self, path=None):
        self.path = Path(path) if path else app_data_dir() / STATS_FILENAME
        self._data = _empty()
        self._lock = threading.Lock()

    def load(self):
        """Charge le fichier. Retourne False si illisible (on repart de zéro, sans l'écraser)."""
        if not self.path.exists():
            return True
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            log.warning("Statistiques illisibles (%s) : %s", self.path, exc)
            return False
        if not _valid(data):
            log.warning("Statistiques invalides (%s) : ignorées", self.path)
            return False
        with self._lock:
            self._data = data
        return True

    def _save(self):
        atomic_write_json(self.path, self._data)

    # ---------- Écriture ----------
    def record(self, words, audio_s, transcribe_s, release_to_paste_s, config, today=None):
        """Enregistre une dictée (nombres seulement)."""
        if not (isinstance(words, int) and words >= 0):
            raise ValueError("words doit être un entier positif")
        today = today or dt.date.today()
        day = today.isoformat()
        with self._lock:
            d = self._data
            d["totals"]["words"] += words
            d["totals"]["dictations"] += 1
            d["totals"]["speech_s"] = round(d["totals"]["speech_s"] + audio_s, 3)

            day_entry = d["days"].setdefault(day, {"words": 0, "dictations": 0, "speech_s": 0.0})
            day_entry["words"] += words
            day_entry["dictations"] += 1
            day_entry["speech_s"] = round(day_entry["speech_s"] + audio_s, 3)

            s = d["streak"]
            last = dt.date.fromisoformat(s["last_day"]) if s["last_day"] else None
            if last != today:
                s["current"] = s["current"] + 1 if last == today - dt.timedelta(days=1) else 1
                s["last_day"] = day
                s["best"] = max(s["best"], s["current"])

            key = config_key(config)
            c = d["configs"].setdefault(key, {
                "model": config["model"], "device": config["device"],
                "compute": config["compute"], "beam": config["beam"], "dictations": 0,
                "transcribe_s_sum": 0.0, "release_to_paste_s_sum": 0.0,
                "release_to_paste_n": 0})
            c["dictations"] += 1
            c["transcribe_s_sum"] = round(c["transcribe_s_sum"] + transcribe_s, 3)
            if release_to_paste_s is not None:
                c["release_to_paste_s_sum"] = round(c["release_to_paste_s_sum"]
                                                    + release_to_paste_s, 3)
                c["release_to_paste_n"] += 1
            self._save()

    def reset(self):
        with self._lock:
            self._data = _empty()
            self._save()
        log.info("Statistiques remises à zéro.")

    # ---------- Lecture ----------
    def snapshot(self, today=None, last_days=14):
        """Vue calculée, prête à afficher."""
        today = today or dt.date.today()
        with self._lock:
            d = json.loads(json.dumps(self._data))
        t, s = d["totals"], d["streak"]
        last = dt.date.fromisoformat(s["last_day"]) if s["last_day"] else None
        current = s["current"] if last and (today - last).days <= 1 else 0
        configs = []
        for c in d["configs"].values():
            n, m = c["dictations"], c["release_to_paste_n"]
            configs.append({
                "label": config_label(c), "dictations": n,
                "transcribe_avg_s": round(c["transcribe_s_sum"] / n, 2) if n else None,
                "release_to_paste_avg_s": (round(c["release_to_paste_s_sum"] / m, 2)
                                           if m else None)})
        configs.sort(key=lambda c: -c["dictations"])
        days = sorted(d["days"].items(), reverse=True)[:last_days]
        return {
            "words": t["words"], "dictations": t["dictations"],
            "speech_min": round(t["speech_s"] / 60, 1),
            "wpm": round(t["words"] / (t["speech_s"] / 60)) if t["speech_s"] > 0 else None,
            "streak_current": current, "streak_best": s["best"],
            "configs": configs,
            "days": [{"date": day, "words": v["words"], "dictations": v["dictations"],
                      "speech_min": round(v["speech_s"] / 60, 1)} for day, v in days],
        }
