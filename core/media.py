"""Film e serie TV: libreria dalla cartella del PC, episodi mancanti, uscite e consigli.

I dati delle serie (episodi, date di uscita, generi, locandine) vengono da TVmaze, gratuito e senza registrazione.
Tutto viene tenuto in una cache sul PC per qualche ora, così il programma resta veloce e funziona anche offline
con gli ultimi dati scaricati.
"""

import datetime as dt
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from core import android, catalogo, impostazioni, tmdb
from core.sincronizza import elenco_locale

API = "https://api.tvmaze.com"
DURATA_CACHE = 12 * 3600
RE_EPISODIO_NUOVO = re.compile(r"^(Serie TV|Anime)/([^/]+)/Stagione (\d+)/.* - S(\d+)E(\d+)(?:-E(\d+))?", re.I)
RE_FILM_NUOVO = re.compile(r"^Film/(.+) \((\d{4})\)", re.I)


# --------------------------------------------------------------------------- libreria locale
def libreria(cartella, online=False):
    """Serie e film nella cartella del PC.
    Restituisce ({serie: {stagione: {episodio: percorso}}}, [(titolo, anno, percorso)])."""
    locali = elenco_locale(cartella)
    mappa = catalogo.nuovi_nomi_cartella(cartella, list(locali), True, online)
    serie, film = {}, []
    libreria.anime = set()
    for rel, nuovo in mappa.items():
        if os.path.splitext(nuovo)[1].lower() not in catalogo.VIDEO:
            continue
        m = RE_EPISODIO_NUOVO.match(nuovo)
        if m:
            nome, st = m.group(2), int(m.group(4))
            if m.group(1).lower() == "anime":
                libreria.anime.add(nome)
            primo, ultimo = int(m.group(5)), int(m.group(6) or m.group(5))
            for ep in range(primo, ultimo + 1):
                serie.setdefault(nome, {}).setdefault(st, {})[ep] = locali[rel][1]
            continue
        m = RE_FILM_NUOVO.match(nuovo)
        if m:
            film.append((m.group(1), int(m.group(2)), locali[rel][1]))
    film.sort(key=lambda f: f[0].lower())
    return dict(sorted(serie.items(), key=lambda kv: kv[0].lower())), film


# --------------------------------------------------------------------------- TVmaze con cache
def _file_cache():
    return os.path.join(android.cartella_dati(), "media_cache.json")


