"""Sincronizzazione di una cartella del PC verso una cartella del telefono Android (via cavo, ADB).

- Copia solo i file nuovi o di dimensione diversa.
- Ogni file viene copiato come "nome.part" e rinominato solo a copia finita:
  sul telefono compaiono solo file completi.
- Facoltativo: toglie dal telefono i file che non ci sono più sul PC (solo nella cartella sincronizzata).
"""

import collections
import json
import os
import posixpath
import subprocess
import threading
import time

from . import android, catalogo

CARTELLE_TELEFONO = ["/sdcard/Movies", "/sdcard/Download", "/sdcard/Music", "/sdcard/Documents", "/sdcard/DCIM"]
IGNORA = {"desktop.ini", "thumbs.db", ".ds_store", ".devicedesk_rinomina.json"}


def q(percorso):
    """Mette un percorso tra apici per la shell del telefono (anche con spazi e apostrofi)."""
    return "'" + percorso.replace("'", "'\\''") + "'"


# --------------------------------------------------------------------------- elenchi
def elenco_locale(cartella):
    """{percorso_relativo_con_/: (dimensione, percorso_completo)}"""
    out = {}
    for radice, _, nomi in os.walk(cartella):
        for n in nomi:
            if n.lower() in IGNORA or n.endswith(".part"):
                continue
            p = os.path.join(radice, n)
            rel = os.path.relpath(p, cartella).replace(os.sep, "/")
            try:
                out[rel] = (os.path.getsize(p), p)
            except OSError:
                pass
    return out


def elenco_remoto(seriale, cartella):
    """{percorso_relativo: dimensione} dei file nella cartella del telefono."""
    android.shell(f"mkdir -p {q(cartella)}", seriale)
    out = android.shell(f"find {q(cartella)} -type f -exec stat -c '%s %n' {{}} +", seriale, timeout=120)
    remoti = {}
    prefisso = cartella.rstrip("/") + "/"
    for riga in out.splitlines():
        dim, _, percorso = riga.strip().partition(" ")
        if not dim.isdigit() or not percorso.startswith(prefisso):
            continue
        remoti[percorso[len(prefisso):]] = int(dim)
    return remoti


def piano(locali, remoti, specchio=False, copiati_prima=()):
    """Cosa copiare e cosa togliere. Restituisce (da_copiare[rel], da_togliere[rel], file_parziali[rel]).

    Si tolgono dal telefono SOLO i file che DeviceDesk stesso aveva copiato (copiati_prima):
    i file che c'erano già sul telefono non vengono mai toccati.
    """
    da_copiare = sorted(rel for rel, (dim, _) in locali.items() if remoti.get(rel) != dim)
    parziali = sorted(rel for rel in remoti if rel.endswith(".part"))
    nostri = set(copiati_prima)
    da_togliere = sorted(rel for rel in remoti
                         if rel not in locali and rel in nostri and not rel.endswith(".part")) if specchio else []
    return da_copiare, da_togliere, parziali


def _file_registro(seriale, cartella_tel):
    nome = "".join(c if c.isalnum() else "_" for c in f"{seriale}{cartella_tel}")
    return os.path.join(android.cartella_dati(), f"sync_{nome}.json")


def copiati_prima(seriale, cartella_tel):
    try:
        with open(_file_registro(seriale, cartella_tel), encoding="utf-8") as f:
            return set(json.load(f))
    except Exception:
        return set()


def _salva_copiati(seriale, cartella_tel, insieme):
    with open(_file_registro(seriale, cartella_tel), "w", encoding="utf-8") as f:
        json.dump(sorted(insieme), f, ensure_ascii=False)


