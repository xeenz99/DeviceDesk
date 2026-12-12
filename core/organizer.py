"""
Motore del riordino: cataloga foto e video, trova doppioni e video inutili.

Cosa fa:
  1. Legge tutte le foto e i video della cartella scelta (anche le sottocartelle).
  2. Li sposta in  <destinazione>/Foto/<anno>/<mese>  in base alla data di scatto.
  3. Separa in cartelle "da controllare":
       _DA_CONTROLLARE/Doppioni_esatti     copie identiche dello stesso file
       _DA_CONTROLLARE/Foto_simili         scatti quasi uguali (raffiche, ripetuti)
       _DA_CONTROLLARE/Video_brevi         video sotto i secondi impostati (spesso accidentali)
       _DA_CONTROLLARE/LivePhoto_video     i mini-video delle Live Photo dell'iPhone
     e mette gli screenshot in  <destinazione>/Screenshot/<anno>.
  4. Crea un report (report.html) e un registro (registro_spostamenti.csv)
     che permette di ANNULLARE tutto con un clic.

Non cancella mai niente: decidi tu cosa eliminare dalle cartelle "da controllare".

Requisiti (una volta sola, nel Prompt dei comandi):
    pip install pillow pillow-heif
(pillow-heif serve per le foto HEIC dell'iPhone; senza, quelle vengono solo spostate
per data del file e non confrontate come "simili".)
"""

import csv
import datetime as dt
import hashlib
import html
import os
import re
import shutil
import struct
import threading

try:
    from PIL import Image, ImageOps
except ImportError:
    Image = None

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIC_OK = True
except Exception:
    HEIC_OK = False

FOTO_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".dng", ".gif", ".bmp"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".3gp", ".avi", ".mkv"}
MESI = ["01 Gennaio", "02 Febbraio", "03 Marzo", "04 Aprile", "05 Maggio", "06 Giugno",
        "07 Luglio", "08 Agosto", "09 Settembre", "10 Ottobre", "11 Novembre", "12 Dicembre"]
CARTELLA_CONTROLLO = "_DA_CONTROLLARE"
REGISTRO = "registro_spostamenti.csv"


# =========================================================================== date
RE_DATA_NOME = re.compile(r"(20\d{2}|19\d{2})[-_]?(\d{2})[-_]?(\d{2})[-_ T]?(\d{2})?[-_.]?(\d{2})?[-_.]?(\d{2})?")


