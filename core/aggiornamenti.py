"""Controllo e installazione degli aggiornamenti da GitHub Releases.

- Programma installato (.exe): scarica l'installer della nuova versione e lo avvia in modalità silenziosa;
  l'installer sostituisce i file e riapre DeviceDesk.
- Programma avviato da Python (prova_subito.bat): scarica il codice della nuova versione e sostituisce i file
  del programma (config e dati restano), poi lo riavvia.
"""

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

from . import android
from .versione import REPO, VERSIONE

UA = {"User-Agent": "DeviceDesk-updater", "Accept": "application/vnd.github+json"}
NON_TOCCARE = {"config.json", "devicedesk.log"}


def repo():
    try:
        with open(os.path.join(android.cartella_dati(), "aggiornamenti.json"), encoding="utf-8") as f:
            return json.load(f).get("repo") or REPO
    except Exception:
        return REPO


def imposta_repo(nome):
    with open(os.path.join(android.cartella_dati(), "aggiornamenti.json"), "w", encoding="utf-8") as f:
        json.dump({"repo": nome.strip()}, f)


def numero(v):
    """'v1.10.2' -> (1, 10, 2): confronto corretto anche con numeri a due cifre."""
    return tuple(int(x) for x in re.findall(r"\d+", v or "")[:3]) or (0,)


def installato():
    return getattr(sys, "frozen", False)


def controlla(timeout=10):
    """None se non c'è niente di nuovo, altrimenti un dizionario con versione, novità e link."""
    r = repo()
    if not r:
        raise RuntimeError("Repository degli aggiornamenti non impostato.")
    req = urllib.request.Request(f"https://api.github.com/repos/{r}/releases/latest", headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        rel = json.loads(resp.read().decode())
    nuova = rel.get("tag_name", "")
    if numero(nuova) <= numero(VERSIONE):
        return None
    setup = next((a for a in rel.get("assets", []) if a.get("name", "").lower().endswith(".exe")), None)
    return {"versione": nuova.lstrip("vV"), "novita": (rel.get("body") or "").strip(),
            "installer": setup and setup["browser_download_url"], "dimensione": setup and setup.get("size"),
            "codice": rel.get("zipball_url")}


def _scarica(url, avanzamento=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=60) as r:
        tot = int(r.headers.get("Content-Length") or 0)
        buf, letti = io.BytesIO(), 0
        while True:
            blocco = r.read(256 * 1024)
            if not blocco:
                break
            buf.write(blocco)
            letti += len(blocco)
            if avanzamento and tot:
                avanzamento(letti / tot)
    return buf.getvalue()


def installa(info, avanzamento=None, log=print):
    """Scarica e installa. Restituisce il comando da lanciare dopo aver chiuso DeviceDesk."""
    if installato():
        if not info.get("installer"):
            raise RuntimeError("In questa versione manca l'installer: riprova più tardi.")
        log(f"Scarico DeviceDesk {info['versione']}…")
        dati = _scarica(info["installer"], avanzamento)
        percorso = os.path.join(tempfile.gettempdir(), f"DeviceDesk_Setup_{info['versione']}.exe")
        with open(percorso, "wb") as f:
            f.write(dati)
        return [percorso, "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"]

    # versione da sorgente: sostituisco i file del programma
    log(f"Scarico il codice di DeviceDesk {info['versione']}…")
    dati = _scarica(info["codice"], avanzamento)
    cartella = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        nomi = z.namelist()
        radice = nomi[0].split("/")[0] + "/"  # GitHub mette tutto dentro "proprietario-repo-hash/"
        for n in nomi:
            rel = n[len(radice):]
            if not rel or n.endswith("/") or os.path.basename(rel) in NON_TOCCARE or rel.startswith((".git/", "dist/", "build/")):
                continue
            dest = os.path.join(cartella, *rel.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with z.open(n) as src, open(dest + ".nuovo", "wb") as out:
                shutil.copyfileobj(src, out)
            os.replace(dest + ".nuovo", dest)
    log("File aggiornati.")
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    return [pyw, os.path.join(cartella, "DeviceDesk.py")]


def avvia_e_chiudi(comando):
    """Avvia l'installer (o il programma aggiornato) e chiude questa copia di DeviceDesk."""
    subprocess.Popen(comando, close_fds=True)
    os._exit(0)
