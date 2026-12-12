"""Raccolta: prende episodi, film e anime da altre cartelle (download, qBittorrent, chiavette…)
e li mette, già catalogati, nella cartella dei film (per esempio E:\\FILM).

Prudente come la rinomina: si sposta da solo solo quello che è verificato online.
Il resto finisce in «da controllare» e aspetta una tua conferma.
"""

import json
import os
import re
import shutil
import threading
import time

from core import analisi_video, android, catalogo, impostazioni, media, tmdb

# file ancora in scaricamento (qBittorrent, browser, uTorrent, Transmission…)
IN_CORSO = (".part", ".!qb", ".crdownload", ".tmp", ".download", ".!ut", ".partial", ".opdownload", ".dd_parziale")
ATTESA_S = 180            # un file deve essere fermo da almeno 3 minuti (finito di scaricare)
MIN_SCONOSCIUTI = 100 * 1024 * 1024   # i video non riconosciuti li mostro solo se sono grandi (no clip e anteprime)
_blocco = threading.Lock()


# --------------------------------------------------------------------------- impostazioni e stato
def cartelle():
    """[{"percorso": ..., "modo": "sposta" | "copia"}]"""
    return [c for c in impostazioni.carica().get("raccolta_cartelle", []) if c.get("percorso")]


def imposta_cartelle(lista):
    impostazioni.imposta("raccolta_cartelle", lista)


def aggiungi_cartella(percorso, modo="sposta"):
    lista = [c for c in cartelle() if os.path.normcase(c["percorso"]) != os.path.normcase(percorso)]
    lista.append({"percorso": percorso, "modo": modo})
    imposta_cartelle(lista)


def togli_cartella(percorso):
    imposta_cartelle([c for c in cartelle() if os.path.normcase(c["percorso"]) != os.path.normcase(percorso)])


def _file_stato():
    return os.path.join(android.cartella_dati(), "raccolta.json")


def stato():
    try:
        with open(_file_stato(), encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    s.setdefault("fatti", {})          # {sorgente: {"dest", "dimensione", "quando", "modo"}}  (copiati: non li rifaccio)
    s.setdefault("da_controllare", {})  # {sorgente: voce}
    s.setdefault("ignorati", [])        # sorgenti che hai detto di lasciare stare
    s.setdefault("storico", [])         # ultime operazioni, per vederle e annullarle
    return s


def salva_stato(s):
    s["storico"] = s["storico"][-500:]
    with _blocco:
        tmp = _file_stato() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f, ensure_ascii=False, indent=1)
        os.replace(tmp, _file_stato())


def suggerite():
    """Cartelle dove di solito arrivano i download: Download di Windows e la cartella di qBittorrent."""
    out = []
    casa = os.path.expanduser("~")
    for p in (os.path.join(casa, "Downloads"), os.path.join(casa, "Download")):
        if os.path.isdir(p):
            out.append(p)
            break
    ini = os.path.join(os.environ.get("APPDATA", ""), "qBittorrent", "qBittorrent.ini")
    try:
        with open(ini, encoding="utf-8", errors="replace") as f:
            for riga in f:
                k, _, v = riga.partition("=")
                if k.strip() in ("Session\\DefaultSavePath", "Downloads\\SavePath") and v.strip():
                    p = os.path.normpath(v.strip().replace("/", os.sep))
                    if os.path.isdir(p) and p not in out:
                        out.append(p)
    except OSError:
        pass
    gia = {os.path.normcase(c["percorso"]) for c in cartelle()}
    return [p for p in out if os.path.normcase(p) not in gia]


# --------------------------------------------------------------------------- cosa c'è di nuovo
def _pronto(percorso, adesso=None):
    """Il file ha finito di scaricarsi? (niente estensioni temporanee, non cambia da qualche minuto)."""
    nome = percorso.lower()
    if nome.endswith(IN_CORSO) or re.search(r"(?:^|[\W_])sample(?:[\W_]|$)", os.path.basename(nome)):
        return False   # ancora in scaricamento, oppure il «sample» di pochi secondi che c'è in molti download
    try:
        st = os.stat(percorso)
    except OSError:
        return False
    if (adesso or time.time()) - st.st_mtime < ATTESA_S:
        return False
    if st.st_size == 0:
        return False
    try:   # su Windows un file ancora in scrittura esclusiva non si apre
        with open(percorso, "rb"):
            pass
    except OSError:
        return False
    return True


