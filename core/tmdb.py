"""TMDB (themoviedb.org): titoli, trame e titoli degli episodi in italiano, film e consigli.

Serve una chiave personale gratuita (themoviedb.org › Impostazioni › API). Senza chiave DeviceDesk usa TVmaze
(solo inglese, solo serie). Le risposte restano in una cache sul PC per qualche ora.
"""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from core import android, impostazioni

API = "https://api.themoviedb.org/3"
IMG = "https://image.tmdb.org/t/p/w342"
DURATA = 12 * 3600
LINGUA = "it-IT"
RE_TITOLO_SEGNAPOSTO = re.compile(r"^(?:episodio|episode)\s*\d+$", re.I)


def chiave():
    return (impostazioni.carica().get("tmdb_chiave") or "").strip()


def attivo():
    return bool(chiave())


def _cache_file():
    return os.path.join(android.cartella_dati(), "tmdb_cache.json")


_CACHE = None


def _cache():
    global _CACHE
    if _CACHE is None:
        try:
            with open(_cache_file(), encoding="utf-8") as f:
                _CACHE = json.load(f)
        except (OSError, ValueError):
            _CACHE = {}
    return _CACHE


def salva_cache():
    if _CACHE is not None:
        try:
            with open(_cache_file(), "w", encoding="utf-8") as f:
                json.dump(_CACHE, f, ensure_ascii=False)
        except OSError:
            pass


def chiama(percorso, durata=DURATA, k=None, **parametri):
    """GET su TMDB in italiano, con cache. None se non trovato o senza internet (e senza cache)."""
    k = k or chiave()
    if not k:
        return None
    parametri.setdefault("language", LINGUA)
    url = API + percorso + "?" + urllib.parse.urlencode(parametri)
    voce = _cache().get(url)
    if voce and time.time() - voce["t"] < durata:
        return voce["d"]
    intestazioni = {"User-Agent": "DeviceDesk", "Accept": "application/json"}
    if len(k) > 40:      # token «v4» (lungo): va nell'intestazione
        intestazioni["Authorization"] = f"Bearer {k}"
    else:                # chiave «v3» (32 caratteri): va nell'indirizzo
        url += "&api_key=" + urllib.parse.quote(k)
    for tentativo in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=intestazioni), timeout=12) as r:
                dati = json.loads(r.read().decode("utf-8", "replace"))
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                dati = None
                break
            if exc.code == 401:
                raise RuntimeError("chiave TMDB non valida") from exc
            if exc.code == 429:
                time.sleep(1 + tentativo)
                continue
            return voce["d"] if voce else None
        except Exception:
            return voce["d"] if voce else None
    else:
        return voce["d"] if voce else None
    _cache()[url.split("&api_key=")[0]] = {"t": time.time(), "d": dati}
    return dati


def prova_chiave(k):
    """True se la chiave funziona."""
    try:
        return chiama("/configuration", durata=0, k=k.strip(), language="en-US") is not None
    except RuntimeError:
        return False


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _anime(d):
    generi = {g.get("id") for g in d.get("genres", [])} | set(d.get("genre_ids", []))
    paesi = set(d.get("origin_country") or []) | {d.get("original_language", "").upper()}
    return 16 in generi and ("JP" in paesi or "JA" in paesi)


STATI = {"Returning Series": "In corso", "Ended": "Conclusa", "Canceled": "Cancellata", "In Production": "In produzione",
         "Planned": "Annunciata", "Pilot": "Episodio pilota"}


def cerca_serie(nome):
    """L'id TMDB della serie che corrisponde meglio al nome (italiano o originale)."""
    ris = (chiama("/search/tv", query=nome) or {}).get("results", [])
    if not ris:
        ris = (chiama("/search/tv", query=nome, language="en-US") or {}).get("results", [])
    k = _norm(nome)
    for r in ris[:8]:
        if k in (_norm(r.get("name")), _norm(r.get("original_name"))):
            return r["id"]
    for r in ris[:3]:   # niente di identico: accetto solo se uno dei due nomi inizia uguale
        if len(k) > 4 and (_norm(r.get("name")).startswith(k) or _norm(r.get("original_name")).startswith(k)):
            return r["id"]
    return None