def cerca_altrove(seriale, nomi, escludi_cartella, radice="/sdcard"):
    """Cerca sul telefono (fuori dalla cartella sincronizzata) file con gli stessi nomi.

    Restituisce {nome_minuscolo: [(dimensione, percorso), ...]}. Il confronto ignora maiuscole/minuscole.
    """
    trovati = {}
    nomi = sorted({n for n in nomi if n})
    escludi = escludi_cartella.rstrip("/") + "/"
    for i in range(0, len(nomi), 40):  # a gruppi, per non fare un comando troppo lungo
        gruppo = nomi[i:i + 40]
        condizioni = " -o ".join(f"-iname {q(n)}" for n in gruppo)
        cmd = (f"find {q(radice)} -path {q(radice + '/Android')} -prune -o -type f \\( {condizioni} \\) "
               f"-exec stat -c '%s %n' {{}} + 2>/dev/null")
        for riga in android.shell(cmd, seriale, timeout=180).splitlines():
            dim, _, percorso = riga.strip().partition(" ")
            if not dim.isdigit() or percorso.startswith(escludi):
                continue
            trovati.setdefault(posixpath.basename(percorso).lower(), []).append((int(dim), percorso))
    return trovati


def filtra_gia_presenti(da_copiare, locali, altrove):
    """Divide i file da copiare in: (da_copiare, gia_presenti[(rel, percorso)], diversi[(rel, percorso)])."""
    resta, presenti, diversi = [], [], []
    for rel in da_copiare:
        dim = locali[rel][0]
        copie = altrove.get(posixpath.basename(rel).lower(), [])
        uguale = next((p for d, p in copie if d == dim), None)
        if uguale:
            presenti.append((rel, uguale))
        else:
            resta.append(rel)
            if copie:
                diversi.append((rel, copie[0][1]))
    return resta, presenti, diversi


# --------------------------------------------------------------------------- copia
def _dimensione_remota(seriale, percorso):
    out = android.shell(f"stat -c %s {q(percorso)} 2>/dev/null", seriale).strip()
    return int(out) if out.isdigit() else 0


def _push(seriale, locale, remoto, timeout):
    exe = android.percorso_adb()
    cmd = [exe, "-s", seriale, "push", locale, remoto]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=android.NO_WINDOW)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or "copia non riuscita")