def _dentro(percorso, cartella):
    try:
        return os.path.commonpath([os.path.normcase(os.path.abspath(percorso)),
                                   os.path.normcase(os.path.abspath(cartella))]) == \
            os.path.normcase(os.path.abspath(cartella))
    except ValueError:   # dischi diversi
        return False


def nuovi(destinazione, s=None, adesso=None):
    """{cartella sorgente: {rel: (dimensione, percorso)}} dei file pronti, non ancora raccolti né ignorati."""
    s = s or stato()
    out = {}
    for c in cartelle():
        sorg = c["percorso"]
        if not os.path.isdir(sorg) or _dentro(sorg, destinazione) or _dentro(destinazione, sorg):
            continue
        trovati = {}
        for radice, dirs, nomi in os.walk(sorg):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            for n in nomi:
                est = os.path.splitext(n)[1].lower()
                if est not in catalogo.VIDEO and est not in catalogo.SOTTOTITOLI:
                    continue
                p = os.path.join(radice, n)
                if p in s["ignorati"]:
                    continue
                fatto = s["fatti"].get(p)
                try:
                    dim = os.path.getsize(p)
                except OSError:
                    continue
                if fatto and fatto.get("dimensione") == dim:
                    continue
                if not _pronto(p, adesso):
                    continue
                trovati[os.path.relpath(p, sorg).replace(os.sep, "/")] = (dim, p)
        if trovati:
            out[sorg] = trovati
    return out


# --------------------------------------------------------------------------- riconoscimento
def esamina(destinazione, s=None, adesso=None):
    """Riconosce i file nuovi. Restituisce (pronti, da_controllare) come liste di voci:
    {"sorgente", "rel", "cartella", "modo", "nuovo", "destinazione", "stato", "motivo", "tipo", "dimensione"}."""
    s = s or stato()
    modi = {c["percorso"]: c.get("modo", "sposta") for c in cartelle()}
    pronti, dubbi = [], []
    for sorg, file in nuovi(destinazione, s, adesso).items():
        voci = {v["rel"]: v for v in media.verifica_nomi(sorg, list(file))}
        for rel, (dim, p) in file.items():
            v = voci.get(rel)
            base = {"sorgente": p, "rel": rel, "cartella": sorg, "modo": modi.get(sorg, "sposta"), "dimensione": dim}
            if v is None:   # non riconosciuto
                if dim >= MIN_SCONOSCIUTI and os.path.splitext(rel)[1].lower() in catalogo.VIDEO:
                    motivo = "non riconosco né una serie né un film dal nome"
                    try:
                        dentro = analisi_video.descrivi(p)
                    except Exception:
                        dentro = {}
                    if dentro.get("sembra"):
                        motivo += f" · dalle immagini sembra: {dentro['sembra']}"
                    if dentro.get("durata"):
                        motivo += f" ({_durata(dentro['durata'])})"
                    dubbi.append({**base, "nuovo": "", "destinazione": "", "stato": media.CONTROLLARE, "tipo": "altro",
                                  "motivo": motivo})
                continue
            if v["stato"] == media.ESCLUSO:
                continue
            voce = {**base, "nuovo": v["nuovo"], "tipo": v["tipo"], "stato": v["stato"], "motivo": v["motivo"],
                    "serie": v.get("serie"), "stagione": v.get("stagione"), "episodio": v.get("episodio"),
                    "destinazione": os.path.join(destinazione, *v["nuovo"].split("/"))}
            trovato = None
            if v["tipo"] == "film" and voce["stato"] == media.SICURO and v["originale"] not in catalogo.correzioni()[
                    "conferma"]:
                # un film si sposta da solo solo se TMDB lo conosce (se no «Video vacanza 2019» diventerebbe un film)
                if tmdb.attivo():
                    a = catalogo.analizza(v["originale"])
                    try:
                        trovato = tmdb.cerca_film(a.get("titolo", ""), a.get("anno"))
                    except RuntimeError:
                        trovato = None
                if not trovato:
                    voce.update(stato=media.CONTROLLARE, motivo="film non trovato online: controlla il titolo")
            if voce["stato"] == media.SICURO and not v.get("sottotitolo") and \
                    v["originale"] not in catalogo.correzioni()["conferma"]:
                motivo = controlla_contenuto(p, voce, v, trovato if v["tipo"] == "film" else None)
                if motivo:
                    voce.update(stato=media.CONTROLLARE, motivo=motivo)
            if voce["stato"] == media.SICURO and os.path.exists(voce["destinazione"]):
                if os.path.getsize(voce["destinazione"]) == dim:
                    voce["gia_presente"] = True
                else:
                    voce.update(stato=media.CONTROLLARE, motivo="c'è già un file con lo stesso nome (ma diverso)")
            (pronti if voce["stato"] == media.SICURO else dubbi).append(voce)
    return pronti, dubbi


