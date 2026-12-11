"""Impostazioni generali di DeviceDesk (tema, avvio con Windows, sottofondo, notifiche)."""

import json
import os

from core import android

PREDEFINITE = {
    "tema": "Scuro",               # Scuro / Chiaro / Sistema
    "sfondo": True,                # chiudendo la finestra resta l'icona vicino all'orologio
    "notifiche": True,
    "barra_classica": False,       # usa la barra del titolo di Windows invece di quella integrata
    "avvisa_disco_pct": 10,        # avviso quando un disco ha meno del 10% libero
}


def _file():
    return os.path.join(android.cartella_dati(), "impostazioni.json")


def carica():
    dati = dict(PREDEFINITE)
    try:
        with open(_file(), encoding="utf-8") as f:
            dati.update(json.load(f))
    except (OSError, ValueError):
        pass
    return dati


def salva(dati):
    tmp = _file() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dati, f, indent=2, ensure_ascii=False)
    os.replace(tmp, _file())


def imposta(chiave, valore):
    d = carica()
    d[chiave] = valore
    salva(d)
    return d