def scheda_serie(nome):
    """Serie in formato compatibile con quello di TVmaze usato da media.py (con i testi in italiano)."""
    sid = cerca_serie(nome)
    if not sid:
        return None
    d = chiama(f"/tv/{sid}")
    if not d:
        return None
    episodi = []
    for st in d.get("seasons", []):
        n = st.get("season_number")
        if not n:   # stagione 0 = speciali
            continue
        s = chiama(f"/tv/{sid}/season/{n}") or {}
        for e in s.get("episodes", []):
            titolo = e.get("name") or ""
            episodi.append({"season": n, "number": e.get("episode_number"), "airdate": e.get("air_date"),
                            "name": "" if RE_TITOLO_SEGNAPOSTO.match(titolo) else titolo, "type": "regular",
                            "runtime": e.get("runtime")})
    prossimo = d.get("next_episode_to_air") or None
    reti = d.get("networks") or []
    return {
        "id": sid, "name": d.get("name") or nome, "akas": [{"name": d.get("original_name", "")}],
        "status": d.get("status"), "stato_it": STATI.get(d.get("status"), d.get("status", "")),
        "genres": [g["name"] for g in d.get("genres", [])], "rating": {"average": round(d.get("vote_average") or 0, 1)
                                                                       or None},
        "network": {"name": reti[0]["name"]} if reti else None, "premiered": d.get("first_air_date") or "",
        "summary": d.get("overview") or "", "image": {"medium": IMG + d["poster_path"]} if d.get("poster_path") else None,
        "url": f"https://www.themoviedb.org/tv/{sid}?language=it-IT", "anime": _anime(d),
        "_embedded": {"episodes": episodi, "nextepisode": {"season": prossimo.get("season_number"),
                                                           "number": prossimo.get("episode_number"),
                                                           "name": prossimo.get("name", ""),
                                                           "airdate": prossimo.get("air_date")} if prossimo else None},
    }


def cerca_film(titolo, anno=None):
    """Film su TMDB: {id, titolo (italiano), originale, anno, trama, locandina, voto, generi, anime, url} o None."""
    parametri = {"query": titolo}
    if anno:
        parametri["year"] = anno
    ris = (chiama("/search/movie", **parametri) or {}).get("results", [])
    if not ris and anno:
        ris = (chiama("/search/movie", query=titolo) or {}).get("results", [])
    k = _norm(titolo)
    scelto = next((r for r in ris[:8] if k in (_norm(r.get("title")), _norm(r.get("original_title")))), None)
    if scelto is None and ris and anno and (ris[0].get("release_date") or "")[:4] == str(anno):
        scelto = ris[0]
    if scelto is None:
        return None
    return _film(scelto)


def _film(r):
    return {"id": r["id"], "titolo": r.get("title") or r.get("original_title", ""), "originale": r.get("original_title"),
            "anno": (r.get("release_date") or "")[:4], "trama": r.get("overview") or "",
            "immagine": IMG + r["poster_path"] if r.get("poster_path") else None,
            "voto": round(r.get("vote_average") or 0, 1) or None, "anime": _anime(r),
            "url": f"https://www.themoviedb.org/movie/{r['id']}?language=it-IT", "tipo": "film"}


def _serie_breve(r):
    return {"id": r["id"], "nome": r.get("name") or r.get("original_name", ""), "anno": (r.get("first_air_date") or "")[:4],
            "trama": r.get("overview") or "", "immagine": IMG + r["poster_path"] if r.get("poster_path") else None,
            "voto": round(r.get("vote_average") or 0, 1) or None, "anime": _anime(r),
            "url": f"https://www.themoviedb.org/tv/{r['id']}?language=it-IT", "tipo": "serie"}


def consigli(ids_serie, ids_film, gia_visti=(), quanti=30):
    """Consigli veri di TMDB («chi ha guardato questa ha guardato anche…»), in italiano.
    Restituisce {"serie": [...], "anime": [...], "film": [...]} ordinati per quante volte sono consigliati."""
    punti, dati = {}, {}
    for tipo, ids in (("tv", ids_serie), ("movie", ids_film)):
        for i in ids:
            for r in (chiama(f"/{tipo}/{i}/recommendations") or {}).get("results", [])[:20]:
                k = (tipo, r["id"])
                punti[k] = punti.get(k, 0) + 1 + (r.get("vote_average") or 0) / 10
                dati[k] = r
    visti = set(gia_visti)
    out = {"serie": [], "anime": [], "film": []}
    for (tipo, rid), p in sorted(punti.items(), key=lambda kv: -kv[1]):
        r = dati[(tipo, rid)]
        voce = _film(r) if tipo == "movie" else _serie_breve(r)
        if (tipo, rid) in visti or not voce["trama"]:
            continue
        gruppo = "anime" if voce["anime"] else "film" if tipo == "movie" else "serie"
        if len(out[gruppo]) < quanti:
            out[gruppo].append(voce)
    return out


def dettagli_film(id_film):
    """Durata, generi, sfondo e saga di un film: {durata, generi, sfondo, saga: {id, nome} | None}."""
    d = chiama(f"/movie/{id_film}") or {}
    saga = d.get("belongs_to_collection") or None
    return {"durata": d.get("runtime"), "generi": [g["name"] for g in d.get("genres") or []],
            "sfondo": "https://image.tmdb.org/t/p/w780" + d["backdrop_path"] if d.get("backdrop_path") else None,
            "saga": {"id": saga["id"], "nome": saga.get("name", "")} if saga else None,
            "trama": d.get("overview") or ""}


def saga(id_saga):
    """I film di una saga, in ordine di uscita: [_film(...)]."""
    d = chiama(f"/collection/{id_saga}") or {}
    parti = [_film(p) for p in d.get("parts") or [] if p.get("release_date")]
    return sorted(parti, key=lambda f: f["anno"] or "9999")