def _durata(minuti):
    m = int(round(minuti))
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m} min"


def controlla_contenuto(percorso, voce, v, film_tmdb=None):
    """Guarda dentro il video: durata giusta? anime davvero animato? Restituisce il motivo del dubbio o ""."""
    try:
        durata = analisi_video.durata_minuti(percorso)
    except Exception:
        durata = None
    if durata is not None:
        if v["tipo"] == "episodio":
            attesa = v.get("durata_attesa")
            if attesa and (durata < attesa * 0.6 or durata > attesa * 1.7):
                return f"dura {_durata(durata)}, l'episodio ufficiale ne dura {_durata(attesa)}: forse è sbagliato o incompleto"
            if not attesa and durata < 5:
                return f"dura solo {_durata(durata)}: troppo poco per un episodio"
        else:
            attesa = None
            if film_tmdb and film_tmdb.get("id"):
                try:
                    attesa = tmdb.dettagli_film(film_tmdb["id"]).get("durata")
                except Exception:
                    attesa = None
            if attesa and durata < attesa * 0.7:
                return f"dura {_durata(durata)}, il film ufficiale ne dura {_durata(attesa)}: forse è incompleto"
            if not attesa and durata < 50:
                return f"dura solo {_durata(durata)}: non sembra un film"
    if voce["nuovo"].startswith(catalogo.CARTELLA_ANIME + "/"):
        try:
            anim = analisi_video.stima_animazione(percorso)
        except Exception:
            anim = None
        if anim is not None and anim < 0.15:
            return "va negli Anime ma le immagini sembrano riprese dal vero"
    return ""


# --------------------------------------------------------------------------- spostamento
def _stesso_disco(a, b):
    return os.path.splitdrive(os.path.abspath(a))[0].lower() == os.path.splitdrive(os.path.abspath(b))[0].lower()


def trasferisci(voce, log=print, avanzamento=None):
    """Sposta o copia un file nella destinazione. Restituisce True se è andato a buon fine."""
    da, a = voce["sorgente"], voce["destinazione"]
    if voce.get("gia_presente"):
        if voce["modo"] == "sposta":
            try:
                os.remove(da)
            except OSError:
                pass
        return True
    os.makedirs(os.path.dirname(a), exist_ok=True)
    if voce["modo"] == "sposta" and _stesso_disco(da, a):
        try:
            os.replace(da, a)
            return True
        except OSError as exc:
            log(f"  saltato ({exc.strerror or exc}): {voce['rel']}")
            return False
    libero = shutil.disk_usage(os.path.dirname(a)).free
    if libero < voce["dimensione"] + 200 * 1024 * 1024:
        log(f"  spazio finito sul disco di destinazione: {voce['rel']}")
        return False
    tmp = a + ".dd_parziale"
    try:
        with open(da, "rb") as fi, open(tmp, "wb") as fo:
            fatti = 0
            while True:
                blocco = fi.read(8 * 1024 * 1024)
                if not blocco:
                    break
                fo.write(blocco)
                fatti += len(blocco)
                if avanzamento:
                    avanzamento(fatti, voce["dimensione"])
        shutil.copystat(da, tmp)
        if os.path.getsize(tmp) != voce["dimensione"]:
            raise OSError("copia incompleta")
        os.replace(tmp, a)
    except OSError as exc:
        log(f"  saltato ({getattr(exc, 'strerror', None) or exc}): {voce['rel']}")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False
    if voce["modo"] == "sposta":
        try:
            os.remove(da)
        except OSError:
            log(f"  copiato ma l'originale è in uso, resta anche lì: {voce['rel']}")
    return True


