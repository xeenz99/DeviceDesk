"""Episodi e film che hai già visto.

Si riempie da solo con quello che guardi su Jellyfin (TV, telefono…) e si può correggere a mano dalla Libreria.
Resta valido anche se poi cancelli i file: un episodio visto e cancellato non risulta «mancante».
"""

import json
import os
import re
import threading

from core import android, catalogo

_blocco = threading.Lock()
RE_CARTELLA = re.compile(r"[\\/](?:Serie TV|Anime)[\\/]([^\\/]+)[\\/]", re.I)


def _file():
    return os.path.join(android.cartella_dati(), "visti.json")


def carica():
    try:
        with open(_file(), encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d.setdefault("serie", {})   # {chiave: {"nome": ..., "episodi": {"1x4": "2026-12-12" | "manuale"}}}
    d.setdefault("film", {})    # {chiave: {"nome": ..., "anno": ..., "data": ...}}
    d.setdefault("tolti", {})   # episodi che hai segnato «non visto» a mano: Jellyfin non li rimette
    return d


def salva(d):
    with _blocco:
        tmp = _file() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, _file())


def _ep(st, ep):
    return f"{int(st)}x{int(ep)}"


def episodi_visti(d, serie):
    """{(stagione, episodio)} visti per questa serie."""
    voce = d["serie"].get(catalogo.chiave(serie)) or {}
    out = set()
    for k in voce.get("episodi", {}):
        st, ep = k.split("x")
        out.add((int(st), int(ep)))
    return out


def segna(serie, st, ep, visto=True, data="manuale", d=None):
    salva_dopo = d is None
    d = d or carica()
    k, e = catalogo.chiave(serie), _ep(st, ep)
    voce = d["serie"].setdefault(k, {"nome": serie, "episodi": {}})
    tolti = d["tolti"].setdefault(k, [])
    if visto:
        voce["episodi"][e] = data
        if e in tolti and data == "manuale":
            tolti.remove(e)
    else:
        voce["episodi"].pop(e, None)
        if e not in tolti:
            tolti.append(e)
    if salva_dopo:
        salva(d)
    return d


def nome_serie(voce_jf):
    """Il nome della serie come nella Libreria: la cartella del file, se no il nome che usa Jellyfin."""
    m = RE_CARTELLA.search(voce_jf.get("percorso") or "")
    return m.group(1) if m else voce_jf.get("serie") or ""


def unisci_jellyfin(attivita):
    """Aggiunge a visti.json quello che Jellyfin segna come visto. Restituisce quanti episodi/film sono nuovi."""
    if not attivita:
        return 0
    d = carica()
    nuovi = 0
    for v in attivita.get("visti", []):
        if v["tipo"] == "episodio" and v.get("stagione") is not None and v.get("episodio") is not None:
            serie = nome_serie(v)
            k, e = catalogo.chiave(serie), _ep(v["stagione"], v["episodio"])
            if e in d["tolti"].get(k, []):
                continue
            voce = d["serie"].setdefault(k, {"nome": serie, "episodi": {}})
            if e not in voce["episodi"]:
                voce["episodi"][e] = v.get("data") or "jellyfin"
                nuovi += 1
        elif v["tipo"] == "film":
            k = catalogo.chiave(v["titolo"])
            if k not in d["film"]:
                d["film"][k] = {"nome": v["titolo"], "anno": v.get("anno"), "data": v.get("data")}
                nuovi += 1
    salva(d)
    return nuovi


def quanti_per_serie(d=None):
    """{chiave serie: numero di episodi visti} (serve ai consigli: pesa di più quello che guardi davvero)."""
    d = d or carica()
    return {k: len(v.get("episodi", {})) for k, v in d["serie"].items()}


def film_visto(d, titolo):
    return catalogo.chiave(titolo) in d["film"]


def segna_film(titolo, visto=True, anno=None):
    d = carica()
    k = catalogo.chiave(titolo)
    if visto:
        d["film"][k] = {"nome": titolo, "anno": anno, "data": "manuale"}
    else:
        d["film"].pop(k, None)
    salva(d)