def sincronizza(seriale, cartella_pc, cartella_tel, specchio=False, log=print, avanzamento=None, stop=None,
                controlla_altrove=True, ordina=False, titoli=True, ordina_pc=False, online=True, seriali_extra=None):
    """Esegue la sincronizzazione. avanzamento(dict) riceve: file, n, tot_file, byte, tot_byte, velocita.
    ordina=True: serie TV e film vengono rinominati e messi in cartelle (Serie TV/Nome/Stagione 01/…) sul telefono."""
    stop = stop or threading.Event()
    cartella_tel = cartella_tel.rstrip("/")
    log("Confronto le cartelle…")
    if ordina and ordina_pc:
        from core import media
        mappa = media.mappa_sicura(cartella_pc, list(elenco_locale(cartella_pc)), titoli)
        if any(a != b for a, b in mappa.items()):
            log("Sistemo i nomi anche nella cartella del PC…")
            catalogo.riordina_pc(cartella_pc, mappa, log)
    locali = elenco_locale(cartella_pc)
    if ordina:
        locali = catalogo.applica_a_locali(locali, titoli, cartella_pc, online)
    remoti = elenco_remoto(seriale, cartella_tel)
    tel_id = android.id_stabile(seriale)  # uguale via cavo e via Wi-Fi
    nostri = copiati_prima(tel_id, cartella_tel)
    da_copiare, da_togliere, parziali = piano(locali, remoti, specchio, nostri)

    for rel in parziali:  # copie interrotte la volta precedente
        android.shell(f"rm -f {q(cartella_tel + '/' + rel)}", seriale)

    # file già copiati da DeviceDesk con un altro nome (es. dopo aver cambiato l'ordine delle serie):
    # li rinomino sul telefono invece di ricopiarli
    vecchi = {}
    for rel, dim in remoti.items():
        if rel in nostri and rel not in locali and not rel.endswith(".part"):
            vecchi.setdefault(dim, []).append(rel)
    spostati = 0
    for rel in list(da_copiare):
        dim = locali[rel][0]
        if dim < 1024 * 1024 or not vecchi.get(dim):
            continue
        vecchio = vecchi[dim].pop(0)
        nuovo = f"{cartella_tel}/{rel}"
        android.shell(f"mkdir -p {q(posixpath.dirname(nuovo))} && mv -f {q(cartella_tel + '/' + vecchio)} {q(nuovo)}",
                      seriale)
        if _dimensione_remota(seriale, nuovo) == dim:
            da_copiare.remove(rel)
            nostri.discard(vecchio)
            nostri.add(rel)
            if vecchio in da_togliere:
                da_togliere.remove(vecchio)
            spostati += 1
            log(f"  ↪ rinominato sul telefono: {vecchio}  →  {rel}")
    if spostati:
        _salva_copiati(tel_id, cartella_tel, nostri)
        # cartelle rimaste vuote dopo gli spostamenti
        android.shell(f"find {q(cartella_tel)} -mindepth 1 -type d -empty -delete 2>/dev/null", seriale)

    if controlla_altrove and da_copiare:
        log("Controllo se questi file ci sono già da un'altra parte sul telefono…")
        altrove = cerca_altrove(seriale, [posixpath.basename(r) for r in da_copiare], cartella_tel)
        da_copiare, presenti, diversi = filtra_gia_presenti(da_copiare, locali, altrove)
        for rel, dove in presenti:
            log(f"  = già presente, non lo copio: {rel}  →  {dove}")
        for rel, dove in diversi:
            log(f"  ! {rel}: sul telefono c'è un file con lo stesso nome ma dimensione diversa "
                f"(forse incompleto): {dove}. Copio quello del PC.")

    tot_byte = sum(locali[r][0] for r in da_copiare)
    if not da_copiare and not da_togliere:
        log("Tutto già sincronizzato ✓")
        return {"copiati": 0, "tolti": 0, "byte": 0}

    log(f"Da copiare: {len(da_copiare)} file ({tot_byte / 1024**3:.2f} GB)"
        + (f" · da togliere: {len(da_togliere)}" if da_togliere else ""))
    fatti_byte, copiati, inizio = 0, 0, time.time()
    # stesso telefono collegato sia via cavo sia via Wi-Fi: due copie alla volta, una per strada
    strade = [seriale] + [s for s in (seriali_extra or []) if s and s != seriale]
    if len(strade) > 1:
        log(f"Uso insieme cavo e Wi-Fi: {len(strade)} copie alla volta.")
    coda = collections.deque(sorted(da_copiare, key=lambda r: -locali[r][0]))   # prima i più grandi
    blocco = threading.Lock()
    in_corso = {}            # rel -> (strada, percorso .part sul telefono)
    per_strada = {s: 0 for s in strade}
    tutti_finiti = threading.Event()

    def osserva():
        while not tutti_finiti.wait(1.0):
            with blocco:
                attivi = list(in_corso.items())
                base = fatti_byte
            parz = sum(_dimensione_remota(seriale, temp) for _, (_, temp) in attivi)
            tempo = max(time.time() - inizio, 0.1)
            if avanzamento and attivi:
                nomi = "  +  ".join(posixpath.basename(r) for r, _ in attivi)
                avanzamento({"file": nomi, "n": copiati + 1, "tot_file": len(da_copiare), "byte": base + parz,
                             "tot_byte": tot_byte, "velocita": (base + parz) / tempo, "strade": len(strade)})

    def lavora(strada, principale):
        nonlocal fatti_byte, copiati
        while not stop.is_set():
            with blocco:
                if not coda:
                    return
                # il cavo (più veloce) prende i file grandi, il Wi-Fi quelli piccoli
                rel = coda.popleft() if principale else coda.pop()
                finale = f"{cartella_tel}/{rel}"
                temp = finale + ".part"
                in_corso[rel] = (strada, temp)
            dim, locale = locali[rel]
            try:
                android.shell(f"mkdir -p {q(posixpath.dirname(finale))}", strada)
                _push(strada, locale, temp, timeout=max(900, dim // (1024 * 1024)))  # almeno 1 MB/s
                android.shell(f"mv -f {q(temp)} {q(finale)}", strada)
                with blocco:
                    nostri.add(rel)
                    _salva_copiati(tel_id, cartella_tel, nostri)
                    copiati += 1
                    fatti_byte += dim
                    per_strada[strada] += dim
                log(f"  ✓ {rel}" + (f"  ({'Wi-Fi' if android.e_wifi(strada) else 'cavo'})" if len(strade) > 1 else ""))
            except Exception as exc:
                try:
                    android.shell(f"rm -f {q(temp)}", strada)
                except Exception:
                    pass
                log(f"  ✗ {rel}: {exc}")
                if not principale:   # il Wi-Fi si è perso: lascio fare al cavo
                    with blocco:
                        coda.append(rel)
                        in_corso.pop(rel, None)
                    return
            finally:
                with blocco:
                    in_corso.pop(rel, None)

    t_oss = threading.Thread(target=osserva, daemon=True)
    t_oss.start()
    lavoratori = [threading.Thread(target=lavora, args=(s, k == 0), daemon=True) for k, s in enumerate(strade)]
    for t in lavoratori:
        t.start()
    for t in lavoratori:
        t.join()
    if any(coda) and not stop.is_set():   # restati in coda (es. Wi-Fi caduto mentre il cavo aveva finito)
        lavora(seriale, True)
    tutti_finiti.set()
    if stop.is_set():
        log("Sincronizzazione interrotta: alla prossima riprende da qui.")
    durata = max(time.time() - inizio, 0.1)
    if fatti_byte:
        dettaglio = ""
        if len(strade) > 1:
            dettaglio = "  ·  " + ", ".join(f"{'Wi-Fi' if android.e_wifi(s) else 'cavo'} {b / 1024**3:.2f} GB"
                                            for s, b in per_strada.items())
        log(f"Velocità media: {fatti_byte / durata / 1024**2:.0f} MB/s{dettaglio}")
    if avanzamento:
        avanzamento({"file": "", "n": copiati, "tot_file": len(da_copiare), "byte": fatti_byte, "tot_byte": tot_byte,
                     "velocita": fatti_byte / durata})

    tolti = 0
    for rel in da_togliere if not stop.is_set() else []:
        android.shell(f"rm -f {q(cartella_tel + '/' + rel)}", seriale)
        nostri.discard(rel)
        tolti += 1
        log(f"  – tolto dal telefono: {rel}")
    _salva_copiati(tel_id, cartella_tel, nostri)

    # avvisa Android (galleria, VLC…) che ci sono file nuovi
    android.shell(f"am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d {q('file://' + cartella_tel)}",
                  seriale)
    android.shell("content call --method scan_volume --uri content://media --arg external_primary", seriale)
    log(f"Sincronizzazione completata: {copiati} copiati, {tolti} tolti.")
    return {"copiati": copiati, "tolti": tolti, "byte": fatti_byte}


def altre_strade(seriale):
    """Seriali dello stesso telefono collegato anche in un altro modo (cavo e Wi-Fi insieme)."""
    try:
        id_tel = android.id_stabile(seriale)
        return [d["seriale"] for d in android.dispositivi() if d["stato"] == "device" and d["seriale"] != seriale
                and android.id_stabile(d["seriale"]) == id_tel]
    except Exception:
        return []


# --------------------------------------------------------------------------- cartelle del telefono
def sottocartelle(seriale, percorso):
    """Nomi delle cartelle dentro «percorso» sul telefono (senza quelle nascoste)."""
    base = percorso.rstrip("/") + "/"   # la barra finale fa seguire il collegamento /sdcard
    out = android.shell(f"find {q(base)} -mindepth 1 -maxdepth 1 -type d 2>/dev/null", seriale, timeout=30)
    nomi = {posixpath.basename(r.strip().rstrip("/")) for r in out.splitlines() if r.strip()}
    return sorted((n for n in nomi if n and not n.startswith(".")), key=str.lower)


def crea_cartella(seriale, percorso):
    android.shell(f"mkdir -p {q(percorso)}", seriale)


# --------------------------------------------------------------------------- impostazioni salvate
def _file_impostazioni():
    return os.path.join(android.cartella_dati(), "sincronizza.json")


def carica_impostazioni():
    try:
        with open(_file_impostazioni(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"cartella_pc": "", "cartella_tel": "/sdcard/Movies/DeviceDesk", "specchio": False, "auto": False,
                "wifi": []}


def salva_impostazioni(dati):
    with open(_file_impostazioni(), "w", encoding="utf-8") as f:
        json.dump(dati, f, indent=2, ensure_ascii=False)


def firma_cartella(cartella):
    """Cambia quando nella cartella del PC si aggiunge, toglie o modifica un file."""
    return hash(tuple(sorted((rel, d) for rel, (d, _) in elenco_locale(cartella).items())))