def _pulisci_cartelle(sorg):
    """Toglie le cartelle rimaste vuote nella sorgente (non la sorgente stessa)."""
    for radice, _, _ in os.walk(sorg, topdown=False):
        if os.path.normcase(radice) == os.path.normcase(sorg):
            continue
        try:
            if not os.listdir(radice):
                os.rmdir(radice)
        except OSError:
            pass


def esegui(voci, log=print, avanzamento=None):
    """Trasferisce le voci (quelle sicure o confermate). Restituisce l'elenco di quelle riuscite."""
    s = stato()
    riuscite = []
    for i, v in enumerate(voci, 1):
        log(f"{'Sposto' if v['modo'] == 'sposta' else 'Copio'} {i} di {len(voci)}: {v['nuovo']}")
        if trasferisci(v, log, (lambda f, t, i=i: avanzamento(i, len(voci), f, t)) if avanzamento else None):
            riuscite.append(v)
            s["fatti"][v["sorgente"]] = {"dest": v["destinazione"], "dimensione": v["dimensione"],
                                         "quando": time.strftime("%Y-%m-%d %H:%M"), "modo": v["modo"]}
            s["da_controllare"].pop(v["sorgente"], None)
            s["storico"].append({"quando": time.strftime("%Y-%m-%d %H:%M"), "da": v["sorgente"],
                                 "a": v["destinazione"], "nuovo": v["nuovo"], "modo": v["modo"],
                                 "gia_presente": bool(v.get("gia_presente"))})
    for sorg in {v["cartella"] for v in riuscite if v["modo"] == "sposta"}:
        _pulisci_cartelle(sorg)
    salva_stato(s)
    return riuscite


def raccogli(destinazione, log=print, avanzamento=None, adesso=None):
    """Un giro completo: trova, riconosce, sposta quelli sicuri, ricorda quelli da controllare.
    Restituisce (riusciti, da_controllare)."""
    s = stato()
    pronti, dubbi = esamina(destinazione, s, adesso)
    for d in dubbi:
        s["da_controllare"][d["sorgente"]] = d
    # tolgo dai «da controllare» quelli che non esistono più
    s["da_controllare"] = {k: v for k, v in s["da_controllare"].items() if os.path.exists(k)}
    salva_stato(s)
    riusciti = esegui(pronti, log, avanzamento) if pronti else []
    if riusciti:
        log(f"Raccolti {len(riusciti)} file in {destinazione}.")
    return riusciti, list(stato()["da_controllare"].values())


# --------------------------------------------------------------------------- scelte sui file da controllare
def conferma(voce):
    """Va bene il nome proposto: lo sposto (e ricordo la scelta)."""
    c = catalogo.correzioni()
    c["conferma"].add(voce["rel"])
    catalogo.salva_correzioni(c)
    return esegui([voce])


def rinomina_serie(voce, nome):
    """Il nome della serie era sbagliato: lo correggo (vale anche per le prossime volte) e ricontrollo."""
    a = catalogo.analizza(voce["rel"])
    if a.get("serie"):
        c = catalogo.correzioni()
        c["serie"][catalogo.chiave(a["serie"])] = nome
        catalogo.salva_correzioni(c)


def ignora(voce):
    s = stato()
    if voce["sorgente"] not in s["ignorati"]:
        s["ignorati"].append(voce["sorgente"])
    s["da_controllare"].pop(voce["sorgente"], None)
    salva_stato(s)


def annulla(operazione):
    """Rimette a posto un'operazione dello storico (riporta il file dov'era, o toglie la copia)."""
    s = stato()
    da, a = operazione["a"], operazione["da"]
    if operazione["modo"] == "copia" or operazione.get("gia_presente"):
        if operazione["modo"] == "copia" and os.path.exists(da) and os.path.exists(a):
            os.remove(da)
    elif os.path.exists(da) and not os.path.exists(a):
        os.makedirs(os.path.dirname(a), exist_ok=True)
        shutil.move(da, a)
    s["storico"] = [o for o in s["storico"] if o != operazione]
    s["fatti"].pop(operazione["da"], None)
    if operazione["da"] not in s["ignorati"]:
        s["ignorati"].append(operazione["da"])   # se no al prossimo giro lo risposta
    salva_stato(s)
