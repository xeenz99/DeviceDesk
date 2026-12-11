"""Pulizia della memoria direttamente sul telefono Android, senza passare le foto sul PC.

Legge l'elenco dei file con ADB, trova doppioni (stessa dimensione e stesso MD5 calcolato sul telefono),
screenshot, registrazioni dello schermo, video molto grandi, download vecchi, media inviati di WhatsApp,
il cestino della Galleria e le miniature in cache. Niente viene cancellato senza conferma.
"""

import posixpath
import time

from core import android
from core.sincronizza import q

WA = "/sdcard/Android/media/com.whatsapp/WhatsApp/Media"
RADICI = ["/sdcard/DCIM", "/sdcard/Pictures", "/sdcard/Movies", "/sdcard/Download", "/sdcard/Documents",
          "/sdcard/Recordings", WA]
FOTO = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".dng", ".bmp"}
VIDEO = {".mp4", ".mov", ".3gp", ".mkv", ".webm", ".avi", ".m4v"}

# (chiave, titolo, spiegazione, selezionata_di_default)
CATEGORIE = [
    ("doppioni", "Doppioni", "Copie identiche dello stesso file: ne resta una.", True),
    ("miniature", "Miniature in cache", "Anteprime create dalla Galleria: si rigenerano da sole.", True),
    ("cestino", "Cestino della Galleria", "File già eliminati che occupano ancora spazio.", False),
    ("screenshot", "Screenshot", "Catture dello schermo.", False),
    ("registrazioni", "Registrazioni dello schermo", "Video dello schermo del telefono.", False),
    ("wa_inviati", "WhatsApp: media inviati", "Copie di foto e video che hai mandato tu (l'originale è in Galleria).", False),
    ("wa_video", "WhatsApp: video ricevuti", "Video arrivati nelle chat, spesso inoltri.", False),
    ("download_vecchi", "Download vecchi", "File nella cartella Download da più di 6 mesi.", False),
    ("video_grandi", "Video molto grandi", "Video oltre 300 MB: controlla se ti servono ancora.", False),
]
TITOLI = {k: t for k, t, _, _ in CATEGORIE}


def _est(p):
    return posixpath.splitext(p)[1].lower()


def elenco(seriale, log=print):
    """[{"p": percorso, "dim": byte, "mt": epoch}]"""
    esistenti = [r for r in RADICI if android.shell(f"[ -d {q(r)} ] && echo si", seriale).strip() == "si"]
    file = []
    for r in esistenti:
        log(f"Leggo {r}…")
        out = android.shell(f"find {q(r)} -type f -exec stat -c '%s %Y %n' {{}} + 2>/dev/null", seriale, timeout=300)
        for riga in out.splitlines():
            parti = riga.strip().split(" ", 2)
            if len(parti) == 3 and parti[0].isdigit() and parti[1].isdigit():
                file.append({"p": parti[2], "dim": int(parti[0]), "mt": int(parti[1])})
    return file


def md5_remoti(seriale, percorsi):
    """{percorso: md5} calcolati sul telefono, a gruppi."""
    out = {}
    for i in range(0, len(percorsi), 30):
        gruppo = percorsi[i:i + 30]
        testo = android.shell("md5sum " + " ".join(q(p) for p in gruppo) + " 2>/dev/null", seriale, timeout=600)
        for riga in testo.splitlines():
            h, _, p = riga.strip().partition(" ")
            p = p.strip().lstrip("*").strip()
            if len(h) == 32:
                out[p] = h
    return out


def preferito(percorsi):
    """Fra copie identiche tiene quella nella fotocamera, poi quella col nome più corto (senza «(1)»)."""
    def voto(p):
        return (0 if "/DCIM/Camera/" in p else 1 if "/DCIM/" in p else 2, "(" in posixpath.basename(p), len(p), p)
    return min(percorsi, key=voto)


