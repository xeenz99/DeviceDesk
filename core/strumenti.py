"""Programmi esterni gratuiti scaricati solo quando servono, nella cartella dati di DeviceDesk.

- scrcpy (Genymobile, open source): schermo del telefono Android sul PC, comandabile con mouse e tastiera.
- FFmpeg (build «essentials» di gyan.dev): compressione dei video.
"""

import json
import os
import shutil
import subprocess
import urllib.request
import zipfile

from core import android

UA = {"User-Agent": "DeviceDesk"}
URL_SCRCPY = "https://api.github.com/repos/Genymobile/scrcpy/releases/latest"
URL_FFMPEG = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _scarica(url, destinazione, avanzamento=None):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r, open(destinazione + ".part", "wb") as f:
        totale = int(r.headers.get("Content-Length") or 0)
        letti = 0
        while True:
            blocco = r.read(1 << 20)
            if not blocco:
                break
            f.write(blocco)
            letti += len(blocco)
            if avanzamento and totale:
                avanzamento(letti / totale)
    os.replace(destinazione + ".part", destinazione)


def _trova(cartella, nome):
    for radice, _, file in os.walk(cartella):
        for f in file:
            if f.lower() == nome.lower():
                return os.path.join(radice, f)
    return None


# --------------------------------------------------------------------------- scrcpy
def cartella_scrcpy():
    return os.path.join(android.cartella_dati(), "scrcpy")


def percorso_scrcpy():
    trovato = shutil.which("scrcpy")
    if trovato:
        return trovato
    return _trova(cartella_scrcpy(), "scrcpy.exe" if os.name == "nt" else "scrcpy") \
        if os.path.isdir(cartella_scrcpy()) else None


def url_scrcpy():
    req = urllib.request.Request(URL_SCRCPY, headers=dict(UA, Accept="application/vnd.github+json"))
    with urllib.request.urlopen(req, timeout=20) as r:
        rel = json.load(r)
    asset = next((a for a in rel.get("assets", []) if "win64" in a["name"] and a["name"].endswith(".zip")), None)
    if not asset:
        raise RuntimeError("Non trovo scrcpy per Windows nell'ultima versione pubblicata.")
    return asset["browser_download_url"], rel.get("tag_name", "")


def scarica_scrcpy(log=print, avanzamento=None):
    url, versione = url_scrcpy()
    log(f"Scarico scrcpy {versione} (circa 10 MB, solo la prima volta)…")
    zip_path = os.path.join(android.cartella_dati(), "scrcpy.zip")
    _scarica(url, zip_path, avanzamento)
    shutil.rmtree(cartella_scrcpy(), ignore_errors=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(cartella_scrcpy())
    os.remove(zip_path)
    p = percorso_scrcpy()
    if not p:
        raise RuntimeError("Download di scrcpy non riuscito.")
    return p


def avvia_scrcpy(seriale, titolo="Telefono", log=print, opzioni=()):
    exe = percorso_scrcpy() or scarica_scrcpy(log)
    env = dict(os.environ)
    adb = android.percorso_adb()
    if adb:
        env["ADB"] = adb   # stesso adb di DeviceDesk: due versioni diverse si disturbano a vicenda
    cmd = [exe, "-s", seriale, "--window-title", titolo, "--stay-awake", *opzioni]
    return subprocess.Popen(cmd, cwd=os.path.dirname(exe), env=env, creationflags=NO_WINDOW,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# --------------------------------------------------------------------------- ffmpeg
def cartella_ffmpeg():
    return os.path.join(android.cartella_dati(), "ffmpeg")


def percorso_ffmpeg():
    trovato = shutil.which("ffmpeg")
    if trovato:
        return trovato
    p = os.path.join(cartella_ffmpeg(), "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    return p if os.path.exists(p) else None


def percorso_ffprobe():
    trovato = shutil.which("ffprobe")
    if trovato:
        return trovato
    p = os.path.join(cartella_ffmpeg(), "ffprobe.exe" if os.name == "nt" else "ffprobe")
    return p if os.path.exists(p) else None


def scarica_ffmpeg(log=print, avanzamento=None):
    log("Scarico FFmpeg per comprimere i video (circa 100 MB, solo la prima volta)…")
    os.makedirs(cartella_ffmpeg(), exist_ok=True)
    zip_path = os.path.join(android.cartella_dati(), "ffmpeg.zip")
    _scarica(URL_FFMPEG, zip_path, avanzamento)
    with zipfile.ZipFile(zip_path) as z:
        for nome in z.namelist():
            base = os.path.basename(nome).lower()
            if base in ("ffmpeg.exe", "ffprobe.exe"):
                with z.open(nome) as src, open(os.path.join(cartella_ffmpeg(), base), "wb") as dst:
                    shutil.copyfileobj(src, dst)
    os.remove(zip_path)
    p = percorso_ffmpeg()
    if not p:
        raise RuntimeError("Download di FFmpeg non riuscito.")
    return p