def data_da_exif(path):
    if Image is None:
        return None
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            valore = None
            try:
                valore = exif.get_ifd(0x8769).get(36867)  # DateTimeOriginal
            except Exception:
                pass
            valore = valore or exif.get(306)              # DateTime
        if valore:
            return dt.datetime.strptime(str(valore).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except Exception:
        return None
    return None


def data_da_nome(nome):
    m = RE_DATA_NOME.search(nome)
    if not m:
        return None
    try:
        a, me, g = int(m.group(1)), int(m.group(2)), int(m.group(3))
        h, mi, s = (int(x) if x else 0 for x in m.group(4, 5, 6))
        d = dt.datetime(a, me, g, h, mi, s)
        return d if dt.datetime(2000, 1, 1) <= d <= dt.datetime.now() + dt.timedelta(days=1) else None
    except ValueError:
        return None


def data_scatto(path, tipo):
    if tipo == "foto":
        d = data_da_exif(path) or data_da_nome(os.path.basename(path))
    else:  # nei video la data nel nome è più affidabile di quella interna
        d = data_da_nome(os.path.basename(path)) or data_video(path)
    if not d:
        st = os.stat(path)
        d = dt.datetime.fromtimestamp(min(st.st_mtime, getattr(st, "st_ctime", st.st_mtime)))
    return d


# =========================================================================== video (mp4/mov)
def _atomi(f, fine):
    while f.tell() < fine - 8:
        inizio = f.tell()
        testa = f.read(8)
        if len(testa) < 8:
            return
        dim, tipo = struct.unpack(">I4s", testa)
        if dim == 1:
            dim = struct.unpack(">Q", f.read(8))[0]
        elif dim == 0:
            dim = fine - inizio
        if dim < 8:
            return
        yield tipo, inizio, dim
        f.seek(inizio + dim)


def _mvhd(path):
    """Legge durata (secondi) e data di creazione dall'intestazione MP4/MOV."""
    try:
        with open(path, "rb") as f:
            fine = os.fstat(f.fileno()).st_size
            for tipo, inizio, dim in _atomi(f, fine):
                if tipo != b"moov":
                    continue
                f.seek(inizio + 8)
                for t2, i2, d2 in _atomi(f, inizio + dim):
                    if t2 != b"mvhd":
                        continue
                    f.seek(i2 + 8)
                    versione = f.read(1)[0]
                    f.read(3)
                    if versione == 1:
                        creato, _, scala, durata = struct.unpack(">QQIQ", f.read(28))
                    else:
                        creato, _, scala, durata = struct.unpack(">IIII", f.read(16))
                    secondi = durata / scala if scala else None
                    data = None
                    if creato > 0:
                        data = dt.datetime(1904, 1, 1) + dt.timedelta(seconds=creato)
                        if not (dt.datetime(2000, 1, 1) <= data <= dt.datetime.now() + dt.timedelta(days=1)):
                            data = None
                    return secondi, data
    except Exception:
        pass
    return None, None


def durata_video(path):
    return _mvhd(path)[0]


def data_video(path):
    return _mvhd(path)[1]


# =========================================================================== confronti
def hash_file(path, blocco=1 << 20):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            b = f.read(blocco)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def dhash(path):
    """Impronta visiva a 64 bit: foto quasi uguali hanno impronte vicine."""
    if Image is None:
        return None
    try:
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            risoluzione = im.size[0] * im.size[1]
            g = im.convert("L").resize((9, 8), Image.LANCZOS)
            px = list(g.getdata())
    except Exception:
        return None
    bit = 0
    for r in range(8):
        for c in range(8):
            bit = (bit << 1) | (px[r * 9 + c] > px[r * 9 + c + 1])
    return bit, risoluzione


def analisi_immagine(path):
    """Impronta visiva, risoluzione e indicatori di qualità, aprendo la foto una volta sola."""
    if Image is None:
        return None
    from PIL import ImageFilter, ImageStat
    try:
        with Image.open(path) as im:
            fotocamera = bool(im.getexif().get(271))  # 271 = marca della fotocamera
            formato = (im.format or "").upper()
            im = ImageOps.exif_transpose(im)
            pixel = im.size[0] * im.size[1]
            larghezza, altezza = im.size
            g = im.convert("L")
        g.thumbnail((512, 512))
        piccola = g.resize((9, 8), Image.LANCZOS)
        px = list(piccola.getdata())
        st = ImageStat.Stat(g)
        lap = g.filter(ImageFilter.Kernel((3, 3), [0, 1, 0, 1, -4, 1, 0, 1, 0], scale=1, offset=128))
        bordo = (3, 3, max(4, g.width - 3), max(4, g.height - 3))
        nitidezza = ImageStat.Stat(lap.crop(bordo)).stddev[0]
        gx = g.filter(ImageFilter.Kernel((3, 3), [-1, 0, 1, -2, 0, 2, -1, 0, 1], scale=1, offset=128)).crop(bordo)
        gy = g.filter(ImageFilter.Kernel((3, 3), [-1, -2, -1, 0, 0, 0, 1, 2, 1], scale=1, offset=128)).crop(bordo)
        sx, sy = ImageStat.Stat(gx).stddev[0], ImageStat.Stat(gy).stddev[0]
        # il mosso cancella i dettagli in una sola direzione: energia molto diversa tra orizzontale e verticale
        anisotropia = (max(sx, sy) / max(min(sx, sy), 0.1)) ** 2
    except Exception:
        return None
    bit = 0
    for r in range(8):
        for c in range(8):
            bit = (bit << 1) | (px[r * 9 + c] > px[r * 9 + c + 1])
    return {"dhash": bit, "pixel": pixel, "luminosita": st.mean[0], "contrasto": st.stddev[0],
            "nitidezza": nitidezza, "anisotropia": anisotropia, "fotocamera": fotocamera,
            "larghezza": larghezza, "altezza": altezza, "formato": formato}


LARGHEZZE_SCHERMO = {720, 750, 828, 1080, 1125, 1170, 1179, 1206, 1242, 1260, 1284, 1290, 1320, 1440}


def sembra_screenshot(x):
    """Screenshot senza «Screenshot» nel nome: PNG/WebP senza dati fotocamera, con le proporzioni di uno schermo
    di telefono e una larghezza tipica dei telefoni."""
    if x.get("fotocamera") or x.get("formato") not in ("PNG", "WEBP") or not x.get("larghezza"):
        return False
    w, h = sorted((x["larghezza"], x["altezza"]))
    return w in LARGHEZZE_SCHERMO and 1.75 <= h / w <= 2.4


def e_cache(path):
    """Miniature della Galleria e file nel cestino del telefono, copiati insieme alle foto."""
    p = path.lower().replace("\\", "/")
    n = os.path.basename(p)
    return "/.thumbnails/" in p or "/.trash" in p or n.startswith(".trashed-") or n.startswith("._") or \
        n == "thumbs.db"


APP_RICEVUTE = ("whatsapp", "telegram", "instagram", "messenger", "snapchat", "facebook", "tiktok",
                "download", "signal", "weixin", "wechat")


def ricevuta(path):
    p = path.lower().replace("\\", "/")
    return any(a in p for a in APP_RICEVUTE)


def e_registrazione_schermo(path):
    n = os.path.basename(path).lower()
    return any(k in n for k in ("screen_recording", "screenrecording", "screen recording",
                                "registrazione schermo", "rpreplay", "screenrecorder"))


def distanza(a, b):
    return bin(a ^ b).count("1")


# =========================================================================== analisi
def tipo_file(nome):
    ext = os.path.splitext(nome)[1].lower()
    return "foto" if ext in FOTO_EXT else "video" if ext in VIDEO_EXT else None


def e_screenshot(path):
    n = os.path.basename(path).lower()
    return "screenshot" in n or "screen_shot" in n or "schermata" in n or \
        os.sep + "screenshots" + os.sep in path.lower()


RE_COPIA = re.compile(r"\(\d+\)|\bcopia\b|\bcopy\b|[-_ ]\d{1,2}$", re.I)


def punteggio_copia(x):
    """Più basso = più probabile che sia l'originale."""
    nome = os.path.splitext(os.path.basename(x["path"]))[0]
    return (bool(RE_COPIA.search(nome)), data_da_nome(nome) is None, x["path"].count(os.sep), x["path"])


def nome_libero(cartella, nome):
    base, ext = os.path.splitext(nome)
    cand, i = os.path.join(cartella, nome), 1
    while os.path.exists(cand):
        cand = os.path.join(cartella, f"{base}_{i}{ext}")
        i += 1
    return cand


TUTTE = ("Doppioni_esatti", "Foto_simili", "Miniature_cache", "Video_brevi", "LivePhoto_video", "Screenshot",
         "Sfocate", "Mosse", "Scure_o_vuote", "Bassa_qualita", "Ricevute", "Registrazioni_schermo", "Video_ricevuti")


def analizza(sorgente, destinazione, secondi_minimi=3, soglia_simili=5, log=print, stop=None, cerca=None):
    """Restituisce l'elenco delle operazioni previste, senza spostare nulla.

    cerca: insieme delle categorie da cercare (None = tutte).
    """
    stop = stop or threading.Event()
    cerca = set(TUTTE if cerca is None else cerca)
    log("Cerco foto e video…")
    file = []
    # Se la cartella finale è dentro quella da analizzare, salto le cartelle già ordinate da DeviceDesk.
    # Se invece è la STESSA cartella, analizzo tutto: altrimenti le foto già ordinate in «Foto/anno/mese»
    # verrebbero ignorate e l'analisi troverebbe 0 file.
    stessa = os.path.normcase(os.path.abspath(sorgente)) == os.path.normcase(os.path.abspath(destinazione))
    escludi = set() if stessa else {os.path.normcase(os.path.abspath(os.path.join(destinazione, x)))
                                    for x in ("Foto", "Screenshot", CARTELLA_CONTROLLO)}
    for radice, cartelle, nomi in os.walk(sorgente):
        cartelle[:] = [c for c in cartelle if os.path.normcase(os.path.abspath(os.path.join(radice, c))) not in escludi]
        for n in nomi:
            t = tipo_file(n)
            p = os.path.join(radice, n)
            if t or (e_cache(p) and n.lower() != "thumbs.db"):
                file.append((p, t or "foto"))
    log(f"Trovati {len(file)} file. Leggo date e dimensioni…")

    info = []
    for i, (p, t) in enumerate(file):
        if stop.is_set():
            return []
        if i % 200 == 0 and i:
            log(f"  letti {i}/{len(file)}")
        try:
            dim = os.path.getsize(p)
        except OSError:
            continue
        info.append({"path": p, "tipo": t, "dim": dim, "data": data_scatto(p, t), "motivo": ""})

    # ---- miniature e cestino della Galleria: spazio sprecato, non sono foto vere
    for x in info:
        if e_cache(x["path"]):
            x["motivo"] = "Miniature_cache" if "Miniature_cache" in cerca else "_ignora"

    # ---- doppioni esatti: stessa dimensione -> stesso hash
    log("Cerco i doppioni esatti…" if "Doppioni_esatti" in cerca else "Doppioni: esclusi dalla ricerca.")
    per_dim = {}
    for x in info if "Doppioni_esatti" in cerca else []:
        if not x["motivo"]:
            per_dim.setdefault(x["dim"], []).append(x)
    for gruppo in per_dim.values():
        if len(gruppo) < 2:
            continue
        per_hash = {}
        for x in gruppo:
            if stop.is_set():
                return []
            try:
                per_hash.setdefault(hash_file(x["path"]), []).append(x)
            except OSError:
                pass
        for copie in per_hash.values():
            copie.sort(key=punteggio_copia)  # tiene l'originale, non "copia (1)"
            for doppio in copie[1:]:
                doppio["motivo"] = "Doppioni_esatti"
                doppio["originale"] = copie[0]["path"]

    # ---- live photo iPhone: IMG_1234.HEIC + IMG_1234.MOV breve
    foto_per_nome = {}
    for x in info:
        if x["tipo"] == "foto":
            foto_per_nome[os.path.join(os.path.dirname(x["path"]),
                                       os.path.splitext(os.path.basename(x["path"]))[0].lower())] = x
    for x in info if "LivePhoto_video" in cerca else []:
        if x["tipo"] == "video" and not x["motivo"]:
            chiave = os.path.join(os.path.dirname(x["path"]), os.path.splitext(os.path.basename(x["path"]))[0].lower())
            if chiave in foto_per_nome:
                d = durata_video(x["path"])
                if d is None or d <= 4:
                    x["motivo"] = "LivePhoto_video"

    # ---- video brevi
    log("Controllo la durata dei video…")
    for x in info:
        if x["tipo"] == "video" and not x["motivo"]:
            d = durata_video(x["path"])
            x["durata"] = d
            if d is not None and d < secondi_minimi and "Video_brevi" in cerca:
                x["motivo"] = "Video_brevi"

    # ---- foto simili (stesso giorno, impronta vicina): tiene la più grande
    serve_immagine = cerca & {"Foto_simili", "Sfocate", "Mosse", "Scure_o_vuote", "Bassa_qualita", "Ricevute"}
    if Image is not None and serve_immagine:
        log("Analizzo le foto (può richiedere qualche minuto)…")
        candidati = [x for x in info if x["tipo"] == "foto" and not x["motivo"] and not e_screenshot(x["path"])]
        per_giorno = {}
        for i, x in enumerate(candidati):
            if stop.is_set():
                return []
            if i % 200 == 0 and i:
                log(f"  confrontate {i}/{len(candidati)}")
            a = analisi_immagine(x["path"])
            if a:
                x.update(a)
                per_giorno.setdefault(x["data"].date(), []).append(x)
        for gruppo in per_giorno.values() if "Foto_simili" in cerca else []:
            gruppo.sort(key=lambda x: x["data"])
            usati = set()
            for i, a in enumerate(gruppo):
                if id(a) in usati:
                    continue
                simili = [a]
                for b in gruppo[i + 1:]:
                    if (b["data"] - a["data"]).total_seconds() > 120:
                        break  # solo scatti a distanza di pochi minuti
                    if id(b) not in usati and distanza(a["dhash"], b["dhash"]) <= soglia_simili:
                        simili.append(b)
                if len(simili) > 1:
                    simili.sort(key=lambda x: (x["pixel"], x["dim"]), reverse=True)
                    for s in simili:
                        usati.add(id(s))
                    for s in simili[1:]:
                        s["motivo"] = "Foto_simili"
                        s["originale"] = simili[0]["path"]

    # ---- possibili inutili (solo suggerimenti: di default si tengono)
    log("Cerco foto e video probabilmente inutili…")
    for x in info:
        if x["motivo"]:
            continue
        if x["tipo"] == "video":
            if e_registrazione_schermo(x["path"]) and "Registrazioni_schermo" in cerca:
                x["motivo"] = "Registrazioni_schermo"
            elif ricevuta(x["path"]) and "Video_ricevuti" in cerca:
                x["motivo"] = "Video_ricevuti"
            continue
        if e_screenshot(x["path"]) or "contrasto" not in x:
            continue
        if sembra_screenshot(x):
            x["screenshot_auto"] = True
            continue
        prove, mp = [], x["pixel"] / 1e6
        scura = x["luminosita"] < 25 and x["contrasto"] < 40
        bruciata = x["luminosita"] > 240 and x["contrasto"] < 25
        if scura or bruciata or x["contrasto"] < 10:
            prove.append(("Scure_o_vuote", "quasi nera" if scura else "bruciata" if bruciata else "di un solo colore"))
        elif x["anisotropia"] >= 2.0 and x["nitidezza"] < 12:
            prove.append(("Mosse", f"dettagli persi in una direzione ({x['anisotropia']:.1f}×)"))
        elif x["nitidezza"] < 4 and x["contrasto"] >= 15:
            prove.append(("Sfocate", f"nitidezza {x['nitidezza']:.1f} (sotto 4)"))
        senza_exif = not x["fotocamera"]
        if senza_exif and (ricevuta(x["path"]) or x["pixel"] < 300_000 or x.get("formato") in ("GIF", "WEBP")):
            # niente dati della fotocamera: immagine arrivata da un'app, salvata da internet, sticker, miniatura
            prove.append(("Ricevute", "da app o internet" if ricevuta(x["path"]) else f"senza dati fotocamera, {mp:.2f} MP"))
        elif x["pixel"] < 300_000:
            prove.append(("Bassa_qualita", f"{x['larghezza']}×{x['altezza']} ({mp:.2f} MP)"))
        scelte = [(m, nota) for m, nota in prove if m in cerca]
        if scelte:
            x["motivo"], x["nota"] = scelte[0]
            x["anche"] = [m for m, _ in scelte[1:]]   # compare anche in queste schede
    # ---- destinazioni
    ops = []
    for x in info:
        d = x["data"]
        nome = os.path.basename(x["path"])
        if x["motivo"]:
            cartella = os.path.join(destinazione, CARTELLA_CONTROLLO, x["motivo"])
        elif e_screenshot(x["path"]) or x.get("screenshot_auto"):
            cartella = os.path.join(destinazione, "Screenshot", str(d.year))
        else:
            cartella = os.path.join(destinazione, "Foto", str(d.year), MESI[d.month - 1])
        if x["motivo"] == "_ignora":
            continue
        x["dest_cartella"] = cartella
        x["cerca_screenshot"] = "Screenshot" in cerca
        x["dest_nome"] = nome
        ops.append(x)
    log("Analisi completata.")
    return ops


# =========================================================================== esecuzione
def esegui(ops, destinazione, log=print, stop=None):
    stop = stop or threading.Event()
    os.makedirs(destinazione, exist_ok=True)
    reg = os.path.join(destinazione, REGISTRO)
    nuovo = not os.path.exists(reg)
    spostati = 0
    nuovi = {}  # percorso vecchio -> nuovo, per abbinare i doppioni alla versione tenuta
    with open(reg, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if nuovo:
            w.writerow(["da", "a", "motivo", "quando"])
        for i, x in enumerate(ops):
            if stop.is_set():
                break
            if os.path.dirname(x["path"]) == x["dest_cartella"]:
                continue  # già al posto giusto
            os.makedirs(x["dest_cartella"], exist_ok=True)
            dest = nome_libero(x["dest_cartella"], x["dest_nome"])
            try:
                shutil.move(x["path"], dest)
            except OSError as exc:
                log(f"  non spostato {x['path']}: {exc}")
                continue
            w.writerow([x["path"], dest, x["motivo"] or "catalogato", dt.datetime.now().isoformat(timespec="seconds")])
            nuovi[x["path"]] = dest
            spostati += 1
            if spostati % 200 == 0:
                log(f"  spostati {spostati}/{len(ops)}")
    salva_abbinamenti(ops, nuovi, destinazione)
    log(f"Fatto: {spostati} file spostati.")
    return spostati


ABBINAMENTI = "abbinamenti.json"


def salva_abbinamenti(ops, nuovi, destinazione):
    """Per ogni doppione/simile ricorda dove è finita la versione tenuta (usato da «Controlla»)."""
    import json
    path = os.path.join(destinazione, ABBINAMENTI)
    try:
        with open(path, encoding="utf-8") as f:
            dati = json.load(f)
    except Exception:
        dati = {}
    for x in ops:
        if x.get("originale") and x["path"] in nuovi:
            dati[nuovi[x["path"]]] = nuovi.get(x["originale"], x["originale"])
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dati, f, indent=1, ensure_ascii=False)


def annulla(destinazione, log=print):
    reg = os.path.join(destinazione, REGISTRO)
    if not os.path.exists(reg):
        log("Nessun registro trovato: niente da annullare.")
        return 0
    with open(reg, encoding="utf-8") as f:
        righe = list(csv.DictReader(f, delimiter=";"))
    rimessi = 0
    for r in reversed(righe):
        if os.path.exists(r["a"]) and not os.path.exists(r["da"]):
            os.makedirs(os.path.dirname(r["da"]), exist_ok=True)
            shutil.move(r["a"], r["da"])
            rimessi += 1
    os.rename(reg, reg + f".annullato_{dt.datetime.now():%Y%m%d_%H%M%S}")
    log(f"Annullato: {rimessi} file rimessi al loro posto.")
    return rimessi


# =========================================================================== report
def gb(n):
    if n >= 1024**3:
        return f"{n / 1024**3:.2f} GB"
    return f"{n / 1024**2:.1f} MB" if n >= 1024**2 else f"{max(1, round(n / 1024))} KB"


def riepilogo(ops):
    r = {"totale": len(ops), "dim_totale": sum(x["dim"] for x in ops)}
    for chiave in ("Doppioni_esatti", "Foto_simili", "Video_brevi", "LivePhoto_video"):
        sel = [x for x in ops if x["motivo"] == chiave]
        r[chiave] = (len(sel), sum(x["dim"] for x in sel))
    r["screenshot"] = sum(1 for x in ops if not x["motivo"] and e_screenshot(x["path"]))
    r["recuperabile"] = sum(v[1] for k, v in r.items() if isinstance(v, tuple))
    anni = {}
    for x in ops:
        if not x["motivo"]:
            anni[x["data"].year] = anni.get(x["data"].year, 0) + 1
    r["anni"] = dict(sorted(anni.items()))
    return r


def scrivi_report(ops, destinazione, prova=True):
    r = riepilogo(ops)
    os.makedirs(destinazione, exist_ok=True)
    righe = "".join(
        f"<tr><td>{html.escape(x['motivo'].replace('_', ' '))}</td><td>{html.escape(os.path.basename(x['path']))}</td>"
        f"<td>{gb(x['dim'])}</td><td>{html.escape(os.path.basename(x.get('originale', '')))}</td></tr>"
        for x in ops if x["motivo"])
    anni = " · ".join(f"<b>{a}</b>: {n}" for a, n in r["anni"].items())
    voci = [("Doppioni esatti", "Doppioni_esatti", "copie identiche: puoi eliminarle senza pensarci"),
            ("Foto simili", "Foto_simili", "scatti quasi uguali: tenuta la versione migliore"),
            ("Video brevi", "Video_brevi", "spesso aperti per sbaglio: dagli un'occhiata"),
            ("Video Live Photo", "LivePhoto_video", "i mini-video dell'iPhone: la foto resta")]
    box = "".join(f"<div class='box'><div class='n'>{r[k][0]}</div><div>{t}</div>"
                  f"<div class='s'>{gb(r[k][1])} · {d}</div></div>" for t, k, d in voci)
    pagina = f"""<!DOCTYPE html><html lang="it"><meta charset="utf-8"><title>Report Riordina Foto</title>
<style>body{{font:15px system-ui,Segoe UI,sans-serif;background:#0f1115;color:#e8eaf0;margin:0;padding:32px}}
h1{{margin:0 0 4px}}.dim{{color:#8b91a1}}.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:24px 0}}
.box{{background:#181b22;border:1px solid #262a33;border-radius:14px;padding:16px}}.n{{font-size:30px;font-weight:700;color:#3ddc97}}
.s{{color:#8b91a1;font-size:13px;margin-top:6px}}.big{{font-size:22px;background:#163d2c;color:#3ddc97;padding:14px 18px;border-radius:12px;display:inline-block}}
table{{width:100%;border-collapse:collapse;margin-top:16px;font-size:13px}}td,th{{padding:6px 8px;border-bottom:1px solid #262a33;text-align:left}}</style>
<h1>Riordina Foto {"– ANTEPRIMA (nulla è stato spostato)" if prova else "– eseguito"}</h1>
<div class="dim">{dt.datetime.now():%d/%m/%Y %H:%M} · {r['totale']} file analizzati · {gb(r['dim_totale'])}</div>
<div class="grid">{box}</div>
<div class="big">Spazio che puoi liberare: <b>{gb(r['recuperabile'])}</b></div>
<p class="dim">Screenshot separati: {r['screenshot']} · Foto e video catalogati per anno: {anni or '–'}</p>
<p class="dim">Nulla viene cancellato: i file dubbi finiscono in <b>{CARTELLA_CONTROLLO}</b>. Controllali e cancella tu.</p>
<h2>File da controllare</h2><table><tr><th>Motivo</th><th>File</th><th>Peso</th><th>Versione tenuta</th></tr>{righe}</table></html>"""
    path = os.path.join(destinazione, "report.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(pagina)
    return path, r


# =========================================================================== flusso unico: analizza -> controlla -> conferma
INUTILI = ("Sfocate", "Mosse", "Scure_o_vuote", "Bassa_qualita", "Ricevute", "Registrazioni_schermo", "Video_ricevuti",
           "Documenti_scontrini", "Schermi_fotografati", "Oggetti_promemoria", "Scatti_accidentali", "Senza_valore")


def gruppi(ops):
    """Raggruppa i risultati dell'analisi per la revisione.

    Restituisce un dizionario: chiave -> lista. Per Doppioni_esatti e Foto_simili ogni elemento è
    un gruppo [migliore, altre…]; per gli altri è la lista dei singoli file.
    """
    per_path = {x["path"]: x for x in ops}
    out = {k: [] for k in ("Doppioni_esatti", "Foto_simili", "Miniature_cache", "Video_brevi", "LivePhoto_video",
                           "Screenshot") + INUTILI}
    tmp = {"Doppioni_esatti": {}, "Foto_simili": {}}
    for x in ops:
        m = x["motivo"]
        if m in tmp and x.get("originale") in per_path:
            tmp[m].setdefault(x["originale"], []).append(x)
        elif m in ("Video_brevi", "LivePhoto_video", "Miniature_cache") or m in INUTILI:
            out[m].append(x)
            for altro in x.get("anche", ()):
                if altro in out:
                    out[altro].append(x)
        elif not m and (e_screenshot(x["path"]) or x.get("screenshot_auto")) and x.get("cerca_screenshot", True):
            out["Screenshot"].append(x)
    for m, d in tmp.items():
        for orig, altri in d.items():
            out[m].append([per_path[orig]] + sorted(altri, key=lambda a: a["path"]))
    # prima i casi più evidenti: le più sfocate, le più scure, le più piccole, i video più corti
    ordine = {"Sfocate": lambda x: x.get("nitidezza", 99), "Mosse": lambda x: x.get("nitidezza", 99),
              "Scure_o_vuote": lambda x: x.get("contrasto", 99), "Bassa_qualita": lambda x: x.get("pixel", 0),
              "Video_brevi": lambda x: x.get("durata") or 0, "Miniature_cache": lambda x: -x["dim"]}
    for m, chiave in ordine.items():
        out[m].sort(key=chiave)
    return out


def decisioni_predefinite(ops):
    """True = elimina. Di default si eliminano doppioni, simili peggiori e video delle Live Photo."""
    return {x["path"]: x["motivo"] in ("Doppioni_esatti", "Foto_simili", "LivePhoto_video", "Miniature_cache") for x in ops}


def cartella_finale(x, destinazione):
    d = x["data"]
    if e_screenshot(x["path"]) or x.get("screenshot_auto"):
        return os.path.join(destinazione, "Screenshot", str(d.year))
    return os.path.join(destinazione, "Foto", str(d.year), MESI[d.month - 1])


def completa(ops, elimina, destinazione, copia=False, cestino=None, log=print, stop=None, lascia=False):
    """Elimina (nel Cestino) i file scelti e sposta/copia tutti gli altri nella cartella finale.

    lascia=True: elimina solo gli scarti e lascia tutti gli altri file dove sono.
    """
    stop = stop or threading.Event()
    da_eliminare = [x["path"] for x in ops if elimina.get(x["path"])]
    eliminati = 0
    if da_eliminare:
        log(f"Sposto nel Cestino {len(da_eliminare)} file…")
        eliminati = cestino(da_eliminare) if cestino else 0
    restanti = [x for x in ops if not elimina.get(x["path"]) and os.path.exists(x["path"])]
    if lascia:
        log(f"Fatto: {eliminati} eliminati nel Cestino, gli altri {len(restanti)} file sono rimasti dove erano.")
        return eliminati, 0
    os.makedirs(destinazione, exist_ok=True)
    reg = os.path.join(destinazione, REGISTRO)
    nuovo = not os.path.exists(reg)
    fatti = 0
    with open(reg, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f, delimiter=";")
        if nuovo:
            w.writerow(["da", "a", "motivo", "quando"])
        for x in restanti:
            if stop.is_set():
                break
            cartella = cartella_finale(x, destinazione)
            os.makedirs(cartella, exist_ok=True)
            dest = nome_libero(cartella, os.path.basename(x["path"]))
            try:
                if copia:
                    shutil.copy2(x["path"], dest)
                else:
                    shutil.move(x["path"], dest)
                    w.writerow([x["path"], dest, "spostato", dt.datetime.now().isoformat(timespec="seconds")])
            except OSError as exc:
                log(f"  non riuscito {x['path']}: {exc}")
                continue
            fatti += 1
            if fatti % 200 == 0:
                log(f"  {fatti}/{len(restanti)} file {'copiati' if copia else 'spostati'}…")
    log(f"Fatto: {eliminati} eliminati nel Cestino, {fatti} {'copiati' if copia else 'spostati'} in {destinazione}.")
    return eliminati, fatti
