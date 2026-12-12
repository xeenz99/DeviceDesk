"""Dopo la visione: propone di cancellare episodi e film che hai già visto, per recuperare spazio.

Da dove so che l'hai visto:
- Jellyfin (TV, telefono, browser): quando un episodio è segnato «visto» (arrivato quasi alla fine);
- i lettori del PC (VLC e MPC-HC): un file aperto di recente e non lasciato a metà. Qui non posso esserne
  sicuro, quindi te li mostro come «forse visti», senza spunta;
- a mano dalla Libreria.

Non cancello mai niente da solo: chiedo sempre. Di base i file vanno nel Cestino (si possono recuperare).
"""

import ctypes
import json
import os
import re
import time
import urllib.parse

from core import android, catalogo, media, visti

# segni di un lettore che non ha ancora finito il file
SOGLIA_GIORNI_LETTORI = 14


def _file_stato():
    return os.path.join(android.cartella_dati(), "pulizia_visti.json")


def stato():
    try:
        with open(_file_stato(), encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    s.setdefault("tieni", [])        # file che hai deciso di tenere: non te li richiedo
    s.setdefault("liberati", 0)      # byte recuperati in tutto
    s.setdefault("ultimo_avviso", 0)
    return s


def salva(s):
    with open(_file_stato(), "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)


# --------------------------------------------------------------------------- lettori del PC
def _vlc():
    """[(percorso, finito, quando)] dagli ultimi file di VLC (posizione 0 = finito o mai fermato a metà)."""
    ini = os.path.join(os.environ.get("APPDATA", ""), "vlc", "vlc-qt-interface.ini")
    try:
        quando = os.path.getmtime(ini)
        with open(ini, encoding="utf-8", errors="replace") as f:
            testo = f.read()
    except OSError:
        return []
    m = re.search(r"\[RecentsMRL\](.*?)(?:\n\[|\Z)", testo, re.S)
    if not m:
        return []
    blocco = m.group(1)
    lista = re.search(r"^list=(.*)$", blocco, re.M)
    tempi = re.search(r"^times=(.*)$", blocco, re.M)
    if not lista:
        return []
    voci = [v.strip().strip('"') for v in lista.group(1).split(",")]
    pos = [v.strip() for v in tempi.group(1).split(",")] if tempi else []
    out = []
    for i, url in enumerate(voci):
        if not url.startswith("file:///"):
            continue
        p = urllib.parse.unquote(url[8:]).replace("/", os.sep)
        try:
            finito = int(pos[i]) <= 0 if i < len(pos) else True
        except ValueError:
            finito = True
        out.append((p, finito, quando))
    return out


def _mpc():
    """[(percorso, finito, quando)] dalla cronologia di MPC-HC (posizione assente/0 = finito)."""
    try:
        import winreg
    except ImportError:
        return []
    out = []
    for radice in (r"Software\MPC-HC\MPC-HC\MediaHistory", r"Software\MPC-HC\MPC-HC\Settings"):
        try:
            chiave = winreg.OpenKey(winreg.HKEY_CURRENT_USER, radice)
        except OSError:
            continue
        sottochiavi = []
        i = 0
        while True:
            try:
                sottochiavi.append(winreg.EnumKey(chiave, i))
            except OSError:
                break
            i += 1
        for nome in sottochiavi:
            try:
                k = winreg.OpenKey(chiave, nome)
            except OSError:
                continue
            valori = {}
            j = 0
            while True:
                try:
                    n, v, _ = winreg.EnumValue(k, j)
                except OSError:
                    break
                valori[n.lower()] = v
                j += 1
            p = valori.get("filename") or valori.get("file")
            if not p or not isinstance(p, str):
                continue
            posizione = valori.get("fileposition") or valori.get("position") or 0
            try:
                finito = int(posizione) <= 0
            except (TypeError, ValueError):
                finito = False
            quando = valori.get("lastopened") or valori.get("lastupdated") or time.time()
            try:
                quando = float(quando)
            except (TypeError, ValueError):
                quando = time.time()
            out.append((p, finito, quando))
    return out


def dai_lettori():
    """{percorso normalizzato: quando} dei file finiti di recente nei lettori del PC."""
    limite = time.time() - SOGLIA_GIORNI_LETTORI * 86400
    out = {}
    for p, finito, quando in _vlc() + _mpc():
        if finito and quando >= limite:
            out[os.path.normcase(os.path.abspath(p))] = quando
    return out


# --------------------------------------------------------------------------- cosa si può cancellare
def candidati(cartella):
    """File ancora sul disco che hai già visto.
    [{"percorso", "dimensione", "serie", "stagione", "episodio", "titolo", "sicuro", "fonte"}]"""
    if not cartella or not os.path.isdir(cartella):
        return []
    s = stato()
    tieni = {os.path.normcase(p) for p in s["tieni"]}
    d = visti.carica()
    lettori = dai_lettori()
    serie, film = media.libreria(cartella)
    out = []
    for nome, stagioni in serie.items():
        gia = visti.episodi_visti(d, nome)
        for st, episodi in stagioni.items():
            for ep, p in episodi.items():
                norm = os.path.normcase(os.path.abspath(p))
                if norm in tieni or not os.path.exists(p):
                    continue
                sicuro = (st, ep) in gia
                if not sicuro and norm not in lettori:
                    continue
                out.append({"percorso": p, "dimensione": os.path.getsize(p), "serie": nome, "stagione": st,
                            "episodio": ep, "titolo": f"{nome} S{st:02d}E{ep:02d}", "sicuro": sicuro,
                            "fonte": "visto" if sicuro else "aperto con un lettore del PC: forse finito"})
    film_visti = set(d["film"])
    for titolo, anno, p in film:
        norm = os.path.normcase(os.path.abspath(p))
        if norm in tieni or not os.path.exists(p):
            continue
        sicuro = catalogo.chiave(titolo) in film_visti
        if not sicuro and norm not in lettori:
            continue
        out.append({"percorso": p, "dimensione": os.path.getsize(p), "serie": "Film", "stagione": None,
                    "episodio": None, "titolo": f"{titolo} ({anno})", "sicuro": sicuro,
                    "fonte": "visto" if sicuro else "aperto con un lettore del PC: forse finito"})
    # episodi uniti (S01E01-E02) compaiono due volte con lo stesso file
    unici = {}
    for c in out:
        unici.setdefault(c["percorso"], c)
    return sorted(unici.values(), key=lambda c: (c["serie"].lower(), c["stagione"] or 0, c["episodio"] or 0))


def da_avvisare(cartella, ogni_ore=6):
    """Candidati sicuri, se è il momento di chiedere (non più di una volta ogni qualche ora)."""
    s = stato()
    if time.time() - s.get("ultimo_avviso", 0) < ogni_ore * 3600:
        return []
    c = [x for x in candidati(cartella) if x["sicuro"]]
    if c:
        s["ultimo_avviso"] = time.time()
        salva(s)
    return c


def tieni(percorsi):
    s = stato()
    for p in percorsi:
        if p not in s["tieni"]:
            s["tieni"].append(p)
    salva(s)


# --------------------------------------------------------------------------- cancellazione
def _nel_cestino(percorsi):
    """Sposta nel Cestino di Windows (si può recuperare). True se è andato tutto bene."""
    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", ctypes.c_void_p), ("wFunc", ctypes.c_uint), ("pFrom", ctypes.c_wchar_p),
                    ("pTo", ctypes.c_wchar_p), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", ctypes.c_int),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", ctypes.c_wchar_p)]
    FO_DELETE, FOF_ALLOWUNDO, FOF_NOCONFIRMATION, FOF_SILENT, FOF_NOERRORUI = 3, 0x40, 0x10, 0x4, 0x400
    op = SHFILEOPSTRUCTW(None, FO_DELETE, "\0".join(percorsi) + "\0\0", None,
                         FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI, 0, None, None)
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted


