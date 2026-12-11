"""Conversione dei formati per liberare spazio senza cancellare niente di importante.

- Foto HEIC/HEIF (iPhone) → JPG, mantenendo data di scatto ed EXIF.
- Video → MP4 compresso (H.265 più piccolo, oppure H.264 più compatibile) con FFmpeg; se c'è una scheda
  NVIDIA usa il suo codificatore (molto più veloce). Il nuovo file si tiene solo se è davvero più piccolo.
Gli originali, se richiesto, vanno nel Cestino di Windows (recuperabili).
"""

import json
import os
import re
import subprocess

from core import strumenti

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
HEIC = {".heic", ".heif"}
VIDEO = {".mp4", ".mov", ".m4v", ".3gp", ".avi", ".mkv", ".wmv", ".mts", ".m2ts"}


def trova(cartella, estensioni, sottocartelle=True):
    out = []
    for radice, cartelle, file in os.walk(cartella):
        for f in file:
            if os.path.splitext(f)[1].lower() in estensioni:
                out.append(os.path.join(radice, f))
        if not sottocartelle:
            break
    return sorted(out)


def nome_uscita(percorso, cartella_uscita, estensione, sorgente):
    if cartella_uscita:
        rel = os.path.relpath(os.path.dirname(percorso), sorgente)
        cartella = os.path.normpath(os.path.join(cartella_uscita, rel))
    else:
        cartella = os.path.dirname(percorso)
    base = os.path.splitext(os.path.basename(percorso))[0]
    candidato = os.path.join(cartella, base + estensione)
    i = 1
    while os.path.exists(candidato) and os.path.normcase(candidato) != os.path.normcase(percorso):
        candidato = os.path.join(cartella, f"{base} ({i}){estensione}")
        i += 1
    if os.path.normcase(candidato) == os.path.normcase(percorso):
        candidato = os.path.join(cartella, f"{base} (compresso){estensione}")
    return candidato


# --------------------------------------------------------------------------- foto
def heic_in_jpg(percorso, uscita, qualita=92):
    from PIL import Image, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
    except Exception as exc:
        raise RuntimeError("Supporto HEIC non disponibile") from exc
    os.makedirs(os.path.dirname(uscita), exist_ok=True)
    with Image.open(percorso) as im:
        exif = im.getexif()
        im2 = ImageOps.exif_transpose(im).convert("RGB")
        if exif:
            exif[0x0112] = 1  # orientamento già applicato
        im2.save(uscita, "JPEG", quality=qualita, exif=exif.tobytes() if exif else b"", optimize=False)
    st = os.stat(percorso)
    os.utime(uscita, (st.st_atime, st.st_mtime))
    return os.path.getsize(uscita)


# --------------------------------------------------------------------------- video
def durata(percorso):
    exe = strumenti.percorso_ffprobe()
    if not exe:
        return None
    r = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "json", percorso],
                       capture_output=True, text=True, timeout=60, creationflags=NO_WINDOW)
    try:
        return float(json.loads(r.stdout)["format"]["duration"])
    except Exception:
        return None


def ha_nvenc():
    exe = strumenti.percorso_ffmpeg()
    if not exe:
        return False
    r = subprocess.run([exe, "-hide_banner", "-f", "lavfi", "-i", "color=black:s=256x256:d=0.2",
                        "-c:v", "hevc_nvenc", "-f", "null", "-"], capture_output=True, text=True, timeout=60,
                       creationflags=NO_WINDOW)
    return r.returncode == 0


def argomenti_video(formato, nvenc):
    """formato: "h265" (più piccolo) o "h264" (più compatibile)."""
    if formato == "h265":
        v = ["-c:v", "hevc_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "28", "-b:v", "0"] if nvenc else \
            ["-c:v", "libx265", "-preset", "medium", "-crf", "26"]
        v += ["-tag:v", "hvc1"]
    else:
        v = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "25", "-b:v", "0"] if nvenc else \
            ["-c:v", "libx264", "-preset", "medium", "-crf", "23"]
    return v + ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-map_metadata", "0",
                "-movflags", "+faststart+use_metadata_tags"]


RE_TEMPO = re.compile(r"out_time_ms=(\d+)")


def comprimi_video(percorso, uscita, formato="h265", nvenc=False, avanzamento=None, stop=None):
    """Restituisce la dimensione del nuovo file, oppure None se non conveniva (nuovo file scartato)."""
    exe = strumenti.percorso_ffmpeg()
    if not exe:
        raise RuntimeError("FFmpeg non presente")
    os.makedirs(os.path.dirname(uscita), exist_ok=True)
    tot = durata(percorso) or 0
    temporaneo = uscita + ".part.mp4"
    cmd = [exe, "-hide_banner", "-y", "-i", percorso, *argomenti_video(formato, nvenc),
           "-progress", "pipe:1", "-nostats", temporaneo]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, creationflags=NO_WINDOW)
    for riga in p.stdout:
        if stop is not None and stop.is_set():
            p.kill()
            break
        m = RE_TEMPO.search(riga)
        if m and tot and avanzamento:
            avanzamento(min(1.0, int(m.group(1)) / 1e6 / tot))
    p.wait()
    if p.returncode != 0 or not os.path.exists(temporaneo):
        if os.path.exists(temporaneo):
            os.remove(temporaneo)
        if stop is not None and stop.is_set():
            return None
        raise RuntimeError("compressione non riuscita")
    nuovo, vecchio = os.path.getsize(temporaneo), os.path.getsize(percorso)
    if nuovo > vecchio * 0.9:
        os.remove(temporaneo)
        return None
    os.replace(temporaneo, uscita)
    st = os.stat(percorso)
    os.utime(uscita, (st.st_atime, st.st_mtime))
    return nuovo