def classifica(file, md5=None, adesso=None):
    """{categoria: [file]}; nei doppioni ogni file ha "tieni" = percorso della copia che resta."""
    adesso = adesso or time.time()
    cat = {k: [] for k, *_ in CATEGORIE}
    per_dim = {}
    for f in file:
        p, pl, e = f["p"], f["p"].lower(), _est(f["p"])
        if "/.thumbnails/" in pl:
            cat["miniature"].append(f)
            continue
        if posixpath.basename(p).startswith(".trashed-") or "/.trash" in pl:
            cat["cestino"].append(f)
            continue
        if "/screenshots/" in pl or "/screenshot" in pl and e in FOTO:
            cat["screenshot"].append(f)
        elif "/screen recordings/" in pl or "screenrecord" in pl or "/screenrecorder/" in pl:
            cat["registrazioni"].append(f)
        if pl.startswith(WA.lower()):
            if "/sent/" in pl or pl.endswith("/sent"):
                cat["wa_inviati"].append(f)
            elif "/whatsapp video/" in pl:
                cat["wa_video"].append(f)
        if pl.startswith("/sdcard/download/") and adesso - f["mt"] > 180 * 86400:
            cat["download_vecchi"].append(f)
        if e in VIDEO and f["dim"] > 300 * 1024 * 1024:
            cat["video_grandi"].append(f)
        if f["dim"] >= 10 * 1024:
            per_dim.setdefault(f["dim"], []).append(f)
    if md5:
        for gruppo in per_dim.values():
            if len(gruppo) < 2:
                continue
            per_hash = {}
            for f in gruppo:
                if md5.get(f["p"]):
                    per_hash.setdefault(md5[f["p"]], []).append(f)
            for copie in per_hash.values():
                if len(copie) < 2:
                    continue
                resta = preferito([c["p"] for c in copie])
                for c in copie:
                    if c["p"] != resta:
                        cat["doppioni"].append(dict(c, tieni=resta))
    return cat


def candidati_doppioni(file):
    """Percorsi che hanno almeno un altro file della stessa dimensione (gli unici su cui calcolare l'MD5)."""
    per_dim = {}
    for f in file:
        if f["dim"] >= 10 * 1024 and "/.thumbnails/" not in f["p"].lower():
            per_dim.setdefault(f["dim"], []).append(f["p"])
    return [p for g in per_dim.values() if len(g) > 1 for p in g]


def analizza(seriale, log=print, stop=None):
    file = elenco(seriale, log)
    cand = candidati_doppioni(file)
    md5 = {}
    if cand and not (stop is not None and stop.is_set()):
        log(f"Confronto {len(cand)} file che potrebbero essere doppioni…")
        md5 = md5_remoti(seriale, cand)
    return classifica(file, md5), sum(f["dim"] for f in file), len(file)


def elimina(seriale, percorsi, log=print):
    """Cancella i file indicati dal telefono e aggiorna la Galleria. Restituisce quanti ne ha tolti."""
    tolti = 0
    for i in range(0, len(percorsi), 40):
        gruppo = percorsi[i:i + 40]
        android.shell("rm -f " + " ".join(q(p) for p in gruppo), seriale, timeout=120)
        rimasti = android.shell("for f in " + " ".join(q(p) for p in gruppo) + '; do [ -e "$f" ] && echo x; done',
                                seriale).count("x")
        tolti += len(gruppo) - rimasti
        log(f"Eliminati {tolti} file su {len(percorsi)}…")
    android.shell("content call --method scan_volume --uri content://media --arg external_primary", seriale, timeout=120)
    return tolti


def copia_e_elimina(seriale, percorsi, cartella_pc, log=print):
    """Prima copia sul PC (mantenendo le cartelle), poi elimina dal telefono solo i file copiati bene."""
    import os
    copiati = []
    for i, p in enumerate(percorsi, 1):
        rel = p[len("/sdcard/"):] if p.startswith("/sdcard/") else p.lstrip("/")
        locale = os.path.join(cartella_pc, *rel.split("/"))
        os.makedirs(os.path.dirname(locale), exist_ok=True)
        android.adb("pull", "-a", p, locale, seriale=seriale, timeout=3600)
        dim = android.shell(f"stat -c %s {q(p)}", seriale).strip()
        if os.path.exists(locale) and dim.isdigit() and os.path.getsize(locale) == int(dim):
            copiati.append(p)
        if i % 20 == 0:
            log(f"Copiati sul PC {i} file su {len(percorsi)}…")
    return elimina(seriale, copiati, log) if copiati else 0, len(copiati)


def anteprima(seriale, percorso, cartella_tmp):
    """Copia un singolo file in una cartella temporanea per guardarlo."""
    import os
    os.makedirs(cartella_tmp, exist_ok=True)
    locale = os.path.join(cartella_tmp, posixpath.basename(percorso))
    android.adb("pull", percorso, locale, seriale=seriale, timeout=600)
    return locale