def _compagni(percorso):
    """Sottotitoli e file collegati con lo stesso nome (Episodio.ita.srt, Episodio.nfo…)."""
    cartella = os.path.dirname(percorso)
    base = os.path.splitext(os.path.basename(percorso))[0].lower()
    out = []
    try:
        nomi = os.listdir(cartella)
    except OSError:
        return out
    for n in nomi:
        p = os.path.join(cartella, n)
        if p == percorso or not os.path.isfile(p):
            continue
        b, est = os.path.splitext(n)
        if b.lower() == base or b.lower().startswith(base + "."):
            if est.lower() in catalogo.SOTTOTITOLI or est.lower() in (".nfo", ".jpg", ".png"):
                out.append(p)
    return out


def cancella(voci, cestino=True, cartella=None, log=print):
    """Cancella i file scelti (e i loro sottotitoli). Restituisce (byte liberati, file non cancellati)."""
    liberati, falliti = 0, []
    for v in voci:
        p = v["percorso"]
        tutti = [p] + _compagni(p)
        dim = sum(os.path.getsize(x) for x in tutti if os.path.exists(x))
        try:
            if cestino and os.name == "nt":
                if not _nel_cestino(tutti):
                    raise OSError("il Cestino ha rifiutato il file (forse è aperto)")
            else:
                for x in tutti:
                    os.remove(x)
            liberati += dim
            log(f"Cancellato: {v['titolo']}")
        except OSError as exc:
            falliti.append((v, str(exc)))
            log(f"Non cancellato ({exc}): {v['titolo']}")
    if cartella:   # cartelle di stagione/serie rimaste vuote
        for radice, _, _ in os.walk(cartella, topdown=False):
            if os.path.normcase(radice) == os.path.normcase(cartella):
                continue
            try:
                if not os.listdir(radice):
                    os.rmdir(radice)
            except OSError:
                pass
    s = stato()
    s["liberati"] = s.get("liberati", 0) + liberati
    salva(s)
    return liberati, falliti


def gb(byte):
    return f"{byte / 1024 ** 3:.1f} GB" if byte >= 1024 ** 3 else f"{byte / 1024 ** 2:.0f} MB"
