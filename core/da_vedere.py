"""Lista «da recuperare»: episodi, stagioni e film che vuoi procurarti o guardare.

Quando un elemento della lista arriva nella cartella dei film (per esempio con la Raccolta) lo tolgo
dalla lista e te lo dico.
"""

import json
import os
import time

from core import android, catalogo


def _file():
    return os.path.join(android.cartella_dati(), "da_vedere.json")


def elenco():
    try:
        with open(_file(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _salva(voci):
    with open(_file(), "w", encoding="utf-8") as f:
        json.dump(voci, f, ensure_ascii=False, indent=1)


def chiave_voce(v):
    if v["tipo"] == "episodio":
        return f"ep|{catalogo.chiave(v['nome'])}|{v['stagione']}|{v['episodio']}"
    if v["tipo"] == "film":
        return f"film|{catalogo.chiave(v['nome'])}|{v.get('anno') or ''}"
    return f"serie|{catalogo.chiave(v['nome'])}"


def aggiungi(*voci):
    """voce: {"tipo": "episodio"|"film"|"serie", "nome", "stagione", "episodio", "titolo", "anno", "uscita",
    "immagine", "trama", "url"}. Restituisce quante sono nuove."""
    lista = elenco()
    gia = {chiave_voce(v) for v in lista}
    nuove = 0
    for v in voci:
        v = dict(v)
        v["id"] = chiave_voce(v)
        if v["id"] in gia:
            continue
        v["aggiunto"] = time.strftime("%Y-%m-%d")
        if isinstance(v.get("uscita"), (tuple, list)) or hasattr(v.get("uscita"), "isoformat"):
            v["uscita"] = v["uscita"].isoformat() if hasattr(v["uscita"], "isoformat") else None
        lista.append(v)
        gia.add(v["id"])
        nuove += 1
    _salva(lista)
    return nuove


def togli(*ids):
    _salva([v for v in elenco() if v["id"] not in ids])


def contiene(v):
    return chiave_voce(v) in {x["id"] for x in elenco()}


def arrivati(analisi, film):
    """Toglie dalla lista quello che adesso è nella libreria. Restituisce le voci arrivate."""
    lista = elenco()
    if not lista:
        return []
    episodi = {}
    for s in analisi or []:
        for k in {catalogo.chiave(s["nome"]), catalogo.chiave(s["info"].get("nome") or s["nome"])}:
            episodi[k] = s["locale"]
    film_k = {catalogo.chiave(t) for t, _, _ in film or []}
    restano, arrivate = [], []
    for v in lista:
        k = catalogo.chiave(v["nome"])
        if v["tipo"] == "episodio" and v["episodio"] in episodi.get(k, {}).get(v["stagione"], {}):
            arrivate.append(v)
        elif v["tipo"] == "film" and k in film_k:
            arrivate.append(v)
        elif v["tipo"] == "serie" and k in episodi:
            arrivate.append(v)
        else:
            restano.append(v)
    if arrivate:
        _salva(restano)
    return arrivate