def _carica_cache():
    try:
        with open(_file_cache(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _salva_cache(cache):
    try:
        with open(_file_cache(), "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except OSError:
        pass


def _scarica(percorso, timeout=12):
    req = urllib.request.Request(API + percorso, headers={"User-Agent": "DeviceDesk"})
    for tentativo in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            if exc.code == 429:   # troppe richieste: TVmaze chiede di aspettare un attimo
                time.sleep(2 + tentativo * 2)
                continue
            raise
    return None


def _ottieni(cache, chiave_cache, percorso, durata=DURATA_CACHE, forza=False):
    voce = cache.get(chiave_cache)
    if voce and not forza and time.time() - voce.get("t", 0) < durata:
        return voce["dati"]
    try:
        dati = _scarica(percorso)
    except Exception:
        return voce["dati"] if voce else None   # offline: uso quello che ho
    cache[chiave_cache] = {"t": time.time(), "dati": dati}
    return dati


def italiano():
    """Testi e nomi in italiano: servono la chiave TMDB e l'opzione accesa (di base è accesa)."""
    return tmdb.attivo() and impostazioni.carica().get("nomi_italiani", True)


def scheda_serie(nome, cache, forza=False):
    """Dati della serie con tutti gli episodi. None se non trovata o senza internet e senza cache.
    Con la chiave TMDB i testi sono in italiano; altrimenti TVmaze (in inglese)."""
    if tmdb.attivo():
        try:
            sc = tmdb.scheda_serie(nome)
            if sc:
                return sc
        except RuntimeError:   # chiave non valida: si continua con TVmaze
            pass
    q = urllib.parse.quote(nome)
    return _ottieni(cache, f"serie:{catalogo.chiave(nome)}", f"/singlesearch/shows?q={q}&embed[]=episodes"
                                                             f"&embed[]=nextepisode", forza=forza)


def _testo(html_breve):
    return re.sub(r"<[^>]+>", "", html_breve or "").strip()


def _data(s):
    try:
        return dt.date.fromisoformat(s) if s else None
    except ValueError:
        return None


def confronta(stagioni_locali, scheda, oggi=None):
    """Per ogni stagione: episodi che hai, che mancano (già usciti) e in arrivo.
    Restituisce {stagione: {"hai": [..], "mancano": [(n, titolo, data)], "arrivo": [(n, titolo, data)],
                            "totale": n_usciti}} e le info della serie."""
    oggi = oggi or dt.date.today()
    episodi = ((scheda or {}).get("_embedded") or {}).get("episodes") or []
    per_stagione = {}
    for e in episodi:
        if e.get("number") is None or e.get("type", "regular") != "regular":
            continue
        per_stagione.setdefault(e["season"], []).append(e)
    out = {}
    for st in sorted(set(per_stagione) | set(stagioni_locali)):
        hai = sorted(stagioni_locali.get(st, {}))
        mancano, arrivo, usciti = [], [], 0
        for e in sorted(per_stagione.get(st, []), key=lambda x: x["number"]):
            data = _data(e.get("airdate"))
            if data and data > oggi:
                arrivo.append((e["number"], e.get("name", ""), data))
                continue
            if data is None and not hai:
                continue
            usciti += 1
            if e["number"] not in stagioni_locali.get(st, {}):
                mancano.append((e["number"], e.get("name", ""), data))
        out[st] = {"hai": hai, "mancano": mancano, "arrivo": arrivo, "totale": max(usciti, len(hai))}
    return out


def info(scheda):
    if not scheda:
        return {}
    prossimo = ((scheda.get("_embedded") or {}).get("nextepisode")) or {}
    rating = (scheda.get("rating") or {}).get("average")
    rete = (scheda.get("network") or scheda.get("webChannel") or {}).get("name", "")
    return {"id": scheda.get("id"), "nome": scheda.get("name", ""), "stato": scheda.get("stato_it") or {
        "Running": "In corso", "Ended": "Conclusa",
            "To Be Determined": "In attesa di rinnovo", "In Development": "In sviluppo"}.get(scheda.get("status"),
                                                                                            scheda.get("status", "")),
            "generi": scheda.get("genres") or [], "voto": rating, "rete": rete, "anno": (scheda.get("premiered") or "")[:4],
            "trama": _testo(scheda.get("summary"))[:600], "immagine": (scheda.get("image") or {}).get("medium"),
            "url": scheda.get("url"), "tipo": scheda.get("type", ""), "lingua": scheda.get("language", ""),
            "anime": bool(scheda.get("anime")), "fonte": "tmdb" if scheda.get("stato_it") is not None else "tvmaze",
            "prossimo": (prossimo.get("season"), prossimo.get("number"), prossimo.get("name", ""),
                         _data(prossimo.get("airdate"))) if prossimo else None}


def analizza_libreria(cartella, avanzamento=None, forza=False):
    """Libreria completa con il confronto online. [{nome, locale, info, stagioni, mancanti, trovata}], film."""
    serie, film = libreria(cartella)
    cache = _carica_cache()
    out = []
    for i, (nome, stagioni) in enumerate(serie.items(), 1):
        if avanzamento:
            avanzamento(nome, i, len(serie))
        sc = scheda_serie(nome, cache, forza)
        conf = confronta(stagioni, sc)
        # stagioni che non hai per niente ma sono uscite: le conto a parte
        mancanti = sum(len(v["mancano"]) for st, v in conf.items() if v["hai"])
        stagioni_assenti = [st for st, v in conf.items() if not v["hai"] and v["totale"]]
        inf = info(sc)
        anime = nome in libreria.anime or inf.get("anime") or "Anime" in inf.get("generi", []) or (
            inf.get("tipo") == "Animation" and inf.get("lingua") == "Japanese")
        out.append({"nome": nome, "locale": stagioni, "info": inf, "stagioni": conf, "mancanti": mancanti,
                    "stagioni_assenti": stagioni_assenti, "trovata": sc is not None, "anime": anime})
    _salva_cache(cache)
    applica_visti(out)
    if tmdb.attivo():   # titoli italiani dei film
        film_it = []
        for titolo, anno, percorso in film:
            try:
                f = tmdb.cerca_film(titolo, anno)
            except RuntimeError:
                f = None
            film_it.append((f["titolo"] if f else titolo, anno, percorso, f))
        film = [(t, a, p) for t, a, p, _ in film_it]
        analizza_libreria.film_info = {p: f for _, _, p, f in film_it if f}
        tmdb.salva_cache()
    return out, film


def applica_visti(analisi, d=None):
    """Segna gli episodi visti (da Jellyfin o a mano). Un episodio visto che non hai più non conta come mancante."""
    from core import visti
    d = d or visti.carica()
    for s in analisi:
        gia = visti.episodi_visti(d, s["nome"])
        if not gia and s["info"].get("nome"):
            gia = visti.episodi_visti(d, s["info"]["nome"])
        mancanti = 0
        for st, v in s["stagioni"].items():
            tutti = v.get("_mancano_tutti", v["mancano"])
            v["_mancano_tutti"] = tutti
            v["visti"] = sorted(ep for (sst, ep) in gia if sst == st)
            v["mancano"] = [m for m in tutti if (st, m[0]) not in gia]
            v["visti_senza_file"] = [m for m in tutti if (st, m[0]) in gia]
            if v["hai"]:
                mancanti += len(v["mancano"])
        s["mancanti"] = mancanti
        s["n_visti"] = len(gia)
    return analisi


# --------------------------------------------------------------------------- uscite
def uscite(analisi, giorni_passati=14, oggi=None):
    """(usciti di recente che non hai, in arrivo) su tutte le serie della libreria."""
    oggi = oggi or dt.date.today()
    recenti, arrivo = [], []
    for s in analisi:
        for st, v in s["stagioni"].items():
            for n, titolo, data in v["mancano"]:
                if data and (oggi - data).days <= giorni_passati:
                    recenti.append((data, s["nome"], st, n, titolo))
            for n, titolo, data in v["arrivo"]:
                arrivo.append((data, s["nome"], st, n, titolo))
    return sorted(recenti, reverse=True), sorted(arrivo)


# --------------------------------------------------------------------------- consigli
def consigliati_divisi(analisi, film=(), forza=False):
    """{"serie": [...], "anime": [...], "film": [...]} di schede da mostrare.
    Con TMDB: consigli veri e in italiano. Senza: serie in onda con i tuoi generi (TVmaze, in inglese)."""
    if tmdb.attivo():
        try:
            # prima le serie che guardi di più (episodi visti), poi quelle che hai solo nella cartella
            ordinate = sorted(analisi, key=lambda s: -s.get("n_visti", 0))
            ids_serie = [s["info"]["id"] for s in ordinate if s["info"].get("fonte") == "tmdb" and s["info"].get("id")]
            info_film = getattr(analizza_libreria, "film_info", {})
            ids_film = [f["id"] for f in info_film.values()]
            visti = {("tv", i) for i in ids_serie} | {("movie", i) for i in ids_film}
            out = tmdb.consigli(ids_serie, ids_film, visti)
            tmdb.salva_cache()
            return out
        except RuntimeError:
            pass
    out = {"serie": [], "anime": [], "film": []}
    for c in consigliati(analisi, forza=forza):
        i = c["info"]
        voce = {"nome": i["nome"], "anno": i.get("anno"), "trama": i.get("trama", ""), "immagine": i.get("immagine"),
                "voto": i.get("voto"), "url": i.get("url"), "stato": i.get("stato"), "perche": c["perche"]}
        out["anime" if "Anime" in i.get("generi", []) else "serie"].append(voce)
    return out


def consigliati(analisi, quanti=24, forza=False):
    """Serie simili a quelle che hai: stessi generi, buon voto, ancora in corso o recenti.
    Candidati: le serie in onda in questi giorni (TVmaze) più quelle collegate per genere."""
    cache = _carica_cache()
    pesi = {}
    for s in analisi:
        for g in s["info"].get("generi", []):
            pesi[g] = pesi.get(g, 0) + 1
    if not pesi:
        return []
    hai = {catalogo.chiave(s["nome"]) for s in analisi} | {catalogo.chiave(s["info"].get("nome", "")) for s in analisi}
    candidati = {}
    oggi = dt.date.today()
    for giorni in range(-7, 8, 2):
        data = (oggi + dt.timedelta(days=giorni)).isoformat()
        for percorso in (f"/schedule/web?date={data}", f"/schedule?country=US&date={data}",
                         f"/schedule?country=IT&date={data}"):
            for voce in _ottieni(cache, f"sched:{percorso}", percorso, durata=24 * 3600, forza=forza) or []:
                show = voce.get("show") or (voce.get("_embedded") or {}).get("show")
                if show and show.get("id"):
                    candidati[show["id"]] = show
    _salva_cache(cache)
    out = []
    for show in candidati.values():
        if catalogo.chiave(show.get("name", "")) in hai or show.get("type") in ("News", "Talk Show", "Sports",
                                                                                  "Game Show", "Award Show"):
            continue
        generi = show.get("genres") or []
        comuni = sum(pesi.get(g, 0) for g in generi)
        voto = (show.get("rating") or {}).get("average") or 0
        if not comuni or voto < 7:
            continue
        punteggio = comuni * 2 + voto + (1 if show.get("status") == "Running" else 0) \
            + min(2, (show.get("weight") or 0) / 50)
        out.append((punteggio, info(show), [g for g in generi if g in pesi]))
    out.sort(key=lambda x: -x[0])
    return [{"info": i, "perche": comuni} for _, i, comuni in out[:quanti]]


# --------------------------------------------------------------------------- locandine
def locandina(url, lato=180):
    """Scarica (una volta) la locandina e restituisce il percorso del file sul PC, o None."""
    if not url:
        return None
    cartella = os.path.join(android.cartella_dati(), "locandine")
    os.makedirs(cartella, exist_ok=True)
    nome = re.sub(r"[^a-z0-9]+", "_", url.lower())[-80:] + ".jpg"
    p = os.path.join(cartella, nome)
    if not os.path.exists(p):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "DeviceDesk"})
            with urllib.request.urlopen(req, timeout=12) as r:
                dati = r.read()
            with open(p, "wb") as f:
                f.write(dati)
        except Exception:
            return None
    return p


# --------------------------------------------------------------------------- avvisi
def _file_visti():
    return os.path.join(android.cartella_dati(), "uscite_avvisate.json")


def nuove_da_avvisare(analisi):
    """Episodi usciti negli ultimi giorni che non hai e di cui non ho ancora avvisato."""
    try:
        with open(_file_visti(), encoding="utf-8") as f:
            visti = set(json.load(f))
    except (OSError, ValueError):
        visti = set()
    recenti, _ = uscite(analisi, giorni_passati=3)
    nuove = [r for r in recenti if f"{r[1]}|{r[2]}|{r[3]}" not in visti]
    if nuove:
        visti |= {f"{r[1]}|{r[2]}|{r[3]}" for r in nuove}
        try:
            with open(_file_visti(), "w", encoding="utf-8") as f:
                json.dump(sorted(visti), f, ensure_ascii=False)
        except OSError:
            pass
    return nuove


# --------------------------------------------------------------------------- nomi verificati (rinomina prudente)
SICURO, CONTROLLARE, ESCLUSO = "sicuro", "da controllare", "escluso"


def _episodi_online(scheda):
    out = {}
    for e in ((scheda or {}).get("_embedded") or {}).get("episodes") or []:
        if e.get("number") is not None:
            out.setdefault(e["season"], set()).add(e["number"])
    return out


def verifica_nomi(cartella, percorsi=None, titoli=True, forza=False):
    """Per ogni file riconosciuto: nome nuovo e quanto è sicuro.

    «sicuro» solo se la serie esiste online e quella stagione e quell'episodio esistono davvero
    (oppure se l'hai confermato tu). Tutto il resto è «da controllare» e non viene rinominato da solo."""
    if percorsi is None:
        percorsi = list(elenco_locale(cartella))
    orig = catalogo.originali(cartella)
    corr = catalogo.correzioni()
    mappa = catalogo.nuovi_nomi_cartella(cartella, percorsi, titoli, online=True)
    cache = _carica_cache()
    schede = {}
    voci = []
    for rel in sorted(percorsi):
        sorgente = orig.get(rel, rel)
        nuovo = mappa[rel]
        a = catalogo.analizza(sorgente)
        if a["tipo"] not in ("episodio", "film"):
            continue
        voce = {"rel": rel, "originale": sorgente, "nuovo": nuovo, "tipo": a["tipo"], "sottotitolo": a["sottotitolo"],
                "stato": SICURO, "motivo": ""}
        m = RE_EPISODIO_NUOVO.match(nuovo)
        if a["tipo"] == "episodio" and m:
            serie, st = m.group(2), int(m.group(4))
            primo, ultimo = int(m.group(5)), int(m.group(6) or m.group(5))
            voce.update(serie=serie, stagione=st, episodio=primo)
            if serie not in schede:
                schede[serie] = scheda_serie(serie, cache, forza)
            sc = schede[serie]
            ep_online = _episodi_online(sc)
            if sc is None:
                voce.update(stato=CONTROLLARE, motivo="serie non trovata online: controlla il nome")
            elif not any(catalogo.chiave(n) == catalogo.chiave(serie) or (n and catalogo.chiave(n).startswith(
                    catalogo.chiave(serie))) for n in [sc.get("name", "")] + [x.get("name", "") for x in sc.get("akas") or []
                                                                               if isinstance(x, dict)]) \
                    and not (sc.get("stato_it") is not None):
                voce.update(stato=CONTROLLARE, motivo=f"online il nome più vicino è «{sc.get('name')}»")
            elif st not in ep_online:
                voce.update(stato=CONTROLLARE, motivo=f"online la serie non ha la stagione {st}")
            elif any(n not in ep_online[st] for n in range(primo, ultimo + 1)):
                voce.update(stato=CONTROLLARE, motivo=f"la stagione {st} online ha {len(ep_online[st])} episodi: "
                                                      f"E{ultimo:02d} non esiste")
            if sc is not None and voce["stato"] == SICURO:   # durata ufficiale (per controllare il file)
                for e in (sc.get("_embedded") or {}).get("episodes") or []:
                    if e.get("season") == st and e.get("number") == primo and e.get("runtime"):
                        voce["durata_attesa"] = e["runtime"] * (ultimo - primo + 1)
                        break
            if sc is not None and italiano() and voce["stato"] == SICURO:
                voce["nuovo"] = _nome_italiano(nuovo, a, sc, st, primo, ultimo, titoli)
                voce["serie"] = catalogo._sicuro(sc.get("name") or serie)
        elif a["tipo"] == "film":
            voce.update(serie="Film")
            if italiano():
                try:
                    f = tmdb.cerca_film(a["titolo"], a["anno"])
                except RuntimeError:
                    f = None
                if f and f["titolo"]:
                    nome = catalogo._sicuro(f"{f['titolo']} ({a['anno']})") + (f".{a['lingua']}" if a.get("lingua")
                                                                                 else "")
                    voce["nuovo"] = f"{catalogo.CARTELLA_FILM}/{nome}{a['est']}"
        if sorgente in corr["conferma"] and voce["stato"] == CONTROLLARE:
            voce.update(stato=SICURO, motivo="confermato da te")
        if sorgente in corr["escludi"]:
            voce.update(stato=ESCLUSO, motivo="lasciato com'è per tua scelta")
        voci.append(voce)
    _salva_cache(cache)
    tmdb.salva_cache()
    # i sottotitoli seguono il loro video
    per_base = {os.path.splitext(v["nuovo"])[0].lower(): v["stato"] for v in voci if not v["sottotitolo"]}
    for v in voci:
        if v["sottotitolo"]:
            base = os.path.splitext(v["nuovo"])[0].lower()
            base = re.sub(r"\.(ita|it|italian|eng|en|english|forced|spa|es|fre|fr|ger|de|sdh)$", "", base)
            if base in per_base and v["stato"] != ESCLUSO:
                v["stato"] = per_base[base]
    return voci


def _nome_italiano(nuovo, a, sc, st, primo, ultimo, titoli):
    """Stesso percorso, ma con il nome italiano della serie e il titolo italiano dell'episodio (se c'è)."""
    serie = catalogo._sicuro(sc.get("name") or "")
    if not serie:
        return nuovo
    radice = nuovo.split("/", 1)[0]
    if sc.get("anime"):
        radice = catalogo.CARTELLA_ANIME
    titolo = ""
    if titoli:
        for e in (sc.get("_embedded") or {}).get("episodes") or []:
            if e.get("season") == st and e.get("number") == primo and e.get("name"):
                titolo = e["name"]
                break
        titolo = titolo or a.get("titolo", "")
    codice = f"S{st:02d}E{primo:02d}" + (f"-E{ultimo:02d}" if ultimo != primo else "")
    nome = catalogo._sicuro(f"{serie} - {codice}" + (f" - {titolo}" if titolo else ""))
    if a.get("lingua"):
        nome += f".{a['lingua']}"
    return f"{radice}/{serie}/Stagione {st:02d}/{nome}{a['est']}"


def mappa_sicura(cartella, percorsi, titoli=True):
    """{rel: nuovo} applicando SOLO i nomi sicuri o confermati; gli altri file restano come sono."""
    voci = {v["rel"]: v for v in verifica_nomi(cartella, percorsi, titoli)}
    return {rel: (voci[rel]["nuovo"] if rel in voci and voci[rel]["stato"] == SICURO else rel) for rel in percorsi}
