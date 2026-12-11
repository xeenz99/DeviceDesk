"""Ricerca delle foto per contenuto («spiaggia», «cane», «scontrino») con l'IA locale di Ollama.

La prima volta l'IA guarda ogni foto e ne scrive una breve descrizione a parole chiave, salvata sul PC:
le ricerche successive sono istantanee e le foto già descritte non vengono più rianalizzate.
"""

import json
import os
import re
import threading
import unicodedata

from core import android, soggetti
from core.organizer import FOTO_EXT

PROMPT = ("Descrivi questa foto in italiano con 12-25 parole chiave separate da virgole: persone (quante, "
          "bambini, adulti), animali, oggetti, cibo, luogo (interno, esterno, spiaggia, montagna, città...), "
          "evento, stagione, colori principali e l'eventuale testo leggibile. Solo parole chiave, niente frasi.")

_lock = threading.Lock()


def _file_cache():
    return os.path.join(android.cartella_dati(), "descrizioni.json")


def carica_cache():
    try:
        with open(_file_cache(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def salva_cache(cache):
    with _lock:
        tmp = _file_cache() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
        os.replace(tmp, _file_cache())


def foto_in(cartella):
    out = []
    for radice, _, file in os.walk(cartella):
        for f in file:
            if os.path.splitext(f)[1].lower() in FOTO_EXT:
                out.append(os.path.join(radice, f))
    return sorted(out)


def da_descrivere(percorsi, cache):
    out = []
    for p in percorsi:
        try:
            mt = int(os.path.getmtime(p))
        except OSError:
            continue
        c = cache.get(p)
        if not c or c.get("mt") != mt:
            out.append(p)
    return out


def descrivi(path, modello=soggetti.MODELLO):
    r = soggetti._post("/api/generate", {"model": modello, "prompt": PROMPT, "stream": False,
                                         "images": [soggetti._immagine_b64(path)],
                                         "options": {"temperature": 0.1, "num_predict": 120}})
    return (r.get("response") or "").strip().replace("\n", " ")


def descrivi_tutte(percorsi, log=print, stop=None, avanzamento=None):
    cache = carica_cache()
    mancanti = da_descrivere(percorsi, cache)
    for i, p in enumerate(mancanti, 1):
        if stop is not None and stop.is_set():
            break
        try:
            cache[p] = {"mt": int(os.path.getmtime(p)), "testo": descrivi(p)}
        except Exception as exc:
            log(f"Non riesco a descrivere {os.path.basename(p)}: {exc}")
        if avanzamento:
            avanzamento(i, len(mancanti))
        if i % 25 == 0:
            salva_cache(cache)
    salva_cache(cache)
    return cache


# --------------------------------------------------------------------------- ricerca
def normalizza(testo):
    t = unicodedata.normalize("NFKD", testo.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def radice(parola):
    """«cani», «cane», «cagnolino» → «can»: confronto tollerante su singolare/plurale."""
    p = parola
    if len(p) > 3 and p[-1] in "aeiou":
        p = p[:-1]
    return p


PAROLE_VUOTE = {"di", "a", "da", "in", "con", "su", "per", "tra", "fra", "il", "lo", "la", "i", "gli", "le",
                "un", "una", "uno", "e", "ed", "o", "del", "della", "dei", "delle", "al", "alla", "foto"}


def cerca(query, cache, cartella=None):
    """[(punteggio, percorso)] ordinati: prima le foto che contengono tutte le parole cercate."""
    parole = [radice(w) for w in re.findall(r"\w+", normalizza(query)) if w not in PAROLE_VUOTE]
    if not parole:
        return []
    base = os.path.normcase(os.path.abspath(cartella)) if cartella else None
    risultati = []
    for p, c in cache.items():
        if base and not os.path.normcase(os.path.abspath(p)).startswith(base):
            continue
        if not os.path.exists(p):
            continue
        parole_foto = {radice(w) for w in re.findall(r"\w+", normalizza(c.get("testo", "")))}
        trovate = sum(1 for q in parole if any(w.startswith(q) or q.startswith(w) and len(w) > 3 for w in parole_foto))
        if trovate:
            risultati.append((trovate / len(parole), p))
    risultati.sort(key=lambda x: (-x[0], x[1]))
    return risultati
